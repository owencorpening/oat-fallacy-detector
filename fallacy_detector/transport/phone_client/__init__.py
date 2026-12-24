import pathlib
import queue
import socket
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

from fallacy_detector.transport.base import AudioSource


def _local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()

_STOP = object()
_CLIENT_HTML = (pathlib.Path(__file__).parent / "client.html").read_bytes()


class _Handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self) -> None:
        self._respond(204, b"")

    def do_GET(self) -> None:
        if self.path == "/":
            self._respond(200, _CLIENT_HTML, content_type="text/html; charset=utf-8")
        else:
            self._respond(404, b"not found")

    def do_POST(self) -> None:
        if self.path == "/chunk":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length)
            chunk = np.frombuffer(body, dtype=np.float32).copy()
            self.server._audio_queue.put(chunk)
            self._respond(200, b"ok")
        elif self.path == "/stop":
            self.server._audio_queue.put(_STOP)
            self._respond(200, b"stopped")
        else:
            self._respond(404, b"not found")

    def _respond(self, code: int, body: bytes, content_type: str = "text/plain") -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_) -> None:
        pass


class PhoneClientAudioSource(AudioSource):
    live = True

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 8765,
        chunk_seconds: float = 5.0,
        sample_rate: int = 16000,
    ):
        self._chunk_size = int(chunk_seconds * sample_rate)
        self._sample_rate = sample_rate
        self._queue: queue.Queue = queue.Queue()

        self._server = ThreadingHTTPServer((host, port), _Handler)
        self._server._audio_queue = self._queue

        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        ip = _local_ip()
        print(f"Phone client ready — open http://{ip}:{port}/ in your browser", file=sys.stderr, flush=True)

    def chunks(self) -> Iterator[np.ndarray]:
        buf: list[np.ndarray] = []
        buf_len = 0

        while True:
            data = self._queue.get()
            if data is _STOP:
                break
            buf.append(data)
            buf_len += len(data)
            while buf_len >= self._chunk_size:
                combined = np.concatenate(buf)
                yield combined[: self._chunk_size]
                remainder = combined[self._chunk_size :]
                buf = [remainder] if len(remainder) else []
                buf_len = len(remainder)

        if buf:
            combined = np.concatenate(buf)
            if len(combined):
                yield combined

    def close(self) -> None:
        self._server.shutdown()
