"""Serves the --watch page and the one recording it plays, to this computer only, until Ctrl+C."""
import mimetypes
import os
import re
import secrets
import sys
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_BLOCK = 256 * 1024


class WatchServer(ThreadingHTTPServer):
    """Listens on 127.0.0.1, on a free port. Everything is under an unguessable path, so that
    other web pages and other users of this computer can't find the recording."""
    daemon_threads = True

    def __init__(self, page: Callable[[str | None], str], policy: str, media_path: str | None = None):
        """page is given the recording's address, or None if there is no media_path."""
        super().__init__(("127.0.0.1", 0), _Handler)
        self.home = f"/{secrets.token_urlsafe(16)}/"
        self.media = f"{self.home}recording" if media_path else None
        self.media_path = media_path
        self.policy = policy
        self.html = page(self.media).encode("utf-8", "replace")
        self.host = f"127.0.0.1:{self.server_port}"
        self.url = f"http://{self.host}{self.home}"

    def handle_error(self, request, client_address) -> None:
        """A browser drops connections all the time, for example on every jump in a video."""
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: WatchServer

    def do_GET(self) -> None:
        if self.headers.get("Host") != self.server.host:  # another site's name pointed at this computer
            self._refuse(403)
        elif self.path == self.server.home:
            self._page()
        elif self.path == self.server.media:
            self._recording()
        else:
            self._refuse(404)

    do_HEAD = do_GET

    def log_message(self, *args) -> None:
        pass

    def _refuse(self, status: int, **headers: str) -> None:
        self._start(status, 0, headers)

    def _start(self, status: int, length: int, headers: dict[str, str]) -> None:
        self.send_response(status)
        for name, value in {"Content-Length": str(length), "Cache-Control": "no-store",
                            "Cross-Origin-Resource-Policy": "same-origin", **headers}.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()

    def _page(self) -> None:
        self._start(200, len(self.server.html), {
            "Content-Type": "text/html; charset=utf-8", "Content-Security-Policy": self.server.policy,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "strict-origin-when-cross-origin"})  # YouTube's player must be told who is asking
        if self.command == "GET":
            self.wfile.write(self.server.html)

    def _recording(self) -> None:
        path = self.server.media_path
        try:
            file = open(path, "rb")
        except OSError:
            self._refuse(404)
            return
        with file:
            size = os.fstat(file.fileno()).st_size
            part = byte_range(self.headers.get("Range"), size)
            if part is None:
                self._refuse(416, Content_Range=f"bytes */{size}")
                return
            first, end = part
            headers = {"Content-Type": mimetypes.guess_type(path)[0] or "application/octet-stream", "Accept-Ranges": "bytes"}
            whole = not self.headers.get("Range")
            if not whole:
                headers["Content-Range"] = f"bytes {first}-{end - 1}/{size}"
            self._start(200 if whole else 206, end - first, headers)
            if self.command != "GET":
                return
            file.seek(first)
            left = end - first
            while left and (block := file.read(min(_BLOCK, left))):
                self.wfile.write(block)
                left -= len(block)
            if left:  # the file got shorter
                self.close_connection = True


def byte_range(header: str | None, size: int) -> tuple[int, int] | None:
    """(first, end) of the bytes asked for, end not included; None if there are none such."""
    if not header:
        return 0, size
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", header.strip())
    if not match or match[0].endswith("=-"):
        return None
    if not match[1]:
        first, end = max(0, size - int(match[2])), size
    else:
        first, end = int(match[1]), min(size, int(match[2]) + 1) if match[2] else size
    return (first, end) if first < end else None


def serve(server: WatchServer, open_browser: bool = True) -> None:
    """Opens the page and answers until Ctrl+C."""
    print(f"Watching at {server.url}\nPress Ctrl+C to stop.", file=sys.stderr, flush=True)
    try:
        if open_browser and not _open(server.url):
            print("No browser opened: open that address yourself, on this computer.", file=sys.stderr)
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
    finally:
        server.server_close()


def _open(url: str) -> bool:
    """Browsers write to the stdout they are started with, which may be someone's JSON: give them stderr."""
    try:
        kept = os.dup(1)
    except OSError:
        return webbrowser.open(url)
    try:
        os.dup2(2, 1)
        return webbrowser.open(url)
    finally:
        os.dup2(kept, 1)
        os.close(kept)
