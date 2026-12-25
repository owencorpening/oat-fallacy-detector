from abc import ABC, abstractmethod
from collections.abc import Iterator
import numpy as np


class SourceError(Exception):
    """The audio can't be had, with a message for the user."""


class AudioSource(ABC):
    # True if the first chunk is the start of a recording, so positions in the audio are times in it.
    timed = False
    # True if the audio is happening now, so what was heard can't be read again.
    live = False
    video_url: str | None = None  # a YouTube watch address, for links to a moment
    title: str | None = None  # the video's

    @abstractmethod
    def chunks(self) -> Iterator[np.ndarray]:
        """Yields float32 16kHz mono audio chunks."""
        ...

    def rest(self) -> np.ndarray:
        """After Ctrl+C on a live source: the audio it has and chunks() hadn't given out yet."""
        return np.empty(0, np.float32)
