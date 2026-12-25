"""Turns saved results into counts. No model is called here."""
from collections import Counter
from dataclasses import dataclass, field

from accuracy.passages import Passage
from fallacy_detector.core.fallacies import FALLACIES

BANDS = [(0.9, "0.90 to 1.00"), (0.8, "0.80 to 0.89"), (0.7, "0.70 to 0.79"), (0.5, "0.50 to 0.69"), (0.0, "below 0.50")]


@dataclass
class Score:
    passages: int = 0
    failed: Counter = field(default_factory=Counter)  # no answer to score: "request" or "unreadable"
    flawed: int = 0  # answered
    found: int = 0  # at least one flag with a right name
    misnamed: int = 0  # flagged, but every name is wrong
    missed: int = 0  # nothing flagged
    sound: int = 0  # answered
    sound_flagged: int = 0
    suspicious: int = 0  # the sound passages written to look like a fallacy
    suspicious_flagged: int = 0
    flags_on_flawed: int = 0
    wrong_names: int = 0  # of those
    bands: dict = field(default_factory=lambda: {name: [0, 0] for _, name in BANDS})  # right, all flags
    by_fallacy: dict = field(default_factory=lambda: {f.name: [0, 0] for f in FALLACIES})  # found, answered
    false_alarm_names: Counter = field(default_factory=Counter)  # flags on sound passages
    dropped: int = 0  # answered passages where the tool dropped a flag whose quote isn't in the passage
    dropped_all: int = 0  # of those, the ones left with no flag at all
    cut_off: int = 0


def band(confidence: float) -> str:
    return next(name for low, name in BANDS if round(confidence, 2) >= low)


def score(passages: list[Passage], results: dict[str, dict]) -> Score:
    """results: passage id -> {"flags": [{"fallacy", "confidence"}], "failed": kind or None, ...}.
    Passages without a result yet are left out."""
    s = Score()
    for p in passages:
        if p.id not in results:
            continue
        r = results[p.id]
        s.passages += 1
        if r["failed"]:
            s.failed[r["failed"]] += 1
            continue
        flags = r["flags"]
        right = [f for f in flags if f["fallacy"] in p.accept]
        for f in flags:
            count = s.bands[band(f["confidence"])]
            count[0] += f in right
            count[1] += 1
        s.dropped += bool(r.get("dropped"))
        s.dropped_all += bool(r.get("dropped")) and not flags
        s.cut_off += bool(r.get("cut_off"))
        if p.sound:
            s.sound += 1
            s.sound_flagged += bool(flags)
            s.suspicious += p.looks_like is not None
            s.suspicious_flagged += p.looks_like is not None and bool(flags)
            s.false_alarm_names.update(f["fallacy"] for f in flags)
            continue
        s.flawed += 1
        s.found += bool(right)
        s.misnamed += bool(flags) and not right
        s.missed += not flags
        s.flags_on_flawed += len(flags)
        s.wrong_names += len(flags) - len(right)
        for name in p.accept:
            s.by_fallacy[name][0] += any(f["fallacy"] == name for f in flags)
            s.by_fallacy[name][1] += 1
    return s


def share(part: int, whole: int) -> str:
    return f"{part} of {whole} ({100 * part / whole:.0f}%)" if whole else "none to count"


def report(s: Score) -> str:
    """Markdown, as it goes in docs/accuracy.md."""
    lines = [
        "| Measure | Result |",
        "| ------- | ------ |",
        f"| Fallacies found, with a right name | {share(s.found, s.flawed)} |",
        f"| Flagged, but only with wrong names | {share(s.misnamed, s.flawed)} |",
        f"| Missed: nothing flagged | {share(s.missed, s.flawed)} |",
        f"| Sound passages wrongly flagged | {share(s.sound_flagged, s.sound)} |",
    ]
    if s.suspicious:
        lines += [
            f"| … written to look suspicious | {share(s.suspicious_flagged, s.suspicious)} |",
            f"| … plain | {share(s.sound_flagged - s.suspicious_flagged, s.sound - s.suspicious)} |",
        ]
    lines += [
        f"| Wrong names, of all flags on flawed passages | {share(s.wrong_names, s.flags_on_flawed)} |",
        f"| Not scored: the request failed | {share(s.failed['request'], s.passages)} |",
        f"| Not scored: the reply was unreadable | {share(s.failed['unreadable'], s.passages)} |",
        f"| Replies with a flag dropped, because its quote isn't in the passage | {share(s.dropped, s.flawed + s.sound)} |",
        f"| … leaving no flag at all | {share(s.dropped_all, s.flawed + s.sound)} |",
        f"| Replies cut off | {share(s.cut_off, s.flawed + s.sound)} |",
        "",
        "| Confidence | Flags that were right |",
        "| ---------- | --------------------- |",
        *(f"| {name} | {share(*s.bands[name])} |" for _, name in BANDS),
        "",
        "| Fallacy | Found | Wrong flags on sound passages |",
        "| ------- | ----- | ----------------------------- |",
        *(f"| {name} | {share(*counts)} | {s.false_alarm_names[name]} |" for name, counts in s.by_fallacy.items()),
    ]
    return "\n".join(lines)
