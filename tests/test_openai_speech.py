"""The openai-whisper speech provider against a small fake server on localhost. Nothing leaves this computer."""
import io
import json
import socket
import sys
import threading
import time
import wave
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest
import yaml

from fallacy_detector import cli
from fallacy_detector.adapters.llm.base import SetupError
from fallacy_detector.adapters.stt import openai_whisper as ow
from tests.conftest import FixedLLM, make_wav

KEY = "not-a-real-key"


def problem(status, code, message="No good."):
    return status, {"error": {"message": message, "type": "x", "code": code}}


def read_form(headers, body) -> dict:
    """The upload as a server reads it: {name: bytes}."""
    form = BytesParser(policy=HTTP).parsebytes(b"Content-Type: " + headers["Content-Type"].encode() + b"\r\n\r\n" + body)
    return {part.get_param("name", header="content-disposition"): part.get_payload(decode=True) for part in form.iter_parts()}


@pytest.fixture
def server():
    """Answers with server.reply: (status, body), None to hang up, or a function of the request number giving one."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            httpd.seen.append((self.path, dict(self.headers), read_form(self.headers, body)))
            reply = httpd.reply(len(httpd.seen)) if callable(httpd.reply) else httpd.reply
            if reply is None:
                return
            status, data = reply
            raw = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(status)
            if status == 307:
                self.send_header("Location", "/elsewhere")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            try:
                self.wfile.write(raw)
            except OSError:
                pass

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    httpd.seen, httpd.reply = [], (200, {"text": " Dana said so. "})
    httpd.url = f"http://127.0.0.1:{httpd.server_port}"
    threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True).start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def command(monkeypatch, tmp_path, capsys, server):
    """Check a recording with the real command; returns (exit status, the JSON lines, stderr, what the model was given)."""
    monkeypatch.chdir(tmp_path)
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(name, raising=False)

    def run(*args, seconds=3, pipeline=None, **profile):
        make_wav("a.wav", seconds)
        llm = FixedLLM(None)
        monkeypatch.setattr(cli, "build_llm", lambda *a: llm)
        profile = {"base_url": server.url, **profile}
        config = {"stt": {"default": "openai-whisper", "openai-whisper": {k: v for k, v in profile.items() if v is not None}},
                  "pipeline": pipeline or {}}
        (tmp_path / "c.yaml").write_text(yaml.safe_dump(config))
        monkeypatch.setattr(sys, "argv", ["fallacy-detector", "--config", "c.yaml", "--source", "file", "--file", "a.wav",
                                          "--format", "json", *args])
        status = 0
        try:
            cli.main()
        except SystemExit as e:
            status = e.code or 0
        out = capsys.readouterr()
        return status, [json.loads(line) for line in out.out.splitlines()], out.err, llm
    return run


def test_a_file(command, server):
    status, [result], err, llm = command(api_key=KEY)
    assert status == 0 and result["complete"] and llm.batch_calls == ["Dana said so."]
    [(path, headers, form)] = server.seen
    assert path == "/v1/audio/transcriptions" and headers["Authorization"] == f"Bearer {KEY}"
    assert form["model"] == b"gpt-transcribe" and form["response_format"] == b"json"  # it knows no other
    with wave.open(io.BytesIO(form["file"])) as f:
        assert (f.getnframes(), f.getframerate(), f.getnchannels()) == (3 * 16000, 16000, 1)
    assert KEY not in err


def test_live_chunks(command, server):
    status, lines, _, llm = command("--realtime", seconds=6, pipeline={"chunk_seconds": 2})
    assert status == 0 and lines == [{"type": "end", "complete": True}]
    assert [text for text, _ in llm.calls] == ["Dana said so."] * 3 and len(server.seen) == 3


def test_a_whisper_model_gives_the_time_of_each_phrase(server):
    server.reply = 200, {"text": "A. B.", "segments": [{"start": 0, "text": " A."}, {"start": 4.5, "text": " B."}]}
    adapter = ow.OpenAIWhisperAdapter(base_url=server.url, model="whisper-1")
    assert list(adapter.segments(np.zeros(16000))) == [(0.0, "A."), (4.5, "B.")]
    assert server.seen[0][2]["response_format"] == b"verbose_json"
    assert adapter.piece_seconds == 600 and ow.OpenAIWhisperAdapter(api_key=KEY).piece_seconds == 60


@pytest.mark.parametrize("segments", [None, [], [{"text": "A."}], [{"start": 0, "text": " "}], "x", [1]])
def test_text_without_usable_times_is_kept(server, segments):
    server.reply = 200, {"text": "A.", "segments": segments}
    assert list(ow.OpenAIWhisperAdapter(base_url=server.url, model="whisper-1").segments(np.zeros(16000))) == [(0.0, "A.")]


def test_a_very_short_end_is_filled_up_with_silence(server):
    ow.OpenAIWhisperAdapter(base_url=server.url).transcribe(np.ones(5, np.float32))
    with wave.open(io.BytesIO(server.seen[0][2]["file"])) as f:
        sound = np.frombuffer(f.readframes(f.getnframes()), np.int16)
    assert len(sound) == 8000 and (sound[:5] == 32767).all() and not sound[5:].any()


# --- no speech, and no answer ------------------------------------------------

def test_an_empty_text_means_nobody_spoke(command, server):
    server.reply = 200, {"text": ""}
    status, [result], err, llm = command()
    assert status == 0 and "no speech detected" in result["warnings"] and not llm.batch_calls
    assert "No fallacies found" not in err


FAILURES = [
    ((200, b""), "check base_url"),
    ((200, {}), "check base_url"),
    ((200, {"text": None}), "check base_url"),
    ((200, b"<html>hello</html>"), "check base_url"),
    (problem(401, "invalid_api_key", f"Incorrect API key provided: {KEY}."), "refused the api_key"),
    (problem(404, "model_not_found"), "no model 'gpt-transcribe'"),
    (problem(400, None, f"Bad {KEY}"), "HTTP 400"),
    (problem(413, None, "Too big."), "HTTP 413"),
    (problem(429, "rate_limit_exceeded"), "HTTP 429"),
    (problem(429, "insufficient_quota"), "no credit left"),
    (problem(503, None), "HTTP 503"),
    ((307, b""), "HTTP 307"),
    (None, "broke off"),
]


@pytest.mark.parametrize("realtime", [False, True])
@pytest.mark.parametrize("reply, message", FAILURES)
def test_a_failure_is_never_a_clean_result(command, server, reply, message, realtime):
    server.reply = reply
    status, lines, err, llm = command(*["--realtime"] * realtime, api_key=KEY)
    assert status == 1 and not lines[-1]["complete"] and not llm.calls and not llm.batch_calls
    assert message in err and len([line for line in err.splitlines() if line.startswith("Error")]) == 1
    assert KEY not in err + json.dumps(lines) and "Traceback" not in err and "No fallacies found" not in err
    assert len(server.seen) == 1  # nothing more is sent, or paid for


def test_a_time_limit(command, server):
    server.reply = lambda n: (time.sleep(1), (200, {"text": "late"}))[1]
    status, [result], err, _ = command(timeout_seconds=0.2)
    assert status == 1 and not result["complete"] and "within 0.2 seconds" in err and "Traceback" not in err


def test_no_server_there(command):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    status, _, err, _ = command(base_url=f"http://127.0.0.1:{port}")
    assert status == 1 and "can't reach" in err and "Traceback" not in err


@pytest.mark.parametrize("reply", [problem(429, "rate_limit_exceeded"), problem(413, None), (200, {}), None])
def test_a_later_piece_that_fails_is_named_and_the_rest_is_checked(command, server, reply):
    server.reply = lambda n: reply if n == 2 else (200, {"text": f"Piece {n}."})
    status, [result], err, llm = command(seconds=150)
    assert status == 1 and not result["complete"] and len(server.seen) > 2
    assert len(result["errors"]) == 1 and result["errors"][0].startswith("not transcribed: ")
    assert "Piece 1." in llm.batch_calls[0] and "Piece 3." in llm.batch_calls[0] and "No fallacies found" not in err


# --- the upload limit --------------------------------------------------------

@pytest.mark.parametrize("model", ["whisper-1", "gpt-transcribe"])
@pytest.mark.parametrize("rate", [16000, 48000, 192000])
def test_pieces_stay_under_the_limit(server, model, rate):
    adapter = ow.OpenAIWhisperAdapter(base_url=server.url, model=model, sample_rate=rate)
    list(adapter.segments(np.zeros(int(adapter.piece_seconds * rate), np.float32)))
    assert len(server.seen[0][2]["file"]) < ow.MAX_UPLOAD_BYTES


def test_a_piece_over_the_limit_is_not_sent(server):
    adapter = ow.OpenAIWhisperAdapter(base_url=server.url)
    with pytest.raises(SetupError, match="chunk_seconds makes uploads of 26 MB"):
        adapter.transcribe(np.zeros(13_000_000, np.float32))
    assert not server.seen


# --- keys and addresses ------------------------------------------------------

def test_openai_itself_needs_a_key(command):
    status, _, err, _ = command(base_url=None)
    assert status == 1 and err == "Error: environment variable OPENAI_API_KEY is not set\n"
    status, _, err, _ = command(base_url=None, api_key="")
    assert status == 1 and err == "Error: OpenAI needs an api_key in the openai-whisper profile\n"
    status, _, err, _ = command(api_key="sk-one\nsk-two")
    assert status == 1 and len(err.splitlines()) == 1 and "sk-" not in err


def test_another_server_needs_no_key_and_never_gets_the_openai_one(command, server, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    assert command()[0] == command(api_key="${OPENAI_API_KEY}")[0] == 0
    monkeypatch.setenv("OTHER_KEY", "abc")
    assert command(api_key="${OTHER_KEY}")[0] == 0
    assert [headers.get("Authorization") for _, headers, _ in server.seen] == [None, None, "Bearer abc"]
    server.reply = problem(401, None)
    assert "set api_key in the openai-whisper profile" in command()[2]


def test_a_bad_address_names_the_profile(command):
    status, _, err, _ = command(base_url="localhost:8000")
    assert status == 1 and err == "Error: openai-whisper base_url must look like http://localhost:8080/v1\n"


def test_the_shipped_profile(monkeypatch):
    packaged = cli.load_config(None)["stt"]
    assert packaged["default"] == "groq"
    assert packaged["openai-whisper"] == {"model": ow.DEFAULT_MODEL, "base_url": ow.OPENAI_URL, "api_key": "${OPENAI_API_KEY}"}
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    assert isinstance(cli.build_stt("openai-whisper", packaged["openai-whisper"]), ow.OpenAIWhisperAdapter)
