from collections.abc import Iterator

import numpy as np
from groq import Groq
from fallacy_detector.adapters.stt.audio import BYTES_PER_SAMPLE, to_wav_bytes
from fallacy_detector.adapters.stt.base import STTAdapter

# Groq takes files of up to 25 MB, on every plan, unless they come from a web
# address (https://console.groq.com/docs/speech-to-text, read 2026-12-24).
MAX_UPLOAD_BYTES = 25_000_000


class GroqWhisperAdapter(STTAdapter):
    def __init__(self, api_key: str, model: str = "whisper-large-v3-turbo", sample_rate: int = 16000):
        self._client = Groq(api_key=api_key)
        self._model = model
        self._sample_rate = sample_rate
        self.piece_seconds = min(600.0, 0.95 * MAX_UPLOAD_BYTES / (BYTES_PER_SAMPLE * sample_rate))

    def transcribe(self, audio_chunk: np.ndarray) -> str:
        wav = to_wav_bytes(audio_chunk, self._sample_rate)
        result = self._client.audio.transcriptions.create(
            file=("chunk.wav", wav, "audio/wav"),
            model=self._model,
            response_format="text",
        )
        return result.strip() if isinstance(result, str) else result.text.strip()

    def segments(self, audio: np.ndarray) -> Iterator[tuple[float, str]]:
        result = self._client.audio.transcriptions.create(
            file=("piece.wav", to_wav_bytes(audio, self._sample_rate), "audio/wav"),
            model=self._model,
            response_format="verbose_json",  # the text with each segment's time
        )
        found = getattr(result, "segments", None)
        if not found:
            yield 0.0, result.text.strip()
            return
        for segment in found:
            yield float(segment["start"]), segment["text"].strip()
