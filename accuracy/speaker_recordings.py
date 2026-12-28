"""python -m accuracy.speaker_recordings: recordings with known speakers, for accuracy.speakers.

    ami WORDS_FOLDER MEETING OUT.vtt     a transcript from the AMI corpus's word files
    mix LIBRISPEECH_FOLDER ID ID OUT     OUT.wav and OUT.vtt: two readers taking turns and talking over each other

Both corpora are CC BY 4.0. Where to get them: docs/evaluations/speaker-labels.md. Nothing is downloaded here.
"""
import html
import random
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from accuracy.speakers import RATE, Phrase

PAUSE = 0.5  # seconds: a longer one starts a new phrase
LONGEST = 8.0  # seconds, about a caption


def clock(seconds: float) -> str:
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}.{ms % 1000:03}"


def to_vtt(phrases: list[Phrase]) -> str:
    cues = [f"{clock(p.start)} --> {clock(p.end)}\n<v {p.name}>{html.escape(p.text, quote=False)}\n"
            for p in sorted(phrases, key=lambda p: p.start)]
    return "\n".join(["WEBVTT\n", *cues])


def ami_phrases(xml: str | bytes, name: str) -> list[Phrase]:
    """One person's words, cut into phrases at pauses, ends of sentences and every LONGEST seconds."""
    phrases, words, start, end = [], [], 0.0, 0.0

    def finish():
        if words:
            phrases.append(Phrase(start, end, " ".join(words), name))
            words.clear()

    for w in ET.fromstring(xml).iter("w"):
        if w.get("punc"):
            if words:
                words[-1] += w.text or ""
                if w.text in (".", "?", "!"):
                    finish()
            continue
        if not w.text or w.get("starttime") is None or w.get("endtime") is None:
            continue
        a, b = float(w.get("starttime")), float(w.get("endtime"))
        if words and (a - end > PAUSE or b - start > LONGEST):
            finish()
        if not words:
            start = a
        words.append(w.text)
        end = b
    finish()
    return phrases


def ami(folder: Path, meeting: str) -> list[Phrase]:
    files = sorted(folder.glob(f"{meeting}.*.words.xml"))
    if not files:
        sys.exit(f"no {meeting}.*.words.xml in {folder}")
    return [p for f in files for p in ami_phrases(f.read_bytes(), f"Person {f.name.split('.')[1]}")]


def plan(lengths: dict[str, list[float]], minutes: float, seed: int = 1) -> list[tuple[str, int, float]]:
    """(reader, which of their clips, when it starts). The readers take turns.

    Two turns in five begin before the one before has ended, by half a second to two seconds.
    After every third turn the other reader also puts a short clip in the middle of it.
    """
    rng = random.Random(seed)
    readers = list(lengths)
    left = {r: list(range(len(lengths[r]))) for r in readers}
    until = dict.fromkeys(readers, 0.0)  # when each has finished: nobody talks over themselves
    placed, now, turn = [], 0.5, 0
    while now < minutes * 60:
        reader, other = readers[turn % 2], readers[1 - turn % 2]
        if not left[reader]:
            break
        now = max(now, until[reader] + 0.1)
        clip = left[reader].pop(0)
        length = lengths[reader][clip]
        placed.append((reader, clip, now))
        until[reader] = now + length
        if turn % 3 == 2:
            short = min(left[other], key=lambda c: lengths[other][c], default=None)
            middle = now + (length - lengths[other][short]) / 2 if short is not None else 0
            if short is not None and lengths[other][short] < length - 1 and middle > until[other]:
                left[other].remove(short)
                placed.append((other, short, middle))
                until[other] = middle + lengths[other][short]
        now += length + (-min(rng.uniform(0.5, 2.0), length / 2) if rng.random() < 0.4 else rng.uniform(0.1, 0.6))
        turn += 1
    return placed


def mix(folder: Path, readers: list[str], minutes: float = 5):
    import numpy as np

    from fallacy_detector.transport.file import FileAudioSource

    clips: dict[str, list] = {}
    for reader in readers:
        lines = [line.split(" ", 1) for f in sorted((folder / reader).glob("*/*.trans.txt")) for line in f.read_text().splitlines()]
        clips[reader] = []
        for name, text in lines:
            sound = np.concatenate(list(FileAudioSource(str(folder / reader / name.split("-")[1] / f"{name}.flac"), sample_rate=RATE).chunks()))
            loud = np.flatnonzero(np.abs(sound) > 0.02 * np.abs(sound).max())  # the silence at both ends isn't speech
            sound = sound[loud[0]:loud[-1] + 1]
            clips[reader].append((sound * 0.08 / np.sqrt(np.mean(sound ** 2)), text.lower()))
    placed = plan({r: [len(s) / RATE for s, _ in c] for r, c in clips.items()}, minutes)
    phrases = [Phrase(at, at + len(clips[r][c][0]) / RATE, clips[r][c][1], f"Reader {r}") for r, c, at in placed]
    audio = np.zeros(int((max(p.end for p in phrases) + 0.5) * RATE), dtype=np.float32)
    for r, c, at in placed:
        first = int(at * RATE)
        audio[first:first + len(clips[r][c][0])] += clips[r][c][0]
    return audio, phrases


def main() -> None:
    match sys.argv[1:]:
        case ["ami", folder, meeting, out]:
            Path(out).write_text(to_vtt(ami(Path(folder), meeting)), encoding="utf-8")
        case ["mix", folder, one, two, out]:
            from fallacy_detector.adapters.stt.audio import to_wav_bytes

            audio, phrases = mix(Path(folder), [one, two])
            Path(f"{out}.wav").write_bytes(to_wav_bytes(audio, RATE))
            Path(f"{out}.vtt").write_text(to_vtt(phrases), encoding="utf-8")
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
