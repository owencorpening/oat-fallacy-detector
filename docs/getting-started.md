# Getting started

## Prerequisites

- Python 3.10+ and [pipx](https://pipx.pypa.io/) (or [uv](https://docs.astral.sh/uv/))
- A [Groq API key](https://console.groq.com/keys) for transcription and an [Anthropic API key](https://console.anthropic.com/) for classification (the defaults)
- A working microphone (for live input) or an audio file to test with

## Install

```bash
pipx install fallacy-detector
```

or, with uv: `uv tool install fallacy-detector`

On Linux, live microphone input needs PortAudio: `sudo apt install libportaudio2` (macOS and Windows: nothing extra).

```bash
export GROQ_API_KEY=gsk_...                # transcription (default: groq)
export ANTHROPIC_API_KEY=sk-ant-...        # classification (default: anthropic)
fallacy-detector --help
```

Or into an existing environment:

```bash
pip install fallacy-detector
```

No install? [Try the browser demo](https://owensappliedthinking.com/tools/fallacy-detector/) (free, no account needed).

It runs with the default config that ships with the package. To change settings, copy [config.yaml](../config.yaml) into the folder you run it from (it's read from `./config.yaml` when present), or pass `--config path/to/file.yaml`.

### For development

```bash
git clone https://github.com/owencorpening/oat-fallacy-detector.git
cd oat-fallacy-detector
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt   # editable install, plus pytest
```

With `--stt whisper-local`, `faster-whisper` downloads the Whisper model on first run (~75 MB for `tiny`). It's cached locally, so that only happens once.

## Set your API keys

```bash
export GROQ_API_KEY=gsk_...
export ANTHROPIC_API_KEY=sk-ant-...
```

Add both to your shell profile (`~/.bashrc`, `~/.zshrc`) to avoid re-entering them each session.

## First run

```bash
fallacy-detector
```

The tool starts listening on your default microphone. Speak a sentence — try something like:

> "If you don't support this policy, you clearly don't care about the country."

After a few seconds you should see:

```
[FALSE DICHOTOMY 0.89] "if you don't support this policy, you clearly don't care about the country"
```

`Ctrl+C` to stop. Without `--realtime`, a clean recording ends with `No fallacies found.` on stderr; with it, nothing is printed for clean audio.

## Test with a file instead

If you don't want to use your mic, point it at a local audio file:

```bash
fallacy-detector --source file --file path/to/audio.mp3
```

Supported formats: anything `ffmpeg` can decode (mp3, wav, m4a, ogg, flac, etc.).

## Test with a YouTube URL

Pass any public YouTube URL. Its captions are used if it has any, otherwise its audio is transcribed (`--audio` always transcribes):

```bash
fallacy-detector --source youtube --url "https://www.youtube.com/watch?v=..."
```

stderr says which was used. The flags appear once the whole transcript has been checked.

## Test with a transcript

A `.txt`, `.srt` or `.vtt` file needs no transcription, so no `GROQ_API_KEY`:

```bash
fallacy-detector --source text --file debate.txt
```

## Troubleshooting

**`Error: not checked: part 2 of 9 …`** — that part of the transcript got no usable answer, so it may contain fallacies that aren't listed. The message gives the reason; the exit status is 1. Run it again, or check your API key and credit if every part failed.

**No flags** — `No fallacies found.` means the whole transcript was checked. If you expected some, the transcription may have missed them. Try speaking more clearly, or lower the Whisper model size check (`tiny` sometimes misses quieter speech — try `base` in `config.yaml`).

**`sounddevice` error on startup** — your system may need `portaudio`:
```bash
sudo apt install libportaudio2     # Ubuntu/Debian
brew install portaudio             # macOS
```

**Slow first response** — the Whisper model loads into memory on the first chunk. Subsequent chunks are faster.

**API key error** — confirm both variables are exported in the current shell session: `echo $GROQ_API_KEY $ANTHROPIC_API_KEY`.

## Next steps

- [Config reference](config.md) — tune chunk size, switch models, change providers
- [Use cases](use-cases.md) — YouTube, streams, meetings, offline files
- [Extending](extending.md) — add your own fallacies or swap in a different LLM
