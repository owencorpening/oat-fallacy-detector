"""Reasons, times, links and --format json. Fake replies only."""
import io
import json
import sys
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from fallacy_detector import cli
from fallacy_detector.adapters.llm.base import LLMAdapter, NoAnswer, Reply
from fallacy_detector.adapters.stt.base import STTAdapter
from fallacy_detector.core.classifier import parse_response
from fallacy_detector.core.fallacies import clock
from fallacy_detector.core.transcript import Cue, Transcript, parse_transcript
from fallacy_detector.transport.base import AudioSource
from fallacy_detector.transport.youtube import YouTubeAudioSource, watch_url

WATCH = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
RATE = 16000


def entry(quote, name="Straw Man", confidence=0.9, **extra):
    return {"fallacy": name, "confidence": confidence, "trigger_phrase": quote, **extra}


class LLM(LLMAdapter):
    """Replies with entries whose quote is in the text it is given, or with whatever fixed reply it has."""

    def __init__(self, *entries, reply=None):
        self.entries, self.reply = entries, reply

    def _answer(self):
        if isinstance(self.reply, BaseException):
            raise self.reply
        return self.reply

    def ask(self, prompt):
        return Reply(self._answer() or json.dumps(self.entries))

    def classify(self, transcript, context):
        raw = self._answer()
        if raw is None:
            raw = next((json.dumps(e) for e in self.entries if e["trigger_phrase"].lower() in transcript.lower()), "null")
        return parse_response(raw, transcript)


class Audio(AudioSource):
    """One transcript per 15-second chunk; Speech turns the chunk's number back into it."""

    def __init__(self, texts, timed=True, video_url=None, then=None):
        self.texts, self.timed, self.video_url, self.then = texts, timed, video_url, then

    def chunks(self):
        for n in range(len(self.texts)):
            yield np.full(15 * RATE, n, dtype=np.float32)
        if self.then:
            raise self.then


class PerChunkSTT(STTAdapter):
    """Answers with the text whose number the chunk is filled with."""

    def __init__(self, texts):
        self._texts = texts

    def transcribe(self, chunk):
        return self._texts[int(chunk[0])]


@pytest.fixture
def run(monkeypatch, tmp_path, capsys):
    """Run the real command; returns (exit status, stdout, stderr)."""
    monkeypatch.chdir(tmp_path)

    def go(llm, *args, audio=None, text=None, name="t.txt"):
        monkeypatch.setattr(cli, "build_llm", lambda *a: llm)
        if audio:
            monkeypatch.setattr(cli, "build_source", lambda *a: audio)
            monkeypatch.setattr(cli, "build_stt", lambda *a: PerChunkSTT(audio.texts))
            args = ("--source", "file", "--file", "a.wav", *args)
        else:
            (tmp_path / name).write_text(text, encoding="utf-8")
            args = ("--source", "text", "--file", name, *args)
        monkeypatch.setattr(sys, "argv", ["fallacy-detector", *args])
        status = 0
        try:
            cli.main()
        except SystemExit as e:
            status = e.code or 0
        out = capsys.readouterr()
        return status, out.out, out.err
    return go


JSON = ("--format", "json")
WHY = "Turns a proposal for bike lanes into a ban on cars."
HEARD = ["Hello and welcome.", "", "So you want to ban all cars.", "And another thing."]


# --- text --------------------------------------------------------------------

@pytest.mark.parametrize("mode", [(), ("--realtime",)])
def test_text_keeps_the_flag_line_first(run, mode):
    llm = LLM(entry("So you want to ban all cars", why=WHY))
    status, out, _ = run(llm, *mode, audio=Audio(HEARD, video_url=WATCH))
    assert status == 0
    assert out.strip().splitlines() == [
        '[STRAW MAN 0.90] "So you want to ban all cars"',
        f"  at 0:30  {WATCH}&t=30s",
        f"  why: {WHY}",
    ]


def test_no_reason_and_no_time_is_just_the_line(run):
    assert run(LLM(entry("ban all cars")), text="You want to ban all cars.")[1] == '[STRAW MAN 0.90] "ban all cars"\n'


def test_a_quote_across_lines_stays_on_one_line(run):
    text = "1\n00:00:01,000 --> 00:00:02,000\nThis is it.\n\n2\n00:00:02,000 --> 00:00:03,000\nOr nothing.\n"
    out = run(LLM(entry("This is it. Or nothing.", why="Two\nlines")), text=text, name="a.srt")[1]
    assert out == '[STRAW MAN 0.90] "This is it. Or nothing."\n  at 0:01\n  why: Two lines\n'


# --- JSON --------------------------------------------------------------------

def test_json_batch(run):
    llm = LLM(entry("So you want to ban all cars", why=WHY))
    status, out, err = run(llm, *JSON, audio=Audio(HEARD, video_url=WATCH))
    assert status == 0 and out.count("\n") == 1 and "Transcribing" in err
    assert json.loads(out) == {"complete": True, "warnings": [], "errors": [], "speakers": [], "flags": [{
        "fallacy": "Straw Man", "confidence": 0.9, "quote": "So you want to ban all cars", "reason": WHY,
        "start": 30.0, "link": f"{WATCH}&t=30s", "speakers": []}]}


def test_json_realtime_is_one_object_per_line(run):
    status, out, _ = run(LLM(entry("So you want to ban all cars", why=WHY)), "--realtime", *JSON, audio=Audio(HEARD))
    lines = [json.loads(line) for line in out.splitlines()]
    assert status == 0 and [x["type"] for x in lines] == ["flag", "end"]
    assert lines[0]["start"] == 30.0 and "link" not in lines[0] and lines[1]["complete"] is True


def test_json_without_flags_and_without_times(run):
    assert json.loads(run(LLM(), *JSON, text="Fine.")[1]) == {"complete": True, "flags": [], "speakers": [], "warnings": [], "errors": []}
    flag, = json.loads(run(LLM(entry("ban all cars")), *JSON, text="You want to ban all cars.")[1])["flags"]
    assert set(flag) == {"fallacy", "confidence", "quote", "speakers"}
    flag, = json.loads(run(LLM(entry("ban all cars")), *JSON, audio=Audio(HEARD, timed=False, video_url=WATCH))[1])["flags"]
    assert set(flag) == {"fallacy", "confidence", "quote", "speakers"}  # live: no recording to look it up in


@pytest.mark.parametrize("reply", ["Sorry, I can't.", NoAnswer("refused"), RuntimeError("connection refused")])
def test_json_says_when_the_check_failed(run, reply):
    status, out, _ = run(LLM(reply=reply), *JSON, text="Hello there.")
    data = json.loads(out)
    assert status == 1 and data["complete"] is False and data["errors"] and data["flags"] == []
    status, out, _ = run(LLM(reply=reply), "--realtime", *JSON, audio=Audio(HEARD))
    lines = [json.loads(line) for line in out.splitlines()]
    assert status == 1 and lines[0]["type"] == "error" and lines[0]["start"] == 0.0
    assert lines[-1] == {"type": "end", "complete": False}


def test_json_cut_off_reply_has_a_warning(run):
    reply = f'[{json.dumps(entry("Hello there"))},{{"fallacy": "Ad'
    data = json.loads(run(LLM(reply=reply), *JSON, text="Hello there.")[1])
    assert len(data["flags"]) == 1 and "cut off" in data["warnings"][0]


def test_json_no_speech(run):
    status, out, _ = run(LLM(), *JSON, audio=Audio([""]))
    assert status == 0 and json.loads(out)["warnings"] == ["no speech detected"]


def test_json_when_transcription_fails(run, monkeypatch):
    with pytest.raises(OSError):
        run(LLM(), *JSON, audio=Audio(HEARD, then=OSError("disk")))


def test_pipeline_reports_failed_transcription_as_incomplete():
    from fallacy_detector.core.pipeline import Pipeline
    out = io.StringIO()
    with pytest.raises(OSError):
        Pipeline(Audio([], then=OSError("disk")), MagicMock(), LLM(), json_out=out).run_batch()
    assert json.loads(out.getvalue())["complete"] is False


def test_ctrl_c(run):
    # While recording: what was heard is checked, with a note. While checking: not a result.
    data = json.loads(run(LLM(), *JSON, audio=Audio(HEARD, then=KeyboardInterrupt()))[1])
    assert data["complete"] is True and "stopped early" in data["warnings"][0]
    status, out, _ = run(LLM(reply=KeyboardInterrupt()), *JSON, text="Hello there.")
    assert status == 130 and json.loads(out)["complete"] is False
    status, out, _ = run(LLM(), "--realtime", *JSON, audio=Audio([], then=KeyboardInterrupt()))
    assert status == 0 and json.loads(out) == {"type": "end", "complete": True}


def test_stray_prints_do_not_reach_the_json(run):
    class Noisy(Audio):
        def chunks(self):
            print("Listening via something...")
            yield from super().chunks()
    status, out, err = run(LLM(), *JSON, audio=Noisy(HEARD))
    assert json.loads(out)["complete"] and "Listening via" in err


# --- times -------------------------------------------------------------------

def starts(run, llm, **kwargs):
    return [f.get("start") for f in json.loads(run(llm, *JSON, **kwargs)[1])["flags"]]


def test_quote_across_two_chunks_gets_the_earlier_time(run):
    texts = ["Hello.", "Either we build", "the road or the town dies.", "Bye."]
    assert starts(run, LLM(entry("Either we build the road or the town dies")), audio=Audio(texts)) == [15.0]


def test_repeated_quotes(run):
    texts = ["He is a crook.", "Everyone does it.", "He is a crook.", "Bye."]
    crook, everyone = entry("He is a crook", "Ad Hominem"), entry("Everyone does it", "Bandwagon")
    assert starts(run, LLM(crook, crook), audio=Audio(texts)) == [0.0, 30.0]
    assert starts(run, LLM(everyone, crook), audio=Audio(texts)) == [15.0, 30.0]  # listed after it, so the later one
    assert starts(run, LLM(entry("Everyone does it. He is a crook", "Ad Hominem")), audio=Audio(texts)) == [15.0]
    assert starts(run, LLM(crook, {**crook, "fallacy": "Red Herring"}), audio=Audio(texts)) == [0.0, 0.0]


def test_repeated_quote_in_realtime_has_both_times(run):
    out = run(LLM(entry("He is a crook")), "--realtime", *JSON, audio=Audio(["He is a crook."] * 2))[1]
    assert sorted(json.loads(x).get("start", 99) for x in out.splitlines()) == [0.0, 15.0, 99]


def test_caption_times(run):
    srt = "1\n00:59:58,500 --> 01:00:00,000\nHello there.\n\n2\n01:01:15,250 --> 01:01:17,000\nBan all cars.\n"
    llm = LLM(entry("Hello there"), entry("Ban all cars"))
    assert starts(run, llm, text=srt, name="a.srt") == [3598.5, 3675.25]
    assert "  at 1:01:15\n" in run(llm, text=srt, name="a.srt")[1]


def test_time_at_every_position():
    transcript = parse_transcript(b"WEBVTT\n\n00:01.000 --> 00:02.000\nOne.\n\n00:03.000 --> 00:04.000\ntwo\n\n00:05.000 --> 00:06.000\nthree\n")
    assert [transcript.time_at(transcript.text.index(w)) for w in ("One", "two", "three")] == [1, 3, 5]
    assert Transcript("a b", [Cue(None, "a b")]).time_at(2) is None


def test_clock():
    assert [clock(s) for s in (0, 9.9, 75.4, 3675)] == ["0:00", "0:09", "1:15", "1:01:15"]


# --- YouTube links -----------------------------------------------------------

ADDRESSES = [WATCH, "https://youtu.be/dQw4w9WgXcQ?si=x", "https://www.youtube.com/shorts/dQw4w9WgXcQ",
             "https://www.youtube.com/live/dQw4w9WgXcQ", "https://m.youtube.com/watch?list=PL1&v=dQw4w9WgXcQ&t=9s",
             "https://www.youtube.com/embed/dQw4w9WgXcQ", "https://music.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"]


@pytest.mark.parametrize("address", ADDRESSES)
def test_every_address_form_gives_the_same_link(address):
    from yt_dlp.extractor.youtube import YoutubeIE
    assert YoutubeIE.suitable(address) or "list=" in address  # yt-dlp's own reading of the address, offline
    assert watch_url({"extractor_key": "Youtube", "id": YoutubeIE.extract_id(address)}) == WATCH


def test_other_sites_get_no_youtube_link():
    assert watch_url({"extractor_key": "Vimeo", "id": "1"}) is None and watch_url({}) is None


@pytest.mark.parametrize("live", [False, True])
def test_youtube_audio_has_times_unless_live(live):
    info = {"url": "https://cdn/x", "extractor_key": "Youtube", "id": "dQw4w9WgXcQ", "is_live": live}
    with patch("fallacy_detector.transport.youtube._audio_info", return_value=info):
        source = YouTubeAudioSource("dQw4w9WgXcQ")
    assert source.timed is (not live) and source.video_url == WATCH


def test_youtube_captions_link_to_the_moment(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    ydl = MagicMock()
    ydl.__enter__.return_value = ydl
    ydl.extract_info.return_value = {
        "extractor_key": "Youtube", "id": "dQw4w9WgXcQ", "language": "en",
        "subtitles": {"en": [{"ext": "vtt", "url": "https://x/en"}]}}
    ydl.urlopen.return_value = io.BytesIO(b"WEBVTT\n\n01:15.900 --> 01:17.000\nBan all cars.\n")
    monkeypatch.setattr(cli, "build_llm", lambda *a: LLM(entry("Ban all cars")))
    monkeypatch.setattr(sys, "argv", ["fallacy-detector", "--source", "youtube", "--url", "https://youtu.be/dQw4w9WgXcQ"])
    with patch("yt_dlp.YoutubeDL", return_value=ydl):
        cli.main()
    assert f"  at 1:15  {WATCH}&t=75s\n" in capsys.readouterr().out
