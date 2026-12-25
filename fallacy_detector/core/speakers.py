"""Who said what, for transcripts that name their speakers.

Names come from WebVTT voice tags or from "NAME:" at the start of lines. Nothing
here changes the transcript's text. A wrong name puts a flag on the wrong person,
so when the pattern isn't clear, nobody is named.
"""
import re
from dataclasses import dataclass

_CLOCK = r"\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?"
# What may stand before a name: a time, a dash or >> for a new speaker, bold or italic marks.
_BEFORE = rf"(?:[\[(]?{_CLOCK}[\])]?\s*(?:[-–—|]\s*)?)?(?:(?:[-–—•]|>{{2,}})\s*)?[*_]{{0,3}}"
_AFTER = rf"[*_]{{0,3}}(?:\s*(?:\([^()\n]{{1,40}}\)|[\[(]?{_CLOCK}[\])]?))?\s*:[*_]{{0,3}}(?=\s|$)"
# "Ann", "DR. SMITH", "Ludwig van der Berg", "Speaker 1". Digits only after a role.
_WORD = r"[^\W\d_a-z][^\W\d_]*(?:['’.\-][^\W\d_]+)*\.?"
_PARTICLE = r"(?:de|del|della|der|den|di|da|dos|van|von|al|el|bin|ibn|la|le|of|the)"
_NAME = rf"{_WORD}(?:\s+(?:{_PARTICLE}\s+){{0,2}}{_WORD}){{0,4}}"
_NUMBERED = r"(?:speaker|voice|participant|guest|caller|interviewer|interviewee|host|panelist|student|witness|man|woman)[ _#]*\d{1,2}"
_LABEL = re.compile(rf"{_BEFORE}(?P<name>(?i:{_NUMBERED})|{_NAME}){_AFTER}")
# Looks like some heading or label, but not surely a name: "Smith, J (Mayor of X):".
_UNSURE = re.compile(rf"{_BEFORE}(?P<name>[^\W\d_a-z][^:.?!\n]{{0,58}}?){_AFTER}")
# A new speaker who isn't named.
_CHANGE = re.compile(r"\s*>{2,}")
_DASH = re.compile(r"\s*[-–—]\s")
_BULLET = re.compile(r"\s*(?:[-•*]|\d+[.)])\s")
# In plain text, the share of lines and of labels that must be the speakers'.
_LEAST_LINES = 0.3
_LEAST_LABELS = 2 / 3

# Words that head a line in notes and essays. Never a name, however often they come back.
_NOT_NAMES = frozenset("""
a action actions find replace strategy challenge deliverables objective objectives scenario mitigation advantage advantages agenda also although analysis and announcement answer answers appendix argument
assumption author background benefit benefits bonus bottom but caption case category cause caution chapter claim claims
clue comment comments con conclusion cons consequence contents context correction cost costs counterargument date
definition description detail details disadvantage disclaimer discussion duration effect email episode error evidence
example examples exercise fact facts fallacy figure file finally first fix footnote format from goal goals heading hint
however idea image important intro introduction issue item key keywords language later lesson link links list listen
location look meaning meanwhile method moral myth name next no note notes now objection objective ok okay or outcome
outline output overview page part pattern place plan point points policy premise problem problems pro pros purpose q
question questions quote re reading reality reason reasons recap reference references remark remember reminder response
result results rule rules scene second section series session setting show so solution solutions source sources speakers
spoiler status step steps still subject subtitle summary table tags takeaway task tense theme then theory therefore thesis
third thus time tip tips title to today tomorrow topic topics total transcript translation truth twist type update
updates version video warning website week well what when where why yes yesterday
""".split())
# Names that are also ordinary words, and roles: their lower-case use elsewhere says nothing.
_ALSO_WORDS = frozenset("""
will mark may grace rose bill frank rich jack hope faith grant art pat sue drew dawn joy bob rob nick don gene dean
earl jean june april august summer autumn olive ivy lily daisy violet iris ruby pearl amber amy ray guy chase chance
hunter mason cooper baker carter miles wade reed heath cliff glen lane brook brown green white black gray king young
moderator host chair chairman chairwoman chairperson interviewer interviewee narrator reporter anchor presenter speaker
president senator governor mayor minister secretary judge justice counsel lawyer attorney witness professor doctor
court teacher student caller guest audience everyone all crowd man woman officer clerk announcer operator journalist
""".split())


@dataclass
class Voice:
    """A stretch of the text from start to the next one. The label itself, up to speech, isn't spoken."""
    start: int
    speech: int
    name: str | None  # None: someone, but it isn't clear who


@dataclass
class Label:
    start: int
    speech: int
    name: str
    sure: bool  # it has the form of a name


def read_label(text: str, start: int, end: int) -> Label | None:
    """The "NAME:" that text[start:end], one line, begins with."""
    line = text[start:end]
    for pattern in (_LABEL, _UNSURE):
        match = pattern.match(line)
        if not match:
            continue
        name = " ".join(match["name"].split()).strip("*_ ")
        words = re.findall(r"[^\W\d_]+", name)
        if pattern is _UNSURE and any(len(w) > 3 and w[0].islower() for w in words):
            return None  # the start of a sentence: "There are three reasons:"
        if words[0].lower() == "the":  # THE COURT speaks, The Fix doesn't
            sure = len(words) == 2 and words[1].lower() in _ALSO_WORDS
        else:
            sure = words[0].lower() not in _NOT_NAMES
        sure = sure and pattern is _LABEL and len(name) <= 40
        return Label(start, start + match.end(), name, sure)
    return None


def key(name: str) -> str:
    """ANN and Ann are the same speaker."""
    return name.casefold().rstrip(".")


def find_voices(text: str, lines: list[int], captions: bool) -> list[Voice]:
    """The speakers named by "NAME:" at the given line starts, or [] if there is no clear pattern.

    A pattern is clear when at least two names come back, or when one does, the first line
    and at least half of all lines have a label, and every label looks like a name.
    A name heard once counts if every line has a name, or if all names are in capitals.
    A label that isn't clearly one of the speakers ends the turn before it, and nobody is
    named until the next clear one.

    Captions are speech, but plain text may be an article with "The fix:" and "The cost:"
    all through it. There, the names must also head a good share of the lines and most
    of the labels, and a bullet point is never a speaker.
    """
    ends = [*lines[1:], len(text)]
    labels: list[Label | None] = [read_label(text, start, end) for start, end in zip(lines, ends)]
    if not captions:
        for label in labels:
            if label and _BULLET.match(text, label.start):
                label.sure = False
    counts: dict[str, int] = {}
    shown: dict[str, str] = {}
    for label in labels:
        if label and label.sure:
            counts[key(label.name)] = counts.get(key(label.name), 0) + 1
            shown.setdefault(key(label.name), label.name)
    for name in list(counts):  # "Rule:" or "Dam Factor:" in a text that also says "rule", "dam" and "factor"
        words = re.findall(r"[^\W\d_]+", name)
        if not _ALSO_WORDS & set(words) and all(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text) for w in words):
            del counts[name]

    back = {name for name, count in counts.items() if count > 1}
    found = [label for label in labels if label]
    short_and_clear = (len(found) > 2 and labels[0] is not None and len(found) >= len(labels) / (2 if len(back) == 1 else 1)
                       and all(key(label.name) in counts for label in found))
    if short_and_clear and back and len(counts) > 1:
        names = set(counts)
    elif len(back) > 1:
        names = set(back)
        if all(shown[name].isupper() for name in back):  # then a once-only NAME in capitals is one too
            names |= {name for name in counts if shown[name].isupper()}
    else:
        return []
    if not captions:
        named = sum(bool(label) and key(label.name) in names for label in labels)
        if named < _LEAST_LINES * len(lines) or named < _LEAST_LABELS * sum(map(bool, labels)):
            return []

    voices = []
    for start, end, label in zip(lines, ends, labels):
        if label:
            known = key(label.name) in names
            voices.append(Voice(start, label.speech if known else start, shown[key(label.name)] if known else None))
        elif _CHANGE.match(text, start, end) or (captions and _DASH.match(text, start, end)):
            voices.append(Voice(start, start, None))
    return voices


def speech(voices: list[Voice], length: int) -> list[tuple[int, int, str | None]]:
    """(start, end, name) of everything said, in order. Text before the first voice is nobody's."""
    if not voices:
        return []
    ends = [*(v.start for v in voices[1:]), length]
    return [(0, voices[0].start, None)] + [(v.speech, end, v.name) for v, end in zip(voices, ends)]


def speakers_of(text: str, voices: list[Voice], start: int, end: int) -> list[str]:
    """Everyone who says part of text[start:end], in order; [] if any of it is by someone unknown."""
    names: list[str] = []
    for a, b, name in speech(voices, len(text)):
        if re.search(r"\w", text[max(a, start):max(a, start, min(b, end))]):
            if name is None:
                return []
            if name not in names:
                names.append(name)
    return names


def summarize(text: str, voices: list[Voice], flagged: list[list[str]]) -> list[dict]:
    """Per speaker, in order of appearance: words spoken, and flags that are theirs alone."""
    totals: dict[str, dict] = {}
    for start, end, name in speech(voices, len(text)):
        if name is None:
            continue
        said = re.sub(r"\[[^\]]*\]", " ", text[start:end])  # [Applause]
        row = totals.setdefault(name, {"name": name, "flags": 0, "words": 0})
        row["words"] += sum(bool(re.search(r"\w", word)) for word in said.split())
    for names in flagged:
        if len(names) == 1:
            totals[names[0]]["flags"] += 1
    return list(totals.values())


SUMMARY_NOTE = "A flag is a model's judgement of one passage and can be wrong. These counts are not a score of anyone."


def summary_lines(speakers: list[dict], flagged: list[list[str]], complete: bool) -> list[str]:
    """The summary as text, with what the numbers leave out."""
    if not speakers:
        return []
    width = max(len(row["name"]) for row in speakers)
    lines = [f"  {row['name']:<{width}}  {_count(row['flags'], 'flag')} in {row['words']:,} word{'' if row['words'] == 1 else 's'}"
             for row in speakers]
    shared = sum(len(names) > 1 for names in flagged)
    unknown = sum(not names for names in flagged)
    if shared:
        lines.append(f"  Not counted for anyone: {_count(shared, 'flag')} across more than one speaker.")
    if unknown:
        lines.append(f"  Not counted for anyone: {_count(unknown, 'flag')} where it isn't clear who spoke.")
    if not complete:
        lines.append("  Part of this wasn't checked, so some counts may be too low.")
    return [*lines, f"  {SUMMARY_NOTE}"]


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"
