"""The phone page's server, over a connection on this computer, and the page itself in Chrome with a fake microphone."""
import http.client
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import types

import numpy as np
import pytest

from fallacy_detector.core.pipeline import Pipeline
from fallacy_detector.transport import phone_client
from fallacy_detector.transport.base import SourceError
from fallacy_detector.transport.phone_client import MAX_BYTES, PhoneClientAudioSource
from tests.conftest import FixedLLM, FixedSTT


@pytest.fixture
def make(request):
    def build(**kwargs):
        source = PhoneClientAudioSource(**{"host": "127.0.0.1", "port": 0, "chunk_seconds": 1, "sample_rate": 100, **kwargs})
        request.addfinalizer(source.close)
        return source
    return build


@pytest.fixture
def phone(make):
    return make()


def port(source) -> int:
    return source._server.server_port


def ask(source, method, path, body=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", port(source), timeout=5)
    try:
        connection.request(method, path, body, headers or {})
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def raw(source, data: bytes) -> bytes:
    """What the server says to exactly these bytes, after which the phone says nothing more."""
    with socket.create_connection(("127.0.0.1", port(source)), timeout=5) as s:
        s.sendall(data)
        s.shutdown(socket.SHUT_WR)
        answer = b""
        while block := s.recv(4096):
            answer += block
    return answer


def samples(first, count):
    return np.arange(first, first + count, dtype=np.float32)


def heard(source):
    return [chunk.tolist() for chunk in source.chunks()]


# --- what it serves, and to whom ---

def test_serves_the_page_and_nothing_else(phone):
    status, page = ask(phone, "GET", "/")
    assert status == 200 and b'<button id="btn">' in page
    for path in ("/client.html", "/__init__.py", "/../__init__.py", "/%2e%2e/__init__.py", "//etc/passwd", "/chunk", "/stop"):
        assert ask(phone, "GET", path) == (404, b"not found"), path
    assert ask(phone, "POST", "/other", b"")[0] == 404
    assert ask(phone, "PUT", "/chunk", b"")[0] == 501


@pytest.mark.parametrize("host, listens, shown", [("127.0.0.1", "127.0.0.1", "127.0.0.1"), ("0.0.0.0", "0.0.0.0", "192.0.2.7")])
def test_listens_where_the_config_says_and_names_an_address_that_works(make, monkeypatch, capsys, host, listens, shown):
    monkeypatch.setattr(phone_client, "_local_ip", lambda: "192.0.2.7")
    source = make(host=host)
    assert source._server.server_address[0] == listens
    assert f"http://{shown}:{port(source)}/" in capsys.readouterr().err


def test_the_page_records_at_the_rate_the_rest_of_the_program_uses(make):
    page = ask(make(sample_rate=8000), "GET", "/")[1]
    assert re.findall(rb"const SAMPLE_RATE = (\d+);", page) == [b"8000"]


def test_a_port_in_use_is_a_plain_error(phone):
    with pytest.raises(SourceError, match=f"port {port(phone)}"):
        PhoneClientAudioSource(host="127.0.0.1", port=port(phone))


# --- audio ---

def test_audio_arrives_in_order_and_the_last_part_is_kept(phone):
    for first in (0, 70, 140):
        assert ask(phone, "POST", "/chunk", samples(first, 70).tobytes()) == (200, b"ok")
    assert ask(phone, "POST", "/stop") == (200, b"stopped")
    assert heard(phone) == [samples(0, 100).tolist(), samples(100, 100).tolist(), samples(200, 10).tolist()]


def test_audio_after_stop_is_refused_not_dropped_in_silence(phone):
    ask(phone, "POST", "/stop")
    assert ask(phone, "POST", "/chunk", samples(0, 10).tobytes())[0] == 410
    assert heard(phone) == []


@pytest.mark.parametrize("message, status", [
    (b"Content-Length: 6\r\n\r\nabcdef", 400),  # not whole samples
    (b"Content-Length: 8\r\n\r\n" + np.array([np.nan, 1], np.float32).tobytes(), 400),
    (b"Content-Length: 8\r\n\r\n" + np.array([np.inf, 1], np.float32).tobytes(), 400),
    (b"Content-Length: many\r\n\r\n", 400),
    (b"Content-Length: -1\r\n\r\nabcd", 400),
    (b"\r\n", 411),
    (b"Content-Length: %d\r\n\r\n" % (MAX_BYTES + 4), 413),
    (b"Content-Length: 99999999999999\r\n\r\n", 413),
])
def test_a_broken_or_huge_message_is_refused_and_the_next_one_works(phone, capfd, message, status):
    answer = raw(phone, b"POST /chunk HTTP/1.0\r\n" + message)
    assert answer.split(b" ")[1] == str(status).encode()
    assert ask(phone, "POST", "/chunk", samples(0, 5).tobytes())[0] == 200
    ask(phone, "POST", "/stop")
    assert heard(phone) == [samples(0, 5).tolist()]
    assert "Traceback" not in capfd.readouterr().err


def test_a_connection_dropped_in_the_middle_adds_nothing(phone, capfd):
    raw(phone, b"POST /chunk HTTP/1.0\r\nContent-Length: 400\r\n\r\n" + samples(0, 50).tobytes())
    with socket.create_connection(("127.0.0.1", port(phone))) as s:  # and one cut off hard
        s.sendall(b"POST /chunk HTTP/1.0\r\nContent-Length: 400\r\n\r\nabc")
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\0\0\0\0\0\0\0")
    ask(phone, "POST", "/chunk", samples(0, 5).tobytes())
    ask(phone, "POST", "/stop")
    assert heard(phone) == [samples(0, 5).tolist()]
    assert "Traceback" not in capfd.readouterr().err


def test_two_phones_at_once_keep_each_message_whole(make):
    phone = make(chunk_seconds=0.5)

    def talk(sign):
        for i in range(20):
            assert ask(phone, "POST", "/chunk", (sign * samples(i * 50 + 1, 50)).tobytes())[0] == 200

    phones = [threading.Thread(target=talk, args=(sign,)) for sign in (1, -1)]
    for p in phones:
        p.start()
    for p in phones:
        p.join()
    ask(phone, "POST", "/stop")  # either phone stops both
    chunks = [np.array(c) for c in heard(phone)]
    assert len(chunks) == 40
    assert all((c > 0).all() or (c < 0).all() for c in chunks)
    for sign in (1, -1):
        mine = np.concatenate([c for c in chunks if c[0] * sign > 0])
        assert (mine * sign).tolist() == samples(1, 1000).tolist()


def test_a_phone_that_hangs_does_not_block_another(phone):
    with socket.create_connection(("127.0.0.1", port(phone))) as stuck:
        stuck.sendall(b"POST /chunk HTTP/1.0\r\nContent-Length: 400\r\n\r\nabc")
        assert ask(phone, "POST", "/chunk", samples(0, 5).tobytes())[0] == 200


def test_ctrl_c_on_the_computer_checks_what_the_phone_already_sent(phone, monkeypatch):
    ask(phone, "POST", "/chunk", samples(0, 130).tobytes())
    real = phone._queue
    assert type(real) is queue.SimpleQueue  # Queue crashes now and then when Ctrl+C arrives as a wait ends

    def ctrl_c_when_quiet(*args, **kwargs):
        if real.empty():
            raise KeyboardInterrupt
        return real.get(*args, **kwargs)

    monkeypatch.setattr(phone, "_queue", types.SimpleNamespace(get=ctrl_c_when_quiet, empty=real.empty))
    lengths = []

    class STT(FixedSTT):
        def transcribe(self, audio):
            lengths.append(len(audio))
            return "Some words."

    assert Pipeline(source=phone, stt=STT(""), llm=FixedLLM(None), sample_rate=100).run_batch() is True
    assert sum(lengths) == 130


def test_close_frees_the_port():
    source = PhoneClientAudioSource(host="127.0.0.1", port=0)
    number = port(source)
    source.close()
    with pytest.raises(ConnectionRefusedError):
        socket.create_connection(("127.0.0.1", number), timeout=5)


# --- the page, in Chrome with a temporary profile and Chrome's own fake microphone (it beeps) ---

CHROME = next(filter(None, map(shutil.which, ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"))), None)


class Chrome:
    """Chrome driven over a pipe (--remote-debugging-pipe), so no port is opened and no package is needed."""

    def __init__(self, profile, url):
        to_chrome, self._out = os.pipe()
        self._in, from_chrome = os.pipe()
        # Chrome reads file descriptor 3 and writes 4. The shell puts the pipes there (sh can't, from numbers over 9).
        self._process = subprocess.Popen(
            ["bash", "-c", f'exec "$@" 3<&{to_chrome} 4>&{from_chrome}', "bash", CHROME, "--headless=new", "--remote-debugging-pipe",
             f"--user-data-dir={profile}", "--no-first-run", "--disable-background-networking", "--no-sandbox",
             "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "about:blank"],
            pass_fds=(to_chrome, from_chrome), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(to_chrome)
        os.close(from_chrome)
        self._reader = os.fdopen(self._in, "rb")
        self._count = 0
        self._session = None
        target = self.send("Target.createTarget", url="about:blank")["targetId"]
        self._session = self.send("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
        self.send("Page.navigate", url=url)
        self.until("document.readyState === 'complete' && !!document.getElementById('btn')")

    def send(self, method, **params):
        self._count += 1
        message = {"id": self._count, "method": method, "params": params, **({"sessionId": self._session} if self._session else {})}
        os.write(self._out, json.dumps(message).encode() + b"\0")
        while True:
            data = bytearray()
            while (byte := self._reader.read(1)) != b"\0":
                assert byte, "Chrome closed"
                data += byte
            answer = json.loads(data)
            if answer.get("id") == self._count:
                assert "error" not in answer, answer
                return answer["result"]

    def run(self, script):
        result = self.send("Runtime.evaluate", expression=script, userGesture=True, awaitPromise=True, returnByValue=True)
        assert "exceptionDetails" not in result, result
        return result["result"].get("value")

    def until(self, condition, seconds=20):
        end = time.monotonic() + seconds
        while not self.run(condition):
            assert time.monotonic() < end, f"never: {condition}; the page says {self.run('document.body.innerText')!r}"
            time.sleep(0.05)

    def close(self):
        self._process.terminate()
        self._process.wait(10)
        self._reader.close()
        os.close(self._out)


@pytest.fixture
def page(tmp_path, request):
    if sys.platform == "win32":
        pytest.skip("this drives Chrome over file descriptors 3 and 4, which Windows can't hand to a program")
    if not CHROME:
        pytest.skip("no Chrome on this computer")

    def open_page(source):
        chrome = Chrome(tmp_path / "profile", f"http://127.0.0.1:{port(source)}/")
        request.addfinalizer(chrome.close)
        return chrome
    return open_page


STATUS = "document.getElementById('status').textContent"
CLICK = "document.getElementById('btn').click()"


def record(chrome, seconds) -> int:
    """Record until the page has heard this many seconds, and return how many samples it sent.

    By the page's count, not by the clock: on a busy computer the fake microphone can start more than a second late.
    """
    chrome.run("""(() => {
        const real = assembleChunk;
        window.sent = 0;
        assembleChunk = (size) => { window.sent += size; return real(size); };
      })()""")
    chrome.run(CLICK)
    chrome.until(f"window.sent + bufLen >= {seconds} * SAMPLE_RATE")
    chrome.run(CLICK)
    chrome.until(STATUS + ".startsWith('Done')")
    return chrome.run("window.sent")


def longest_sound(audio, sample_rate) -> float:
    """Seconds of the longest stretch above 0.05 with no gap over 5 ms in it."""
    loud = np.flatnonzero(np.abs(audio) > 0.05)
    stretches = np.split(loud, np.flatnonzero(np.diff(loud) > 0.005 * sample_rate) + 1)
    return max((s[-1] - s[0] + 1) / sample_rate if len(s) else 0 for s in stretches)


def test_a_recording_shorter_than_a_chunk_reaches_the_server(make, page):
    source = make(sample_rate=16000, chunk_seconds=15)
    sent = record(page(source), 2)
    (audio,) = source.chunks()
    assert len(audio) == sent >= 2 * 16000
    # Chrome's microphone beeps twice a second, for 46 ms, with a peak of 0.95 nearly always. The peak can pass 1
    # (1.04 seen once): changing the sample rate overshoots at a sharp edge, 1.18 for a full-scale square wave.
    # That does no harm, since to_wav_bytes limits what is uploaded and Whisper on this computer takes any level.
    assert 0.5 < np.abs(audio).max() < 1.3
    assert 0.035 < longest_sound(audio, 16000) < 0.06


def test_chunks_arrive_in_order_even_when_one_is_slow_and_stop_comes_last(make, page):
    source = make(sample_rate=16000, chunk_seconds=1)
    chrome = page(source)
    # The first upload is held back; each says how much audio it has.
    chrome.run("""window.log = []; const send = window.fetch; let first = true;
        window.fetch = async (url, o) => {
          if (first) { first = false; await new Promise((r) => setTimeout(r, 1500)); }
          const res = await send(url, o);
          window.log.push(url.split('/').pop() + (o.body ? ' ' + o.body.byteLength / 4 : ''));
          return res;
        }; document.getElementById('chunk_secs').value = '1';""")
    record(chrome, 2.6)
    *chunks, stop = chrome.run("window.log")
    assert stop == "stop"
    sizes = [int(c.split()[1]) for c in chunks]
    assert len(sizes) >= 3 and sizes[:-1] == [16000] * (len(sizes) - 1) and 0 < sizes[-1] <= 16000
    assert sum(len(c) for c in source.chunks()) == sum(sizes)


def test_an_empty_chunk_length_still_records(make, page):
    source = make(sample_rate=16000)
    chrome = page(source)
    chrome.run("document.getElementById('chunk_secs').value = ''")
    record(chrome, 1)
    assert sum(len(c) for c in source.chunks()) >= 16000


def test_recording_after_the_check_has_begun_says_so(make, page):
    source = make(sample_rate=16000)
    chrome = page(source)
    ask(source, "POST", "/stop")
    chrome.run("document.getElementById('chunk_secs').value = '1'")
    chrome.run(CLICK)
    chrome.until(STATUS + ".includes('already')")
    chrome.run(CLICK)
    chrome.until("document.getElementById('btn').textContent === 'Record'")
    assert not chrome.run(STATUS + ".startsWith('Done')")
