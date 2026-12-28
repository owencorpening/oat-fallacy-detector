"""Batch mode sends long pieces cut at pauses; realtime still sends chunks. Fake speech and models only."""
import http.server
import io
import json
import threading
import wave
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from fallacy_detector.adapters.stt.base import STTAdapter
from fallacy_detector.adapters.stt.groq_whisper import MAX_UPLOAD_BYTES, GroqWhisperAdapter
from fallacy_detector.core.pieces import Pieces, find_pause
from fallacy_detector.core.pipeline import LIVE_PIECE_SECONDS, Pipeline
from fallacy_detector.transport.base import AudioSource
from fallacy_detector.transport.stream_url import StreamURLAudioSource
from tests.conftest import FixedLLM, ScriptedLLM, make_wav, needs_faster_whisper

RATE = 1000  # a low rate keeps long recordings small


def speech(seconds, pauses=(), rate=RATE):
    """Noise as loud as speech, with 0.5 s of near-silence starting at each of pauses."""
    rng = np.random.default_rng(0)
    audio = rng.normal(0, 0.1, int(seconds * rate)).astype(np.float32)
    for at in pauses:
        audio[int(at * rate): int((at + 0.5) * rate)] *= 0.01
    return audio


def cut_up(audio, seconds, chunk=5, rate=RATE):
    pieces = Pieces(seconds, rate)
    out = [p for i in range(0, len(audio), chunk * rate) for p in pieces.add(audio[i:i + chunk * rate])]
    rest = pieces.rest()
    return out + ([rest] if rest else [])


# --- cutting ---

def test_nothing_is_lost_or_repeated_and_cuts_are_in_pauses():
    pauses = [7, 23, 41, 48, 77, 99, 118]
    audio = speech(130, pauses)
    pieces = cut_up(audio, 30)
    assert len(pieces) > 4
    assert np.array_equal(np.concatenate([a for _, a in pieces]), audio)
    at = 0
    for start, piece in pieces:
        assert start == at and len(piece) <= 30 * RATE
        at += len(piece)
    for start, _ in pieces[1:]:
        assert any(p <= start / RATE <= p + 0.5 for p in pauses), start / RATE


def test_an_early_pause_is_used_if_the_second_half_has_none():
    assert 3 <= find_pause(speech(30, [3]), RATE) / RATE <= 3.5


def test_a_later_pause_is_preferred():
    assert 20 <= find_pause(speech(30, [3, 20]), RATE) / RATE <= 20.5


@pytest.mark.parametrize("audio", [speech(65), np.zeros(65 * RATE, np.float32), speech(65)[:RATE // 10]])
def test_audio_without_pauses_or_speech_is_still_cut_whole(audio):
    pieces = cut_up(audio, 30)
    assert np.array_equal(np.concatenate([a for _, a in pieces]), audio)
    assert all(0 < len(a) <= 30 * RATE for _, a in pieces)


def test_a_chunk_longer_than_a_piece_is_cut_too():
    audio = speech(100, [20, 45, 70])
    pieces = cut_up(audio, 30, chunk=100)
    assert max(len(a) for _, a in pieces) <= 30 * RATE
    assert np.array_equal(np.concatenate([a for _, a in pieces]), audio)


# --- the pipeline ---

class Recording(AudioSource):
    timed = True

    def __init__(self, audio, live=False, then=None):
        self.audio, self.live, self.timed, self.then = audio, live, not live, then

    def chunks(self):
        for i in range(0, len(self.audio), 5 * RATE):
            yield self.audio[i:i + 5 * RATE]
        if self.then:
            raise self.then


class LongSTT(STTAdapter):
    """Says one word for every 10 s, and writes down what it was sent. act(number of the piece, word) may raise."""

    piece_seconds = 600.0

    def __init__(self, act=lambda piece, word: None):
        self.sent, self.act = [], act

    def transcribe(self, audio):
        self.sent.append(audio)
        return "chunk."

    def segments(self, audio):
        self.sent.append(audio)
        number = len(self.sent)
        for word in range(max(1, len(audio) // (10 * RATE))):
            self.act(number, word)
            yield word * 10.0, f"P{number}w{word}."


def run(source, stt, llm=None, batch=True):
    out = io.StringIO()
    llm = llm or ScriptedLLM("[]")
    pipeline = Pipeline(source=source, stt=stt, llm=llm, sample_rate=RATE, json_out=out)
    ok = pipeline.run_batch() if batch else pipeline.run()
    return ok, [json.loads(line) for line in out.getvalue().splitlines()], llm


def fail_on(piece, error, after=0):
    def act(number, word):
        if number == piece and word >= after:
            raise error
    return act


TWENTY_FIVE_MINUTES = speech(1500, [550, 1100])


def test_a_short_recording_goes_out_whole():
    audio, stt = speech(261), LongSTT()
    assert run(Recording(audio), stt)[0] is True
    assert len(stt.sent) == 1 and np.array_equal(stt.sent[0], audio)


def test_a_long_recording_goes_out_in_ten_minute_pieces_with_exact_times():
    stt = LongSTT()
    quote = {"fallacy": "Straw Man", "confidence": 0.9, "trigger_phrase": "P2w3"}
    ok, (report,), _ = run(Recording(TWENTY_FIVE_MINUTES), stt, ScriptedLLM(json.dumps([quote])))
    assert ok and len(stt.sent) == 3
    assert np.array_equal(np.concatenate(stt.sent), TWENTY_FIVE_MINUTES)
    assert report["flags"][0]["start"] == pytest.approx(len(stt.sent[0]) / RATE + 30, abs=0.01)


def test_realtime_still_sends_every_chunk_as_it_is():
    audio, stt = speech(62), LongSTT()
    llm = FixedLLM(None)
    assert run(Recording(audio), stt, llm, batch=False)[0] is True
    assert [len(a) for a in stt.sent] == [5 * RATE] * 12 + [2 * RATE]
    assert np.array_equal(np.concatenate(stt.sent), audio)
    assert sorted(text for text, _ in llm.calls) == ["chunk."] * 13


def test_an_adapter_without_segments_still_gets_chunks():
    class Old(STTAdapter):
        sent = 0

        def transcribe(self, audio):
            self.sent += 1
            return "word."

    stt = Old()
    run(Recording(speech(62)), stt)
    assert stt.sent == 13


def test_ctrl_c_checks_what_is_transcribed_even_inside_a_piece():
    stt = LongSTT(fail_on(2, KeyboardInterrupt(), after=3))
    ok, (report,), llm = run(Recording(TWENTY_FIVE_MINUTES), stt)
    assert ok and report["warnings"] == ["stopped early: only what was heard until then was checked"]
    assert "P1w0." in llm.prompts[0] and "P2w2." in llm.prompts[0] and "P2w3." not in llm.prompts[0]
    assert len(stt.sent) == 2


def test_a_live_source_is_sent_by_the_minute_and_stopping_loses_nothing():
    audio = speech(150, [50, 100])
    stt = LongSTT()
    ok, (report,), _ = run(Recording(audio, live=True, then=KeyboardInterrupt()), stt)
    assert ok and report["warnings"]
    assert max(len(a) for a in stt.sent) <= LIVE_PIECE_SECONDS * RATE
    assert np.array_equal(np.concatenate(stt.sent), audio)


def test_stopping_a_live_source_mid_piece_does_that_piece_again_once():
    audio = speech(150, [50, 100])
    stt = LongSTT(fail_on(2, KeyboardInterrupt(), after=1))
    ok, _, llm = run(Recording(audio, live=True), stt)
    assert ok
    assert np.array_equal(stt.sent[1], stt.sent[2])
    assert "P1w0." in llm.prompts[0] and "P3w0." in llm.prompts[0] and "P2w0." not in llm.prompts[0]


def test_stopping_a_live_source_twice_goes_on_with_what_there_is():
    def act(number, word):
        if number >= 2:
            raise KeyboardInterrupt
    ok, _, llm = run(Recording(speech(150, [50, 100]), live=True), LongSTT(act))
    assert ok and "P1w0." in llm.prompts[0]


def test_a_failed_piece_is_reported_and_the_rest_is_checked(capsys):
    stt = LongSTT(fail_on(2, RuntimeError("rate limit")))
    ok, (report,), llm = run(Recording(TWENTY_FIVE_MINUTES), stt)
    assert ok is False and report["complete"] is False
    assert report["errors"] == ["not transcribed: 9:10 to 18:20 of the audio: rate limit"]
    assert "P1w0." in llm.prompts[0] and "P3w0." in llm.prompts[0]
    err = capsys.readouterr().err
    assert "Error: not transcribed: 9:10" in err and "No fallacies found" not in err


def test_a_failed_piece_beside_silence_is_not_a_clean_result(capsys):
    class Silent(LongSTT):
        def segments(self, audio):
            self.sent.append(audio)
            if len(self.sent) == 2:
                raise RuntimeError("rate limit")
            return iter(())

    ok, (report,), _ = run(Recording(TWENTY_FIVE_MINUTES), Silent())
    assert ok is False and report["errors"]
    assert "No speech" not in capsys.readouterr().err


def test_failing_from_the_start_stops_at_once():
    stt = LongSTT(fail_on(1, RuntimeError("bad key")))
    with pytest.raises(RuntimeError):
        run(Recording(TWENTY_FIVE_MINUTES), stt)
    assert len(stt.sent) == 1


# --- the adapters ---

def groq_adapter(result, rate=16000):
    adapter = GroqWhisperAdapter(api_key="test-key", sample_rate=rate)
    adapter._client = MagicMock()
    adapter._client.audio.transcriptions.create.return_value = result
    return adapter


@pytest.mark.parametrize("rate", [16000, 44100, 48000])
def test_groq_uploads_stay_under_its_limit(rate):
    adapter = groq_adapter(SimpleNamespace(text="hi", segments=[]), rate)
    longest = np.zeros(int(adapter.piece_seconds * rate), np.float32)
    assert list(adapter.segments(longest)) == [(0.0, "hi")]
    _, wav, _ = adapter._client.audio.transcriptions.create.call_args.kwargs["file"]
    assert len(wav) < MAX_UPLOAD_BYTES
    with wave.open(io.BytesIO(wav)) as f:
        assert f.getnframes() == len(longest)


def test_groq_segments_have_times_and_realtime_asks_for_text():
    adapter = groq_adapter(SimpleNamespace(text="A. B.", segments=[
        {"start": 0, "text": " A."}, {"start": 4.5, "text": " B."}]))
    assert list(adapter.segments(np.zeros(16000))) == [(0.0, "A."), (4.5, "B.")]
    create = adapter._client.audio.transcriptions.create
    assert create.call_args.kwargs["response_format"] == "verbose_json"
    assert adapter.transcribe(np.zeros(16000)) == "A. B."
    assert create.call_args.kwargs["response_format"] == "text"


@needs_faster_whisper
def test_local_whisper_segments_are_read_one_by_one():
    from fallacy_detector.adapters.stt.whisper_local import WhisperLocalAdapter

    adapter = WhisperLocalAdapter.__new__(WhisperLocalAdapter)
    read = []

    def found():
        for start, text in [(0.5, " A. "), (3.0, " B.")]:
            read.append(text)
            yield SimpleNamespace(start=start, text=text)

    adapter._model = MagicMock()
    adapter._model.transcribe.side_effect = lambda *a, **k: (found(), None)
    assert next(adapter.segments(np.zeros(10))) == (0.5, "A.") and len(read) == 1
    assert adapter.transcribe(np.zeros(10)) == "A. B."


# --- a file on a web server that hangs up while a piece is transcribed ---

def test_a_dropped_download_is_picked_up_again(tmp_path):
    make_wav(str(tmp_path / "a.wav"), 60)
    data = (tmp_path / "a.wav").read_bytes()
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            wanted = self.headers.get("Range")
            begin = int(wanted.split("=")[1].split("-")[0]) if wanted else 0
            asked.append(begin)
            self.send_response(206 if wanted else 200)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(len(data) - begin))
            if wanted:
                self.send_header("Content-Range", f"bytes {begin}-{len(data) - 1}/{len(data)}")
            self.end_headers()
            self.wfile.write(data[begin:begin + len(data) // 2])  # and hang up
            self.close_connection = True

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        source = StreamURLAudioSource(f"http://127.0.0.1:{server.server_port}/a.wav", chunk_seconds=15)
        heard = sum(len(chunk) for chunk in source.chunks())
    finally:
        server.shutdown()
        server.server_close()
    assert heard == 60 * 16000
    assert len(asked) > 1
