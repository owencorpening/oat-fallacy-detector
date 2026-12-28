# AGENTS.md — fallacy-detector

Real-time CLI tool that listens to audio, transcribes it, and detects logical fallacies.

## Python Environment

This project uses a local venv at `.venv/`. Always use it — never the system Python.

```bash
# install / sync deps
.venv/bin/pip install -r requirements.txt

# run (the editable install puts the command in the venv)
.venv/bin/fallacy-detector

# test
.venv/bin/python -m pytest tests/
```

If `.venv/` does not exist yet: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`

**Releases:** `bin/release <version>`; see Releasing in the README. Add a line under "Unreleased" in CHANGELOG.md for any change users will notice. Never push a `v*` tag: it publishes to PyPI at once, and it is Owen's to push.

**VS Code:** select the venv interpreter to silence "package not found" warnings — `Ctrl+Shift+P` → *Python: Select Interpreter* → `.venv/bin/python`.

## Architecture

Adapter pattern throughout — all providers are swappable via `config.yaml`.

```
fallacy-detector/
  fallacy_detector/      # the package (published to PyPI as fallacy-detector)
    adapters/
      llm/               # LLMAdapter base + anthropic_adapter, ollama_adapter, openai_adapter
      stt/               # STTAdapter base + groq_whisper, whisper_local, openai_whisper
      openai_server.py   # requests to OpenAI or a server like it, shared by both openai adapters
    core/
      pipeline.py        # audio capture → STT → LLM → stdout
      fallacies.py       # FallacyDefinition, FallacyResult, top-10 definitions + examples
      speakers.py        # who said what, from <v Name> tags or NAME: lines
      report.py          # one batch result as an HTML page (--html)
      watch.py, watch.js # the page that plays the recording with the flags beside it (--watch)
      watch_turns.js     # when each flag comes up over the video; tested in Node
      transcript.py      # plain text, .srt and .vtt → one transcript
      classifier.py      # prompt builder + response parser
    transport/           # audio sources: mic, file, stream, YouTube, phone
    watch_server.py      # serves that page and its recording on 127.0.0.1
    cli.py               # CLI entry point (the fallacy-detector command)
    default_config.yaml  # shipped config, used when there's no ./config.yaml
  config.yaml            # local config; keep default_config.yaml in step with it
  worker/                # Cloudflare Worker for the site's web demo (JS; npm test). See docs/demo-worker.md
  accuracy/              # the accuracy test: calls a model, so by hand only, never in CI. See docs/accuracy.md
                         # speakers.py there measures speaker labels from audio: docs/evaluations/speaker-labels.md
  pyproject.toml
```

## Running

```bash
pip install fallacy-detector            # or, from a clone: pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-...
fallacy-detector                        # ./config.yaml if present, else the packaged default
fallacy-detector --config myconfig.yaml
```

Output on stdout: one `[NAME 0.87] "quote"` line per flag, then indented lines for its time, link and reason. `--format json` writes JSON instead; docs/output.md describes both, and scripts rely on them. Batch mode (the default) says `No fallacies found.` on stderr if clean,
and exits 1 if any part of the transcript could not be checked: never show a failed check as a clean result.
```
[STRAW MAN 0.87] "so you're saying we should just ban everything"
```

## Extending

### Add a new LLM provider
1. Create `fallacy_detector/adapters/llm/myprovider_adapter.py` subclassing `LLMAdapter`
2. Implement `classify(transcript, context) → FallacyResult | None` (realtime) and `ask(prompt) → Reply` (batch)
3. Add the provider name to `build_llm()` in `fallacy_detector/cli.py`
4. Add an `llm.myprovider` section to `config.yaml` and `default_config.yaml`; `llm.default` picks the one in use

### Add a new STT provider
1. Create `fallacy_detector/adapters/stt/myprovider.py` subclassing `STTAdapter`
2. Implement `transcribe(audio_chunk: np.ndarray) → str`. If it can give times, also `segments(audio)` and `piece_seconds`, for long pieces in batch mode (docs/extending.md)
3. Add the provider name to `build_stt()` in `fallacy_detector/cli.py`
4. Add an `stt.myprovider` section to `config.yaml` and `default_config.yaml`; `stt.default` picks the one in use

### Add or tune fallacies
Edit `fallacy_detector/core/fallacies.py` — the `FALLACIES` list drives both the prompt and the parser.

## Config reference

```yaml
stt:
  default: groq             # groq | whisper-local | openai-whisper
  groq:
    api_key: ${GROQ_API_KEY}

llm:
  default: anthropic        # anthropic | ollama | openai; one section each, see docs/config.md
  anthropic:
    model: claude-haiku-4-5-20251001
    api_key: ${ANTHROPIC_API_KEY}

pipeline:
  chunk_seconds: 15         # audio window per inference call, with --realtime
  context_window: 3         # previous chunks fed to LLM for continuity
  sample_rate: 16000
```

## Fallacies detected

Straw Man, Ad Hominem, False Dichotomy, Slippery Slope, Appeal to Authority,
Hasty Generalization, Circular Reasoning, Red Herring, Appeal to Emotion, Bandwagon.
