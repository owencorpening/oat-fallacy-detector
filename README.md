<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/owencorpening/oat-fallacy-detector/master/brand/banner/fallacy-detector-readme-1280x320-dark.png">
  <img src="https://raw.githubusercontent.com/owencorpening/oat-fallacy-detector/master/brand/banner/fallacy-detector-readme-1280x320.png" alt="Fallacy Detector: Listens to live audio and flags logical fallacies as they happen." width="100%">
</picture>

# Fallacy Detector

[![PyPI](https://img.shields.io/pypi/v/fallacy-detector)](https://pypi.org/project/fallacy-detector/) [![tests](https://img.shields.io/github/actions/workflow/status/owencorpening/oat-fallacy-detector/test.yml?label=tests)](https://github.com/owencorpening/oat-fallacy-detector/actions/workflows/test.yml) [![license](https://img.shields.io/github/license/owencorpening/oat-fallacy-detector)](https://github.com/owencorpening/oat-fallacy-detector/blob/master/LICENSE) [![status](https://img.shields.io/badge/status-stable-green)](https://github.com/owencorpening/oat-fallacy-detector)

Real-time CLI tool that listens to audio, transcribes it, and flags logical fallacies as they happen.

```text
[STRAW MAN 0.87] "so you're saying we should just ban everything"
  at 12:34  https://www.youtube.com/watch?v=VIDEO_ID&t=754s
  why: Turns a call for tighter rules into a call for a total ban.
[AD HOMINEM 0.91] "why would we listen to her — she went bankrupt twice"
  at 21:05  https://www.youtube.com/watch?v=VIDEO_ID&t=1265s
  why: Attacks her finances instead of answering her argument.
```

Audio comes from a microphone, local file, HTTP stream, or YouTube URL. It also reads transcripts: plain text, `.srt`, `.vtt`, and YouTube captions. By default, transcription runs on Groq's hosted Whisper and classification on Anthropic's Claude; the alternatives are local Whisper, a local Ollama model, and OpenAI or any server with the same API. All are swappable via `config.yaml`.

## Install

```bash
pipx install fallacy-detector
```

or, with uv: `uv tool install fallacy-detector`

On Linux, live microphone input needs PortAudio: `sudo apt install libportaudio2` (macOS and Windows: nothing extra). [What is tested on each system](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/getting-started.md#what-is-tested-on-each-system).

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

For development, clone the repo and install it editable, with pytest:

```bash
git clone https://github.com/owencorpening/oat-fallacy-detector.git
cd oat-fallacy-detector
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q
```

## Sources

| Source | Flag | Example |
| ------ | ---- | ------- |
| Microphone (default) | `--source mic` | `fallacy-detector` |
| Local file | `--source file --file path/to/audio.wav` | `fallacy-detector --source file --file debate.mp3` |
| Transcript (`.txt`, `.srt`, `.vtt`) | `--source text --file path/to/debate.txt` | `fallacy-detector --source text --file debate.srt` |
| Transcript on stdin | `--source text --file -` | `pbpaste \| fallacy-detector --source text --file -` |
| HTTP stream | `--source stream --url <url>` | `fallacy-detector --source stream --url http://...` |
| YouTube | `--source youtube --url <url>` | `fallacy-detector --source youtube --url https://youtu.be/...` |
| Phone on the same network | `--source phone` ([who can reach it](docs/config.md#the-phone-page)) | `fallacy-detector --source phone` |

**Text needs no transcription key.** With `--source text`, only the classification provider's key is used, and with `--llm ollama` no key at all. Caption numbers, times and repeated lines are removed before the text is checked. A file with nothing to check is an error (exit status 1).

**YouTube uses captions when it can:** the video's manual captions in its own language, then the automatic ones, then the audio. stderr says which was used. `--audio` always transcribes the audio, and so does `--realtime`.

## Results and exit status

By default the whole recording is transcribed first, then checked. (`--realtime` checks each chunk as it arrives instead. It exits with status 1 if any chunk couldn't be checked.) Flags go to stdout, everything else to stderr:

- **Clean:** stderr says `No fallacies found.`; exit status 0.
- **A reply was cut off:** its complete entries are kept, with a warning on stderr that some may be missing; exit status 0.
- **Part of the recording couldn't be transcribed:** stderr gives the times that are missing, the rest is checked, and the exit status is 1. If the first piece fails, it stops there.
- **Part of the transcript couldn't be checked** (failed request or unreadable reply): stderr names the part and its first words, flags from the other parts are still printed, and the exit status is 1.

**Transcripts that name their speakers** (`<v Ann>` in a `.vtt`, or `ANN:` at the start of lines) get the speaker on each flag, and a summary of flags and words spoken per speaker. If it isn't clear who spoke, nobody is named. Recordings have no speaker names. [Details](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/output.md#who-said-it).

**For scripts, use `--format json`:** one object with the flags and whether the check was complete, or one object per line with `--realtime`. [docs/output.md](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/output.md) describes both formats, how exact the times are, and what the reasons cost.

**To share a result, add `--html report.html`:** one web page with the source, date, model, every flag and the transcript with the flagged passages marked. It opens offline, loads nothing and sends nothing; to get a PDF, open it in a browser and print to PDF. If part of the check failed, the page says so at the top. It won't overwrite a file unless you add `--force`, and it doesn't work with `--realtime`. The page holds the whole transcript, so check that you may share it.

```bash
fallacy-detector --source text --file debate.srt --html report.html
```

**To watch with the flags beside the video, add `--watch`** (with `--source youtube` or `--source file`). After the check, your browser opens a page with the player, a timeline and the list of flags. The current flag is highlighted, and clicking one jumps there. Tick a box to also have each flag come up over the video at its time (under the player for YouTube, which allows nothing over it). Ctrl+C stops it. The page is served to this computer only, and a local file is played from where it is. YouTube is contacted only when you press "Load the YouTube player". [Details](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/output.md#watch-with-the-flags).

```bash
fallacy-detector --source youtube --url https://youtu.be/... --watch
```

**Long transcripts take more requests.** The transcript is sent in parts of up to 6,000 characters, one request each, split at sentence ends. An hour of speech (about 51,000 characters) is roughly 9 to 14 requests instead of one. Every request repeats the instructions, and later ones include 600 characters of earlier text, which adds about 900 input tokens per part. At Claude Haiku 4.5's list price ($1 per million input tokens, $5 per million output) that hour costs an estimated 2 to 3 cents for input, up from about 1.5, plus the answers: at most 2 cents per part (4,096 tokens), usually far less. These are estimates at 4 characters per token, not measured bills.

**Recordings are transcribed in long pieces.** Without `--realtime`, audio goes to Whisper in pieces of up to 10 minutes, cut at a pause, because 15-second pieces cut words off. On a test speech that took the errors of the local `small` model from 18 to 9 in 583 words. An hour of audio is about 8 Groq requests instead of 240, for the same price (billed by length, $0.04 an hour on 2026-12-24). A microphone, phone or stream goes by the minute. Details: [docs/config.md](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/config.md#how-audio-is-sent).

## Configuration

All options live in `config.yaml`. `fallacy-detector` reads `./config.yaml` if there is one in the current folder, otherwise the default config that ships with the package; `--config path/to/file.yaml` picks another. The defaults are `groq` for transcription (model `whisper-large-v3-turbo`) and `anthropic` for classification (model `claude-haiku-4-5-20251001`), so `ANTHROPIC_API_KEY` must be set, and `GROQ_API_KEY` too when there is audio to transcribe. Use `--stt whisper-local` or `--llm ollama` to run either step locally instead, or `--stt openai-whisper` and `--llm openai` with `OPENAI_API_KEY` set to use OpenAI.

**`--stt whisper-local` downloads its model once:** 464 MB for `small`, the default. On a laptop processor (Ryzen 7 5700U) it took 58 seconds for a speech of 3 min 39 s, so an hour of audio is roughly 16 minutes. `model_size: tiny` is 75 MB and about five times faster, but made 15 errors where `small` made 9. [Measurements](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/evaluations/local-whisper.md).

```yaml
stt:
  default: groq

  whisper-local:
    model_size: small   # tiny | base | small | medium | large

  groq:
    model: whisper-large-v3-turbo   # whisper-large-v3 | whisper-large-v3-turbo | distil-whisper-large-v3-en
    api_key: ${GROQ_API_KEY}

  openai-whisper:   # or any server with the same transcription API: see docs/config.md
    model: gpt-transcribe
    base_url: https://api.openai.com/v1
    api_key: ${OPENAI_API_KEY}

llm:
  default: anthropic

  ollama:
    model: llama3.2
    base_url: http://localhost:11434

  anthropic:
    model: claude-haiku-4-5-20251001
    api_key: ${ANTHROPIC_API_KEY}

  openai:   # or any server with the same Chat Completions API: see docs/config.md
    model: gpt-6-luna
    base_url: https://api.openai.com/v1
    api_key: ${OPENAI_API_KEY}
    reasoning_effort: none   # remove for a server that doesn't know it

pipeline:
  chunk_seconds: 15   # with --realtime: length of each chunk
  context_window: 3   # number of previous chunks included in LLM context
  sample_rate: 16000
```

Pass a different config file with `--config myconfig.yaml`.

See [docs/config.md](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/config.md) for the full reference.

## Fallacies detected

Straw Man, Ad Hominem, False Dichotomy, Slippery Slope, Appeal to Authority, Hasty Generalization, Circular Reasoning, Red Herring, Appeal to Emotion, Bandwagon.

Definitions and examples: [docs/fallacies.md](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/fallacies.md)

## Docs

- [Getting started](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/getting-started.md) — install, first run, troubleshooting
- [Use cases](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/use-cases.md) — YouTube, streams, files, transcripts, batch processing
- [Output](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/output.md) — text and JSON formats, times and links
- [Architecture](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/architecture.md) — how the pipeline works
- [Config reference](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/config.md) — all config options
- [Fallacies](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/fallacies.md) — what's detected and how
- [Accuracy](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/accuracy.md) — how often it is right, how often it flags something sound, and how to test a model yourself
- [Extending](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/extending.md) — adding providers and fallacies
- [Alternatives](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/competitors.md) — how it compares with other tools
- [Web demo Worker](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/demo-worker.md) — the Cloudflare Worker behind the site's demo page: spending caps, secrets, how to change or stop it

## Alternatives

- To check a written transcript once, a general chatbot such as ChatGPT or Claude needs nothing installed.
- To see results over the video you're watching, real_time_fallacy_detection shows them in an on-screen overlay.

See [docs/competitors.md](https://github.com/owencorpening/oat-fallacy-detector/blob/master/docs/competitors.md) for a sourced comparison.

## Releasing

For the maintainer, from a clean `master`:

```bash
bin/release 0.1.6 --dry-run   # everything except the commit, push, PR and merge
bin/release 0.1.6
```

It bumps the version, dates the "Unreleased" section of CHANGELOG.md, runs the Python and Worker tests, builds the wheel and sdist into `dist/`, checks their files, version and size, installs the wheel in a new environment, then opens and merges a PR once its checks pass. If anything fails, or you press Ctrl+C, it undoes its edits and says how to go on.

It never tags, publishes or deploys. It ends with "Your steps", filled in for that release: pushing the tag (which publishes to PyPI at once, and can't be undone), checking the PyPI page, and deploying the demo Worker if it changed.

A change that users will notice adds a line under "Unreleased" in the same PR.

## License

MIT. See [LICENSE](https://github.com/owencorpening/oat-fallacy-detector/blob/master/LICENSE).

---

<sub>**AN OAT TOOL** from [Owen's Applied Thinking](https://owensappliedthinking.com/): *Where reasoning meets the real world.*</sub>
