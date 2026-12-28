"""--html: the page core/report.py builds and the command that writes it. Fake replies only."""
import json
import re
from html.parser import HTMLParser

import pytest

from fallacy_detector.adapters.llm.base import NoAnswer, Reply
from fallacy_detector.core.report import _CSS, build_report
from tests.test_output import HEARD, JSON, LLM, WATCH, WHY, Audio, entry, run  # noqa: F401 (run is a fixture)

HTML = ("--html", "report.html")


class Page(HTMLParser):
    """The tags, the visible text and the marked passages of a page."""

    def __init__(self, page):
        super().__init__()
        self.tags, self.attrs, self.text, self.marks, self._in = [], [], "", [], []
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attrs += attrs
        if tag not in ("meta", "br"):
            self._in.append(tag)
        if tag == "mark":
            self.marks.append("")

    def handle_endtag(self, tag):
        assert self._in.pop() == tag  # well formed

    def handle_data(self, data):
        if "style" not in self._in:
            self.text += data
        if "mark" in self._in:
            self.marks[-1] += data

    def values(self, name):
        return [value for key, value in self.attrs if key == name]


@pytest.fixture
def report(run, tmp_path):  # noqa: F811
    """Run the command with --html; returns (exit status, stdout, stderr, the page)."""
    def go(llm, *args, **kwargs):
        status, out, err = run(llm, *HTML, *args, **kwargs)
        return status, out, err, Page((tmp_path / "report.html").read_text(encoding="utf-8"))
    return go


def flag(quote, text, **extra):
    at = text.index(quote)
    return {"fallacy": "Straw Man", "confidence": 0.9, "quote": quote, "span": [at, at + len(quote)], **extra}


def page_of(text, *flags, **extra):
    return Page(build_report({"complete": True, "transcript": [{"text": text}], "flags": list(flags), **extra}))


# --- what it shows -----------------------------------------------------------

def test_shows_the_flag_and_marks_the_passage(report):
    llm = LLM(entry("So you want to ban all cars", why=WHY))
    llm._model = "some-model"
    status, out, err, page = report(llm, audio=Audio(HEARD, video_url=WATCH))
    assert status == 0 and out.startswith("[STRAW MAN 0.90]") and "Report written to report.html" in err
    for shown in (WATCH, "some-model", "1. Straw Man", "“So you want to ban all cars”", WHY, "confidence 0.90",
                  "at 0:30", "1 flag", "can be wrong", "Hello and welcome."):
        assert shown in page.text
    assert re.search(r"\d{4}-\d\d-\d\d \d\d:\d\d", page.text)
    assert page.marks == ["So you want to ban all cars"]
    assert f"{WATCH}&t=30s" in page.values("href")


def test_no_link_and_no_time_when_unknown(report):
    page = report(LLM(entry("ban all cars")), text="You want to ban all cars.")[3]
    assert "t.txt" in page.text and "at 0:" not in page.text and page.marks == ["ban all cars"]


def test_a_clean_result(report):
    status, _, _, page = report(LLM(), text="Fine.")
    assert status == 0 and "No fallacies found." in page.text and "Incomplete" not in page.text


def test_links_inside_the_page_have_a_target():
    text = "One two. Three four."
    page = page_of(text, flag("One two", text), flag("Three four", text), {"fallacy": "Bandwagon", "quote": "elsewhere"})
    targets = [h[1:] for h in page.values("href") if h.startswith("#")]
    ids = page.values("id")
    assert len(ids) == len(set(ids)) and set(targets) <= set(ids)
    assert "passage-1" in ids and "passage-3" not in ids


def test_overlapping_and_touching_passages():
    text = "All of them lie. Everybody knows it."
    page = page_of(text, flag("All of them lie", text), flag("them lie. Everybody", text), flag("Everybody knows", text))
    assert page.marks == ["All of ", "them lie", ". ", "Everybody", " knows"]
    assert re.sub(r"\d", "", page.text.split("Transcript")[1]).split("Made with")[0].strip() == text


def test_a_passage_across_captions_and_paragraphs():
    segments = [{"text": "x" * 400 + " this is", "start": 0.0}, {"text": "it. " + "y" * 400 + ".", "start": 5.0},
                {"text": "Or nothing. " + "z" * 790, "start": 9.0}, {"text": "The end.", "start": 70.0}]
    text = " ".join(s["text"] for s in segments)
    page = Page(build_report({"complete": True, "transcript": segments, "flags": [flag(f"this is it. {'y' * 400}. Or nothing", text)]}))
    assert "".join(page.marks).startswith("this is it.") and page.marks[-1] == "Or nothing"
    assert page.text.count("1:10") == 1  # a paragraph shows the time it starts
    for segment in segments:
        assert segment["text"][-7:] in page.text


def test_lines_of_plain_text_are_paragraphs():
    text = "Ann: Hello.\n\nBob: Everyone does it.\nAnn: Bye."
    page = page_of(text, flag("Everyone does it", text))
    assert page.marks == ["Everyone does it"] and page.text.count("Bob:") == 1
    assert build_report({"transcript": [{"text": text}]}).count('<p dir="auto">') == 3


def test_works_from_a_saved_json_result(run):  # noqa: F811
    saved = run(LLM(entry("So you want to ban all cars", why=WHY)), *JSON, audio=Audio(HEARD, video_url=WATCH))[1]
    page = Page(build_report(json.loads(saved)))
    assert WHY in page.text and "Transcript" not in page.text and "passage-1" not in page.values("id")


# --- failures never look clean -----------------------------------------------

@pytest.mark.parametrize("reply", ["Sorry, I can't.", NoAnswer("refused"), RuntimeError("connection refused")])
def test_a_failed_check(report, reply):
    status, _, _, page = report(LLM(reply=reply), text="Hello there.")
    assert status == 1 and "Incomplete" in page.text and "No fallacies found" not in page.text
    assert "Hello there." in page.text


def test_one_failed_part_is_named_beside_the_flags_of_the_others(report):
    class Second(LLM):
        def ask(self, prompt):
            if "Beginning" in prompt.split("<<<")[1]:
                return Reply(json.dumps(self.entries))
            raise NoAnswer("HTTP 500")
    text = "Beginning. Ban all cars. " + "Words go here. " * 420 + "\nBye."
    status, _, _, page = report(Second(entry("Ban all cars")), text=text)
    assert status == 1 and "Incomplete" in page.text and "part 2 of 2" in page.text and "HTTP 500" in page.text
    assert page.marks == ["Ban all cars"]


def test_failed_transcription_leaves_an_incomplete_report(report, tmp_path):
    with pytest.raises(OSError):
        report(LLM(), audio=Audio(HEARD, then=OSError("disk")))
    page = Page((tmp_path / "report.html").read_text(encoding="utf-8"))
    assert "Incomplete" in page.text and "disk" in page.text


def test_stopped_check(report):
    status, _, _, page = report(LLM(reply=KeyboardInterrupt()), text="Hello there.")
    assert status == 130 and "Incomplete" in page.text and "stopped before" in page.text


def test_warnings_are_not_a_clean_result(report):
    status, _, _, page = report(LLM(), audio=Audio([""]))
    assert status == 0 and "no speech detected" in page.text and "No fallacies found" not in page.text


@pytest.mark.parametrize("data", [{}, {"complete": False}, {"complete": "yes"}, {"complete": True, "errors": ["x"]}])
def test_anything_but_a_complete_result_is_incomplete(data):
    page = Page(build_report(data))
    assert "Incomplete" in page.text and "No fallacies found" not in page.text


# --- safe to open and to share -----------------------------------------------

EVIL = '<script>alert(1)</script><img src=x onerror="alert(2)">&amp;\'"</p></style>'


def test_everything_is_escaped():
    text = f"Before {EVIL} after"
    page = page_of(text, flag(EVIL, text, reason=EVIL, fallacy=EVIL, link=f'https://x/"{EVIL}', start=1),
                   source=EVIL, model=EVIL, date=EVIL, warnings=[EVIL], errors=[EVIL])
    assert not {"script", "img"} & set(page.tags) and "onerror" not in dict(page.attrs)
    assert page.marks == [EVIL] and page.text.count(EVIL) >= 7


def test_a_transcript_with_html_in_it(report):
    text = f"Well. {EVIL} So you want to ban all cars."
    page = report(LLM(entry("So you want to ban all cars", why=EVIL)), text=text)[3]
    assert "script" not in page.tags and "img" not in page.tags and page.text.count(EVIL) == 2


@pytest.mark.parametrize("address", ["javascript:alert(1)", "data:text/html,x", " https://x"])
def test_only_web_addresses_become_links(address):
    page = page_of("Hi there", flag("Hi there", "Hi there", link=address, start=1), source=address)
    assert address not in page.values("href")


def test_nothing_is_loaded():
    text = "Hi there"
    html = build_report({"complete": True, "transcript": [{"text": text}], "flags": [flag(text, text)], "video_url": WATCH})
    page = Page(html)
    assert not {"script", "link", "img", "iframe", "base", "form"} & set(page.tags) and not page.values("src")
    assert "url(" not in html and "@import" not in html and "default-src 'none'" in html


@pytest.mark.parametrize("args, shown", [
    (("--source", "text", "--file", "/home/someone/private/a.txt"), "a.txt"),
    (("--source", "text", "--file", "-"), "standard input"),
    (("--source", "stream", "--url", "https://me:pw@radio.example:8000/live.mp3?token=abc"), "https://radio.example:8000/live.mp3"),
    (("--source", "mic"), "microphone"),
])
def test_the_source_shows_no_folders_or_secrets(args, shown):
    import argparse

    from fallacy_detector import cli
    parser = argparse.ArgumentParser()
    for name in ("--source", "--file", "--url"):
        parser.add_argument(name)
    assert cli.describe_source(parser.parse_args(args)) == shown


# --- the file ----------------------------------------------------------------

class NeverAsked(LLM):
    def ask(self, prompt):
        raise AssertionError("the model was asked")


def test_does_not_overwrite_unless_forced(run, tmp_path):  # noqa: F811
    (tmp_path / "report.html").write_text("mine")
    status, out, err = run(NeverAsked(), *HTML, text="Fine.")
    assert status == 1 and "--force" in err and (tmp_path / "report.html").read_text() == "mine"
    assert run(LLM(), *HTML, "--force", text="Fine.")[0] == 0
    assert "No fallacies found." in (tmp_path / "report.html").read_text()


@pytest.mark.parametrize("args, message", [
    (("--html", "missing/report.html"), "no such folder"), (("--html", "."), "file name"), (("--html", ""), "file name"),
    (("--html", "t.txt", "--force"), "file being checked"),
])
def test_a_path_that_cannot_work_is_refused_before_the_check(run, args, message):  # noqa: F811
    status, out, err = run(NeverAsked(), *args, text="Fine.")
    assert status == 1 and message in err and not out


def test_realtime_is_refused(run):  # noqa: F811
    status, _, err = run(LLM(), *HTML, "--realtime", audio=Audio(HEARD))
    assert status == 1 and "--realtime" in err


def test_a_failed_write_keeps_the_result_and_exits_1(run, tmp_path):  # noqa: F811
    class Slow(LLM):
        def ask(self, prompt):  # another program makes the file meanwhile
            (tmp_path / "report.html").write_text("theirs")
            return super().ask(prompt)
    status, out, err = run(Slow(entry("Ban all cars")), *HTML, text="Ban all cars.")
    assert status == 1 and out.startswith("[STRAW MAN") and "can't write the report" in err
    assert (tmp_path / "report.html").read_text() == "theirs"


def test_json_is_the_same_with_a_report(run):  # noqa: F811
    llm = LLM(entry("So you want to ban all cars", why=WHY))
    plain = run(llm, *JSON, audio=Audio(HEARD, video_url=WATCH))[1]
    assert run(llm, *JSON, *HTML, audio=Audio(HEARD, video_url=WATCH))[1] == plain


# --- for everyone --------------------------------------------------------------

def test_every_link_says_which_flag_it_is_for():
    text = "You want to ban all cars. Everyone agrees."
    page = page_of(text, flag("ban all cars", text, start=5.0, link=f"{WATCH}&t=5s"), flag("Everyone agrees", text, fallacy="Bandwagon"))
    assert page.values("aria-label") == [
        "0:05: flag 1, Straw Man, in the video", "in the transcript: flag 1, Straw Man", "in the transcript: flag 2, Bandwagon",
        "Flag 1, Straw Man", "Flag 2, Bandwagon"]
    assert page.values("role") == ["list"]  # Safari forgets it is a list without bullets


def contrast(one, two):
    def light(colour):
        colour = "".join(c * 2 for c in colour) if len(colour) == 3 else colour
        parts = [int(colour[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        return sum(w * (p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4) for w, p in zip((0.2126, 0.7152, 0.0722), parts))
    low, high = sorted((light(one), light(two)))
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("theme", [0, 1, 2], ids=["light", "dark", "print"])
def test_text_can_be_read(theme):
    """Every text colour on every background it is used on, in this page and the --watch page."""
    themes = [dict(re.findall(r"--([\w-]+): #(\w+)", block)) for block in re.findall(r":root \{(.*?)\}", _CSS, re.S)]
    assert len(themes) == 3 and all(len(t) == 10 for t in themes)
    colours = themes[theme]
    pairs = [("ink", "page"), ("soft", "page"), ("link", "page"), ("ink", "mark"), ("ink", "warn-page"), ("ink", "bad-page"), ("bad", "bad-page"), ("page", "link")]
    assert {pair: round(contrast(colours[pair[0]], colours[pair[1]]), 1) for pair in pairs if contrast(colours[pair[0]], colours[pair[1]]) < 4.5} == {}
    # Not text: the line beside the flag that is playing, and the marks on the timeline.
    assert contrast(colours["edge"], colours["page"]) >= 3
    assert contrast(colours["edge"], colours["line"]) >= 3 or theme == 2  # the timeline isn't printed
