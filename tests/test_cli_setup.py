"""What a user sees when something the command needs is missing or wrong: one line, exit 1, no traceback."""
import re
import socket
import sys

import pytest

from fallacy_detector import cli
from tests.conftest import FixedLLM, FixedSTT, make_wav, needs_faster_whisper


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # the packaged default config, not a local one
    for key in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def fakes(monkeypatch):
    monkeypatch.setattr(cli, "build_llm", lambda *a: FixedLLM(None))
    monkeypatch.setattr(cli, "build_stt", lambda *a: FixedSTT("Hello there."))


@pytest.fixture
def fails(monkeypatch, capsys):
    """Runs the command, which must exit with this status, and gives back stderr."""
    def run(*args, code=1):
        monkeypatch.setattr(sys, "argv", ["fallacy-detector", *args])
        with pytest.raises(SystemExit) as e:
            cli.main()
        out, err = capsys.readouterr()
        assert e.value.code == code, err
        assert "Traceback" not in err and "Fatal" not in err
        return err
    return run


def test_missing_keys_are_named(fails, monkeypatch, tmp_path):
    make_wav("a.wav", 1)
    assert "ANTHROPIC_API_KEY is not set" in fails("--source", "file", "--file", "a.wav")
    monkeypatch.setattr(cli, "build_llm", lambda *a: FixedLLM(None))
    assert "GROQ_API_KEY is not set" in fails("--source", "file", "--file", "a.wav")


@pytest.mark.parametrize("option, provider, package", [
    ("--llm", "anthropic", "anthropic"), ("--stt", "groq", "groq"), ("--stt", "whisper-local", "faster_whisper")])
def test_a_missing_package_is_named(fails, monkeypatch, option, provider, package):
    monkeypatch.setattr(sys, "version_info", (3, 14, 0, "final", 0))
    without_package(monkeypatch, option, package)
    err = fails("--source", "file", "--file", "a.wav", option, provider)
    assert f"needs the Python package {package}, which isn't installed" in err


def test_local_whisper_on_python_3_15_says_what_to_do(fails, monkeypatch):
    monkeypatch.setattr(sys, "version_info", (3, 15, 0, "final", 0))
    without_package(monkeypatch, "--stt", "faster_whisper")
    err = fails("--source", "file", "--file", "a.wav", "--stt", "whisper-local")
    assert "doesn't work on Python 3.15 yet" in err and "--python 3.14" in err


def without_package(monkeypatch, option, package):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("GROQ_API_KEY", "x")
    if option == "--stt":
        monkeypatch.setattr(cli, "build_llm", lambda *a: FixedLLM(None))
    monkeypatch.setitem(sys.modules, package, None)
    for name in [n for n in sys.modules if n.startswith("fallacy_detector.adapters.") and not n.endswith("base")]:
        monkeypatch.delitem(sys.modules, name)
    make_wav("a.wav", 1)


@needs_faster_whisper
@pytest.mark.parametrize("cfg, size", [
    (None, "small"), ({}, "small"), ({"model_size": "tiny"}, "tiny"), ({"model_size": "medium"}, "medium")])
def test_local_whisper_is_small_unless_you_choose(monkeypatch, cfg, size):
    from fallacy_detector.adapters.stt import whisper_local

    loaded = []  # a stand-in, so nothing is downloaded
    monkeypatch.setattr(whisper_local, "WhisperModel", lambda name, **kwargs: loaded.append(name))
    if cfg is None:
        cfg = cli.load_config(None)["stt"]["whisper-local"]
    cli.build_stt("whisper-local", cfg)
    assert loaded == [size]


def test_missing_portaudio_says_how_to_get_it(fails, fakes, monkeypatch):
    class NoPortAudio:
        def find_spec(self, name, *args):
            if name == "sounddevice":
                raise OSError("PortAudio library not found")

    monkeypatch.delitem(sys.modules, "sounddevice", raising=False)
    monkeypatch.delitem(sys.modules, "fallacy_detector.transport.microphone", raising=False)
    monkeypatch.setattr(sys, "meta_path", [NoPortAudio(), *sys.meta_path])
    err = fails("--source", "mic")
    assert "PortAudio library not found" in err and "libportaudio2" in err


def test_openai_speech_needs_its_key_before_it_listens(fails, monkeypatch):
    monkeypatch.setattr(cli, "build_llm", lambda *a: FixedLLM(None))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    err = fails("--stt", "openai-whisper", "--source", "mic")
    assert err == "Error: environment variable OPENAI_API_KEY is not set\n"


@pytest.mark.parametrize("option, words", [("--llm", "Unknown LLM provider: nope"), ("--stt", "Unknown STT provider: nope")])
def test_an_unknown_provider_is_named(fails, monkeypatch, option, words):
    if option == "--stt":
        monkeypatch.setattr(cli, "build_llm", lambda *a: FixedLLM(None))
    assert words in fails(option, "nope", "--source", "mic")


def test_a_bad_option_shows_the_choices(fails):
    err = fails("--source", "telepathy", code=2)
    assert "invalid choice" in err and "phone" in err


@pytest.mark.parametrize("source", ["file", "stream", "youtube"])
def test_a_source_without_its_address(fails, fakes, source):
    assert ("--file" if source == "file" else "--url") + " required" in fails("--source", source)


@pytest.mark.parametrize("text, words", [
    (None, "can't read my.yaml: No such file or directory"),
    ("stt: [unclosed", "my.yaml isn't valid YAML"),
    ("just words", "my.yaml isn't a Fallacy Detector config"),
    ("stt: groq", "my.yaml isn't a Fallacy Detector config"),
    (b"\xff\xfe\x00", "my.yaml isn't"),
])
def test_a_config_that_cannot_be_used(fails, tmp_path, text, words):
    if text is not None:
        (tmp_path / "my.yaml").write_bytes(text if isinstance(text, bytes) else text.encode())
    assert words in fails("--config", "my.yaml", "--source", "mic")


def test_an_empty_section_means_the_defaults(fails, tmp_path):
    (tmp_path / "my.yaml").write_text("llm:\n  default: anthropic\n  anthropic:\nstt:\npipeline:\n")
    assert "ANTHROPIC_API_KEY is not set" in fails("--config", "my.yaml", "--source", "mic")


@pytest.mark.parametrize("realtime", [[], ["--realtime"]])
@pytest.mark.parametrize("name, words", [
    ("gone.wav", "can't read gone.wav: No such file or directory"),
    ("folder", "can't read folder: "),
    ("notes.wav", "can't read notes.wav as audio"),
    ("silent.mp4", "there is no sound in silent.mp4"),
])
def test_a_recording_that_cannot_be_read(fails, fakes, tmp_path, name, words, realtime):
    import av

    (tmp_path / "folder").mkdir()
    (tmp_path / "notes.wav").write_text("not audio at all")
    with av.open(str(tmp_path / "silent.mp4"), "w") as video:  # a picture and no audio track
        stream = video.add_stream("mpeg4", rate=5)
        stream.codec_context.width = stream.codec_context.height = 32
        for _ in range(3):
            video.mux(stream.encode(av.VideoFrame(32, 32, "yuv420p")))
        video.mux(stream.encode())
    assert words in fails("--source", "file", "--file", name, *realtime)


def test_the_phone_port_in_use(fails, fakes, tmp_path):
    with socket.create_server(("127.0.0.1", 0)) as taken:
        number = taken.getsockname()[1]
        (tmp_path / "my.yaml").write_text(f"pipeline:\n  phone:\n    host: 127.0.0.1\n    port: {number}\n")
        assert f"port {number}" in fails("--config", "my.yaml", "--source", "phone")


@pytest.mark.parametrize("realtime", [[], ["--realtime"]])
def test_a_stream_that_cannot_be_reached_keeps_its_password_out_of_the_message(fails, fakes, realtime):
    with socket.create_server(("127.0.0.1", 0)) as gone:
        number = gone.getsockname()[1]
    err = fails("--source", "stream", "--url", f"http://me:secret@127.0.0.1:{number}/live.mp3", *realtime)
    # Windows retries a refused connection until FFmpeg gives up
    reason = "refused|timed out" if sys.platform == "win32" else "Connection refused"
    assert re.search(f"can't read the stream: .*({reason})", err, re.I) and "secret" not in err


@pytest.mark.parametrize("audio", [[], ["--audio"]])
def test_a_video_that_cannot_be_had(fails, fakes, monkeypatch, audio):
    import yt_dlp

    def gone(self, url, download):
        raise yt_dlp.utils.DownloadError("ERROR: [youtube] abc: Video unavailable")

    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", gone)
    err = fails("--source", "youtube", "--url", "https://youtu.be/abc", *audio)
    assert "Error: can't get the video: [youtube] abc: Video unavailable" in err
