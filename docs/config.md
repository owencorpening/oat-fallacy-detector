# Config reference

`fallacy-detector` reads `./config.yaml` if there is one, else the default that
ships with the package ([default_config.yaml](../fallacy_detector/default_config.yaml)).
`--config` picks another file. A config file replaces the default completely, so
start from a copy of it.

`stt` and `llm` have the same layout: one section per provider, named after it,
and `default:` says which one is used. `--stt` and `--llm` pick another for one run.

## `stt` — Speech-to-text

```yaml
stt:
  default: groq

  whisper-local:
    model_size: tiny

  groq:
    model: whisper-large-v3-turbo
    api_key: ${GROQ_API_KEY}
```

| Provider | Key | If left out | Description |
| -------- | --- | ----------- | ----------- |
| `groq` | `model` | `whisper-large-v3-turbo` | Groq's hosted Whisper model |
| | `api_key` | `${GROQ_API_KEY}` | Groq API key |
| `whisper-local` | `model_size` | `tiny` | `tiny` `base` `small` `medium` `large`. Runs on your computer, no key |

`openai-whisper` is a placeholder and doesn't work yet.

**Whisper model tradeoffs:**

| Size | Speed | Accuracy | VRAM |
| ---- | ----- | -------- | ---- |
| `tiny` | fastest | lowest | ~1 GB |
| `base` | fast | decent | ~1 GB |
| `small` | moderate | good | ~2 GB |
| `medium` | slow | very good | ~5 GB |
| `large` | slowest | best | ~10 GB |

`tiny` works well for clear speech. Use `small` or `base` for noisy environments or accented speech.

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
| `chunk_seconds` | `15` | Length of each audio chunk fed to STT (5 if left out of your own file) |
| `context_window` | `3` | Number of previous transcripts included in the LLM prompt |
| `sample_rate` | `16000` | Audio sample rate in Hz. Whisper expects 16000. |

**Tuning tips:**

- Shorter `chunk_seconds` gives lower latency but may cut sentences mid-thought, reducing accuracy.
- Longer `chunk_seconds` gives the LLM more context per call but increases end-to-end delay.
- `context_window: 0` disables context; each chunk is classified in isolation.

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
