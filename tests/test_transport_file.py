import numpy as np
import pytest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from fallacy_detector.transport.file import FileAudioSource

SAMPLE_RATE = 16000
CHUNK_SECONDS = 5


def test_yields_correct_chunk_size(audio_file):
    source = FileAudioSource(audio_file, chunk_seconds=CHUNK_SECONDS, sample_rate=SAMPLE_RATE)
    chunks = list(source.chunks())

    # 12s audio / 5s chunks = 2 full chunks + 1 partial
    assert len(chunks) == 3
    assert len(chunks[0]) == CHUNK_SECONDS * SAMPLE_RATE
    assert len(chunks[1]) == CHUNK_SECONDS * SAMPLE_RATE
    assert len(chunks[2]) < CHUNK_SECONDS * SAMPLE_RATE  # partial tail


def test_chunks_are_float32(audio_file):
    source = FileAudioSource(audio_file, chunk_seconds=CHUNK_SECONDS, sample_rate=SAMPLE_RATE)
    for chunk in source.chunks():
        assert chunk.dtype == np.float32


def test_short_file_yields_single_partial_chunk(short_audio_file):
    source = FileAudioSource(short_audio_file, chunk_seconds=CHUNK_SECONDS, sample_rate=SAMPLE_RATE)
    chunks = list(source.chunks())
    # 3s < 5s chunk, so one partial chunk
    assert len(chunks) == 1
    assert len(chunks[0]) < CHUNK_SECONDS * SAMPLE_RATE


def test_chunk_seconds_respected(audio_file):
    source = FileAudioSource(audio_file, chunk_seconds=3, sample_rate=SAMPLE_RATE)
    chunks = list(source.chunks())
    full_chunks = [c for c in chunks[:-1]]
    for c in full_chunks:
        assert len(c) == 3 * SAMPLE_RATE


def test_total_samples_preserved(audio_file):
    source = FileAudioSource(audio_file, chunk_seconds=CHUNK_SECONDS, sample_rate=SAMPLE_RATE)
    chunks = list(source.chunks())
    total = sum(len(c) for c in chunks)
    # 12s * 16000 = 192000 samples (allow small resampler rounding)
    assert abs(total - 12 * SAMPLE_RATE) < 512


@pytest.mark.parametrize("how", ["transcribe", "segments"])
@pytest.mark.parametrize("name", ["groq", "openai"])
def test_every_adapter_that_uploads_limits_sound_louder_than_full_scale(monkeypatch, name, how):
    """Any source can go over full scale. As a whole number, 1.2 would wrap round to a loud click."""
    import io
    import wave
    from types import SimpleNamespace

    uploads = []
    if name == "groq":
        from fallacy_detector.adapters.stt.groq_whisper import GroqWhisperAdapter
        adapter = GroqWhisperAdapter(api_key="not-a-real-key")

        def create(file, **_):
            uploads.append(file[1])
            return SimpleNamespace(text="Hello.")
        monkeypatch.setattr(adapter, "_client", SimpleNamespace(audio=SimpleNamespace(transcriptions=SimpleNamespace(create=create))))
    else:
        from fallacy_detector.adapters.stt.openai_whisper import OpenAIWhisperAdapter
        adapter = OpenAIWhisperAdapter(api_key="not-a-real-key")

        def post(body, content_type):
            uploads.append(body[body.index(b"RIFF"):])
            return {"text": "Hello."}
        monkeypatch.setattr(adapter._server, "post", post)
    loud = np.array([1.2, -1.2, 0.5, 40, -40], np.float32)
    assert adapter.transcribe(loud) == "Hello." if how == "transcribe" else list(adapter.segments(loud)) == [(0.0, "Hello.")]
    with wave.open(io.BytesIO(uploads[0])) as f:
        assert np.frombuffer(f.readframes(5), np.int16).tolist() == [32767, -32767, 16383, 32767, -32767]


def test_sound_louder_than_full_scale_is_clipped_not_turned_over():
    """Decoded MP3 goes past 1.0; as 16-bit numbers that used to wrap round to the other sign."""
    import io
    import wave

    from fallacy_detector.adapters.stt.audio import to_wav_bytes

    data = to_wav_bytes(np.array([1.2, -1.2, 0.5], np.float32), 16000)
    with wave.open(io.BytesIO(data)) as f:
        assert np.frombuffer(f.readframes(3), np.int16).tolist() == [32767, -32767, 16383]


def test_ctrl_c_on_a_stream_keeps_the_part_not_yet_a_whole_chunk(audio_file):
    from fallacy_detector.transport.stream_url import StreamURLAudioSource

    source = StreamURLAudioSource(audio_file, chunk_seconds=5)
    chunks = source.chunks()
    first = next(chunks)
    source._buf.append(np.ones(7, np.float32))  # decoded when Ctrl+C came
    chunks.close()
    rest = source.rest()
    everything = np.concatenate(list(FileAudioSource(audio_file).chunks()))
    held = len(rest) - 7
    assert held < 16000  # the chunk already given out isn't in it again
    assert rest.tolist() == [*everything[len(first) : len(first) + held], *[1] * 7]
    assert len(source.rest()) == 0
