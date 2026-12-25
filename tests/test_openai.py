"""The openai provider against a small fake server on localhost. Nothing leaves this computer."""
import json
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml

from fallacy_detector import cli
from fallacy_detector.adapters.llm import openai_adapter as oa
from fallacy_detector.adapters.llm.base import SetupError
from fallacy_detector.adapters.openai_server import endpoint, is_openai
from tests.conftest import FixedSTT

TEXT = "So Dana wants to ban cars from downtown. Dana doesn't even own a car."
STRAW = json.dumps({"fallacy": "Straw Man", "confidence": 0.9, "trigger_phrase": "So Dana wants to ban cars from downtown"})
LINE = '[STRAW MAN 0.90] "So Dana wants to ban cars from downtown"\n'
KEY = "not-a-real-key"


def chat(content, reason="stop", **message):
    return 200, {"choices": [{"index": 0, "finish_reason": reason,
                              "message": {"role": "assistant", "content": content, **message}}]}


def problem(status, code, message="No good."):
    return status, {"error": {"message": message, "type": "x", "code": code}}


@pytest.fixture
def server():
    """Answers with server.reply: (status, body), or a function of the request number giving one."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            httpd.seen.append((self.path, dict(self.headers), body))
            reply = httpd.reply(len(httpd.seen)) if callable(httpd.reply) else httpd.reply
            if reply is None:  # hang up without answering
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
    httpd.seen, httpd.reply = [], chat("[]")
    httpd.url = f"http://127.0.0.1:{httpd.server_port}"
    threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True).start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def command(monkeypatch, tmp_path, capsys, server):
    """Run the real command with an openai profile; returns (exit status, stdout, stderr)."""
    monkeypatch.chdir(tmp_path)
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(name, raising=False)

    class Source:
        def chunks(self):
            for _ in range(3):
                yield None
                time.sleep(0.15)

    monkeypatch.setattr(cli, "build_stt", lambda *a: FixedSTT(TEXT))
    monkeypatch.setattr(cli, "build_source", lambda *a: Source())

    def run(realtime=False, text=TEXT, **profile):
        profile = {"model": "m", "base_url": server.url, **profile}
        config = {"llm": {"default": "openai", "openai": {k: v for k, v in profile.items() if v is not None}}}
        (tmp_path / "c.yaml").write_text(yaml.safe_dump(config))
        (tmp_path / "t.txt").write_text(text)
        args = ["--source", "file", "--file", "a.wav", "--realtime"] if realtime else ["--source", "text", "--file", "t.txt"]
        monkeypatch.setattr(sys, "argv", ["fallacy-detector", "--config", "c.yaml", *args])
        status = 0
        try:
            cli.main()
        except SystemExit as e:
            status = e.code or 0
        out = capsys.readouterr()
        return status, out.out, out.err
    return run


def errors(stderr):
    return [line for line in stderr.splitlines() if line.startswith("Error")]


# --- both modes --------------------------------------------------------------

def test_batch(command, server):
    server.reply = chat(f"[{STRAW}]")
    assert command(api_key=KEY, reasoning_effort="none")[:2] == (0, LINE)
    path, headers, body = server.seen[0]
    assert path == "/v1/chat/completions" and headers["Authorization"] == f"Bearer {KEY}"
    assert body["model"] == "m" and body["reasoning_effort"] == "none" and TEXT in body["messages"][0]["content"]


def test_realtime(command, server):
    server.reply = chat(STRAW)
    status, out, err = command(realtime=True)
    assert status == 0 and out.strip() == LINE.strip() and not errors(err)
    assert len(server.seen) == 3


def test_realtime_waits_for_the_last_answer(command, server):
    server.reply = lambda n: (time.sleep(0.6), chat(STRAW if n == 3 else "null"))[1]
    assert command(realtime=True)[1].strip() == LINE.strip()


def test_nothing_found_is_clean(command, server):
    status, out, err = command()
    assert (status, out) == (0, "") and "No fallacies found." in err
    server.reply = chat("null")
    assert command(realtime=True)[:2] == (0, "")


# --- replies that aren't an answer -------------------------------------------

NOT_ANSWERS = [
    (chat("[", "length"), "cut off|could not be read"),
    (chat("", "length"), "cut off before"),
    (chat(None, refusal="I can't help with that."), "refused"),
    (chat("[]", refusal="No."), "refused"),
    (chat("[]", "content_filter"), "content filter"),
    (chat(""), "empty"),
    (chat(None), "empty"),
    (problem(500, None), "HTTP 500"),
    (problem(429, "rate_limit_exceeded_x"), "HTTP 429"),
    (None, "broke off"),
]


@pytest.mark.parametrize("reply, message", NOT_ANSWERS)
@pytest.mark.parametrize("realtime", [False, True])
def test_no_answer_is_never_a_clean_result(command, server, reply, message, realtime):
    import re
    server.reply = reply
    status, out, err = command(realtime=realtime)
    assert status == 1 and out == "" and "No fallacies found" not in err
    if not realtime:
        assert re.search(message, err)
    else:
        assert err.count("Not checked:") == 3  # and it kept listening


def test_cut_off_batch_reply_keeps_what_is_there_and_warns(command, server):
    server.reply = chat(f'[{STRAW},{{"fallacy": "Ad Hom', "length")
    status, out, err = command()
    assert out == LINE and "cut off" in err
    server.reply = chat("[]", "length")  # looks complete, but the provider says it isn't
    assert "No fallacies found" not in command()[2]


def test_one_bad_part_does_not_stop_the_rest(command, server):
    server.reply = lambda n: problem(500, None) if n == 2 else chat("[]")
    status, _, err = command(text="This is a sentence about bikes. " * 500)
    assert status == 1 and len(server.seen) > 2 and len(errors(err)) == 1 and "Incomplete: 1 of" in err


# --- setup mistakes: one line, exit 1 ----------------------------------------

LONG = "This is a sentence about bikes. " * 500  # several parts, still one line


@pytest.mark.parametrize("reply, message", [
    (problem(401, "invalid_api_key", f"Incorrect API key provided: {KEY}."), "refused the api_key"),
    (problem(404, "model_not_found", "The model `m` does not exist."), "no model 'm'"),
    (problem(400, "model_not_found"), "no model 'm'"),
    (problem(403, None, "Country not supported."), "HTTP 403"),
    (problem(429, "credit_balance_exhausted"), "no credit left"),
    (problem(429, "project_spend_limit_exceeded"), "no credit left"),
    (problem(400, None, f"bad\nheader {KEY} " + "x" * 900), "HTTP 400"),
    ((307, b""), "HTTP 307"),
    ((200, b"<html>hello</html>"), "check base_url"),
    ((200, {"message": "hi"}), "check base_url"),
    ((200, [1]), "check base_url"),
])
@pytest.mark.parametrize("realtime", [False, True])
def test_setup_mistakes(command, server, reply, message, realtime):
    server.reply = reply
    status, out, err = command(realtime=realtime, text=LONG, api_key=KEY)
    assert status == 1 and out == ""
    assert len(errors(err)) == 1 and message in errors(err)[0] and len(errors(err)[0]) < 400
    assert KEY not in err and "Traceback" not in err
    if not realtime:
        assert len(server.seen) == 1  # didn't try, or pay for, the other parts


@pytest.mark.parametrize("realtime", [False, True])
def test_unreachable_server(command, realtime):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    status, _, err = command(realtime=realtime, text=LONG, base_url=f"http://127.0.0.1:{port}")
    assert status == 1 and len(errors(err)) == 1 and "can't reach" in err


def test_openai_itself_needs_a_key(command, monkeypatch):
    status, _, err = command(base_url=None)
    assert status == 1 and err == "Error: environment variable OPENAI_API_KEY is not set\n"
    status, _, err = command(base_url=None, api_key="")
    assert status == 1 and len(err.splitlines()) == 1 and "needs an api_key" in err


@pytest.mark.parametrize("key", ["sk-one\nsk-two", "sk-“quoted”", "two words"])
def test_a_garbled_key_is_reported_without_showing_it(command, key):
    status, _, err = command(api_key=key)
    assert status == 1 and len(err.splitlines()) == 1 and "sk-" not in err and "words" not in err


def test_time_limit(command, server):
    server.reply = lambda n: (time.sleep(1), chat("[]"))[1]
    status, _, err = command(timeout_seconds=0.2)
    assert status == 1 and "within 0.2 seconds" in err


# --- keys and addresses ------------------------------------------------------

def test_a_local_server_needs_no_key_and_never_gets_the_openai_one(command, server, monkeypatch):
    assert command(api_key="${OPENAI_API_KEY}")[0] == 0
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    assert command(api_key="${OPENAI_API_KEY}")[0] == command()[0] == 0
    monkeypatch.setenv("OTHER_KEY", "abc")
    assert command(api_key="${OTHER_KEY}")[0] == 0
    assert [h.get("Authorization") for _, h, _ in server.seen] == [None, None, None, "Bearer abc"]
    assert "reasoning_effort" not in server.seen[0][2]


def test_a_server_that_wants_a_key_says_so(command, server):
    server.reply = problem(401, None)
    assert "set api_key" in command()[2]


@pytest.mark.parametrize("base_url, url", [
    ("http://localhost:8080", "http://localhost:8080/v1/chat/completions"),
    ("http://localhost:8080/", "http://localhost:8080/v1/chat/completions"),
    ("http://localhost:8080/v1", "http://localhost:8080/v1/chat/completions"),
    ("http://localhost:8080/v1/", "http://localhost:8080/v1/chat/completions"),
    ("https://openrouter.ai/api/v1", "https://openrouter.ai/api/v1/chat/completions"),
    ("http://x/v1/chat/completions", "http://x/v1/chat/completions"),
])
def test_base_url(base_url, url):
    assert endpoint(base_url) == url


@pytest.mark.parametrize("bad", ["localhost:8080", "", "file:///etc/passwd", "http://", "http://me:pw@host/v1", "http://[x", "http://h:99999"])
def test_bad_base_url(bad):
    with pytest.raises(SetupError, match="must look like"):
        oa.OpenAIAdapter(base_url=bad)


@pytest.mark.parametrize("url, yes", [("https://api.openai.com/v1", True), ("https://eu.api.openai.com", True),
                                      ("https://openai.com.evil.example", False), ("http://notopenai.com", False)])
def test_which_servers_are_openais(url, yes):
    assert is_openai(url) is yes


def test_shipped_config_has_the_profile_and_keeps_anthropic_as_default(monkeypatch):
    packaged = cli.load_config(None)
    assert packaged["llm"]["default"] == "anthropic"
    assert packaged["llm"]["openai"] == {"model": oa.DEFAULT_MODEL, "base_url": oa.OPENAI_URL,
                                         "api_key": "${OPENAI_API_KEY}", "reasoning_effort": "none"}
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    assert isinstance(cli.build_llm("openai", packaged["llm"]["openai"]), oa.OpenAIAdapter)
