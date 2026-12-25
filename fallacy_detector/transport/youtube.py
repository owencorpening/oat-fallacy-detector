from collections.abc import Callable
from urllib.parse import urljoin

import yt_dlp

from fallacy_detector.core.transcript import Transcript, TranscriptError, decode, parse_transcript
from fallacy_detector.transport.base import SourceError
from fallacy_detector.transport.stream_url import StreamURLAudioSource


def _extract(ydl, url: str) -> dict:
    try:
        return ydl.extract_info(url, download=False)
    except yt_dlp.utils.YoutubeDLError as e:
        raise SourceError(f"can't get the video: {str(e).removeprefix('ERROR: ')}") from None


def _audio_info(url: str) -> dict:
    opts = {
        "format": "bestaudio/best",
        "quiet": True,
        "no_warnings": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        return _extract(ydl, url)


def watch_url(info: dict) -> str | None:
    """The video's address, whichever form the user gave. None for other sites yt-dlp can read."""
    if info.get("extractor_key") != "Youtube" or not info.get("id"):
        return None
    return f"https://www.youtube.com/watch?v={info['id']}"


def fetch_captions(url: str, log: Callable[[str], None]) -> tuple[str, Transcript] | None:
    """("manual" or "automatic", transcript) in the language spoken, or None if there is nothing usable."""
    opts = {"quiet": True, "no_warnings": True, "ignore_no_formats_error": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = _extract(ydl, url)
        if info.get("is_live"):  # its captions so far are not the whole transcript
            return None
        language = info.get("language")
        for kind, tracks in (
            ("manual", info.get("subtitles") or {}),
            ("automatic", info.get("automatic_captions") or {}),
        ):
            track = _pick_track(tracks, language)
            if track is None:
                continue
            try:
                transcript = parse_transcript(_download(ydl, track["url"]), captions=True)
                transcript.video_url = watch_url(info)
                transcript.title = info.get("title")
                return kind, transcript
            except (OSError, yt_dlp.utils.YoutubeDLError, TranscriptError) as e:
                log(f"Couldn't use the {kind} captions: {e}")
    return None


def _pick_track(tracks: dict, language: str | None) -> dict | None:
    """The WebVTT track in the video's own language, never a translation."""
    usable = {}
    for code, formats in tracks.items():
        # "tlang" marks YouTube's machine translations of another track.
        vtt = [f for f in formats if f.get("ext") == "vtt" and f.get("url") and "tlang=" not in f["url"]]
        if vtt:
            # The same captions may also be offered as a playlist; prefer the plain file.
            usable[code] = min(vtt, key=lambda f: "m3u8" in (f.get("protocol") or ""))
    original = [code for code in usable if code.endswith("-orig")]
    if original:
        return usable[original[0]]
    wanted = (language or "en").split("-")[0].lower()
    # Exact code first, then variants such as en-GB.
    matches = sorted((c for c in usable if c.split("-")[0].lower() == wanted), key=lambda c: (c != language, len(c)))
    if matches:
        return usable[matches[0]]
    if language is None and len(usable) == 1:
        return next(iter(usable.values()))
    return None


def _download(ydl, url: str) -> bytes:
    data = ydl.urlopen(url).read()
    if not data.startswith(b"#EXTM3U"):
        return data
    parts = [line for line in decode(data).split("\n") if line.strip() and not line.startswith("#")]
    return "\n\n".join(decode(ydl.urlopen(urljoin(url, part.strip())).read()) for part in parts).encode()


class YouTubeAudioSource(StreamURLAudioSource):
    def __init__(self, url: str, chunk_seconds: float = 5.0, sample_rate: int = 16000):
        info = _audio_info(url)
        super().__init__(info["url"], chunk_seconds=chunk_seconds, sample_rate=sample_rate)
        self.live = bool(info.get("is_live"))
        self.timed = not self.live  # a live stream starts at "now", not at 0:00
        self.video_url = watch_url(info)
        self.title = info.get("title")
