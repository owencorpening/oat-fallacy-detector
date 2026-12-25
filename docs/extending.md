# Extending the detector

There is no plug-in system: a new model, speech service or audio source is a new
file, plus a few lines you add by hand to `fallacy_detector/cli.py`. So work in a
clone of this repo ([how](getting-started.md#for-development)), not in an
installed copy, which the next upgrade would overwrite.

In the examples, `myprovider`, `mystt` and `mysource` stand for the Python package
of the service you are adding. `tests/test_docs.py` takes every example out of this
page and runs it with fakes for those packages, so what you see here works.

Your config file replaces the default one completely, so start from a copy of
[config.yaml](../config.yaml) and add the lines shown.

## Add a new LLM provider

1. Create `fallacy_detector/adapters/llm/myprovider_adapter.py`:

```python
from myprovider import KeyRefused, MyProviderClient

from fallacy_detector.adapters.llm.base import LLMAdapter, NoAnswer, Reply, SetupError
from fallacy_detector.core.classifier import build_prompt, parse_response
from fallacy_detector.core.fallacies import FallacyResult


class MyProviderAdapter(LLMAdapter):
    def __init__(self, api_key: str, model: str):
        self._client = MyProviderClient(api_key=api_key)
        self._model = model  # the report shows this name

    def ask(self, prompt: str) -> Reply:
        """One part of a transcript. The base class makes the prompt and reads the reply."""
        try:
            response = self._client.complete(model=self._model, prompt=prompt)
        except KeyRefused as e:
            raise SetupError(f"MyProvider refused the API key: {e}") from e
        if response.refused:
            raise NoAnswer("the model refused to answer")
        return Reply(response.text, cut_off=response.hit_length_limit)

    def classify(self, transcript: str, context: list[str]) -> FallacyResult | None:
        """One chunk, with --realtime."""
        return parse_response(self.ask(build_prompt(transcript, context)).text, transcript)
```

2. Register it in `fallacy_detector/cli.py` inside `build_llm()`, before the last `else:`:

```python
elif provider == "myprovider":
    from fallacy_detector.adapters.llm.myprovider_adapter import MyProviderAdapter
    return MyProviderAdapter(
        api_key=resolve_env(cfg.get("api_key", "${MY_PROVIDER_API_KEY}")),
        model=cfg.get("model", "my-default-model"),
    )
```

3. Set it in `config.yaml`, under `llm:`:

```yaml
llm:
  default: myprovider
  myprovider:
    model: my-model-name
    api_key: ${MY_PROVIDER_API_KEY}
```

### When there is no answer

**Never return something that reads as "no fallacies" when the model gave no
answer.** Return its reply as it came, or raise:

| What happened | Do this | What the user gets |
| --- | --- | --- |
| Wrong key, address or model name | `raise SetupError(message)` | On the first part: one error, and nothing more is sent |
| This request failed or was refused | `raise NoAnswer(message)` | That part is listed as not checked, the rest goes on, exit status 1 |
| The reply stopped at a length limit | `Reply(text, cut_off=True)` | The flags that are complete, with a warning |
| The reply is empty or isn't JSON | return it as it is | Listed as not checked: only a real `[]` counts as "no fallacies" |

Any other exception counts like `NoAnswer`, except with `--realtime`, where it ends
the run. So turn a timeout or a busy server into `NoAnswer`.

A prompt holds up to 6,000 characters of transcript, 600 more as context, and the
instructions. Leave room for a long reply: the Anthropic adapter allows 4,096 tokens.

## Add a new STT provider

1. Create `fallacy_detector/adapters/stt/myprovider.py`. If the service can say when
each phrase was spoken:

```python
from collections.abc import Iterator

import numpy as np
from mystt import MySTTClient

from fallacy_detector.adapters.stt.base import STTAdapter


class MySTTAdapter(STTAdapter):
    piece_seconds = 600.0  # the longest audio it takes at once, 10 minutes here

    def __init__(self, api_key: str, sample_rate: int = 16000):
        self._client = MySTTClient(api_key=api_key)
        self._sample_rate = sample_rate

    def segments(self, audio: np.ndarray) -> Iterator[tuple[float, str]]:
        """Each phrase with its start, in seconds from the start of this audio."""
        result = self._client.transcribe(audio, rate=self._sample_rate)
        if result.error:
            raise RuntimeError(f"MySTT: {result.error}")
        for phrase in result.phrases:
            yield phrase.start, phrase.text.strip()

    def transcribe(self, audio: np.ndarray) -> str:
        """One chunk, with --realtime. An empty string means nobody spoke."""
        return " ".join(text for _, text in self.segments(audio))
```

If it only gives text, leave out `piece_seconds` and `segments()`:

```python
import numpy as np
from mystt import MySTTClient

from fallacy_detector.adapters.stt.base import STTAdapter


class MySTTAdapter(STTAdapter):
    def __init__(self, api_key: str, sample_rate: int = 16000):
        self._client = MySTTClient(api_key=api_key)
        self._sample_rate = sample_rate

    def transcribe(self, audio: np.ndarray) -> str:
        """An empty string means nobody spoke."""
        result = self._client.transcribe(audio, rate=self._sample_rate)
        if result.error:
            raise RuntimeError(f"MySTT: {result.error}")
        return result.text.strip()
```

2. Register it in `fallacy_detector/cli.py` inside `build_stt()`, before the last `else:`:

```python
elif provider == "mystt":
    from fallacy_detector.adapters.stt.myprovider import MySTTAdapter
    return MySTTAdapter(
        api_key=resolve_env(cfg.get("api_key", "${MY_STT_API_KEY}")),
        sample_rate=sample_rate,
    )
```

3. Set it in `config.yaml`, under `stt:`:

```yaml
stt:
  default: mystt
  mystt:
    api_key: ${MY_STT_API_KEY}
```

### What it is given

`audio` is a mono `float32` array at `sample_rate` (16,000 a second unless the config
says otherwise). Loud sound can go past ±1, so clip it before turning it into
whole numbers.

| | Length of each piece |
| --- | --- |
| With `piece_seconds` | Up to that long, cut at a pause. From a live source, 60 seconds at most |
| Without it | About `chunk_seconds` (15 in the default config), cut wherever that falls, so words get lost at the cuts |
| With `--realtime` | About `chunk_seconds`, through `transcribe()` |

The last piece can be very short.

### Times

Give each phrase's start in seconds **from the start of the audio you were handed**,
in order. The program adds where that piece was in the recording. A flag then shows
the start of the phrase its quote begins in. Without `segments()` it shows the start
of the piece. Times only appear if the source is `timed` (below).

### When it fails

**An empty string, or no phrases, means nobody spoke.** Raise for everything else: a
service that returned nothing usable must not look like silence. If the first piece
fails, the run stops with that error. If a later one does, its place in the recording is
listed as not transcribed, the rest is still checked, and the exit status is 1. With
`--realtime` any failure ends the run. Raise `SetupError` (in `adapters/llm/base.py`)
for a wrong key, so the user gets a message and no traceback.

## Add a new audio source

1. Create `fallacy_detector/transport/mysource.py`:

```python
from collections.abc import Iterator

import numpy as np
from mysource import MyConnection

from fallacy_detector.transport.base import AudioSource, SourceError


class MyAudioSource(AudioSource):
    timed = False  # True if it plays a recording from its start, so flags can show a time
    live = True  # the sound is happening now, so after Ctrl+C what was heard is still checked

    def __init__(self, chunk_seconds: float = 5, sample_rate: int = 16000):
        self._chunk_size = int(chunk_seconds * sample_rate)
        self._sample_rate = sample_rate
        self._held = np.empty(0, np.float32)  # heard, and not yet given out

    def chunks(self) -> Iterator[np.ndarray]:
        """Mono float32 arrays of chunk_seconds each. Returning means the sound has ended."""
        try:
            for samples in MyConnection(rate=self._sample_rate):
                self._held = np.concatenate([self._held, samples])
                while len(self._held) >= self._chunk_size:
                    chunk, self._held = np.split(self._held, [self._chunk_size])
                    yield chunk
        except ConnectionError as e:
            raise SourceError(f"MySource stopped: {e}") from e
        if len(self._held):
            yield self.rest()

    def rest(self) -> np.ndarray:
        """The end of the sound: what chunks() was still holding. Also asked for after Ctrl+C."""
        chunk, self._held = self._held, np.empty(0, np.float32)
        return chunk
```

2. Register it in `fallacy_detector/cli.py` inside `build_source()`, before the last `else:`:

```python
elif source == "mysource":
    from fallacy_detector.transport.mysource import MyAudioSource
    return MyAudioSource(chunk_seconds=chunk_seconds, sample_rate=sample_rate)
```

3. Add it to the `--source` choices in `build_parser()`, in the same file:

```python
parser.add_argument("--source", choices=["file", "text", "stream", "youtube", "mic", "phone", "mysource"], default="mic")
```

- **If the sound can't be had, or breaks off, raise `SourceError`** with a message for
  the user. Just returning means it ended normally, and the check would look complete.
- **Give out the last bit too,** even if it is shorter than a chunk.
- **`rest()`** matters only for a `live` source. Without it, the seconds before Ctrl+C
  are lost.
- **`timed = True`** only if the first sample is the start of the recording.

## Add or tune fallacies

All fallacy definitions live in `fallacy_detector/core/fallacies.py` in the `FALLACIES` list. Each entry is a `FallacyDefinition`:

```python
FallacyDefinition(
    name="My Fallacy",
    description="One sentence describing the pattern.",
    examples=[
        "Example A — the fallacious claim.",
        "Example B — another form of it.",
    ],
)
```

The `FALLACIES` list drives both the LLM prompt and the response parser, so the command needs no other change. Adding strong, concrete examples improves detection accuracy more than tweaking descriptions.

If you are sending the change to this repo, update these too: [fallacies.md](fallacies.md), the browser demo's own list in `worker/src/analyze.js`, and the test passages in `accuracy/passages.jsonl`.
