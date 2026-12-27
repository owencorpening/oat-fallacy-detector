# Getting started

## Prerequisites

- Python 3.10 to 3.14 (or 3.15, with [one exception](#install)) and [pipx](https://pipx.pypa.io/) (or [uv](https://docs.astral.sh/uv/))
- A [Groq API key](https://console.groq.com/keys) for transcription and an [Anthropic API key](https://console.anthropic.com/) for classification (the defaults)
- A working microphone (for live input) or an audio file to test with

## Install

```bash
pipx install fallacy-detector
```

or, with uv: `uv tool install fallacy-detector`

**On Python 3.15, everything works except `--stt whisper-local`** (checked 2026-12-27). It needs `onnxruntime`, which [has no build for 3.15 yet](https://github.com/microsoft/onnxruntime/issues/33271). Version 0.1.5 and older don't install on 3.15 at all: they stop with `Failed to build 'av'`. For either, name an older Python: `uv tool install --python 3.14 fallacy-detector`, which downloads it if needed, or `pipx install --python python3.14 fallacy-detector`, if you have it. pipx from Homebrew uses 3.15.

On Linux, live microphone input needs PortAudio: `sudo apt install libportaudio2` (macOS and Windows: nothing extra).

```bash
export GROQ_API_KEY=gsk_...                # transcription (default: groq)
export ANTHROPIC_API_KEY=sk-ant-...        # classification (default: anthropic)
fallacy-detector --help
```

In Windows PowerShell, set the keys like this instead:

```powershell
$env:GROQ_API_KEY = "gsk_..."
$env:ANTHROPIC_API_KEY = "sk-ant-..."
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

With `--stt whisper-local`, `faster-whisper` downloads the Whisper model on first run (464 MB for `small`, the default; 75 MB for `tiny`). It's cached locally, so that only happens once. [How fast each size is](config.md#stt--speech-to-text).

## Set your API keys

```bash
export GROQ_API_KEY=gsk_...
export ANTHROPIC_API_KEY=sk-ant-...
```

Add both to your shell profile (`~/.bashrc`, `~/.zshrc`) to avoid re-entering them each session. On Windows, `setx GROQ_API_KEY "gsk_..."` keeps a key for every window you open afterwards.

## First run

```bash
fallacy-detector
```

The tool starts listening on your default microphone. Speak a sentence — try something like this — then press `Ctrl+C`:

> "If you don't support this policy, you clearly don't care about the country."

It transcribes what it heard, checks it, and prints something like:

```
[FALSE DICHOTOMY 0.89] "If you don't support this policy, you clearly don't care about the country."
  why: It allows only two positions: support the policy or not care.
```

If it finds nothing it says `No fallacies found.`

To get flags while you are still talking, use `--realtime`. It checks 15 seconds at a time, prints nothing for clean audio, and stops at `Ctrl+C`:

```bash
fallacy-detector --realtime
```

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

**No flags** — `No fallacies found.` means the whole transcript was checked. If you expected some, the transcription may have missed words. Try speaking more clearly. With `--stt whisper-local`, try a bigger model than the default `small`: set `model_size: medium` in `config.yaml`.

**`can't use the microphone: PortAudio library not found`** — on Linux, install it:
```bash
sudo apt install libportaudio2
```

**`can't use the microphone: Error initializing PortAudio`** — PortAudio is there, but the computer has no sound system running, as on a server.

**Slow start with `--stt whisper-local`** — the Whisper model is loaded into memory first, and downloaded the first time (464 MB for `small`, the default).

**`environment variable … is not set`** — export that key in the shell you are using. Only the providers in use need one.

## What is tested on each system

[A workflow](../.github/workflows/test.yml) tests Linux and Windows on every pull request, and macOS once a week, with no key and no model:

| | Linux | macOS | Windows |
|---|---|---|---|
| The tests, on Python | 3.10 to 3.15 | 3.10 and 3.14 | 3.10 and 3.14 |
| Install with pipx, uv and pip on Python 3.14, then `--help` | yes | yes | yes |
| File names with spaces and accents, Windows text files, Ctrl+C | yes | yes | yes |
| The microphone library | finds no sound system, and says so | loads | loads |
| The phone page in a real Chrome | yes | no | no |

**Nobody has tried a real microphone on macOS or Windows as part of this:** the workflow's computers have none. The same goes for `--watch` in a real browser there; a stand-in browser is opened instead. The commands were run from a copy of the code, not from PyPI.

## Next steps

- [Config reference](config.md) — tune chunk size, switch models, change providers
- [Use cases](use-cases.md) — YouTube, streams, meetings, offline files
- [Extending](extending.md) — add your own fallacies or swap in a different LLM
