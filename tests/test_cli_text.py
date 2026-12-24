"""Text and caption input through the command line. No network, no API keys."""
import io
import sys
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
import yt_dlp

from tests.conftest import FixedLLM, FixedSTT
from fallacy_detector import cli
from fallacy_detector.adapters.llm.ollama_adapter import OllamaAdapter

SRT = b"1\n00:00:01,000 --> 00:00:02,000\nHello there.\n"
VTT = b"WEBVTT\n\n00:01.000 --> 00:02.000\nHello there.\n"
URL = "https://youtube.com/watch?v=abc123"


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # the packaged default config, not a local one
    for key in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def llm(monkeypatch, straw_man_result):
    fake = FixedLLM(straw_man_result)
    monkeypatch.setattr(cli, "build_llm", lambda *a: fake)
    return fake


@pytest.fixture
def audio(monkeypatch):
    """Replaces the audio path, and records whether it was used."""
    source = MagicMock()
    source.chunks.return_value = [np.zeros(16, np.float32)]
    build = MagicMock(return_value=source)
    monkeypatch.setattr(cli, "build_source", build)
    monkeypatch.setattr(cli, "build_stt", lambda *a: FixedSTT("from the audio"))
    return build


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["fallacy-detector", *args])
    try:
        cli.main()
    except SystemExit as e:
        return e.code or 0
    return 0


@pytest.mark.parametrize("name, data", [("a.txt", b"Hello there."), ("a.srt", SRT), ("a.VTT", VTT)])
def test_file_formats(monkeypatch, tmp_path, capsys, llm, straw_man_result, name, data):
    (tmp_path / name).write_bytes(data)
    assert run(monkeypatch, "--source", "text", "--file", name) == 0
    assert llm.batch_calls == ["Hello there."]
    assert capsys.readouterr().out == f"{straw_man_result}\n"


@pytest.mark.parametrize("data", [b"Hello there.", SRT, VTT])
def test_stdin(monkeypatch, llm, data):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data)))
    assert run(monkeypatch, "--source", "text", "--file", "-") == 0
    assert llm.batch_calls == ["Hello there."]


def test_text_with_ollama_needs_no_key(monkeypatch, tmp_path):
    (tmp_path / "a.txt").write_text("Hello there.")
    seen = []
    monkeypatch.setattr(OllamaAdapter, "classify_all", lambda self, text: seen.append(text) or FixedLLM(None).classify_all(text))
    assert run(monkeypatch, "--source", "text", "--file", "a.txt", "--llm", "ollama") == 0
    assert seen == ["Hello there."]


def test_text_with_anthropic_asks_only_for_its_key(monkeypatch, tmp_path, capsys):
    (tmp_path / "a.txt").write_text("Hello there.")
    assert run(monkeypatch, "--source", "text", "--file", "a.txt", "--llm", "anthropic") == 1
    err = capsys.readouterr().err
    assert "ANTHROPIC_API_KEY" in err and "GROQ" not in err


@pytest.mark.parametrize("args", [
    ["--file", "empty.txt"], ["--file", "missing.txt"], ["--file", "."], ["--file", "binary.txt"],
    ["--file", "words.srt"], [], ["--file", "words.srt", "--realtime"],
])
def test_bad_input_is_an_error(monkeypatch, tmp_path, capsys, llm, args):
    (tmp_path / "empty.txt").write_bytes(b"")
    (tmp_path / "binary.txt").write_bytes(b"ID3\x04\x00\x00\xff\xfb")
    (tmp_path / "words.srt").write_bytes(b"no captions here")
    assert run(monkeypatch, "--source", "text", *args) == 1
    out, err = capsys.readouterr()
    assert out == "" and err.startswith("Error: ")
    assert llm.batch_calls == []


def track(name, **extra):
    return [{"ext": "json3", "url": f"https://x/{name}.json"}, {"ext": "vtt", "url": f"https://x/{name}", **extra}]


def youtube(info, pages):
    """A stand-in for yt_dlp.YoutubeDL serving these pages; anything else fails."""
    ydl = MagicMock()
    ydl.__enter__.return_value = ydl
    ydl.__exit__.return_value = False
    ydl.extract_info.return_value = info

    def urlopen(url):
        if url not in pages:
            raise yt_dlp.utils.DownloadError(f"HTTP Error 429 for {url}")
        return io.BytesIO(pages[url])

    ydl.urlopen.side_effect = urlopen
    return patch("yt_dlp.YoutubeDL", return_value=ydl)


def vtt(text):
    return f"WEBVTT\n\n00:01.000 --> 00:02.000\n{text}\n".encode()


BOTH = {
    "language": "en",
    "subtitles": {"de": track("de"), "en-eEY6OEpapPo": track("manual")},
    "automatic_captions": {"fr": track("fr?tlang=fr"), "en": track("en"), "en-orig": track("auto")},
}
PAGES = {f"https://x/{n}": vtt(n) for n in ("de", "manual", "fr?tlang=fr", "en", "auto")}


@pytest.mark.parametrize("info, pages, expected, says", [
    (BOTH, PAGES, "manual", "manual captions"),
    ({**BOTH, "subtitles": {}}, PAGES, "auto", "automatic captions"),
    ({**BOTH, "subtitles": {"de": track("de")}}, PAGES, "auto", "automatic captions"),  # a translation
    ({**BOTH, "language": None}, PAGES, "manual", "manual captions"),
    ({"subtitles": {"de": track("de")}}, PAGES, "de", "manual captions"),
    (BOTH, {"https://x/auto": vtt("auto")}, "auto", "Couldn't use the manual captions"),
    (BOTH, {"https://x/manual": vtt("[Music]"), "https://x/auto": vtt("auto")}, "auto", "automatic captions"),
])
def test_youtube_uses_captions(monkeypatch, capsys, llm, audio, info, pages, expected, says):
    with youtube(info, pages):
        assert run(monkeypatch, "--source", "youtube", "--url", URL) == 0
    assert llm.batch_calls == [expected]
    audio.assert_not_called()
    assert says in capsys.readouterr().err


def test_youtube_captions_need_no_transcription_key(monkeypatch, llm):
    with youtube(BOTH, PAGES):
        assert run(monkeypatch, "--source", "youtube", "--url", URL, "--stt", "groq") == 0
    assert llm.batch_calls == ["manual"]


def test_youtube_captions_behind_a_playlist(monkeypatch, llm, audio):
    info = {"language": "en", "automatic_captions": {"en": track("list/a", protocol="m3u8_native")}}
    pages = {
        "https://x/list/a": b"#EXTM3U\n#EXTINF:9,\nhttps://x/one\n#EXTINF:9,\ntwo\n#EXT-X-ENDLIST\n",
        "https://x/one": vtt("first"),
        "https://x/list/two": vtt("second").replace(b"00:01.", b"00:11.").replace(b"00:02.", b"00:12."),
    }
    with youtube(info, pages):
        assert run(monkeypatch, "--source", "youtube", "--url", URL) == 0
    assert llm.batch_calls == ["first second"]


@pytest.mark.parametrize("info, pages", [
    ({}, {}),
    (BOTH, {}),
    ({**BOTH, "is_live": True}, PAGES),
    ({"language": "en", "automatic_captions": {"fr": track("fr?tlang=fr")}}, PAGES),
])
def test_youtube_falls_back_to_audio(monkeypatch, capsys, llm, audio, info, pages):
    with youtube(info, pages):
        assert run(monkeypatch, "--source", "youtube", "--url", URL) == 0
    assert llm.batch_calls == ["from the audio"]
    assert "transcribing the audio" in capsys.readouterr().err


def test_audio_option_skips_captions(monkeypatch, llm, audio):
    with youtube(BOTH, PAGES) as ydl:
        assert run(monkeypatch, "--source", "youtube", "--url", URL, "--audio") == 0
    ydl.assert_not_called()
    assert llm.batch_calls == ["from the audio"]
