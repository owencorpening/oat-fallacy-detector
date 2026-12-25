from collections.abc import Iterator
import av
import numpy as np

from fallacy_detector.transport.base import AudioSource
from fallacy_detector.transport.open_audio import open_audio

# av.open handles HTTP, RTSP, and HLS transparently via ffmpeg.
# For RTSP: rtsp://host/path
# For HLS:  http://host/playlist.m3u8
# For HTTP MP3/AAC: http://host/stream.mp3


class StreamURLAudioSource(AudioSource):
    live = True  # it may be, and there is no way to tell

    def __init__(self, url: str, chunk_seconds: float = 5.0, sample_rate: int = 16000):
        self._url = url
        self._chunk_size = int(chunk_seconds * sample_rate)
        self._sample_rate = sample_rate
        self._buf: list[np.ndarray] = []  # decoded, and not yet given out by chunks()

    def chunks(self) -> Iterator[np.ndarray]:
        options = {
            "rtsp_transport": "tcp",   # more reliable than UDP for RTSP
            "stimeout": "5000000",     # 5s connection timeout (microseconds)
            "reconnect": "1",          # HTTP: a file's server may hang up while a long piece is transcribed
        }
        container = open_audio(self._url, "the stream", options)
        resampler = av.AudioResampler(format="fltp", layout="mono", rate=self._sample_rate)

        buf_len = 0

        def _drain(frame) -> Iterator[np.ndarray]:
            nonlocal buf_len
            for rf in resampler.resample(frame):
                arr = rf.to_ndarray()[0]
                self._buf.append(arr)
                buf_len += len(arr)
                while buf_len >= self._chunk_size:
                    combined = np.concatenate(self._buf)
                    remainder = combined[self._chunk_size :]
                    self._buf = [remainder] if len(remainder) else []
                    buf_len = len(remainder)
                    yield combined[: self._chunk_size]

        try:
            for frame in container.decode(audio=0):
                yield from _drain(frame)
            # flush resampler
            yield from _drain(None)
        finally:
            container.close()

        # yield final partial chunk if any audio remains
        if len(rest := self.rest()):
            yield rest

    def rest(self) -> np.ndarray:
        blocks, self._buf = self._buf, []
        return np.concatenate(blocks) if blocks else np.empty(0, np.float32)
