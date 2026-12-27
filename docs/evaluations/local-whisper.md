# faster-whisper or whisper.cpp for local transcription

Checked 2026-12-24 for [issue #5](https://github.com/owencorpening/oat-fallacy-detector/issues/5).

**The short version:** the `whisper-local` provider already is faster-whisper.
The gains left are in how this tool uses it, not in switching.

## What it does

Both run OpenAI's Whisper speech-to-text models on your own computer, with no
API.

- **[faster-whisper](https://github.com/SYSTRAN/faster-whisper)** is a Python
  library. `whisper_local.py` uses it on the processor, with 8-bit models and
  `small` as the default size (`tiny` until 2026-12-27). Its GPU support is for NVIDIA cards.
- **[whisper.cpp](https://github.com/ggml-org/whisper.cpp)** is a C/C++
  program. It also supports AMD and Intel graphics, through Vulkan.

## Licence

- **Code:** both are MIT ([faster-whisper](https://github.com/SYSTRAN/faster-whisper/blob/master/LICENSE),
  [whisper.cpp](https://github.com/ggml-org/whisper.cpp/blob/master/LICENSE)).
- **Model weights:** OpenAI releases them under
  [MIT](https://github.com/openai/whisper#license). The converted copies are
  also marked MIT ([faster-whisper's](https://huggingface.co/Systran/faster-whisper-small),
  [whisper.cpp's](https://huggingface.co/ggerganov/whisper.cpp)).

Nothing here limits commercial use.

## Cost

Free, no account or key. Models download once: `tiny` is 75 MB, `small` 464 MB
and `large-v3-turbo` 1.6 GB.

I transcribed a 3 min 39 s [presidential address](https://obamawhitehouse.archives.gov/the-press-office/2016/12/17/weekly-address-ensuring-fair-and-competitive-marketplace)
from 2016 and compared it with the official text (583 words), on a Ryzen 7
5700U processor. "15 s pieces" is what this tool does today.

| Model | Audio sent as | Time | Peak memory | Word errors |
|---|---|---|---|---|
| `tiny` (default then) | 15 s pieces | 16 s | 340 MB | 22 |
| `tiny` | whole file | 11 s | 413 MB | 15 |
| `base` | 15 s pieces | 34 s | 439 MB | 18 |
| `base` | whole file | 20 s | 457 MB | 12 |
| `small` | 15 s pieces | 90 s | 647 MB | 18 |
| `small` | whole file | 57 s | 828 MB | 9 |
| `small` | whole file, batched | 35 s | 1.7 GB | 8 |
| `large-v3-turbo` | whole file | 128 s | 1.7 GB | 8 |

Seven of the errors appear in every run. They look like places where the
speaker left the written text, so 7 is about the best score possible.

**Update, 2026-12-24:** the tool now sends files whole, or in pieces of up to
10 minutes cut at a pause ([#34](https://github.com/owencorpening/oat-fallacy-detector/issues/34)).
The table and the text below describe how it was before. Measured again with
the new code, on the same speech and computer:

| Model | Download | Before: 15 s pieces | Now: whole file | Peak memory now |
|---|---|---|---|---|
| `tiny` (default then) | 75 MB | 22 errors, 17 s | 15 errors, 11 s | 407 MB |
| `base` | 142 MB | 18 errors, 37 s | 12 errors, 24 s | 462 MB |
| `small` | 464 MB | 18 errors, 88 s | 9 errors, 58 s | 826 MB |

One run each; times leave out loading the model (about a second or less). In
pieces of up to a minute, as for a live source, `tiny` also made 15 errors.
(This page first gave the speech's length as 4 min 21 s, which is what the MP3
file's header says. The audio in it lasts 3 min 39 s.)

**Update, 2026-12-27:** the default model is now `small`
([#34](https://github.com/owencorpening/oat-fallacy-detector/issues/34)). By the
times above, an hour of audio takes roughly 16 minutes with it on this computer,
and 3 with `tiny`.

## Fit for this repo

- **Cutting the audio into 15 s pieces costs the most.** Sending the whole file
  was faster and more accurate at every size tested. Cuts that land mid-sentence
  drop or invent words: `small` made 18 errors in pieces and 9 without.
  By default the whole recording is transcribed before checking starts, so a
  file doesn't need short pieces. `--realtime` does.
- **`tiny` was a weak default.** It turned "non-compete agreements" into
  "competigrements". A fallacy checker depends on the exact wording.
- **whisper.cpp** has no official pip package. The
  [official routes](https://github.com/ggml-org/whisper.cpp#quick-start) are
  building from source, Docker or Conan, and that is harder on users than
  `pip install`. The Python packages on PyPI are other people's. In
  [faster-whisper's own benchmark](https://github.com/SYSTRAN/faster-whisper#benchmark)
  for `small` on a processor (older versions of both), faster-whisper's 8-bit mode took 1 min 42 s and
  whisper.cpp, at full precision, 2 min 5 s. whisper.cpp used less memory.

## Recommendation

**Adopt faster-whisper, which means keep it. No to whisper.cpp.**

Two changes would help more than any switch:

1. For files, send the whole recording or much longer pieces, not 15 s.
2. Make `small` the recommended local model, or the default.

whisper.cpp would be worth another look if it gets an official pip package, or
if running on AMD or Intel graphics becomes important.

**What I ran:** the present provider's own code and faster-whisper 1.2.1, one
run per row, with other programs open. It was one clear speaker reading a
script; a debate with people talking over each other will do worse.
**What I only read:** whisper.cpp's docs, and all the licences.
**Not tried:** whisper.cpp itself, because the official routes need a build, a
running Docker service or Conan; the GPU, because faster-whisper needs NVIDIA
and this machine has AMD; and Groq, which needs a key.
