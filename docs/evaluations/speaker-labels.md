# Telling speakers apart in a recording

Checked 2026-12-24, from each project's own pages; sherpa-onnx measured 2026-12-27.

**The short version: not yet.** [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)
is free, local and needs no sign-up. Told how many people there are, it gave 85 to 100% of
Whisper's one-person phrases to the right person. But 22 to 40% of Whisper's phrases have two
people in them, and no single name is right for those. [The numbers](#measured).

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

## Measured

With sherpa-onnx 2.0.4 and its default settings. Each phrase goes to the voice that talks most
in it. The voices are then matched to the names as well as they can be, which a person would have
to do by listening. No fallacy model was run: a flag quotes a phrase, so phrases stand in for flags.
Only phrases of five words or more count here.

| Recording | People | Whisper's phrases with one person: right | Whisper's phrases with two people | Transcript's own phrases: right |
|---|---|---|---|---|
| AMI meeting ES2004a, 17.5 min | 4 | 149 of 149 | 43 of 192 (22%) | 144 of 158 (91%) |
| AMI meeting IS1009a, 14 min | 4 | 59 of 61 (97%) | 40 of 101 (40%) | 117 of 136 (86%) |
| Mixed: a man and a woman, 5 min | 2 | 53 of 53 | 32 of 85 (38%) | 53 of 61 (87%) |
| Mixed: two men, 5 min | 2 | 40 of 47 (85%) | 20 of 67 (30%) | 34 of 48 (71%) |

This is with the number of speakers given and the WeSpeaker ResNet34-LM voice model. TitaNet
large was no better overall: 100%, 97%, 100% and 91% in the first column.

- **Two people in one phrase** is the main problem. "Two people" means the second has at least a fifth of the talk. The tool would put one name on all of it.
- **Talking over each other:** in the transcript's own phrases, 67 to 86% were right where someone else talked too. Part of that is the rule, not the model: with every voice told apart perfectly it still gets only 85 to 99% of all the phrases, depending on how ties fall.
- **Number of speakers not given:** at the default threshold, 0.5, it heard 32 and 36 voices in the meetings and 6 and 11 in the clips, and 57 to 77% of Whisper's one-person phrases were right. At 0.9 it heard 5, 7, 2 and 2, and did as well as with the number given. That threshold was picked on these same recordings, so it may not hold for others.
- **Time:** one minute of audio took 19 s on one thread and 9 s on four (WeSpeaker), or 29 s and 13 s (TitaNet), on a Ryzen 7 5700U. That is more than the 0.11 to 0.30 in the table above. The long runs took 0.6 to 1.1 of the recording's length in processor time with other work going on.
- **Memory:** at most 300 to 560 MB (WeSpeaker) and 455 to 680 MB (TitaNet), without Whisper.

**What this doesn't show:** none of these is a debate. The meetings are calm, and the clips are
people reading aloud, mixed by a script. Whisper was the `base` model, not this tool's default
`small`, and its phrases differ a little from run to run.

### Run it again

[accuracy/speakers.py](../../accuracy/speakers.py) takes any recording with a `.vtt` or `.srt` that
names its speakers. It needs `sherpa-onnx` and, for `--whisper`, `faster-whisper`; keep them in
an environment of their own. Audio and models stay out of the repo.

```bash
python -m accuracy.speaker_recordings ami words ES2004a ES2004a.vtt
python -m accuracy.speaker_recordings mix LibriSpeech/dev-clean-2 777 3000 two-men      # 251 2035 for the man and woman
python -m accuracy.speakers ES2004a.Mix-Headset.wav ES2004a.vtt --segmentation model.onnx \
  --voices wespeaker_en_voxceleb_resnet34_LM.onnx --whisper base --threshold 0.5 0.9
```

- **[AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/)**, CC BY 4.0: the Mix-Headset audio, and the word files in the manual annotations 1.6.2.
- **[Mini LibriSpeech](https://www.openslr.org/31/)** dev-clean-2, CC BY 4.0: readers 777, 3000, 251 and 2035.
- **Models**, from sherpa-onnx's releases: pyannote segmentation 3.0 (MIT), and [WeSpeaker ResNet34-LM](https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM) and [TitaNet large](https://huggingface.co/nvidia/speakerverification_en_titanet_large), both CC-BY-4.0, which needs a credit.

## Cutting phrases where the voice changes

### The limit, set before measuring

Written and committed on 2027-01-01, before the first run. It is met only if all three hold in
each of the four recordings, with the number of speakers given. Phrases are those of five words
or more, and "two people" means the same as above.

1. **At most 10% of the phrases that get a name have two people in them.** A name on a flag says
   that this person made a bad argument, so a wrong one accuses somebody. The voice model alone
   already gives up to 15% of one-person phrases to the wrong person. Mixed phrases should
   add less than that, not two to four times as much as now.
2. **One-person phrases are still right as often,** to within 3 points of the old way in the same run.
3. **At least 75% of the words still get a name,** counted against the words in Whisper's uncut phrases. Without
   this, a tool could meet the first two by cutting everything small or naming nobody.

The way of cutting was also fixed first, and has nothing tuned on these recordings. Each word goes
to the voice that talks most during it. Where two voices each talk for at least half of a word, it
is nobody's. A word with no voice goes with the word before it. A phrase is cut wherever that
changes.

## Verdict: not yet

The voices are told apart well enough to go on, but not the phrases. Before building it:

1. Cut Whisper's phrases where the voice changes, using its word times, and measure again. Where two people talk at once, name nobody.
2. Try a real debate with a transcript that names its speakers.

Then, as an optional extra (`pip install fallacy-detector[speakers]`) with `--speakers 2` to give
the number, and with the result labelled as a guess ("speaker 1, by voice"), never with a name.

pyannote, WhisperX and Sortformer: no, because of the token, the graphics card, or both.
