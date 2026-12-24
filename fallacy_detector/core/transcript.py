"""Read plain text, SubRip (.srt) and WebVTT (.vtt) into one transcript."""
import html
import re
from dataclasses import dataclass, field

# 00:01:02.500 --> 00:01:04.000 (hours optional; SubRip uses a comma)
_TIME = r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})"
_TIMING = re.compile(rf"^\s*{_TIME}\s*-->\s*{_TIME}")
_SENTENCE_END = re.compile(r"[.?!][\"'”’)\]]*$")

# Rolling captions repeat a line only while the cues touch. The same words after
# a pause are the speaker repeating them, and are kept.
_TOUCHING_SECONDS = 0.1
# Unpunctuated captions still need places where a long transcript can be split.
_MAX_UNBROKEN_CHARS = 1000


class TranscriptError(Exception):
    """The input can't be read as a transcript. The message is for the user."""


@dataclass
class Cue:
    start: float | None  # seconds from the start of the recording; None for plain text
    text: str


@dataclass
class Transcript:
    text: str  # what the model sees
    cues: list[Cue] = field(default_factory=list)  # their texts, one character apart, make up text
    video_url: str | None = None  # a YouTube watch address, for links to a moment

    def time_at(self, position: int) -> float | None:
        """When the cue or audio chunk holding this offset in the text starts."""
        start, offset = None, 0
        for cue in self.cues:
            if offset > position:
                break
            start = cue.start
            offset += len(cue.text) + 1
        return start


def decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"
    else:
        encoding = "utf-8-sig"
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError:
        text = "\0"
    if "\0" in text:
        raise TranscriptError("this isn't UTF-8 or UTF-16 text; save it as UTF-8 plain text, .srt or .vtt")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def parse_transcript(data: bytes, captions: bool = False) -> Transcript:
    """Read a transcript. Captions are recognised by their content, so they also work on stdin.

    ``captions``: the input must be captions (it was named .srt or .vtt).
    Raises TranscriptError if there is nothing to check.
    """
    text = decode(data)
    is_vtt = text.startswith("WEBVTT")
    if captions or is_vtt or _starts_like_srt(text):
        cues = _drop_rolling_repeats(_read_cues(text, is_vtt))
        if not cues:
            raise TranscriptError("no captions with text found in it")
        transcript = Transcript(_join(cues), cues)
        words = re.sub(r"\[[^\]]*\]", "", transcript.text)  # [Music], [Applause]
    else:
        text = text.strip()
        transcript = Transcript(text, [Cue(None, text)])
        words = text
    if not re.search(r"\w", words):
        raise TranscriptError("it has no words to check")
    return transcript


def _starts_like_srt(text: str) -> bool:
    first = [line for line in text.split("\n") if line.strip()][:2]
    return any(_TIMING.match(line) for line in first)


def _seconds(hours: str | None, minutes: str, seconds: str, fraction: str) -> float:
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + float("0." + fraction)


def _read_cues(text: str, is_vtt: bool) -> list[tuple[float, float, list[str]]]:
    lines = text.split("\n")
    timings = [(i, m) for i, line in enumerate(lines) if (m := _TIMING.match(line))]
    cues = []
    for n, (i, m) in enumerate(timings):
        block = lines[i + 1:timings[n + 1][0] if n + 1 < len(timings) else len(lines)]
        if is_vtt:
            # An empty line ends a WebVTT cue. What follows is the next cue's
            # name, a NOTE or a STYLE block.
            block = block[:block.index("")] if "" in block else block
        else:
            # SubRip files in the wild have stray empty lines inside a cue, so
            # keep everything except the number that belongs to the next cue.
            while block and not block[-1].strip():
                block.pop()
            if n + 1 < len(timings) and block and block[-1].strip().isdigit():
                block.pop()
        g = m.groups()
        cues.append((_seconds(*g[:4]), _seconds(*g[4:]), [t for t in map(_clean, block) if t]))
    return cues


def _clean(line: str) -> str:
    line = re.sub(r"<v(?:\.[^\s>]*)?\s+([^>]+)>", r"\1: ", line)  # WebVTT speaker name
    line = re.sub(r"</?[a-zA-Z][^>]*>|<[\d:.]+>|\{\\[^}]*\}", "", line)  # styling and word times
    return " ".join(html.unescape(line).split())


def _drop_rolling_repeats(raw: list[tuple[float, float, list[str]]]) -> list[Cue]:
    cues = []
    shown: list[str] = []  # the lines of the cue before
    shown_until = None
    for start, end, lines in raw:
        repeated = 0
        if shown_until is not None and start - shown_until <= _TOUCHING_SECONDS:
            for k in range(min(len(shown), len(lines)), 0, -1):
                if shown[-k:] == lines[:k]:
                    repeated = k
                    break
        if lines[repeated:]:
            cues.append(Cue(start, " ".join(lines[repeated:])))
        shown, shown_until = lines, end
    return cues


def _join(cues: list[Cue]) -> str:
    """One text, with line breaks where a long transcript may be split."""
    out = ""
    unbroken = 0
    for cue in cues:
        out += cue.text
        unbroken = 0 if _SENTENCE_END.search(cue.text) else unbroken + len(cue.text)
        if unbroken == 0 or unbroken > _MAX_UNBROKEN_CHARS:
            out += "\n"
            unbroken = 0
        else:
            out += " "
    return out.strip()
