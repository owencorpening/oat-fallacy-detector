"""Join a source's short chunks into long pieces for transcription, cut at pauses.

Whisper drops or invents words where a cut lands in speech, so batch mode makes
few cuts and puts them where nobody is talking.
"""
from collections.abc import Iterator

import numpy as np

_FRAME_SECONDS = 0.02
_PAUSE_SECONDS = 0.3
# Quieter than this share of the piece's usual level counts as a pause.
_PAUSE_LEVEL = 0.2


def find_pause(audio: np.ndarray, sample_rate: int) -> int:
    """Where to cut: the middle of the quietest moment in the second half, or anywhere if that half has no pause."""
    frame = max(1, int(_FRAME_SECONDS * sample_rate))
    count = len(audio) // frame
    width = round(_PAUSE_SECONDS / _FRAME_SECONDS)
    if count < 2 * width:
        return len(audio)
    energy = np.square(audio[: count * frame], dtype=np.float32).reshape(count, frame).mean(axis=1)
    level = np.convolve(energy, np.ones(width) / width, mode="valid")  # of each 0.3 s
    half = len(level) // 2
    best = half + int(np.argmin(level[half:]))
    if level[best] > _PAUSE_LEVEL**2 * energy.mean():
        earlier = int(np.argmin(level))
        if level[earlier] <= _PAUSE_LEVEL**2 * energy.mean():
            best = earlier
    moment = energy[best : best + width]
    # The quietest frame of it; of equally quiet ones, the one nearest the middle.
    quietest = np.flatnonzero(moment == moment.min())
    middle = quietest[np.argmin(np.abs(quietest - width // 2))]
    return int(best + middle) * frame + frame // 2


class Pieces:
    """Collects chunks and gives back (first sample, audio) pieces. No sample is lost or repeated."""

    def __init__(self, seconds: float | None, sample_rate: int):
        """With seconds None, every chunk is a piece of its own."""
        self._limit = max(1, int(seconds * sample_rate)) if seconds else None
        self._sample_rate = sample_rate
        self._start = 0
        self._chunks: list[np.ndarray] = []
        self._length = 0

    def add(self, chunk: np.ndarray) -> Iterator[tuple[int, np.ndarray]]:
        self._chunks.append(chunk)
        self._length += len(chunk)
        while self._limit is None or self._length > self._limit:
            audio = self._join()
            cut = len(audio) if self._limit is None else find_pause(audio[: self._limit], self._sample_rate)
            start = self._start
            # A copy, so that the piece's memory is freed.
            self._chunks, self._length, self._start = [audio[cut:].copy()], len(audio) - cut, start + cut
            yield start, audio[:cut]
            if self._limit is None:
                break

    def rest(self) -> tuple[int, np.ndarray] | None:
        """What has been added and not given back yet."""
        if not self._length:
            return None
        piece = self._start, self._join()
        self._chunks, self._length, self._start = [], 0, self._start + self._length
        return piece

    def _join(self) -> np.ndarray:
        return self._chunks[0] if len(self._chunks) == 1 else np.concatenate(self._chunks)
