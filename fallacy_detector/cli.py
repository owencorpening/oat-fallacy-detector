"""The fallacy-detector command."""
import argparse
import contextlib
import os
import sys
from importlib import resources

import yaml

LOCAL_CONFIG = "config.yaml"
OPENAI_KEY = "${OPENAI_API_KEY}"


def default_config_path() -> str | None:
    """./config.yaml if there is one, else None (the packaged default)."""
    return LOCAL_CONFIG if os.path.isfile(LOCAL_CONFIG) else None


def load_config(path: str | None) -> dict:
    if path is None:
        text = resources.files("fallacy_detector").joinpath("default_config.yaml").read_text(encoding="utf-8")
        return yaml.safe_load(text)
    with open(path) as f:
        return yaml.safe_load(f)


def resolve_env(value: str) -> str:
    if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
        var = value[2:-1]
        resolved = os.environ.get(var)
        if not resolved:
            print(f"Error: environment variable {var} is not set", file=sys.stderr)
            sys.exit(1)
        return resolved
    return value


def build_stt(provider: str, cfg: dict, sample_rate: int = 16000):
    if provider == "whisper-local":
        from fallacy_detector.adapters.stt.whisper_local import WhisperLocalAdapter
        return WhisperLocalAdapter(model_size=cfg.get("model_size", "tiny"))
    elif provider == "openai-whisper":
        from fallacy_detector.adapters.stt.openai_whisper import OpenAIWhisperAdapter
        return OpenAIWhisperAdapter(
            api_key=resolve_env(cfg["api_key"]),
            model=cfg.get("model", "whisper-1"),
        )
    elif provider == "groq":
        from fallacy_detector.adapters.stt.groq_whisper import GroqWhisperAdapter
        return GroqWhisperAdapter(
            api_key=resolve_env(cfg.get("api_key", "${GROQ_API_KEY}")),
            model=cfg.get("model", "whisper-large-v3-turbo"),
            sample_rate=sample_rate,
        )
    else:
        print(f"Unknown STT provider: {provider}", file=sys.stderr)
        sys.exit(1)


def build_llm(provider: str, cfg: dict):
    if provider == "anthropic":
        from fallacy_detector.adapters.llm.anthropic_adapter import AnthropicAdapter
        return AnthropicAdapter(
            api_key=resolve_env(cfg.get("api_key", "${ANTHROPIC_API_KEY}")),
            model=cfg.get("model", "claude-haiku-4-5-20251001"),
        )
    elif provider == "openai":
        from fallacy_detector.adapters.llm.base import SetupError
        from fallacy_detector.adapters.llm.openai_adapter import (
            DEFAULT_MODEL, OPENAI_URL, TIMEOUT_SECONDS, OpenAIAdapter, is_openai)
        base_url = cfg.get("base_url") or OPENAI_URL
        api_key = cfg.get("api_key", OPENAI_KEY)
        if api_key == OPENAI_KEY and not is_openai(base_url):
            api_key = None  # the profile's default: never send an OpenAI key to another server
        try:
            return OpenAIAdapter(
                api_key=resolve_env(api_key),
                model=cfg.get("model", DEFAULT_MODEL),
                base_url=base_url,
                reasoning_effort=cfg.get("reasoning_effort"),
                timeout_seconds=cfg.get("timeout_seconds", TIMEOUT_SECONDS),
            )
        except SetupError as e:
            _usage_error(str(e))
    elif provider == "ollama":
        from fallacy_detector.adapters.llm.ollama_adapter import OllamaAdapter
        return OllamaAdapter(
            model=cfg.get("model", "llama3.2"),
            base_url=cfg.get("base_url", "http://localhost:11434"),
        )
    else:
        print(f"Unknown LLM provider: {provider}", file=sys.stderr)
        sys.exit(1)


def _usage_error(message: str) -> None:
    print(f"Error: {message}", file=sys.stderr)
    sys.exit(1)


def read_transcript(path: str | None):
    """The Transcript in a file, or of stdin for "-". Exits 1 if there is nothing to check."""
    from fallacy_detector.core.transcript import TranscriptError, parse_transcript

    if not path:
        _usage_error("--file required with --source text (use --file - for stdin)")
    name = "stdin" if path == "-" else path
    try:
        if path == "-":
            data = sys.stdin.buffer.read()
        else:
            with open(path, "rb") as f:
                data = f.read()
        return parse_transcript(data, captions=path.lower().endswith((".srt", ".vtt")))
    except OSError as e:
        _usage_error(f"can't read {name}: {e.strerror or e}")
    except TranscriptError as e:
        _usage_error(f"can't use {name}: {e}")


def read_youtube_captions(url: str | None):
    """The Transcript in the video's captions, or None to transcribe its audio instead. Says which on stderr."""
    if not url:
        _usage_error("--url required with --source youtube")
    from fallacy_detector.transport.youtube import fetch_captions

    found = fetch_captions(url, log=lambda message: print(message, file=sys.stderr))
    if found is None:
        print("No usable captions; transcribing the audio.", file=sys.stderr)
        return None
    kind, transcript = found
    print(f"Using the video's {kind} captions (--audio transcribes the audio instead).", file=sys.stderr)
    return transcript


def build_source(args, pipeline_cfg: dict):
    sample_rate = pipeline_cfg.get("sample_rate", 16000)
    chunk_seconds = pipeline_cfg.get("chunk_seconds", 5)

    source = args.source or "mic"

    if source == "file":
        if not args.file:
            print("Error: --file required with --source file", file=sys.stderr)
            sys.exit(1)
        from fallacy_detector.transport.file import FileAudioSource
        return FileAudioSource(args.file, chunk_seconds=chunk_seconds, sample_rate=sample_rate)
    elif source == "stream":
        if not args.url:
            print("Error: --url required with --source stream", file=sys.stderr)
            sys.exit(1)
        from fallacy_detector.transport.stream_url import StreamURLAudioSource
        return StreamURLAudioSource(args.url, chunk_seconds=chunk_seconds, sample_rate=sample_rate)
    elif source == "youtube":
        if not args.url:
            print("Error: --url required with --source youtube", file=sys.stderr)
            sys.exit(1)
        from fallacy_detector.transport.youtube import YouTubeAudioSource
        return YouTubeAudioSource(args.url, chunk_seconds=chunk_seconds, sample_rate=sample_rate)
    elif source == "mic":
        from fallacy_detector.transport.microphone import MicrophoneAudioSource
        return MicrophoneAudioSource(chunk_seconds=chunk_seconds, sample_rate=sample_rate)
    elif source == "phone":
        from fallacy_detector.transport.phone_client import PhoneClientAudioSource
        phone_cfg = pipeline_cfg.get("phone", {})
        return PhoneClientAudioSource(
            host=phone_cfg.get("host", "0.0.0.0"),
            port=phone_cfg.get("port", 8765),
            chunk_seconds=chunk_seconds,
            sample_rate=sample_rate,
        )
    else:
        print(f"Unknown source: {source}", file=sys.stderr)
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(prog="fallacy-detector", description="Real-time logical fallacy detector")
    parser.add_argument(
        "--config",
        default=default_config_path(),
        help="Config file (default: ./config.yaml if it exists, else the packaged default)",
    )
    parser.add_argument("--source", choices=["file", "text", "stream", "youtube", "mic", "phone"], default="mic")
    parser.add_argument("--file", help="Path to an audio file (--source file) or a .txt, .srt or .vtt transcript (--source text; - for stdin)")
    parser.add_argument("--url", help="URL for --source stream or youtube")
    parser.add_argument("--audio", action="store_true", help="With --source youtube, transcribe the audio even if the video has captions")
    parser.add_argument("--realtime", action="store_true", help="Classify each chunk as it arrives instead of waiting for the full transcript")
    parser.add_argument("--llm", help="LLM profile to use, e.g. ollama or anthropic (overrides config default)")
    parser.add_argument("--stt", help="STT profile to use, e.g. whisper-local or groq (overrides config default)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="json writes one JSON object to stdout, or one per line with --realtime")
    args = parser.parse_args()
    if args.realtime and args.source == "text":
        _usage_error("--realtime needs an audio source, not --source text")

    if args.format == "json":
        out = sys.stdout
        with contextlib.redirect_stdout(sys.stderr):  # whatever else prints, stdout stays valid JSON
            _run(args, out)
    else:
        _run(args)


def _run(args, json_out=None) -> None:
    config = load_config(args.config)
    pipeline_cfg = config.get("pipeline", {})
    sample_rate = pipeline_cfg.get("sample_rate", 16000)

    stt_cfg = config.get("stt", {})
    stt_provider = args.stt or stt_cfg.get("default", "whisper-local")
    stt_profile = stt_cfg.get(stt_provider, {})

    llm_cfg = config.get("llm", {})
    llm_provider = args.llm or llm_cfg.get("default", "ollama")
    llm_profile = llm_cfg.get(llm_provider, {})

    llm = build_llm(llm_provider, llm_profile)

    # Transcription is only set up when there is audio to transcribe, so text
    # and captions don't need its API key.
    text = None
    if args.source == "text":
        text = read_transcript(args.file)
    elif args.source == "youtube" and not args.audio and not args.realtime:
        text = read_youtube_captions(args.url)
    stt = source = None
    if text is None:
        stt = build_stt(stt_provider, stt_profile, sample_rate)
        source = build_source(args, pipeline_cfg)

    from fallacy_detector.core.pipeline import Pipeline
    pipeline = Pipeline(
        source=source,
        stt=stt,
        llm=llm,
        context_window=pipeline_cfg.get("context_window", 3),
        sample_rate=sample_rate,
        json_out=json_out,
    )

    try:
        if text is not None:
            if not pipeline.run_text(text):
                sys.exit(1)
        elif args.realtime:
            if not pipeline.run():
                sys.exit(1)
        elif not pipeline.run_batch():
            sys.exit(1)
    except KeyboardInterrupt:
        print("\nStopped before the check finished.", file=sys.stderr)
        sys.exit(130)
    except Exception as e:
        print(f"\nFatal error: {type(e).__name__}: {e}", file=sys.stderr)
        raise


if __name__ == "__main__":
    main()
