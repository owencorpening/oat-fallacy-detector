import numpy as np
from fallacy_detector.adapters.llm.base import SetupError
from fallacy_detector.adapters.stt.base import STTAdapter


class OpenAIWhisperAdapter(STTAdapter):
    """Stub — not yet implemented."""

    def __init__(self):
        raise SetupError("openai-whisper doesn't work yet; use groq or whisper-local")

    def transcribe(self, audio_chunk: np.ndarray) -> str:
        raise NotImplementedError
