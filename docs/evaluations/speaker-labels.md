# Telling speakers apart in a recording

Checked 2026-12-24, from each project's own pages. Nothing was installed or run, so
the speeds and error rates are the projects' own.

**The short version: later.** [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)
fits this tool: free, local, no sign-up, and quick enough on a processor. But no tool
here has been tested on debates, and a mistake puts a flag on the wrong person.

Transcripts that already name their speakers are handled: see
[Who said it](../output.md#who-said-it).

## The tools

| Tool | Code licence | Model licence | Sign-up or token | Speed on a processor |
|---|---|---|---|---|
| [sherpa-onnx](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/models.html) 2.0.4 | [Apache-2.0](https://github.com/k2-fsa/sherpa-onnx/blob/master/LICENSE) | Two models. Finds changes of speaker: a copy of [pyannote segmentation-3.0](https://huggingface.co/pyannote/segmentation-3.0), MIT. Compares voices: several to pick from, [each with its own licence](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models) | No: plain downloads from GitHub | 0.11 to 0.30 of the recording's length in its examples with this model (57 s of audio, one thread). They don't name the processor |
| [diarize](https://github.com/FoxNoseTech/diarize) 0.1.2 | [Apache-2.0](https://github.com/FoxNoseTech/diarize/blob/main/LICENSE) | Its page says Silero VAD is MIT and the WeSpeaker model Apache-2.0. WeSpeaker's [own page](https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM) says CC-BY-4.0 | No | About 0.12 of the length. The page with the method is gone (404) |
| [pyannote.audio](https://github.com/pyannote/pyannote-audio) 4.2.0, community-1 | [MIT](https://github.com/pyannote/pyannote-audio/blob/main/LICENSE) | [CC-BY-4.0](https://huggingface.co/pyannote/speaker-diarization-community-1) | **Yes:** a Hugging Face account, its conditions accepted, and a token | Only given for an NVIDIA H100: 31 to 37 s per hour of audio. diarize's page measured 0.86 of the length on a processor |
| [WhisperX](https://github.com/m-bain/whisperX) | [BSD-2-Clause](https://github.com/m-bain/whisperX/blob/main/LICENSE) | Uses pyannote community-1 | **Yes**, the same | Not given |
| [NVIDIA Sortformer](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2.1) v2.1, up to 4 speakers | Runs in NVIDIA NeMo | [NVIDIA Open Model License](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/) | Its page's example says a token is needed; the files aren't gated | Only given for an NVIDIA RTX 6000 |

"0.12 of the length" means 7 minutes for an hour of audio.

## What it would take

- **Size:** sherpa-onnx needs only its own package. Its models are about 6 MB (speaker changes) and 27 to 101 MB (the English voice models looked at). The other four need PyTorch, which this tool doesn't use.
- **Joining it up:** the tools give times and "speaker_00", not names. Each Whisper phrase would get the speaker who talks most in it. Someone would still have to say who speaker_00 is.
- **How many speakers:** sherpa-onnx asks for the number; without it, there is a threshold to tune.

## What can go wrong

- **Counting speakers.** On diarize's own tests the number was right for 58% of files (VoxConverse) and 25% of meetings (AMI).
- **Error rates.** diarize reports about 5% on VoxConverse and 15% on meetings; its page gives pyannote community-1 about 11% on VoxConverse. These are the share of time given to the wrong speaker, missed or made up.
- **People talking over each other**, as in most debates. diarize doesn't model it at all.

A caption file that says who spoke is certain. This isn't, and the summary per speaker would look just as certain as it does now.

## Verdict: later

Not now, and not as a dependency. Worth building when there is a test: two or three
debate recordings with a transcript that names the speakers, and a count of how many
flags land on the right person. Then:

1. Try sherpa-onnx first, as an optional extra (`pip install fallacy-detector[speakers]`), with `--speakers 2` to give the number.
2. Pick a voice model whose licence is clear. [NVIDIA's TitaNet large](https://huggingface.co/nvidia/speakerverification_en_titanet_large) is CC-BY-4.0, which needs a credit.
3. Label the result as a guess ("speaker 1, by voice"), never with a name.

pyannote, WhisperX and Sortformer: no, because of the token, the graphics card, or both.
