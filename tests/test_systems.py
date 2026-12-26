"""What differs between Linux, macOS and Windows: file names, output, Ctrl+C and the browser. The real program is
started, with a stand-in for the model and for speech, so no key is needed."""
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request

import pytest

from tests.conftest import make_wav

SAID = "Tout le monde le fait déjà, donc c'est bien. सब यही करते हैं।"
FOLDER = "Mes débats été"

PROGRAM = '''
import json, signal, sys, types
import fallacy_detector.cli as cli
from fallacy_detector.adapters.llm.base import LLMAdapter, Reply
from fallacy_detector.adapters.stt.base import STTAdapter

if sys.platform == "win32":  # a test can't send Ctrl+C to one program on Windows, but it can send Ctrl+Break
    signal.signal(signal.SIGBREAK, signal.default_int_handler)

SAID = %r

class Model(LLMAdapter):
    model = "stand-in"
    def ask(self, prompt):
        return Reply(json.dumps([{"fallacy": "Bandwagon", "confidence": 0.9, "trigger_phrase": SAID, "why": "“Déjà” → सब"}], ensure_ascii=False))
    classify = None

class Speech(STTAdapter):
    def transcribe(self, audio):
        return SAID

class Microphone:  # opened, and never hears anything
    def __init__(self, **settings): pass
    def __enter__(self): return self
    def __exit__(self, *exc): pass

sys.modules["sounddevice"] = types.SimpleNamespace(InputStream=Microphone, PortAudioError=OSError)
cli.build_llm = lambda *a: Model()
cli.build_stt = lambda *a: Speech()
cli.main()
''' % SAID


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / FOLDER
    path.mkdir()
    (tmp_path / "program.py").write_text(PROGRAM, encoding="utf-8")
    return path


def start(folder, *args, **env):
    kept = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8", "BROWSER")}
    return subprocess.Popen(
        [sys.executable, str(folder.parent / "program.py"), *args], cwd=folder, env={**kept, **env},
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0)


def finish(process):
    try:
        out, err = process.communicate(timeout=60)
    finally:
        process.kill()
    assert b"Traceback" not in err, err.decode("utf-8", "replace")
    return process.returncode, out, err


def ctrl_c(process):
    process.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGINT)


def wait_for(process, words):
    """Reads stderr up to these words."""
    line = b""
    while words not in line:
        line = process.stderr.readline()
        assert line, f"it ended without saying {words}"
    return line.decode("utf-8")


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
@pytest.mark.parametrize("name", ["Le débat d'été.txt", "Le débat d'été.srt"])
def test_windows_text_files_in_a_folder_with_spaces_and_accents(folder, name, encoding):
    text = f"1\n00:00:01,000 --> 00:00:04,000\n{SAID}\n" if name.endswith(".srt") else f"{SAID}\n"
    (folder / name).write_bytes(text.replace("\n", "\r\n").encode(encoding))
    status, out, err = finish(start(folder, "--source", "text", "--file", str(folder / name),
                                    "--html", str(folder / "résultat 1.html"), "--format", "json"))
    result = json.loads(out)
    assert status == 0 and result["flags"][0]["quote"] == SAID
    page = (folder / "résultat 1.html").read_text(encoding="utf-8")
    assert "fait déjà" in page and "सब यही" in page and name.replace("'", "&#x27;") in page and "résultat 1.html" in err.decode("utf-8")


def test_a_config_saved_by_notepad(folder):
    (folder / "réglages.yaml").write_bytes("# été\r\nllm:\r\n  default: ollama\r\n".encode("utf-8-sig"))
    (folder / "a.txt").write_text(SAID, encoding="utf-8")
    assert finish(start(folder, "--config", "réglages.yaml", "--source", "text", "--file", "a.txt"))[0] == 0


def test_output_to_a_file_or_pipe_keeps_every_letter(folder):
    (folder / "a.txt").write_text(SAID, encoding="utf-8")
    status, out, _ = finish(start(folder, "--source", "text", "--file", "a.txt"))
    assert status == 0 and SAID in out.decode("utf-8") and "“Déjà” → सब" in out.decode("utf-8")


def test_an_output_with_few_letters_is_no_crash(folder):
    (folder / "a.txt").write_text(SAID, encoding="utf-8")
    status, out, _ = finish(start(folder, "--source", "text", "--file", "a.txt", PYTHONIOENCODING="cp1252"))
    assert status == 0 and "BANDWAGON" in out.decode("cp1252") and "fait déjà" in out.decode("cp1252")


@pytest.mark.parametrize("source, ready", [("mic", b"Listening via microphone"), ("phone", b"Phone client ready")])
@pytest.mark.parametrize("realtime", [[], ["--realtime"]], ids=["", "realtime"])
def test_ctrl_c_is_heard_while_nothing_is_said(folder, source, ready, realtime):
    (folder / "c.yaml").write_text("pipeline:\n  phone:\n    host: 127.0.0.1\n    port: 0\n")
    process = start(folder, "--config", "c.yaml", "--source", source, *realtime)
    wait_for(process, ready)
    time.sleep(1)  # so that it is waiting
    ctrl_c(process)
    began = time.monotonic()
    finish(process)
    assert time.monotonic() - began < 10


def test_watch_opens_the_browser_and_stops_with_ctrl_c(folder):
    """BROWSER stands in for the real browser, so what isn't tested is only which one the system would start."""
    make_wav(str(folder / "débat 1.wav"), 1)
    browser = folder.parent / "browser.py"
    browser.write_text("import sys\nprint('noise from the browser')\nopen(sys.argv[1], 'w').write(sys.argv[2])\n")
    opened = folder.parent / "opened.txt"
    command = " ".join(f'"{str(p).replace(os.sep, "/")}"' for p in (sys.executable, browser, opened))
    process = start(folder, "--source", "file", "--file", "débat 1.wav", "--watch", "--format", "json", BROWSER=f"{command} %s")
    url = wait_for(process, b"Watching at").split()[-1]
    until = time.monotonic() + 30
    while not (opened.exists() and opened.read_text()) and time.monotonic() < until:
        time.sleep(0.1)
    assert opened.read_text() == url
    with urllib.request.urlopen(url) as page:
        assert "fait déjà" in page.read().decode("utf-8")
    ctrl_c(process)
    status, out, err = finish(process)
    assert status == 0 and b"Stopped." in err and json.loads(out)["flags"][0]["quote"] == SAID
