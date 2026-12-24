from abc import ABC, abstractmethod
from collections.abc import Iterator

import numpy as np


class STTAdapter(ABC):
    # The longest audio segments() takes at once. None: only chunk_seconds at a
    # time, which is right for an adapter that can't say when a word was spoken.
    piece_seconds: float | None = None

    @abstractmethod
    def transcribe(self, audio_chunk: np.ndarray) -> str:
        """Transcribe a numpy audio array (float32, 16kHz mono) to text."""
        ...

    def segments(self, audio: np.ndarray) -> Iterator[tuple[float, str]]:
        """(seconds from the start of this audio, text) of each stretch of speech, as they are ready.

        Batch mode uses this. The default is transcribe() as one stretch.
        """
        yield 0.0, self.transcribe(audio)
