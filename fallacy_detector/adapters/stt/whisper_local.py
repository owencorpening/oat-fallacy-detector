import sys
from collections.abc import Iterator

import numpy as np
from fallacy_detector.adapters.llm.base import SetupError
from fallacy_detector.adapters.stt.base import STTAdapter

try:
    from faster_whisper import WhisperModel
except ModuleNotFoundError as e:
    # pyproject.toml leaves it out there, because onnxruntime, which it needs, has no build for 3.15 (2026-12-27).
    if e.name == "faster_whisper" and sys.version_info >= (3, 15):
        raise SetupError("--stt whisper-local doesn't work on Python 3.15 yet. Install fallacy-detector with Python 3.14 or "
                         "older (uv tool install --python 3.14 fallacy-detector), or use another --stt") from None
    raise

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
