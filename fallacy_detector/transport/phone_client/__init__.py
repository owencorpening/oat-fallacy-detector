import os
import pathlib
import queue
import socket
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

from fallacy_detector.transport.base import AudioSource, SourceError


_PAGE_RATE = b"const SAMPLE_RATE = 16000;"
_STOP = object()
MAX_BYTES = 16_000_000  # the page's longest chunk, 60 s, at 48 kHz is 11.5 MB
_CLIENT_HTML = (pathlib.Path(__file__).parent / "client.html").read_bytes()


def _local_ip() -> str:
    """This computer's address on the network it reaches the internet by. Nothing is sent."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


class _Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # on Windows this would let two runs share a port, and lose audio

    def __init__(self, address: tuple[str, int], audio: queue.SimpleQueue, sample_rate: int):
        super().__init__(address, _Handler)
        self.audio = audio
        self.page = _CLIENT_HTML.replace(_PAGE_RATE, b"const SAMPLE_RATE = %d;" % sample_rate)
        self.stopped = False  # no more audio is wanted
        self.lock = threading.Lock()  # so nothing is queued after _STOP

    def handle_error(self, request, client_address) -> None:
        """Phones lose their connection all the time."""
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


class _Handler(BaseHTTPRequestHandler):
    timeout = 60  # seconds without a byte, then the connection is dropped
    server: _Server

    def do_OPTIONS(self) -> None:
        self._respond(204, b"")

    def do_GET(self) -> None:
        if self.path == "/":
            self._respond(200, self.server.page, content_type="text/html; charset=utf-8")
        else:
            self._respond(404, b"not found")

    def do_POST(self) -> None:
        if self.path == "/chunk":
            self._chunk()
        elif self.path == "/stop":
            self._add(_STOP, b"stopped")
        else:
            self._respond(404, b"not found")

    def _chunk(self) -> None:
        length = self.headers.get("Content-Length")
        if length is None:
            self._respond(411, b"no length")
            return
        if not (length.isascii() and length.isdigit()):
            self._respond(400, b"not a length")
            return
        if int(length) > MAX_BYTES:
            self._respond(413, b"too long")
            return
        if int(length) % 4:
            self._respond(400, b"not audio")
            return
        body = self.rfile.read(int(length))
        if len(body) < int(length):  # the phone went away
            return
        chunk = np.frombuffer(body, dtype=np.float32).copy()
        if not np.isfinite(chunk).all():
            self._respond(400, b"not audio")
            return
        self._add(chunk, b"ok")

    def _add(self, item, answer: bytes) -> None:
        with self.server.lock:
            wanted = not self.server.stopped
            if wanted:
                self.server.stopped = item is _STOP
                self.server.audio.put(item)
        self._respond(200 if wanted else 410, answer if wanted else b"the check has already started")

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
        self._queue: queue.SimpleQueue = queue.SimpleQueue()  # not Queue: Ctrl+C as a wait ends can break its lock

        self._buf: list[np.ndarray] = []  # received, and not yet given out by chunks()

        try:
            self._server = _Server((host, port), self._queue, sample_rate)
        except (OSError, OverflowError) as e:
            raise SourceError(f"can't open the phone page on {host} port {port}: {getattr(e, 'strerror', None) or e}. "
                              "Another run may be using it; pipeline.phone in the config sets the port") from None

        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        address = _local_ip() if host in ("", "0.0.0.0") else host
        print(f"Phone client ready — open http://{address}:{self._server.server_port}/ in your browser",
              file=sys.stderr, flush=True)

    def chunks(self) -> Iterator[np.ndarray]:
        while True:
            try:
                data = self._queue.get(timeout=0.5)  # Windows can't interrupt a wait without a timeout
            except queue.Empty:
                continue
            if data is _STOP:
                break
            self._buf.append(data)
            while sum(map(len, self._buf)) >= self._chunk_size:
                combined = np.concatenate(self._buf)
                self._buf = [combined[self._chunk_size :]]
                yield combined[: self._chunk_size]

        if len(rest := self.rest()):
            yield rest

    def rest(self) -> np.ndarray:
        with self._server.lock:
            self._server.stopped = True
        while not self._queue.empty():
            if (data := self._queue.get()) is not _STOP:
                self._buf.append(data)
        blocks, self._buf = self._buf, []
        return np.concatenate(blocks) if blocks else np.empty(0, np.float32)

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
