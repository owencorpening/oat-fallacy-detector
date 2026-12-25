"""The test passages: our own, and MAFALDA's, which is downloaded when asked for."""
import hashlib
import json
import random
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).parent
CACHE = HERE / ".cache"  # git-ignored: MAFALDA's text is never committed here

MAFALDA_COMMIT = "0df434477b914a20f55c0592ba05a53fe924c65b"
MAFALDA_URL = f"https://raw.githubusercontent.com/ChadiHelwe/MAFALDA/{MAFALDA_COMMIT}/datasets/gold_standard_dataset.jsonl"
MAFALDA_SHA256 = "f714d58e7a21a66d63bc03ead98f376e2d9ab7a35d3f847d92ac1c2e0179004d"

# MAFALDA's label -> ours. docs/accuracy.md gives the reasons.
MAFALDA_MAP = {
    "ad hominem": "Ad Hominem",
    "tu quoque": "Ad Hominem",
    "ad populum": "Bandwagon",
    "appeal to (false) authority": "Appeal to Authority",
    "appeal to anger": "Appeal to Emotion",
    "appeal to fear": "Appeal to Emotion",
    "appeal to pity": "Appeal to Emotion",
    "appeal to positive emotion": "Appeal to Emotion",
    "appeal to worse problems": "Red Herring",
    "circular reasoning": "Circular Reasoning",
    "false dilemma": "False Dichotomy",
    "hasty generalization": "Hasty Generalization",
    "slippery slope": "Slippery Slope",
    "straw man": "Straw Man",
}
# None of our ten. "nothing" means the annotators also accept "no fallacy"; "to clean" is a leftover in the data.
MAFALDA_UNMAPPED = {
    "appeal to nature", "appeal to ridicule", "appeal to tradition", "causal oversimplification", "equivocation",
    "fallacy of division", "false analogy", "false causality", "guilt by association", "nothing", "to clean",
}


@dataclass
class Passage:
    id: str
    text: str
    accept: list[str] = field(default_factory=list)  # any of these names is right; none: the passage is sound
    looks_like: str | None = None  # a sound passage written to resemble this fallacy

    @property
    def sound(self) -> bool:
        return not self.accept


def own_passages() -> list[Passage]:
    rows = [json.loads(line) for line in (HERE / "passages.jsonl").read_text(encoding="utf-8").splitlines()]
    return [Passage(r["id"], r["text"], r["accept"], r.get("looks_like")) for r in rows]


def from_mafalda(rows: list[dict]) -> list[Passage]:
    """The texts that can be scored: sound ones, and those with at least one label of ours. A text whose only
    fallacies are outside our ten is left out, and so is one where "no fallacy" is also an accepted answer."""
    passages = []
    for number, row in enumerate(rows, 1):
        labels = {label[2].lower() for label in row["labels"]}
        if unknown := labels - MAFALDA_MAP.keys() - MAFALDA_UNMAPPED:
            raise ValueError(f"MAFALDA has labels we don't know: {sorted(unknown)}")
        accept = sorted({MAFALDA_MAP[label] for label in labels if label in MAFALDA_MAP})
        if "nothing" in labels or (labels and not accept):
            continue
        passages.append(Passage(f"mafalda-{number}", row["text"].strip(), accept))
    return passages


def mafalda_passages() -> list[Passage]:
    path = CACHE / "mafalda.jsonl"
    if not path.exists():
        with urllib.request.urlopen(MAFALDA_URL, timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != MAFALDA_SHA256:
            raise ValueError("the MAFALDA download isn't the file this test was written for")
        CACHE.mkdir(exist_ok=True)
        path.write_bytes(data)
    return from_mafalda([json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()])


def sample(passages: list[Passage], size: int | None) -> list[Passage]:
    """The same `size` passages every time, half of them sound where there are enough. None: all of them."""
    if not size or size >= len(passages):
        return passages
    pick = random.Random(30)
    sound = [p for p in passages if p.sound]
    flawed = [p for p in passages if not p.sound]
    n_sound = max(size - len(flawed), min(size // 2, len(sound)))
    chosen = {p.id for p in pick.sample(sound, n_sound) + pick.sample(flawed, size - n_sound)}
    return [p for p in passages if p.id in chosen]


SETS = {"own": own_passages, "mafalda": mafalda_passages}
