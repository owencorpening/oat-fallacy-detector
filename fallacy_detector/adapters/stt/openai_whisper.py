"""OpenAI's speech-to-text, and any server with its transcription API.

Checked against OpenAI's docs on 2026-12-25:
https://developers.openai.com/api/docs/guides/speech-to-text
https://developers.openai.com/api/reference/resources/audio/subresources/transcriptions/methods/create

Only Whisper models say when each phrase was spoken, and OpenAI shuts its own one,
whisper-1, down on 2027-02-26. gpt-transcribe gives the text alone.
"""
import uuid
from collections.abc import Iterator

import numpy as np

from fallacy_detector.adapters.llm.base import SetupError
from fallacy_detector.adapters.openai_server import OPENAI_URL, TIMEOUT_SECONDS, OpenAIServer
from fallacy_detector.adapters.stt.audio import BYTES_PER_SAMPLE, to_wav_bytes
from fallacy_detector.adapters.stt.base import STTAdapter

DEFAULT_MODEL = "gpt-transcribe"
MAX_UPLOAD_BYTES = 25_000_000  # "files up to 25 MB", in the guide above

# Without phrase times a flag gets the start of its piece, so those pieces are shorter.
_TIMED_PIECE_SECONDS = 600.0
_UNTIMED_PIECE_SECONDS = 60.0
# The end of a recording can be a few samples long, which a service may refuse
# as too short. Silence after it changes nothing.
_SHORTEST_SECONDS = 0.5


class OpenAIWhisperAdapter(STTAdapter):
    def __init__(
        self,
        api_key: str | None = None,
        model: str = DEFAULT_MODEL,
        base_url: str = OPENAI_URL,
        timeout_seconds: float = TIMEOUT_SECONDS,
        sample_rate: int = 16000,
    ):
        self._server = OpenAIServer(base_url, "/audio/transcriptions", api_key, model, timeout_seconds,
                                    "openai-whisper", "transcription")
        self._model = model
        self._sample_rate = sample_rate
        self._timed = "whisper" in model.lower()
        self.piece_seconds = min(_TIMED_PIECE_SECONDS if self._timed else _UNTIMED_PIECE_SECONDS,
                                 0.95 * MAX_UPLOAD_BYTES / (BYTES_PER_SAMPLE * sample_rate))

    def _ask(self, audio: np.ndarray, response_format: str) -> dict:
        short = int(_SHORTEST_SECONDS * self._sample_rate) - len(audio)
        if short > 0:
            audio = np.pad(audio, (0, short))
        wav = to_wav_bytes(audio, self._sample_rate)
        if len(wav) > MAX_UPLOAD_BYTES:  # only with --realtime: the other pieces are cut to fit
            raise SetupError(f"chunk_seconds makes uploads of {len(wav) / 1e6:.0f} MB, and OpenAI takes 25 MB at most; "
                             "make it shorter")
        boundary = uuid.uuid4().hex
        fields = "".join(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
            for name, value in [("model", self._model), ("response_format", response_format)])
        head = (f'{fields}--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="audio.wav"\r\n'
                "Content-Type: audio/wav\r\n\r\n")
        body = head.encode() + wav + f"\r\n--{boundary}--\r\n".encode()
        data = self._server.post(body, f"multipart/form-data; boundary={boundary}")
        if not isinstance(data.get("text"), str):  # an empty text is silence; no text at all is not
            raise self._server.wrong_format()
        return data

    def transcribe(self, audio_chunk: np.ndarray) -> str:
        return self._ask(audio_chunk, "json")["text"].strip()

    def segments(self, audio: np.ndarray) -> Iterator[tuple[float, str]]:
        data = self._ask(audio, "verbose_json" if self._timed else "json")
        try:
            found = [(float(s["start"]), s["text"].strip()) for s in data.get("segments") or []]
        except (KeyError, TypeError, ValueError, AttributeError):
            found = []
        if any(text for _, text in found):
            yield from found
        else:  # no times, but never lose the text
            yield 0.0, data["text"].strip()
