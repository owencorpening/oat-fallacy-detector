import pytest

from fallacy_detector.core.transcript import TranscriptError, parse_transcript

SRT = """1
00:00:01,000 --> 00:00:03,500
<i>We should cut</i> the budget,

2
00:01:04,000 --> 00:01:06,000
- or lose
everything.

3
00:01:07,000 --> 00:01:08,000
That's it.
"""

VTT = """WEBVTT
Kind: captions
Language: en

STYLE
::cue { color: red }

NOTE a comment

intro
00:01.000 --> 00:03.500 align:start position:0%
<v Ann>Fish &amp; chips

01:00:04.250 --> 01:00:06.000
are <b>good</b>.
"""

ROLLING = """WEBVTT
Kind: captions
Language: en

00:00:00.080 --> 00:00:02.510 align:start position:0%
 
welcome<00:00:00.400><c> to</c><00:00:00.700><c> the</c>

00:00:02.510 --> 00:00:02.520 align:start position:0%
welcome to the
 

00:00:02.520 --> 00:00:05.000 align:start position:0%
welcome to the
debate<00:00:03.000><c> tonight</c>

00:00:05.000 --> 00:00:05.010 align:start position:0%
debate tonight
 

00:00:05.010 --> 00:00:08.000 align:start position:0%
debate tonight
friends
"""


def test_plain_text_is_kept_as_written():
    result = parse_transcript(b"One line.\r\nAnother line.\n")
    assert result.text == "One line.\nAnother line."
    assert result.cues[0].start is None


def test_plain_text_with_times_is_not_captions():
    text = "Notes.\nThe meeting ran.\n00:00:01,000 --> 00:00:02,000 was odd."
    assert parse_transcript(text.encode()).text == text


@pytest.mark.parametrize("captions", [True, False])
def test_srt(captions):
    result = parse_transcript(SRT.encode(), captions=captions)
    assert result.text == "We should cut the budget, - or lose everything.\nThat's it."
    assert [c.start for c in result.cues] == [1.0, 64.0, 67.0]


def test_srt_with_an_empty_line_inside_a_cue():
    data = b"1\n00:00:01,000 --> 00:00:02,000\nfirst\n\nsecond\n\n2\n00:00:03,000 --> 00:00:04,000\nthird\n"
    assert parse_transcript(data).text == "first second third"


def test_vtt():
    result = parse_transcript(VTT.encode())
    assert result.text == "Ann: Fish & chips are good."
    assert [c.start for c in result.cues] == [1.0, 3604.25]


def test_rolling_captions_appear_once():
    result = parse_transcript(ROLLING.encode())
    assert result.text == "welcome to the debate tonight friends"
    assert [c.start for c in result.cues] == [0.08, 2.52, 5.01]


def test_a_line_said_again_after_a_pause_is_kept():
    data = b"1\n00:00:01,000 --> 00:00:02,000\nNo.\n\n2\n00:00:05,000 --> 00:00:06,000\nNo.\n"
    assert parse_transcript(data).text == "No.\nNo."


def test_unpunctuated_captions_get_line_breaks():
    cues = "\n\n".join(f"00:{i // 60:02}:{i % 60:02}.000 --> 00:{i // 60:02}:{i % 60:02}.500\nword number {i}" for i in range(300))
    text = parse_transcript(f"WEBVTT\n\n{cues}\n".encode()).text
    assert max(map(len, text.split("\n"))) < 1200


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16"])
@pytest.mark.parametrize("source", [SRT, VTT, "Déjà vu."])
def test_byte_order_mark(source, encoding):
    assert parse_transcript(source.encode(encoding)) == parse_transcript(source.encode())


@pytest.mark.parametrize("data, captions", [
    (b"", False), (b" \n\n", False), (b"\xef\xbb\xbf", False), (b"...", False),
    (b"WEBVTT\n", False), (b"just words", True),
    (b"WEBVTT\n\n00:01.000 --> 00:02.000\n[Music]\n", False),
    (b"\xff\xfb\x90\x00\x00", False), (b"RIFF\x00\x00\x00\x00WAVE", False),
])
def test_nothing_to_check_is_an_error(data, captions):
    with pytest.raises(TranscriptError):
        parse_transcript(data, captions=captions)
