# Architecture

## Overview

```
Audio source → STT adapter → LLM adapter → stdout
       ↑              ↑             ↑
  transport/      adapters/stt/ adapters/llm/
```

By default the whole recording is transcribed, then checked ([batch mode](#batch-mode-the-default)). With `--realtime`, the pipeline pulls fixed-length audio chunks from a source and transcribes them one after another. Each transcript is then classified in its own thread, so the next chunk doesn't wait for the model.

## Components

### Transport layer (`fallacy_detector/transport/`)

Audio sources implement `AudioSource.chunks()`, which yields `float32` 16 kHz mono NumPy arrays. Five sources ship out of the box:

| Class | File | Description |
|-------|------|-------------|
| `MicrophoneAudioSource` | `fallacy_detector/transport/microphone.py` | Live mic via `sounddevice` |
| `FileAudioSource` | `fallacy_detector/transport/file.py` | Local audio file |
| `StreamURLAudioSource` | `fallacy_detector/transport/stream_url.py` | HTTP audio stream |
| `YouTubeAudioSource` | `fallacy_detector/transport/youtube.py` | YouTube URL via `yt-dlp` |
| `PhoneClientAudioSource` | `fallacy_detector/transport/phone_client/__init__.py` | A phone's browser on the same network |

Text skips this step and the STT adapter. `--source text` (a file or stdin) and YouTube captions (`fetch_captions()` in `youtube.py`) go through `core/transcript.py`, then straight to `Pipeline.run_text()`. YouTube falls back to the audio source when a video has no usable captions.

### STT adapters (`fallacy_detector/adapters/stt/`)

`STTAdapter.transcribe(chunk: np.ndarray) → str` — takes a chunk, returns a transcript string (empty string if nothing audible). Realtime uses it.

`STTAdapter.segments(audio) → (seconds, text) pairs` — the same for a long piece, with the time of each phrase. Batch mode uses it. `piece_seconds` is the longest piece the adapter takes; without one it still gets chunks.

| Adapter | Key dep | Notes |
|---------|---------|-------|
| `GroqWhisperAdapter` | `groq` | Groq's hosted Whisper; default |
| `WhisperLocalAdapter` | `faster-whisper` | Runs on-device |
| `OpenAIWhisperAdapter` | none | OpenAI's speech-to-text, or any server with its transcription API. Not yet run against the real service |

### LLM adapters (`fallacy_detector/adapters/llm/`)

`LLMAdapter.classify(transcript, context) → FallacyResult | None` — sends the transcript plus recent context to the model and returns a parsed result or `None` if clean (`--realtime`).

`LLMAdapter.ask(prompt) → Reply` — sends one batch prompt and returns the raw text, plus whether the provider cut it off. The base class's `classify_all(transcript) → BatchResult` does the rest (see [Batch mode](#batch-mode-the-default)).

| Adapter | Key dep | Notes |
|---------|---------|-------|
| `AnthropicAdapter` | `anthropic` | Uses Claude; default |
| `OllamaAdapter` | none | A local Ollama server |
| `OpenAIAdapter` | none | OpenAI, or any server with its Chat Completions API |

### Core (`fallacy_detector/core/`)

| Module | Responsibility |
|--------|----------------|
| `pipeline.py` | Orchestrates chunk → STT → LLM → print loop |
| `pieces.py` | Joins chunks into long pieces for batch mode, cut at pauses |
| `transcript.py` | Reads plain text, `.srt` and `.vtt`; keeps each caption's start time |
| `classifier.py` | Builds the LLM prompt; parses JSON response |
| `fallacies.py` | `FallacyDefinition` list + `FallacyResult` dataclass |
| `speakers.py` | Finds who is speaking, in transcripts that name them |
| `report.py` | Builds the `--html` page |
| `watch.py`, `watch.js`, `watch_turns.js` | Build the `--watch` page; `fallacy_detector/watch_server.py` serves it |

### Entry point (`fallacy_detector/cli.py`)

Parses CLI args, reads `config.yaml`, wires up the chosen source/STT/LLM (no STT for text or captions), and calls `Pipeline.run_batch()`, `Pipeline.run_text()` for text, or `Pipeline.run()` with `--realtime`. Exits 1 if any part of the transcript was left unchecked.

## Batch mode (the default)

Ported from the web demo's Worker (`worker/src/analyze.js`):

1. Transcribe everything, in pieces of up to 10 minutes (1 minute from a live source) cut at pauses. A piece that fails is named and the rest goes on, unless it is the first. Then split the text into parts of up to 6,000 characters at line or sentence ends.
2. Ask the model about each part in turn, with the 600 characters before it as context.
3. Parse each reply, allowing code fences, surrounding text and a cut-off end. Only a real empty array counts as "no fallacies"; anything else unreadable marks the part as failed.
4. Drop unsupported fallacy names and quotes that aren't in the part, and report the same fallacy on overlapping text once.
5. Look up each quote's start time from the caption or Whisper phrase it begins in, and its speaker if the transcript names them (`core/speakers.py`).
6. Print flags to stdout, as text or JSON; warnings, failed parts or `No fallacies found.` go to stderr.
7. With `--html`, hand the same result, plus the transcript and where each quote is in it, to `core/report.py`, which returns the page.

## Data flow (`--realtime`)

```
1. AudioSource.chunks()
      yields np.ndarray (float32, 16kHz, mono)

2. Pipeline._heard()  [main thread]
      transcript = STTAdapter.transcribe(chunk)

3. Pipeline._classify(transcript)  [in a daemon thread]
      result = LLMAdapter.classify(transcript, context_deque)
      context_deque.append(transcript)

4. If result is not None:
      print it   →  "[STRAW MAN 0.87] \"quote\"", then its time, link and reason
      (or one JSON line with --format json: see output.md)
```

## Context window

The pipeline keeps a rolling deque of the last N transcripts (`context_window` in config). Each LLM call receives the current transcript plus those previous ones, so the classifier can spot fallacies that span sentence boundaries.

## Threading model

`Pipeline.run()` starts a new daemon thread for each chunk that has speech in it. The main thread waits on `AudioSource.chunks()` (which is a blocking generator) and transcribes. Threads share `_context` but only the append operation is performed after the classify call, so interleaving is bounded and low-risk for the use case.
