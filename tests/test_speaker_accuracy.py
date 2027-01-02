"""The scoring of accuracy.speakers, on made-up turns. No audio, and sherpa-onnx isn't needed."""
from accuracy.speaker_recordings import ami_phrases, plan, to_vtt
from accuracy.speakers import Phrase, Turn, best_names, cut, give_truth, name_whole, naming, read_phrases, score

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


def words(text, start=0.0):
    """One second for each word."""
    return [Phrase(start + i, start + i + 1, w) for i, w in enumerate(text.split())]


def test_a_phrase_is_cut_where_the_voice_changes():
    turns = [Turn(0, 3.2, 7), Turn(3.2, 6, 3), Turn(8, 10, 3)]
    assert cut([words("a b c d e f"), words("g h", 8)], turns) == [
        (Phrase(0, 3, "a b c"), 7), (Phrase(3, 6, "d e f"), 3), (Phrase(8, 10, "g h"), 3)]


def test_a_word_with_two_voices_is_nobodys_and_one_with_none_goes_with_its_neighbour():
    turns = [Turn(1, 4, 0), Turn(2.9, 5, 1), Turn(7, 8, 1)]
    # a: silence before the first voice. d: both. f and g: silence after voice 1.
    assert cut([words("a b c d e f g h")], turns) == [
        (Phrase(0, 3, "a b c"), 0), (Phrase(3, 4, "d"), None), (Phrase(4, 8, "e f g h"), 1)]
    assert cut([words("a b")], []) == [(Phrase(0, 2, "a b"), None)]


def test_cutting_finds_both_people_where_a_whole_phrase_has_one_name():
    named = [Phrase(0, 6, SAID, "Ann"), Phrase(6, 12, SAID, "Bob")]
    turns = [Turn(0, 6, 1), Turn(6, 12, 0)]
    said = words(f"{SAID} {SAID}")
    whole = naming(name_whole([Phrase(0, 12, f"{SAID} {SAID}")], turns), named)
    assert (whole["named"], whole["shared"], whole["single"], whole["words"]) == (1, 1, 0, 12)
    assert naming(cut([said], turns), named) == {"named": 2, "shared": 0, "empty": 0, "single": 2, "right": 2, "words": 12}


def test_short_pieces_and_nobodys_are_not_counted_as_named():
    named = [Phrase(0, 20, SAID, "Ann")]
    pieces = [(Phrase(0, 6, SAID), 0), (Phrase(6, 8, "too short"), 0), (Phrase(8, 14, SAID), None), (Phrase(30, 36, SAID), 0)]
    assert naming(pieces, named) == {"named": 2, "shared": 0, "empty": 1, "single": 1, "right": 1, "words": 12}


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
