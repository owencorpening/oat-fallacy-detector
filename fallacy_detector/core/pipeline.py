import collections
import json
import sys
import threading
from collections.abc import Callable
from dataclasses import replace
from typing import TextIO

from fallacy_detector.adapters.llm.base import LLMAdapter, NoAnswer, PartProblem
from fallacy_detector.adapters.stt.base import STTAdapter
from fallacy_detector.core.classifier import UnreadableReply
from fallacy_detector.core.fallacies import FallacyResult
from fallacy_detector.core.pieces import Pieces
from fallacy_detector.core.speakers import summarize, summary_lines
from fallacy_detector.core.transcript import Cue, Transcript
from fallacy_detector.transport.base import AudioSource, SourceError

# Batch mode on a live source: short enough that little is left to transcribe when it is stopped.
LIVE_PIECE_SECONDS = 60.0


def _err(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _dot_progress(label: str, stop: threading.Event) -> None:
    print(label, end="", file=sys.stderr, flush=True)
    while not stop.wait(3.0):
        print(".", end="", file=sys.stderr, flush=True)
    print("", file=sys.stderr)


def _describe(problem: PartProblem, parts: int) -> str:
    return f'part {problem.part} of {parts} (starts "{problem.opening}"): {problem.message}'


def _clock(seconds: float) -> str:
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes // 60}:{minutes % 60:02}:{seconds:02}" if minutes >= 60 else f"{minutes}:{seconds:02}"


class Pipeline:
    """Prints flags to stdout as text or, if ``json_out`` is given, writes JSON there instead.

    JSON is one object per batch run, or one per line in realtime. docs/output.md describes it.
    ``on_result`` is given a batch run's result, finished or not, as the data core/report.py takes.
    """

    def __init__(
        self,
        source: AudioSource | None = None,
        stt: STTAdapter | None = None,
        llm: LLMAdapter | None = None,
        context_window: int = 3,
        sample_rate: int = 16000,
        json_out: TextIO | None = None,
        on_result: Callable[[dict], None] | None = None,
    ):
        self._source = source
        self._stt = stt
        self._llm = llm
        self._sample_rate = sample_rate
        self._json_out = json_out
        self._on_result = on_result
        self._context: collections.deque[str] = collections.deque(maxlen=context_window)
        self._seen: collections.deque[tuple] = collections.deque(maxlen=10)
        self._stop = threading.Event()
        self._unchecked = False  # realtime: something could not be classified
        self._ended = False  # realtime: the last line is written
        self._lock = threading.Lock()

    def _heard(self):
        """(start time or None, transcript) of every audio chunk with speech in it."""
        timed = getattr(self._source, "timed", False) is True
        samples = 0
        for chunk in self._source.chunks():
            start = samples / self._sample_rate if timed else None
            if timed:
                samples += len(chunk)
            yield start, self._stt.transcribe(chunk)

    def _write_json(self, value: dict) -> None:
        print(json.dumps(value), file=self._json_out, flush=True)

    # --- realtime ---

    def run(self) -> bool:
        """Realtime mode. False if any of the transcript could not be checked."""
        threads: list[threading.Thread] = []
        _err("Listening (waiting for audio)…")
        try:
            for start, transcript in self._heard():
                if self._stop.is_set():
                    break
                if transcript:
                    print(".", end="", file=sys.stderr, flush=True)
                    threads = [t for t in threads if t.is_alive()]
                    threads.append(threading.Thread(target=self._classify, args=(transcript, start), daemon=True))
                    threads[-1].start()
            if not self._stop.is_set():
                for thread in threads:  # the last chunks' answers are still on their way
                    thread.join()
        except KeyboardInterrupt:  # the usual way to stop listening
            waiting = sum(t.is_alive() for t in threads)
            _err("\nStopped." + (f" {waiting} chunk(s) not checked yet." if waiting else ""))
            return self._end(waiting == 0)
        except BaseException as e:
            if not isinstance(e, SourceError):  # the command says it
                _err(f"\nrun() exited with {type(e).__name__}: {e}")
            self._end(False)
            raise
        _err("\nStream ended.")
        return self._end(True)

    def _end(self, finished: bool) -> bool:
        with self._lock:
            complete = finished and not self._unchecked
            self._ended = True
            if self._json_out:
                self._write_json({"type": "end", "complete": complete})
        return complete

    def _classify(self, transcript: str, start: float | None = None) -> None:
        try:
            result = self._llm.classify(transcript, list(self._context))
        except (NoAnswer, UnreadableReply) as e:  # this chunk only; keep listening
            self._not_checked(e, transcript, start)
            return
        except Exception as e:
            self._not_checked(e, transcript, start, stop=True)
            return

        self._context.append(transcript)
        if not result:
            return
        result = self._timed(result, start, getattr(self._source, "video_url", None))
        key = (result.name, result.trigger_phrase.lower(), start)
        with self._lock:
            if key in self._seen or self._ended:
                return
            self._seen.append(key)
            if self._json_out:
                self._write_json({"type": "flag", **result.as_dict()})
            else:
                print("\n" + "\n".join([str(result), *result.details()]), flush=True)

    def _not_checked(self, error: Exception, transcript: str, start: float | None, stop: bool = False) -> None:
        message = str(error) or type(error).__name__
        with self._lock:
            self._unchecked = True
            if self._ended or self._stop.is_set():  # chunks already on their way fail the same way: say it once
                return
            if stop:
                self._stop.set()
                _err(f"\nError: {message}")
            else:
                _err(f'\nNot checked: "{" ".join(transcript.split()[:8])}": {message}')
            if self._json_out:
                self._write_json({"type": "error", "message": message,
                                  **({} if start is None else {"start": round(start, 3)})})

    @staticmethod
    def _timed(result: FallacyResult, start: float | None, video_url: object) -> FallacyResult:
        if start is None:
            return result
        link = f"{video_url}&t={int(start)}s" if isinstance(video_url, str) else None
        return replace(result, start=start, link=link)

    # --- batch ---

    def run_batch(self) -> bool:
        """Transcribe everything, then classify it. False if any of the transcript could not be checked."""
        cues: list[Cue] = []
        warnings: list[str] = []
        errors: list[str] = []
        stop = threading.Event()
        t = threading.Thread(target=_dot_progress, args=("Transcribing", stop), daemon=True)
        t.start()
        try:
            if self._transcribe(cues, errors):
                warnings.append("stopped early: only what was heard until then was checked")
        except Exception as e:
            self._report([], warnings, [f"transcription failed: {e}"], self._as_transcript(cues))
            raise
        finally:
            stop.set()
            t.join()

        for message in errors:
            _err(f"Error: {message}")
        if not cues and errors:
            self._report([], warnings, errors)
            return False
        if not cues:
            _err("No speech detected.")
            self._report([], [*warnings, "no speech detected"], [])
            return True

        return self.run_text(self._as_transcript(cues), warnings, errors)

    def _as_transcript(self, cues: list[Cue]) -> Transcript:
        return Transcript(" ".join(cue.text for cue in cues), cues,
                          getattr(self._source, "video_url", None), getattr(self._source, "title", None))

    def _transcribe(self, cues: list[Cue], errors: list[str]) -> bool:
        """Fill cues from the whole source, in long pieces cut at pauses. True if the user stopped it.

        A piece that fails is added to errors and the rest goes on, but the first
        one raises: a wrong key or a missing model fails every time.
        """
        live = getattr(self._source, "live", False) is True
        timed = getattr(self._source, "timed", False) is True
        seconds = self._stt.piece_seconds
        if live and seconds:
            seconds = min(seconds, LIVE_PIECE_SECONDS)
        pieces = Pieces(seconds, self._sample_rate)
        worked = False
        unfinished = None  # the piece being transcribed, and how many cues came before it

        def transcribe(first: int, audio) -> None:
            nonlocal worked, unfinished
            unfinished = first, audio, len(cues)
            begins = first / self._sample_rate
            try:
                for offset, text in self._stt.segments(audio):
                    if text:
                        cues.append(Cue(begins + offset if timed else None, text))
                worked = True
            except Exception as e:
                if not worked:
                    raise
                ends = begins + len(audio) / self._sample_rate
                errors.append(f"not transcribed: {_clock(begins)} to {_clock(ends)} of the audio: {e or type(e).__name__}")
            unfinished = None

        chunks = self._source.chunks()
        try:
            for chunk in chunks:
                for piece in pieces.add(chunk):
                    transcribe(*piece)
            if rest := pieces.rest():
                transcribe(*rest)
            return False
        except KeyboardInterrupt:  # the usual way to stop recording
            if not live:  # keep what is done
                return True
        # A live source can't be heard again, so finish what it already gave.
        try:
            if close := getattr(chunks, "close", None):  # stop listening
                close()
            if unfinished:
                first, audio, before = unfinished
                del cues[before:]
                transcribe(first, audio)
            for piece in pieces.add(self._source.rest()):
                transcribe(*piece)
            if rest := pieces.rest():
                transcribe(*rest)
        except KeyboardInterrupt:  # stopped again: go on with what there is
            pass
        return True

    def _report(
        self, results: list[FallacyResult], warnings: list[str], errors: list[str], transcript: Transcript | None = None
    ) -> None:
        transcript = transcript or self._as_transcript([])
        flagged = [r.speakers for r in results]
        speakers = summarize(transcript.text, transcript.voices, flagged)
        data = {"complete": not errors, "flags": [r.as_dict() for r in results], "speakers": speakers,
                "warnings": warnings, "errors": errors}
        if self._json_out:
            self._write_json(data)
        else:
            for result in results:
                print("\n".join([str(result), *result.details()]), flush=True)
        if speakers:
            _err("\n".join(["By speaker:", *summary_lines(speakers, flagged, not errors)]))
        if self._on_result:
            for result, flag in zip(results, data["flags"]):
                if result.position is not None and result.end is not None:
                    flag["span"] = [result.position, result.end]
            self._on_result({**data, "video_url": transcript.video_url, "title": transcript.title, "transcript": [
                {"text": cue.text, **({} if cue.start is None else {"start": cue.start})} for cue in transcript.cues]})

    def run_text(
        self, transcript: Transcript, warnings: list[str] | None = None, errors: list[str] | None = None
    ) -> bool:
        """Classify a finished transcript; needs no source or STT. False if any of it could not be checked.

        errors are the parts of the recording that never became text.
        """
        warnings = list(warnings or [])
        errors = list(errors or [])
        stop2 = threading.Event()
        t2 = threading.Thread(target=_dot_progress, args=("Analyzing", stop2), daemon=True)
        t2.start()
        try:
            batch = self._llm.classify_all(transcript.text)
        except BaseException as e:
            stop2.set()
            t2.join()
            message = "stopped before the check finished" if isinstance(e, KeyboardInterrupt) else str(e)
            self._report([], warnings, [*errors, message or type(e).__name__], transcript)
            if not isinstance(e, Exception):
                raise
            _err(f"Error: {e}")
            return False
        finally:
            stop2.set()
            t2.join()

        seen: set[tuple] = set()
        results = []
        for result in batch.results:
            if result.position is not None:
                result = self._timed(result, transcript.time_at(result.position), transcript.video_url)
                if result.end is not None:
                    result = replace(result, speakers=transcript.speakers_of(result.position, result.end))
            key = (result.name, result.trigger_phrase.lower(), result.start)
            if key not in seen:
                seen.add(key)
                results.append(result)
        warned = [_describe(problem, batch.parts) for problem in batch.warnings]
        failed = [f"not checked: {_describe(problem, batch.parts)}" for problem in batch.failed]
        self._report(results, warnings + warned, errors + failed, transcript)

        for message in warned:
            _err(f"Warning: {message}")
        for message in failed:
            _err(f"Error: {message}")
        if failed:
            _err(f"Incomplete: {len(failed)} of {batch.parts} part(s) could not be checked.")
        elif errors:
            _err("Incomplete: some of the recording could not be transcribed, so it wasn't checked.")
        elif not results and not warned:
            _err("No fallacies found.")
        return not failed and not errors
