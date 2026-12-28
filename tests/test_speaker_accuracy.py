"""The scoring of accuracy.speakers, on made-up turns. No audio, and sherpa-onnx isn't needed."""
from accuracy.speaker_recordings import ami_phrases, plan, to_vtt
from accuracy.speakers import Phrase, Turn, best_names, give_truth, read_phrases, score

SAID = "one two three four five six"


def test_reads_names_times_and_text():
    vtt = ("WEBVTT\n\nNOTE by hand\n\n1\n00:00:01.500 --> 00:00:03.000\n<v Ann>So &lt;this&gt; is\nit.</v>\n\n"
           "01:00:00,250 --> 01:00:02,000\nBOB: No.\n\n00:05.000 --> 00:06.000\nwho knows\n")
    assert read_phrases(vtt) == [Phrase(1.5, 3, "So <this> is it.", "Ann"), Phrase(3600.25, 3602, "No.", "BOB"), Phrase(5, 6, "who knows", None)]


def test_what_is_written_is_read_back():
    phrases = [Phrase(0.25, 1, "R&D < five", "Person A"), Phrase(3599.999, 3601, "Yes.", "Person B")]
    assert read_phrases(to_vtt(phrases[::-1])) == phrases


def test_each_phrase_goes_to_the_voice_that_talks_most_in_it():
    named = [Phrase(0, 10, SAID, "Ann"), Phrase(10, 20, SAID, "Bob"), Phrase(20, 30, SAID, "Ann"), Phrase(30, 40, SAID, "Bob"), Phrase(50, 55, SAID, "Ann")]
    turns = [Turn(0, 10, 7), Turn(9, 20, 3), Turn(20, 24, 7), Turn(24, 30, 3), Turn(30, 40, 3)]
    result = score(named, turns, named)
    assert result["long"] == {"phrases": 5, "right": 3, "wrong": 1, "nobody": 1, "guess": 3}
    assert (result["voices"], result["people"]) == (2, 2)


def test_short_phrases_and_talking_over_each_other_are_counted_apart():
    named = [Phrase(0, 10, SAID, "Ann"), Phrase(9, 9.5, "Yeah, okay.", "Bob"), Phrase(10, 20, SAID, "Bob"), Phrase(20, 30, SAID, "Ann"), Phrase(29.8, 40, SAID, "Bob")]
    turns = [Turn(0, 10, 0), Turn(10, 20, 1), Turn(20, 30, 0), Turn(30, 40, 1)]
    result = score(named, turns, named)
    assert [(result[g]["right"], result[g]["phrases"]) for g in ("all", "long", "alone", "over")] == [(4, 5), (4, 4), (3, 3), (1, 1)]


def test_one_voice_is_one_person():
    # Greedy would call voice 0 Ann (5 right) and leave voice 1 with nothing.
    heard = [("Ann", 0)] * 5 + [("Bob", 0)] * 4 + [("Ann", 1)] * 4 + [("Cat", 2), ("Ann", None)]
    assert best_names(heard) == {0: "Bob", 1: "Ann", 2: "Cat"}
    assert best_names([("Ann", None)]) == {}
    # One person split into two voices: only one of them is hers.
    assert best_names([("Ann", 0)] * 3 + [("Ann", 1)] * 2) == {0: "Ann"}


def test_no_voices_at_all():
    named = [Phrase(0, 1, SAID, "Ann")]
    assert score(named, [], named)["long"] == {"phrases": 1, "right": 0, "wrong": 0, "nobody": 1, "guess": 1}


def test_whispers_phrases_get_a_name_only_if_one_person_talks_in_them():
    named = [Phrase(0, 10, SAID, "Ann"), Phrase(10, 20, SAID, "Bob")]
    phrases = [Phrase(0, 8, "a"), Phrase(8, 12, "b"), Phrase(9, 20, "c"), Phrase(21, 22, "d")]
    known, shared, empty = give_truth(phrases, named)
    assert [(p.text, p.name) for p in known] == [("a", "Ann"), ("c", "Bob")]
    assert ([p.text for p in shared], empty) == (["b"], 1)


def test_ami_words_become_phrases():
    word = '<w starttime="{}" endtime="{}">{}</w>'
    xml = ("<r>" + word.format(0, 0.4, "So") + word.format(0.4, 0.8, "yes") + '<w starttime="0.8" endtime="0.8" punc="true">.</w>'
           + word.format(0.9, 1.2, "Then") + "<vocalsound/>" + word.format(1.9, 2.2, "stop") + "<w>untimed</w>" + word.format(2.2, 10, "slowly") + "</r>")
    assert ami_phrases(xml, "A") == [Phrase(0, 0.8, "So yes.", "A"), Phrase(0.9, 1.2, "Then", "A"), Phrase(1.9, 2.2, "stop", "A"), Phrase(2.2, 10, "slowly", "A")]


def test_the_plan_takes_turns_overlaps_and_never_repeats_a_clip():
    lengths = {"1": [6.0, 2.0, 7.0, 5.0, 8.0, 6.5] * 5, "2": [5.5, 1.5, 9.0, 4.0, 7.5, 6.0] * 5}
    placed = plan(lengths, 2)
    assert placed == plan(lengths, 2)
    assert len({(r, c) for r, c, _ in placed}) == len(placed)
    ends = [(at, at + lengths[r][c], r) for r, c, at in placed]
    overlaps = [min(b[1], a[1]) - b[0] for a in ends for b in ends if a[2] < b[2] and b[0] < a[1] and a[0] < b[1]]
    assert len(overlaps) > 3
    assert not [1 for a in ends for b in ends if a is not b and a[2] == b[2] and a[0] < b[1] and b[0] < a[1]]  # nobody talks over themselves
