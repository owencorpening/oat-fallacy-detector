# Requires audio hardware + sounddevice + PortAudio.
import contextlib
import queue
import sys
from collections.abc import Iterator
import numpy as np

from fallacy_detector.transport.base import AudioSource, SourceError

try:
    import sounddevice as sd
except OSError as e:  # the package is there, but not the system library it needs
    raise SourceError(f"can't use the microphone: {e}. On Linux: sudo apt install libportaudio2") from None
except ImportError:
    raise
except Exception as e:  # PortAudioError, which can't be imported: the library is there, but finds no sound system
    raise SourceError(f"can't use the microphone: {e}") from None


class MicrophoneAudioSource(AudioSource):
    live = True

    def __init__(self, chunk_seconds: float = 5.0, sample_rate: int = 16000):
        self._chunk_size = int(chunk_seconds * sample_rate)
        self._sample_rate = sample_rate
        self._queue: queue.SimpleQueue[np.ndarray] = queue.SimpleQueue()  # not Queue: Ctrl+C as a wait ends can break its lock
        self._buf: list[np.ndarray] = []  # heard, and not yet given out by chunks()
        self._lost = False

    def _callback(self, indata: np.ndarray, frames: int, time, status) -> None:
        self._queue.put(indata.copy())
        if status and status.input_overflow and not self._lost:
            self._lost = True
            print("\nWarning: some audio from the microphone was lost (this computer couldn't keep up).", file=sys.stderr)

    def chunks(self) -> Iterator[np.ndarray]:
        with contextlib.ExitStack() as stack:
            try:
                stack.enter_context(sd.InputStream(
                    samplerate=self._sample_rate,
                    channels=1,
                    dtype="float32",
                    callback=self._callback,
                    blocksize=1024,
                ))
            except (sd.PortAudioError, ValueError) as e:  # ValueError: no such device
                raise SourceError(f"can't use the microphone: {e}") from None
            print("Listening via microphone... (press Ctrl+C to stop)", file=sys.stderr)
            while True:
                try:
                    self._buf.append(self._queue.get(timeout=0.5))  # Windows can't interrupt a wait without a timeout
                except queue.Empty:
                    continue
                if sum(map(len, self._buf)) >= self._chunk_size:
                    audio = np.concatenate(self._buf).flatten()
                    self._buf = []
                    yield audio

    def rest(self) -> np.ndarray:
        while not self._queue.empty():
            self._buf.append(self._queue.get())
        blocks, self._buf = self._buf, []
        return np.concatenate(blocks).flatten() if blocks else np.empty(0, np.float32)
