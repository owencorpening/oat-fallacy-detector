"""The accuracy test's data, scoring and runner, with saved replies. No model is called."""
import json
import re

import pytest

from accuracy import __main__ as runner
from accuracy.passages import MAFALDA_MAP, MAFALDA_UNMAPPED, Passage, from_mafalda, own_passages, sample
from accuracy.scoring import band, report, score
from fallacy_detector.adapters.llm.base import NoAnswer, Reply
from fallacy_detector.core.fallacies import FALLACIES
from tests.conftest import ScriptedLLM

NAMES = {f.name for f in FALLACIES}


def flag(name, quote, confidence=0.9):
    return {"fallacy": name, "confidence": confidence, "trigger_phrase": quote, "why": "Because."}


def reply(*flags):
    return json.dumps(list(flags))


# ---- The passages ----

def test_own_set_covers_every_fallacy_and_has_as_many_sound_passages():
    passages = own_passages()
    assert len({p.id for p in passages}) == len(passages)
    flawed = [p for p in passages if not p.sound]
    assert len(flawed) == len(passages) - len(flawed)
    for name in NAMES:
        assert sum(p.accept[0] == name for p in flawed) >= 3
        assert sum(p.looks_like == name for p in passages) >= 2
    assert all(set(p.accept) <= NAMES for p in passages)


def test_own_passages_are_not_the_examples_in_the_prompt():
    for p in own_passages():
        for f in FALLACIES:
            for example in f.examples:
                assert example.lower() not in p.text.lower() and p.text.lower() not in example.lower()


def test_mafalda_labels_are_mapped_or_listed_as_unmapped():
    assert set(MAFALDA_MAP.values()) == NAMES
    assert not MAFALDA_MAP.keys() & MAFALDA_UNMAPPED
    row = lambda *labels: {"text": "x\n", "labels": [[0, 1, label] for label in labels]}
    kept = from_mafalda([
        row(), row("ad populum", "Appeal to Ridicule"), row("false analogy"), row("slippery slope", "nothing"),
        row("tu quoque", "ad hominem"),
    ])
    assert [(p.id, p.accept) for p in kept] == [
        ("mafalda-1", []), ("mafalda-2", ["Bandwagon"]), ("mafalda-5", ["Ad Hominem"])]
    with pytest.raises(ValueError, match="new label"):
        from_mafalda([row("new label")])


def test_sample_is_repeatable_and_half_sound():
    passages = [Passage(f"s{i}", "x") for i in range(20)] + [Passage(f"f{i}", "x", ["Bandwagon"]) for i in range(30)]
    first = sample(passages, 10)
    assert first == sample(passages, 10)
    assert sum(p.sound for p in first) == 5
    assert sample(passages, None) == sample(passages, 50) == passages
    assert len(sample(passages, 45)) == 45


# ---- Scoring saved replies ----

SAVED = [
    # passage, reply, what it should count as
    (Passage("right", "Everyone buys it, so it works.", ["Bandwagon"]), reply(flag("Bandwagon", "Everyone buys it", 0.95))),
    (Passage("other-right-name", "Look at my farm.", ["Red Herring", "Appeal to Emotion"]), reply(flag("appeal to emotion", "my farm", 0.6))),
    (Passage("right-and-wrong", "He is ugly, so no.", ["Ad Hominem"]),
     reply(flag("Ad Hominem", "He is ugly", 0.85), flag("Straw Man", "so no.", 0.85))),
    (Passage("wrong-name", "It is good because it is good.", ["Circular Reasoning"]), reply(flag("Red Herring", "it is good", 0.9))),
    (Passage("missed", "One bus broke, so all do.", ["Hasty Generalization"]), "[]"),
    (Passage("unreadable", "This way or ruin.", ["False Dichotomy"]), "I think this passage is interesting."),
    (Passage("clean", "The shop opens at nine."), "[]"),
    (Passage("false-alarm", "Most of us voted yes.", [], "Bandwagon"), reply(flag("Bandwagon", "Most of us", 0.9))),
    # The model quotes the prompt's example, not the passage: the tool drops that flag.
    (Passage("quotes-the-prompt", "It rained on Monday.", [], "Red Herring"), reply(flag("Bandwagon", "Millions of people use this supplement"))),
    (Passage("refused", "Nobody answers this one."), NoAnswer("the model refused to answer")),
]


@pytest.fixture
def scored():
    results = {p.id: runner.check(ScriptedLLM(saved), p) for p, saved in SAVED}
    return score([p for p, _ in SAVED], results)


def test_found_missed_and_misnamed_are_counted_apart(scored):
    assert (scored.flawed, scored.found, scored.misnamed, scored.missed) == (5, 3, 1, 1)
    assert (scored.flags_on_flawed, scored.wrong_names) == (5, 2)
    assert scored.by_fallacy["Bandwagon"] == [1, 1]
    assert scored.by_fallacy["Red Herring"] == [0, 1]
    assert scored.by_fallacy["Appeal to Emotion"] == [1, 1]


def test_failed_and_unreadable_replies_are_never_no_fallacy(scored):
    assert scored.failed == {"unreadable": 1, "request": 1}
    assert scored.passages == 10
    assert scored.flawed + scored.sound == 8


def test_sound_passages_wrongly_flagged(scored):
    assert (scored.sound, scored.sound_flagged) == (3, 1)
    assert (scored.suspicious, scored.suspicious_flagged) == (2, 1)
    assert scored.false_alarm_names == {"Bandwagon": 1}
    assert (scored.dropped, scored.dropped_all) == (1, 1)


def test_confidence_bands_count_flags_on_every_passage(scored):
    assert scored.bands["0.90 to 1.00"] == [1, 3]  # right, wrong name, false alarm
    assert scored.bands["0.80 to 0.89"] == [1, 2]
    assert scored.bands["0.50 to 0.69"] == [1, 1]
    assert scored.bands["below 0.50"] == [0, 0]
    assert [band(c) for c in (1, 0.9, 0.899, 0.89, 0.7, 0.5, 0.0)] == [
        "0.90 to 1.00", "0.90 to 1.00", "0.90 to 1.00", "0.80 to 0.89", "0.70 to 0.79", "0.50 to 0.69", "below 0.50"]


def test_report_gives_counts_beside_percentages(scored):
    text = report(scored)
    assert "| Fallacies found, with a right name | 3 of 5 (60%) |" in text
    assert "| Sound passages wrongly flagged | 1 of 3 (33%) |" in text
    assert "| Not scored: the reply was unreadable | 1 of 10 (10%) |" in text
    assert "| below 0.50 | none to count |" in text
    assert not re.search(r"(?<!\()\b\d+%", text)  # never a percentage without its counts


def test_a_cut_off_reply_is_scored_and_counted():
    p = Passage("p", "Everyone buys it, so it works.", ["Bandwagon"])
    s = score([p], {"p": runner.check(ScriptedLLM(Reply(reply(flag("Bandwagon", "Everyone buys it")), cut_off=True)), p)})
    assert (s.found, s.cut_off) == (1, 1)


# ---- The runner ----

HEAD = {"provider": "fake", "model": "m", "set": "own", "version": "1", "date": "2026-12-24"}
TWO = [Passage("a", "Everyone buys it."), Passage("b", "The shop opens at nine.")]


def test_a_stopped_run_goes_on_and_retries_failed_requests(tmp_path):
    path = tmp_path / "out" / "r.jsonl"
    runner.run(ScriptedLLM(lambda p: NoAnswer("busy") if "nine" in p else "[]"), TWO, path, HEAD)
    assert runner.read(path)[1]["b"]["failed"] == "request"
    llm = ScriptedLLM("not an answer")
    runner.run(llm, TWO, path, {**HEAD, "date": "2027-01-01"})
    head, results = runner.read(path)
    assert len(llm.prompts) == 1
    assert (results["a"]["failed"], results["b"]["failed"], results["b"]["reply"]) == (None, "unreadable", "not an answer")
    assert head == HEAD
    with pytest.raises(SystemExit, match="another run"):
        runner.run(llm, TWO, path, {**HEAD, "model": "other"})


def test_a_dead_service_stops_the_run(tmp_path):
    llm = ScriptedLLM(ConnectionRefusedError("refused"))
    with pytest.raises(SystemExit, match="3 failed requests"):
        runner.run(llm, own_passages(), tmp_path / "r.jsonl", HEAD)
    assert len(llm.prompts) == 3


def test_one_command_for_any_provider(tmp_path, monkeypatch, capsys):
    asked = []
    monkeypatch.setattr(runner, "build_llm", lambda provider, cfg: asked.append((provider, cfg["model"])) or ScriptedLLM("[]"))
    out = tmp_path / "r.jsonl"
    runner.main(["--llm", "anthropic", "--sample", "4", "--out", str(out)])
    runner.main(["--llm", "ollama", "--model", "x:1b", "--sample", "2", "--out", str(tmp_path / "s.jsonl")])
    assert asked == [("anthropic", "claude-haiku-4-5-20251001"), ("ollama", "x:1b")]
    first = capsys.readouterr().out
    assert "| Sound passages wrongly flagged | 0 of 2 (0%) |" in first
    runner.main(["--score", str(out)])
    assert len(asked) == 2
    assert capsys.readouterr().out == first[:first.index("ollama")]
