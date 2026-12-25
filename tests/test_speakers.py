"""Who said it: names in transcripts, flags by speaker, and the summary. Fake replies only."""
import json
from pathlib import Path

import pytest

from fallacy_detector.adapters.llm.base import NoAnswer, Reply
from fallacy_detector.core.classifier import build_batch_prompt
from fallacy_detector.core.report import build_report
from fallacy_detector.core.transcript import parse_transcript
from tests.test_output import HEARD, JSON, LLM, Audio, entry, run  # noqa: F401 (run is a fixture)
from tests.transcript_samples import NAMED, UNNAMED

DEBATE = """ANN: We should slow the ferries near the marina.
BOB: So you want to ban all ferries.
It is that simple.
ANN: I said slow them.
BOB: Everyone knows the docks were falling apart.
"""


def said(text, captions=False):
    """[(name, the words)] of a transcript, in order."""
    from fallacy_detector.core.speakers import speech
    transcript = parse_transcript(text if isinstance(text, bytes) else text.encode(), captions=captions)
    parts = speech(transcript.voices, len(transcript.text))
    return [(name, " ".join(transcript.text[a:b].split())) for a, b, name in parts if transcript.text[a:b].strip()]


def names(text, captions=False):
    return {name for name, _ in said(text, captions) if name}


def srt(*cues):
    return "\n".join(f"{n}\n00:00:{n:02},000 --> 00:00:{n:02},900\n{cue}\n" for n, cue in enumerate(cues, 1))


# --- the model is sent the same text as before ---------------------------------

BEFORE = json.loads((Path(__file__).parent / "data" / "transcript_text.json").read_text(encoding="utf-8"))
SAMPLES = {**{f"unnamed-{k}": v for k, v in UNNAMED.items()}, **{f"named-{k}": v for k, v in NAMED.items()}}


@pytest.mark.parametrize("sample", SAMPLES)
def test_the_text_sent_to_the_model_is_unchanged(sample, tmp_path, monkeypatch, capsys):
    """BEFORE was written by the code from before speakers were read."""
    from fallacy_detector.core.pipeline import Pipeline
    sent = []

    class Listening(LLM):
        def ask(self, prompt):
            sent.append(prompt)
            return Reply("[]")
    transcript = parse_transcript(SAMPLES[sample])
    Pipeline(llm=Listening()).run_text(transcript)
    assert sent == [build_batch_prompt(BEFORE[sample]["text"], 0, len(BEFORE[sample]["text"]))]
    assert [cue.start for cue in transcript.cues] == BEFORE[sample]["starts"]


@pytest.mark.parametrize("sample", UNNAMED)
def test_no_names_in_the_unnamed(sample):
    assert parse_transcript(UNNAMED[sample]).voices == []


# --- names that are clear --------------------------------------------------------

def test_lines():
    assert said(DEBATE) == [
        ("ANN", "We should slow the ferries near the marina."), ("BOB", "So you want to ban all ferries. It is that simple."),
        ("ANN", "I said slow them."), ("BOB", "Everyone knows the docks were falling apart.")]


@pytest.mark.parametrize("a, b, expected", [
    ("Ann Smith", "Dr. J. van der Berg", None), ("SEN. O'NEIL", "MODERATOR", None), ("Speaker 1", "Speaker 2", None),
    ("SPEAKER_00", "SPEAKER_01", None), ("José Núñez", "Łukasz", None), ("Анна", "Борис", None), ("Will", "Mark", None), ("THE COURT", "MR. FIX", None),
    ("**Ann:**", "**Bob:**", {"Ann", "Bob"}), ("[00:01:02] Ann", "[00:01:09] Bob", {"Ann", "Bob"}), ("Ann (via Zoom)", "Bob [00:12]", {"Ann", "Bob"}),
    ("00:12 Ann", "00:15 Bob", {"Ann", "Bob"}), (">> ANN", ">> BOB", {"ANN", "BOB"}),
])
def test_forms_of_a_name(a, b, expected):
    lines = [f"{who if who.endswith(':**') else who + ':'} I will mark this down." for who in (a, b, a, b)]
    assert names("\n".join(lines)) == (expected or {a, b})


def test_name_on_its_own_line_and_long_speeches():
    text = "Ann:\nOne.\nTwo.\n\nBob:\nThree.\n\nANN:\nFour.\n\nBob:\nFive.\n"
    assert said(text) == [("Ann", "One. Two."), ("Bob", "Three."), ("Ann", "Four."), ("Bob", "Five.")]


def test_voice_tags():
    assert said(NAMED["tags"]) == [("Ann", "Hello there."), ("Bob O'Hara", "Hi"), (None, "[laughs]"), ("Ann", "Yes."), (None, "Who said this?")]


def test_a_tag_holds_for_its_own_cue_and_beats_lines():
    vtt = "WEBVTT\n\n00:01.000 --> 00:02.000\n<v Ann>I told\nBOB: stop.\n\n00:02.000 --> 00:03.000\nAnd then?\n"
    assert said(vtt) == [("Ann", "I told BOB: stop."), (None, "And then?")]


def test_rolling_captions_with_tags():
    vtt = ("WEBVTT\n\n00:01.000 --> 00:02.000\n<v Ann>one\n\n00:02.000 --> 00:03.000\n<v Ann>one\n<v Bob>two\n\n"
           "00:03.000 --> 00:04.000\n<v Bob>two\n<v Ann>three\n")
    assert said(vtt) == [("Ann", "one"), ("Bob", "two"), ("Ann", "three")]


def test_srt_lines_and_a_dash_for_someone_new():
    text = srt("ANN: Hello", "again.", "BOB: Hi.", "- Who is there?", "Nobody.", "ANN: Me.", "BOB: Oh.")
    assert said(text) == [("ANN", "Hello again."), ("BOB", "Hi."), (None, "- Who is there? Nobody."), ("ANN", "Me."), ("BOB", "Oh.")]


# --- when it isn't clear, nobody -------------------------------------------------

@pytest.mark.parametrize("text", [
    "Note: this is a draft.\nNote: this is the end.\nWarning: hot.\nWarning: cold.",
    "10:30: we met.\n10:45: we left.\n10:30 again.\n10:45: again.",
    "Q: Why?\nA: Because.\nQ: Really?\nA: Yes.",
    "Problem: taxes.\nSolution: cut them.\nProblem: roads.\nSolution: build.",
    "Ann: only one name.\nAnd more.\nAnn: here.",
    "Dear Ann: thanks.\nDear Bob: thanks too.",
    "He said: no.\nShe said: yes.\nHe said: no.\nShe said: yes.",
    "https://example.org\nhttps://example.com\nJohn 3:16\nJohn 3:17\nLuke 1:2\nLuke 1:3",
    "Rule: a rule.\nCorner: a corner.\nRule: two.\nCorner: three.",
    "- Texas: wide.\n- Ohio: narrow.\n- Texas: long.\n- Ohio: short.",
    "Texas: wide.\nOhio: narrow.\n" + "And here is a long text about roads.\n" * 12 + "Texas: long.\nOhio: short.",
    "Ann: Hello. Bob: Hi. Ann: Bye. Bob: Bye.",
    "ann: hello\nbob: hi\nann: bye\nbob: bye",
])
def test_not_names(text):
    assert names(text) == set()


def test_an_unclear_label_ends_the_turn_before_it():
    text = DEBATE + "Smith, J (Mayor of Dover): I agree.\nWith both.\nNote: applause.\nANN: Thanks.\n"
    assert said(text)[4:] == [
        (None, "Smith, J (Mayor of Dover): I agree. With both."), (None, "Note: applause."), ("ANN", "Thanks.")]


def test_a_name_heard_once():
    assert said("Ann: One.\nBob: Two.\nAnn: Three.")[1] == ("Bob", "Two.")
    assert said("Ann: One.\nBob: Two.\nMore.\nAnn: Three.")[1] == ("Bob", "Two. More.")
    assert names("Ann: One.\nBob: Two.\nMore.\nNote: Three.\nAnn: Four.") == set()  # not every label is a name
    assert said(DEBATE + "CLERK: Time.\n")[-1] == ("CLERK", "Time.")  # in capitals like the others
    text = DEBATE.replace("ANN", "Ann").replace("BOB", "Bob") + "Dover: a fine town.\n"
    assert said(text)[-1] == (None, "Dover: a fine town.")


def test_a_sentence_with_a_colon_does_not_end_the_turn():
    assert said(DEBATE + "There are three reasons: cost, time and noise.\n")[-1][0] == "BOB"


def test_text_before_the_first_name_is_nobodys():
    assert said("The debate of 5 May\n" + DEBATE)[0] == (None, "The debate of 5 May")


# --- flags -------------------------------------------------------------------------

def test_flags_say_who(run):  # noqa: F811
    llm = LLM(entry("So you want to ban all ferries", why="It twists it."), entry("Everyone knows the docks", "Bandwagon"))
    status, out, err = run(llm, text=DEBATE)
    assert status == 0 and out.splitlines()[:3] == ['[STRAW MAN 0.90] "So you want to ban all ferries"', "  said by: BOB", "  why: It twists it."]
    assert "By speaker:\n  ANN  0 flags in 12 words\n  BOB  2 flags in 18 words\n" in err
    assert "not a score of anyone" in err and "By speaker" not in out

    data = json.loads(run(llm, *JSON, text=DEBATE)[1])
    assert [f["speakers"] for f in data["flags"]] == [["BOB"], ["BOB"]]
    assert data["speakers"] == [{"name": "ANN", "flags": 0, "words": 12}, {"name": "BOB", "flags": 2, "words": 18}]


def test_a_flag_across_two_speakers_is_nobodys_alone(run):  # noqa: F811
    llm = LLM(entry("It is that simple. ANN: I said slow them"))
    status, out, err = run(llm, text=DEBATE)
    assert "  runs across speakers: BOB / ANN\n" in out and "said by" not in out
    assert "ANN  0 flags" in err and "BOB  0 flags" in err and "1 flag across more than one speaker" in err
    data = json.loads(run(llm, *JSON, text=DEBATE)[1])
    assert data["flags"][0]["speakers"] == ["BOB", "ANN"] and [s["flags"] for s in data["speakers"]] == [0, 0]


def test_a_flag_partly_by_someone_unknown_names_nobody(run):  # noqa: F811
    text = DEBATE + "Note: applause for that.\nANN: Fine.\n"
    llm = LLM(entry("the docks were falling apart. Note: applause for that"))
    _, out, err = run(llm, text=text)
    assert "said by" not in out and "across" not in out and "1 flag where it isn't clear who spoke" in err
    assert json.loads(run(llm, *JSON, text=text)[1])["flags"][0]["speakers"] == []


def test_the_same_words_by_two_people(run):  # noqa: F811
    text = "ANN: He is a crook.\nBOB: Everyone does it.\nANN: No.\nBOB: He is a crook.\n"
    data = json.loads(run(LLM(entry("Everyone does it"), entry("He is a crook", "Ad Hominem")), *JSON, text=text)[1])
    assert [f["speakers"] for f in data["flags"]] == [["BOB"], ["BOB"]]


def test_no_names_no_summary(run):  # noqa: F811
    llm = LLM(entry("ban all cars"))
    status, out, err = run(llm, text="You want to ban all cars.")
    assert out == '[STRAW MAN 0.90] "ban all cars"\n' and "speaker" not in err.lower()
    data = json.loads(run(llm, *JSON, text="You want to ban all cars.")[1])
    assert data["speakers"] == [] and data["flags"][0]["speakers"] == []
    line = json.loads(run(LLM(entry("So you want to ban all cars")), "--realtime", *JSON, audio=Audio(HEARD))[1].splitlines()[0])
    assert line["speakers"] == []


def test_an_unfinished_check_says_the_counts_may_be_low(run):  # noqa: F811
    status, _, err = run(LLM(reply=NoAnswer("refused")), text=DEBATE)
    assert status == 1 and "some counts may be too low" in err


def test_the_report_shows_who(run, tmp_path):  # noqa: F811
    run(LLM(entry("So you want to ban all ferries")), "--html", "r.html", text=DEBATE)
    page = (tmp_path / "r.html").read_text(encoding="utf-8")
    assert "Said by <strong>BOB</strong>" in page and '<th scope="row">BOB</th><td>1</td><td>18</td>' in page
    assert "not a score of anyone" in page and "By speaker" not in build_report({"complete": True})
    evil = build_report({"complete": True, "speakers": [{"name": "<img src=x>", "flags": 1, "words": 2}],
                         "flags": [{"fallacy": "X", "quote": "q", "speakers": ["<img src=x>", "B"]}]})
    assert "<img" not in evil and "Runs across speakers:" in evil
