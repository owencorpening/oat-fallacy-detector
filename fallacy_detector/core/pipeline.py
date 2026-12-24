import collections
import sys
import threading
import time
import numpy as np

from fallacy_detector.adapters.llm.base import LLMAdapter, NoAnswer, PartProblem
from fallacy_detector.adapters.stt.base import STTAdapter
from fallacy_detector.transport.base import AudioSource


def _err(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _dot_progress(label: str, stop: threading.Event) -> None:
    print(label, end="", file=sys.stderr, flush=True)
    while not stop.wait(3.0):
        print(".", end="", file=sys.stderr, flush=True)
    print("", file=sys.stderr)


def _describe(problem: PartProblem, parts: int) -> str:
    return f'part {problem.part} of {parts} (starts "{problem.opening}"): {problem.message}'


class Pipeline:
    def __init__(
        self,
        source: AudioSource | None = None,
        stt: STTAdapter | None = None,
        llm: LLMAdapter | None = None,
        context_window: int = 3,
    ):
        self._source = source
        self._stt = stt
        self._llm = llm
        self._context: collections.deque[str] = collections.deque(maxlen=context_window)
        self._seen: collections.deque[str] = collections.deque(maxlen=10)
        self._stop = threading.Event()
        self._unchecked = False  # realtime: something could not be classified
        self._lock = threading.Lock()

    def run(self) -> bool:
        """Realtime mode. False if any of the transcript could not be checked."""
        threads: list[threading.Thread] = []
        _err("Listening (waiting for audio)…")
        try:
            for chunk in self._source.chunks():
                if self._stop.is_set():
                    break
                transcript = self._stt.transcribe(chunk)
                if transcript:
                    print(".", end="", file=sys.stderr, flush=True)
                    threads = [t for t in threads if t.is_alive()]
                    threads.append(threading.Thread(target=self._classify, args=(transcript,), daemon=True))
                    threads[-1].start()
            if not self._stop.is_set():
                for thread in threads:  # the last chunks' answers are still on their way
                    thread.join()
        except BaseException as e:
            _err(f"\nrun() exited with {type(e).__name__}: {e}")
            raise
        _err("\nStream ended.")
        return not self._unchecked

    def run_batch(self) -> bool:
        """Transcribe everything, then classify it. False if any of the transcript could not be checked."""
        chunks: list[str] = []
        stop = threading.Event()
        t = threading.Thread(target=_dot_progress, args=("Transcribing", stop), daemon=True)
        t.start()
        try:
            for chunk in self._source.chunks():
                transcript = self._stt.transcribe(chunk)
                if transcript:
                    chunks.append(transcript)
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            t.join()

        if not chunks:
            _err("No speech detected.")
            return True

        return self.run_text(" ".join(chunks))

    def run_text(self, full: str) -> bool:
        """Classify a finished transcript; needs no source or STT. False if any of it could not be checked."""
        stop2 = threading.Event()
        t2 = threading.Thread(target=_dot_progress, args=("Analyzing", stop2), daemon=True)
        t2.start()
        try:
            batch = self._llm.classify_all(full)
        except Exception as e:
            stop2.set()
            t2.join()
            _err(f"Error: {e}")
            return False
        finally:
            stop2.set()
            t2.join()

        seen: set[str] = set()
        for result in batch.results:
            key = f"{result.name}:{result.trigger_phrase.lower()}"
            if key not in seen:
                seen.add(key)
                print(str(result), flush=True)

        for problem in batch.warnings:
            _err(f"Warning: {_describe(problem, batch.parts)}")
        for problem in batch.failed:
            _err(f"Error: not checked: {_describe(problem, batch.parts)}")
        if batch.failed:
            _err(f"Incomplete: {len(batch.failed)} of {batch.parts} part(s) could not be checked.")
        elif not batch.results and not batch.warnings:
            _err("No fallacies found.")
        return not batch.failed

    def _classify(self, transcript: str) -> None:
        try:
            result = self._llm.classify(transcript, list(self._context))
        except NoAnswer as e:  # this chunk only; keep listening
            self._unchecked = True
            _err(f'\nNot checked: "{" ".join(transcript.split()[:8])}": {e}')
            return
        except Exception as e:
            with self._lock:  # chunks already on their way fail the same way: say it once
                self._unchecked, first = True, not self._stop.is_set()
                self._stop.set()
            if first:
                _err(f"\nError: {e}")
            return

        self._context.append(transcript)
        if result:
            key = f"{result.name}:{result.trigger_phrase.lower()}"
            if key not in self._seen:
                self._seen.append(key)
                print(f"\n{result}", flush=True)
