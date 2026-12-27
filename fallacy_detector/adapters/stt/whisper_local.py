from collections.abc import Iterator

import numpy as np
from faster_whisper import WhisperModel
from fallacy_detector.adapters.stt.base import STTAdapter

DEFAULT_MODEL_SIZE = "small"


class WhisperLocalAdapter(STTAdapter):
    # Whisper works in 30 s windows, so longer pieces gain nothing here and cost memory.
    piece_seconds = 600.0

    def __init__(self, model_size: str = DEFAULT_MODEL_SIZE):
        self._model = WhisperModel(model_size, device="cpu", compute_type="int8")

    def transcribe(self, audio_chunk: np.ndarray) -> str:
        return " ".join(text for _, text in self.segments(audio_chunk)).strip()

    def segments(self, audio: np.ndarray) -> Iterator[tuple[float, str]]:
        found, _ = self._model.transcribe(audio, vad_filter=True)
        for segment in found:  # decoded one by one, so stopping early keeps what is done
            yield segment.start, segment.text.strip()
