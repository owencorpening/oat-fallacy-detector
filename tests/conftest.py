import importlib.util
import wave
import struct
import numpy as np
import pytest

from fallacy_detector.adapters.llm.base import BatchResult, LLMAdapter, Reply
from fallacy_detector.adapters.stt.base import STTAdapter
from fallacy_detector.core.fallacies import FallacyResult

# pyproject.toml leaves it out on Python 3.15.
needs_faster_whisper = pytest.mark.skipif(
    importlib.util.find_spec("faster_whisper") is None, reason="needs faster-whisper, which isn't installed")


def make_wav(path: str, duration_seconds: float = 10.0, sample_rate: int = 16000) -> None:
    n = int(duration_seconds * sample_rate)
    samples = (np.sin(2 * np.pi * 440 * np.arange(n) / sample_rate) * 8000).astype(np.int16)
    with wave.open(path, "w") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sample_rate)
        f.writeframes(samples.tobytes())


@pytest.fixture
def audio_file(tmp_path):
    path = str(tmp_path / "test.wav")
    make_wav(path, duration_seconds=12.0)
    return path


@pytest.fixture
def short_audio_file(tmp_path):
    path = str(tmp_path / "short.wav")
    make_wav(path, duration_seconds=3.0)
    return path


class FixedSTT(STTAdapter):
    def __init__(self, text: str):
        self._text = text

    def transcribe(self, audio_chunk: np.ndarray) -> str:
        return self._text


class FixedLLM(LLMAdapter):
    def __init__(self, result: FallacyResult | None):
        self._result = result
        self.calls: list[tuple[str, list[str]]] = []
        self.batch_calls: list[str] = []

    def classify(self, transcript: str, context: list[str]) -> FallacyResult | None:
        self.calls.append((transcript, context))
        return self._result

    def ask(self, prompt: str) -> Reply:
        raise AssertionError("FixedLLM answers classify_all directly")

    def classify_all(self, transcript: str) -> BatchResult:
        self.batch_calls.append(transcript)
        return BatchResult(results=[self._result] if self._result else [])


class ScriptedLLM(LLMAdapter):
    """Batch mode with fake raw replies: a str, a Reply, an exception, or a function of the prompt."""

    def __init__(self, reply):
        self._reply = reply
        self.prompts: list[str] = []

    def classify(self, transcript: str, context: list[str]) -> FallacyResult | None:
        raise AssertionError("batch mode must not call classify")

    def ask(self, prompt: str) -> Reply:
        self.prompts.append(prompt)
        reply = self._reply(prompt) if callable(self._reply) else self._reply
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, Reply) else Reply(reply)


@pytest.fixture
def straw_man_result():
    return FallacyResult(
        name="Straw Man",
        confidence=0.91,
        trigger_phrase="so you're saying we should ban everything",
    )
