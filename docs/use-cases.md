# Use cases

## Live debate or speech monitoring

Point the tool at your microphone while watching a debate, political speech, or press conference in the same room.

```bash
fallacy-detector --source mic
```

For better pickup of audio playing from speakers, route system audio to a virtual mic (e.g. PulseAudio loopback on Linux, Blackhole on macOS) and set that as your default input device.

## Analyze a YouTube video

Pass a YouTube URL directly. If the video has captions, they are checked straight away, with no transcription: manual captions first, then automatic ones. Otherwise `yt-dlp` pipes the audio to be transcribed; no file is saved. stderr says which was used.

```bash
fallacy-detector --source youtube --url "https://www.youtube.com/watch?v=..."
```

Each flag has a link that opens the video at that moment ([how exact](output.md#how-exact-the-times-are)).

This works on most public videos, including long-form content. Automatic captions often have no punctuation and some wrong words. To transcribe the audio instead, add `--audio`:

```bash
fallacy-detector --source youtube --audio --url "https://www.youtube.com/watch?v=..."
```

## Check a transcript

Plain text, `.srt` and `.vtt` files need no transcription, so no Groq key:

```bash
fallacy-detector --source text --file debate.txt
fallacy-detector --source text --file captions.srt
cat debate.txt | fallacy-detector --source text --file -
```

With `--llm ollama` nothing leaves your machine and no API key is needed.

## Analyze a local recording

Run it against any audio or video file on disk:

```bash
fallacy-detector --source file --file recording.mp3
fallacy-detector --source file --file interview.wav
fallacy-detector --source file --file lecture.m4a
```

Processing runs at roughly real-time speed — a 10-minute file takes about 10 minutes. To save the output:

```bash
fallacy-detector --source file --file lecture.m4a > fallacies.txt
```

## Monitor a live stream

Any HTTP audio stream URL works with `--source stream`:

```bash
fallacy-detector --source stream --url "http://stream.example.com/live.mp3"
```

Useful for radio streams, podcast live feeds, or any continuous audio URL.

## Batch processing multiple files

Wrap the tool in a shell loop to process a folder:

```bash
for f in recordings/*.mp3; do
  echo "=== $f ===" >> output.txt
  fallacy-detector --source file --file "$f" >> output.txt || echo "INCOMPLETE: $f" >> output.txt
done
```

The command exits with status 1 when any part of a transcript couldn't be checked, so an empty result with status 0 is a clean one (or a file with no speech; stderr says which).

## Educational use

Paste a debate transcript into a text file, or use a recording. Each flag comes with a one-sentence reason to discuss. To count them (this uses [jq](https://jqlang.org)):

```bash
fallacy-detector --source text --file debate.txt --format json | jq -r '.flags[].fallacy' | sort | uniq -c | sort -rn
```

That gives a ranked frequency count of which fallacies appeared most.

## Reducing cost on long content

Long transcripts are sent in parts of up to 6,000 characters, one request per part: see [Results and exit status](../README.md#results-and-exit-status) for how many and what that costs.

The default model (`claude-haiku-4-5-20251001`) is fast and cheap. For long recordings where accuracy matters more than cost:

```yaml
# config.yaml
llm:
  default: anthropic
  anthropic:
    model: claude-sonnet-4-6
    api_key: ${ANTHROPIC_API_KEY}
```

To pay nothing per request, use a model on your own computer: `--llm ollama`, or the `openai` provider pointed at a local server such as llama.cpp or LM Studio ([how](config.md#another-server-with-openais-api)). With local transcription too (`--stt whisper-local`), nothing leaves your machine.

## Increasing accuracy for noisy audio

Switch local Whisper to a larger model than the default `small` for difficult audio conditions:

```yaml
# config.yaml
stt:
  default: whisper-local
  whisper-local:
    model_size: medium   # or large, slower still
```

With `--realtime`, increase `chunk_seconds` if speech is slow or has long pauses between thoughts:

```yaml
pipeline:
  chunk_seconds: 20
  context_window: 5
```
