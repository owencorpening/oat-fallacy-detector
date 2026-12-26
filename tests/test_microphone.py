"""The microphone, with a fake sounddevice. No device is opened and nothing is recorded."""
import queue
import sys
import types

import numpy as np
import pytest

from fallacy_detector.core.pipeline import Pipeline
from fallacy_detector.transport.base import SourceError
from tests.conftest import FixedLLM, FixedSTT

RATE = 1000


class PortAudioError(Exception):
    pass


class Stream:
    """Gives its blocks as soon as it is opened, then is quiet until the test's Ctrl+C."""

    opened: list["Stream"] = []
    blocks: list[np.ndarray] = []
    overflow = False
    broken: Exception | None = None

    def __init__(self, callback, **settings):
        if Stream.broken:
            raise Stream.broken
        self.callback, self.settings, self.closed = callback, settings, False
        Stream.opened.append(self)

    def __enter__(self):
        for block in Stream.blocks:
            reused = block.reshape(-1, 1).copy()
            self.callback(reused, len(block), None, types.SimpleNamespace(input_overflow=Stream.overflow))
            reused[:] = 99  # PortAudio writes the next block into the same memory
        return self

    def __exit__(self, *exc):
        self.closed = True


@pytest.fixture
def mic(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(InputStream=Stream, PortAudioError=PortAudioError))
    monkeypatch.delitem(sys.modules, "fallacy_detector.transport.microphone", raising=False)
    from fallacy_detector.transport import microphone

    monkeypatch.setattr(Stream, "opened", [])
    monkeypatch.setattr(Stream, "blocks", [np.arange(i * 400, (i + 1) * 400, dtype=np.float32) for i in range(6)])
    source = microphone.MicrophoneAudioSource(chunk_seconds=1, sample_rate=RATE)
    real = source._queue
    assert type(real) is queue.SimpleQueue  # Queue crashes now and then when Ctrl+C arrives as a wait ends

    def ctrl_c_when_quiet(*args, **kwargs):
        if real.empty():
            raise KeyboardInterrupt
        return real.get(*args, **kwargs)

    monkeypatch.setattr(source, "_queue", types.SimpleNamespace(get=ctrl_c_when_quiet, put=real.put, empty=real.empty))
    yield source
    sys.modules.pop("fallacy_detector.transport.microphone", None)


def test_blocks_become_chunks_in_order_and_ctrl_c_closes_the_device(mic):
    got = []
    with pytest.raises(KeyboardInterrupt):
        for chunk in mic.chunks():
            got.append(chunk)
    assert [(c.dtype, c.ndim) for c in got] == [(np.float32, 1)] * 2
    assert np.concatenate([*got, mic.rest()]).tolist() == list(range(2400))
    (stream,) = Stream.opened
    assert stream.closed
    assert (stream.settings["samplerate"], stream.settings["channels"], stream.settings["dtype"]) == (RATE, 1, "float32")


class Recorder(FixedSTT):
    piece_seconds = 60.0

    def __init__(self, interrupt=False):
        super().__init__("Some words.")
        self.heard, self.interrupt = [], interrupt

    def transcribe(self, audio):
        if self.interrupt:
            self.interrupt = False
            raise KeyboardInterrupt
        self.heard.append(audio)
        return self._text


def test_a_sentence_shorter_than_a_chunk_is_checked_after_ctrl_c(mic):
    Stream.blocks = Stream.blocks[:2]  # 0.8 s, and a chunk is 1 s
    stt, llm = Recorder(), FixedLLM(None)
    assert Pipeline(source=mic, stt=stt, llm=llm, sample_rate=RATE).run_batch() is True
    assert np.concatenate(stt.heard).tolist() == list(range(800))
    assert llm.batch_calls == ["Some words."]


def test_ctrl_c_during_transcription_loses_nothing(mic):
    stt = Recorder(interrupt=True)
    stt.piece_seconds = None  # each chunk is transcribed as it comes
    Pipeline(source=mic, stt=stt, llm=FixedLLM(None), sample_rate=RATE).run_batch()
    assert np.concatenate(stt.heard).tolist() == list(range(2400))
    assert Stream.opened[0].closed


def test_lost_audio_is_reported_once(mic, monkeypatch, capsys):
    monkeypatch.setattr(Stream, "overflow", True)
    with pytest.raises(KeyboardInterrupt):
        list(mic.chunks())
    assert capsys.readouterr().err.count("some audio from the microphone was lost") == 1


def test_a_computer_with_no_sound_system_is_a_plain_error(monkeypatch, tmp_path):
    """The real library raises its own error while it is imported, as on a Linux server with PortAudio installed."""
    (tmp_path / "sounddevice.py").write_text("class PortAudioError(Exception): pass\nraise PortAudioError('Error initializing PortAudio')\n")
    monkeypatch.syspath_prepend(tmp_path)
    for name in ("sounddevice", "fallacy_detector.transport.microphone"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    with pytest.raises(SourceError, match="can't use the microphone: Error initializing PortAudio"):
        import fallacy_detector.transport.microphone  # noqa: F401


def test_no_microphone_is_a_plain_error(mic, monkeypatch):
    monkeypatch.setattr(Stream, "broken", PortAudioError("Error querying device -1"))
    with pytest.raises(SourceError, match="can't use the microphone: Error querying device -1"):
        next(mic.chunks())
