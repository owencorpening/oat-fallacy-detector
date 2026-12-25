from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from fallacy_detector.core.classifier import (
    build_batch_prompt,
    dedupe,
    parse_batch_reply,
    split_transcript,
    to_flags,
)
from fallacy_detector.core.fallacies import FallacyResult


class SetupError(Exception):
    """Something only the user can fix (key, address, model). Every request would fail the same way."""


class NoAnswer(Exception):
    """This request got no usable answer; the next one may."""


@dataclass
class Reply:
    """A model's raw answer to a batch prompt."""
    text: str
    cut_off: bool = False  # the provider says it stopped at a length limit


@dataclass
class PartProblem:
    part: int  # 1-based
    opening: str  # first words of the part, so it can be found in the recording
    message: str


@dataclass
class BatchResult:
    results: list[FallacyResult] = field(default_factory=list)
    parts: int = 1
    failed: list[PartProblem] = field(default_factory=list)  # parts that were not checked
    warnings: list[PartProblem] = field(default_factory=list)  # parts checked, but maybe not fully


class LLMAdapter(ABC):
    _model: str | None = None  # its name, for the report

    @property
    def model(self) -> str | None:
        return self._model

    @abstractmethod
    def classify(self, transcript: str, context: list[str]) -> FallacyResult | None:
        """Classify a single chunk for fallacies (realtime mode)."""
        ...

    @abstractmethod
    def ask(self, prompt: str) -> Reply:
        """Send one batch-mode prompt and return the raw reply. Raise if there is no answer."""
        ...

    def classify_all(self, transcript: str) -> BatchResult:
        """Classify a full transcript, part by part (batch mode). A failed part doesn't stop the rest,
        unless the very first request shows the setup is wrong: that SetupError is raised once."""
        parts = split_transcript(transcript)
        batch = BatchResult(parts=len(parts))
        flags = []
        for number, (start, end) in enumerate(parts, 1):
            opening = " ".join(transcript[start:end].split()[:8])
            try:
                reply = self.ask(build_batch_prompt(transcript, start, end))
                entries, cut_off = parse_batch_reply(reply.text)
            except Exception as e:
                if isinstance(e, SetupError) and number == 1:
                    raise
                batch.failed.append(PartProblem(number, opening, str(e) or type(e).__name__))
                continue
            found, unlocated = to_flags(transcript, start, end, entries)
            flags += found
            if cut_off or reply.cut_off:
                batch.warnings.append(PartProblem(
                    number, opening, "the model's reply was cut off; kept its complete entries, but some may be missing"))
            if unlocated:
                batch.warnings.append(PartProblem(
                    number, opening, f"dropped {unlocated} flag(s) whose quote isn't in the transcript"))
        batch.results = dedupe(flags)
        return batch
