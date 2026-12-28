# Changelog

Versions are on [PyPI](https://pypi.org/project/fallacy-detector/#history). Notes start after 0.1.5.

## Unreleased

- `--stt whisper-local` now uses the `small` model, not `tiny`: fewer wrong words (9, was 15, in a 583-word test), but a 464 MB download the first time and about five times slower. A `model_size` you set yourself is kept; to go back, set `model_size: tiny` under `stt:` → `whisper-local:` in `config.yaml`. (#34)
- Long transcripts are checked in parts, so nothing past the first request is lost, and a check that fails is never reported as "no fallacies": it is named on stderr and the command exits 1. (#32)
- Reads transcripts: `--source text` takes plain text, `.srt` and `.vtt`, and `--file -` reads stdin. `--source youtube` uses the video's captions when it has them; `--audio` forces the audio. (#35)
- `--llm openai` works, with OpenAI or any server that has the Chat Completions API. Not yet run against the real OpenAI service. (#37)
- `--stt openai-whisper` works, with OpenAI's `gpt-transcribe` ($0.0045 a minute on 2026-12-25) or any server that has the same transcription API. Not yet run against the real OpenAI service. `whisper-1` works too and gives exact times, but OpenAI shuts it down on February 26, 2027. If the first request for speech gets no answer, that is now one line, not a traceback.
- Each flag says why it was flagged and, where the source has times, when, with a YouTube link that opens there. `--format json` gives the same for scripts. (#38)
- Recordings are transcribed in pieces of up to 10 minutes cut at pauses, not every 15 seconds, so fewer words are lost and times are more exact. Part of a recording that can't be transcribed is reported, and the command exits 1. `chunk_seconds` now only matters with `--realtime`. (#34)
- Demo Worker: a reply it can't read is an error, not a clean result. (#36) `/stats` also gives visitors, refusals by kind and the last 7 days. (#39)
- `--watch` plays the YouTube video, or the local video or audio file, in your browser after the check, with a timeline and the flags beside it. The page is served to your computer only, until Ctrl+C.
- On that page, a box shows each flag over a local video at its time, for a few seconds. For YouTube, which allows nothing over its player, and for sound files, it comes up right under the player.
- Transcripts that name their speakers: each flag says who was speaking, with a summary of flags and words per speaker. JSON has a new `speakers` field in each flag and at the top. If it isn't clear who spoke, nobody is named.
- `--html report.html` also saves the result as one web page to share or print, with the flagged passages marked in the transcript. It opens offline and loads nothing. `--force` overwrites an existing file.
- The `--watch` page and the `--html` report work by keyboard and say more to a screen reader: the timeline can be reached with Tab and the arrow keys, each mark and link says which flag it is, and the focus always shows. A printed `--watch` page keeps the names of the flags, which used to be missing.
- The phone page sends the end of the recording: before, anything after the last whole chunk was lost, so a short recording never arrived. Its audio stays in order, and broken or huge messages are refused.
- Ctrl+C no longer loses the last seconds from the microphone, the phone or a stream (except with `--realtime`).
- A missing package, microphone, file, stream or video, a port in use, or a config that can't be read gives one line that says so, not a traceback.
- Sound louder than full scale is clipped before it goes to Groq. It used to turn into noise.
- README: a comparison with other tools, and a standard badge row. (#22, #23, #24)
- An accuracy test that counts false alarms as well as fallacies found, for any model, and first results for a small local one: [docs/accuracy.md](docs/accuracy.md). (#30)
- The guide to adding your own model, speech service or audio source is rewritten and its examples run as tests. It says what to do when there is no answer, so a failure never looks like "no fallacies". The config reference lists every command-line option.
- The source package no longer includes the tests. (`bin/release`)
- The tests also run on Windows and macOS. [What is tested where](docs/getting-started.md#what-is-tested-on-each-system).
- Windows: output sent to a file or another program is UTF-8, so accents and other alphabets survive. A letter the output can't show is replaced and no longer stops the program.
- Windows: a second run with `--source phone` says that the port is in use. Before, both ran and the audio went to one of them. A stream that can't be reached says why, not "Error number -138".
- Installs on Python 3.15, which pipx from Homebrew uses. Everything works there except `--stt whisper-local`, which says so: a package it needs has no build for 3.15 yet.
- Ctrl+C with the microphone or the phone could now and then end in a traceback instead of the check. Fixed.
- Linux: a computer with PortAudio but no sound system gives one line about the microphone, not a traceback.
