# Config reference

`fallacy-detector` reads `./config.yaml` if there is one, else the default that
ships with the package ([default_config.yaml](../fallacy_detector/default_config.yaml)).
`--config` picks another file. A config file replaces the default completely, so
start from a copy of it.

`stt` and `llm` have the same layout: one section per provider, named after it,
and `default:` says which one is used. `--stt` and `--llm` pick another for one run.
If your file has no `default:`, or leaves the whole section out, you get
`whisper-local` and `ollama`, the two that need no key.

## Command-line options

| Option | Default | What it does |
| ------ | ------- | ------------ |
| `--source` | `mic` | `file` `text` `stream` `youtube` `mic` `phone` |
| `--file` | | The audio file (`--source file`) or transcript (`--source text`; `-` for stdin) |
| `--url` | | The address, for `--source stream` or `youtube` |
| `--audio` | off | With `--source youtube`, transcribe the audio even if there are captions |
| `--realtime` | off | Check each chunk as it arrives, not the whole recording at the end |
| `--llm` | from the config | Which `llm` section to use |
| `--stt` | from the config | Which `stt` section to use |
| `--config` | `./config.yaml`, else the packaged one | Which config file to read |
| `--format` | `text` | `text` `json`. [The JSON](output.md) |
| `--html` | | Also write the result to this file as a web page |
| `--force` | off | Let `--html` overwrite a file |
| `--watch` | off | Afterwards, play the recording with the flags beside it, or over a local video |

## `stt` — Speech-to-text

```yaml
stt:
  default: groq

  whisper-local:
    model_size: small

  groq:
    model: whisper-large-v3-turbo
    api_key: ${GROQ_API_KEY}

  openai-whisper:
    model: gpt-transcribe
    base_url: https://api.openai.com/v1
    api_key: ${OPENAI_API_KEY}
```

| Provider | Key | If left out | Description |
| -------- | --- | ----------- | ----------- |
| `groq` | `model` | `whisper-large-v3-turbo` | Groq's hosted Whisper model |
| | `api_key` | `${GROQ_API_KEY}` | Groq API key |
| `whisper-local` | `model_size` | `small` | `tiny` `base` `small` `medium` `large`. Runs on your computer, no key |
| `openai-whisper` | `model` | `gpt-transcribe` | OpenAI's speech model, $0.0045 a minute ([its prices](https://developers.openai.com/api/docs/pricing), read 2026-12-25) |
| | `base_url` | `https://api.openai.com/v1` | OpenAI, or another server ([below](#speech-from-openai)) |
| | `api_key` | `${OPENAI_API_KEY}` | Required for OpenAI itself |
| | `timeout_seconds` | `120` | How long to wait for each piece |

**Whisper model tradeoffs:**

| Size | Speed | Accuracy | VRAM |
| ---- | ----- | -------- | ---- |
| `tiny` | fastest | lowest | ~1 GB |
| `base` | fast | decent | ~1 GB |
| `small` | moderate | good | ~2 GB |
| `medium` | slow | very good | ~5 GB |
| `large` | slowest | best | ~10 GB |

The default is `small`. On a Ryzen 7 5700U processor, a clear speech of 3 min 39 s (583 words) gave:

| Size | Download, once | Time | Word errors | Peak memory |
| ---- | -------------- | ---- | ----------- | ----------- |
| `tiny` | 75 MB | 11 s | 15 | 407 MB |
| `base` | 142 MB | 24 s | 12 | 462 MB |
| `small` | 464 MB | 58 s | 9 | 826 MB |

By these times an hour of audio takes roughly 3 minutes with `tiny`, 7 with `base` and 16 with
`small`. Set `model_size: tiny` if the download or the wait is too much, and `medium` for noisy or
accented speech. [How it was measured](evaluations/local-whisper.md#cost).

### Speech from OpenAI

**Not yet run against the real OpenAI service**, only against a stand-in for it. To
try it, take a recording of about a minute; `--llm openai` uses the same key:

```bash
export OPENAI_API_KEY=sk-...
fallacy-detector --stt openai-whisper --llm openai --source file --file one-minute.mp3
```

A minute of speech is $0.0045 and the check of its text a small part of a cent, so
the whole should cost less than one cent.

| Model | Price a minute | Times |
| --- | --- | --- |
| `gpt-transcribe` | $0.0045 | none, so a flag shows the start of its piece, up to 1 minute early |
| `whisper-1` | $0.006 | the start of each phrase. **OpenAI shuts it down on February 26, 2027** |

`gpt-4o-transcribe` and `gpt-4o-mini-transcribe` shut down that day too. Prices, dates
and the 25 MB upload limit are from OpenAI's [price list](https://developers.openai.com/api/docs/pricing)
and [speech-to-text guide](https://developers.openai.com/api/docs/guides/speech-to-text),
read 2026-12-25.

**Another server** with the same API (`/v1/audio/transcriptions`) works too, such as one
on your own computer:

```yaml
stt:
  default: openai-whisper
  openai-whisper:
    model: whisper-small                # the name your server uses
    base_url: http://localhost:8000/v1
    timeout_seconds: 600                # a local model can be slow
```

A model with `whisper` in its name is asked for the time of each phrase. No key is
sent unless you name one; `${OPENAI_API_KEY}` only ever goes to OpenAI.

## `llm` — Language model

```yaml
llm:
  default: anthropic

  ollama:
    model: llama3.2
    base_url: http://localhost:11434

  anthropic:
    model: claude-haiku-4-5-20251001
    api_key: ${ANTHROPIC_API_KEY}

  openai:
    model: gpt-6-luna
    base_url: https://api.openai.com/v1
    api_key: ${OPENAI_API_KEY}
    reasoning_effort: none
```

| Provider | Key | If left out | Description |
| -------- | --- | ----------- | ----------- |
| `anthropic` | `model` | `claude-haiku-4-5-20251001` | Haiku is fastest and cheapest; Sonnet is more accurate |
| | `api_key` | `${ANTHROPIC_API_KEY}` | Anthropic API key |
| `ollama` | `model` | `llama3.2` | Pull it first: `ollama pull llama3.2` |
| | `base_url` | `http://localhost:11434` | Where [Ollama](https://ollama.com) runs. No key |
| `openai` | `model` | `gpt-6-luna` | OpenAI's cheapest current model: $0.10 per million tokens in, $0.50 out ([checked](https://developers.openai.com/api/docs/models/gpt-6-luna) 2026-12-24) |
| | `base_url` | `https://api.openai.com/v1` | OpenAI, or another server (below) |
| | `api_key` | `${OPENAI_API_KEY}` | Required for OpenAI itself |
| | `reasoning_effort` | not sent | How long the model thinks first. `none` is quickest and cheapest |
| | `timeout_seconds` | `120` | How long to wait for each answer |

### Another server with OpenAI's API

`openai` works with any server that has the Chat Completions API, such as
llama.cpp, LM Studio, vLLM or OpenRouter:

```yaml
llm:
  default: openai
  openai:
    model: qwen3-8b                     # the name your server uses
    base_url: http://localhost:8080/v1
    timeout_seconds: 600                # a local model can be slow
```

- **`base_url`:** with only a host, `/v1` is added. With a path, it is used as
  written (`https://openrouter.ai/api/v1`). A trailing slash makes no difference.
- **`api_key`:** a local server usually needs none, so leave it out. For a hosted
  one, name its own variable: `api_key: ${OPENROUTER_API_KEY}`.
  `${OPENAI_API_KEY}` is only ever sent to OpenAI.
- **`reasoning_effort`:** leave it out unless the server knows it.

## `pipeline` — Chunk and context settings

```yaml
pipeline:
  chunk_seconds: 15
  context_window: 3
  sample_rate: 16000
```

| Key | Default | Description |
| --- | ------- | ----------- |
| `chunk_seconds` | `15` | With `--realtime`, the length of each audio chunk fed to STT (`5` if left out of your own file). Without it, see [How audio is sent](#how-audio-is-sent) |
| `context_window` | `3` | Number of previous transcripts included in the LLM prompt |
| `sample_rate` | `16000` | Audio sample rate in Hz. Whisper expects 16000. |

**Tuning tips:**

These matter with `--realtime`:

- Shorter `chunk_seconds` gives lower latency but may cut sentences mid-thought, reducing accuracy.
- Longer `chunk_seconds` gives the LLM more context per call but increases end-to-end delay.
- `context_window: 0` disables context; each chunk is classified in isolation.

### The phone page

`--source phone` serves a page that records on your phone and sends the sound to
this computer. The address is printed when it starts. Press **Stop** on the page,
or Ctrl+C on the computer, to check what was recorded.

```yaml
pipeline:
  phone:
    host: 0.0.0.0   # 127.0.0.1: this computer only
    port: 8765
```

- **Who can reach it:** with `0.0.0.0`, any device on the same network, while the
  command runs. There is no password: whoever opens the page can add sound or stop
  the recording. They can't hear the recording or see the result. Use it on a
  network you trust.
- **Several phones** can send at once, but it is one recording: their sound is
  joined in the order it arrives, and Stop on one stops them all.
- **Browsers only allow the microphone over HTTPS** or on the computer itself. The
  page says how to get round that.

### How audio is sent

Without `--realtime`, `chunk_seconds` no longer decides what Whisper gets. Cuts
in the middle of speech drop or invent words, so there are fewer of them:

| Source | Pieces |
| ------ | ------ |
| Audio file, YouTube audio | up to 10 minutes; a shorter recording goes out whole |
| Microphone, phone, HTTP stream, live YouTube video | up to 1 minute, so little is left to do when you press Ctrl+C |

With `openai-whisper` and a model that gives no times, such as `gpt-transcribe`,
pieces are up to 1 minute from any source.

Each piece ends at the quietest moment of its second half. Only audio with no
pause at all can be cut inside a word. Nothing is dropped or sent twice.

**Ctrl+C** stops transcribing and checks what there is. A live source first
finishes the audio it already sent, to the last word; press Ctrl+C again to
skip that. With `--realtime`, Ctrl+C stops at once and the last, unfinished
chunk isn't checked.

**Groq** takes uploads of up to 25 MB and bills at least 10 seconds a request
([its docs](https://console.groq.com/docs/speech-to-text), read 2026-12-24). A
10-minute piece is 19 MB. With a higher `sample_rate` the pieces get shorter to
stay under the limit.

| An hour of audio on Groq | 15 s pieces (before) | Now |
| --- | --- | --- |
| Requests | 240 | about 8, at most 12 (60 to 120 for a live source) |
| Cost with `whisper-large-v3-turbo`, $0.04 an hour | $0.04 | $0.04 |

The [rate limits](https://console.groq.com/docs/rate-limits) listed that day
were 100 requests and 2 hours of audio a day, and 30 minutes of audio an hour.
Before, 25 minutes of audio used up the requests; now the audio limits come
first. Your own limits are in your Groq account.

**Local Whisper** with `tiny` used at most 811 MB of memory on a 2-hour file,
and took 5 min 26 s on a Ryzen 7 5700U. Memory doesn't grow with the length of
the recording. Bigger models need more:
[measurements](evaluations/local-whisper.md#cost).

## Environment variables

An `api_key` can be written as `${VAR_NAME}`. It is read at startup, only for the provider in use; if the variable isn't set, the program exits with an error message.

```yaml
llm:
  anthropic:
    api_key: ${ANTHROPIC_API_KEY}
```

You can also set the key literally (not recommended for shared configs):

```yaml
llm:
  anthropic:
    api_key: sk-ant-...
```
