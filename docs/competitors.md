# Fallacy Detector and its alternatives

## Summary

What most people would reach for instead is a general chatbot such as ChatGPT: paste a transcript and ask which fallacies it contains. The closest dedicated tool is real_time_fallacy_detection, an open-source project that transcribes live audio with Whisper and shows fallacies in an on-screen overlay. Fallacy Detector wins on setup and inputs: it installs with `pipx`, takes a microphone, a file, an HTTP stream or a YouTube link, lets you swap the transcription and classification providers, and reports a fixed list of fallacies with a confidence score. It loses to a chatbot on effort, since a chatbot needs no install and no API keys of your own and can discuss its answer; and to real_time_fallacy_detection if you want results over the video you are watching rather than in a terminal.

## Feature comparison

| Feature | Fallacy Detector [1] | General chatbot (ChatGPT) [2] | real_time_fallacy_detection [3] |
| --- | --- | --- | --- |
| Price | Free, MIT; the default hosted providers use your own API keys | Free tier; file uploads limited | Free, MIT |
| Install | `pipx install fallacy-detector` | None, in the browser | Clone and run, with conda and pip |
| Live audio | Yes: microphone, file, HTTP stream or YouTube | Not stated | Yes, routed through a VB-Audio virtual device |
| Transcript files | Yes: `.txt`, `.srt`, `.vtt` and YouTube captions | Yes, pasted or uploaded | Not stated |
| Transcription | Whisper, hosted (Groq) or local | Not stated | Whisper, local or through the API |
| Classification | Claude or a local Ollama model, swappable | Its own model | A local model, or the ChatGPT API |
| Fallacies reported | 10 named types, each with a confidence score | Whatever you ask for | Not stated |
| Shows results | Terminal lines | Chat reply | Transparent overlay |
| Paste a transcript in a browser | Yes, the free web demo | Yes | Not stated |
| Platforms | Python 3.10+ on Linux, macOS and Windows | Web | Built on Windows; others not stated |

## Sources

Checked dates are `YYYY-MM-DD`. Refresh at each minor release or every six months, whichever comes first.

1. Fallacy Detector: [README.md](../README.md) and `pyproject.toml` in this repository, version 0.1.5, checked 2026-12-10
2. ChatGPT plans: <https://chatgpt.com/pricing>, checked 2026-12-10
3. real_time_fallacy_detection: <https://github.com/latent-variable/real_time_fallacy_detection>, checked 2026-12-10
