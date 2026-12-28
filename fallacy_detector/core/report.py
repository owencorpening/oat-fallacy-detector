"""One batch result as a single HTML page: no scripts, nothing loaded from the network.

build_report takes plain data, the object ``--format json`` writes plus what only a
report shows, so it needs no pipeline and no model:

    source      what was checked: a file name or an address
    date        when, as text
    model       which model gave the flags
    video_url   a YouTube watch address
    title       the video's title (core/watch.py)
    transcript  [{"start": seconds or absent, "text": "..."}], one character apart
    speakers    as in the JSON
    flags       as in the JSON, plus "span": [start, end] in the joined transcript

Everything except ``complete`` may be missing; anything but True there counts as incomplete.
"""
from html import escape
from itertools import pairwise

from fallacy_detector.core.fallacies import clock
from fallacy_detector.core.speakers import summary_lines

PROJECT_URL = "https://github.com/owencorpening/oat-fallacy-detector"

# A paragraph of captions ends at the first sentence end after this many characters, or at the longer limit.
_PARAGRAPH_CHARS = 350
_LONGEST_PARAGRAPH_CHARS = 800

_CSS = """
:root { color-scheme: light dark; --page: #fff; --ink: #1c2126; --soft: #57606a; --line: #d5dade;
  --link: #0b5cad; --mark: #ffe9a8; --edge: #a86500; --bad: #b3261e; --bad-page: #fdeeed; --warn-page: #fff6e0; }
@media (prefers-color-scheme: dark) { :root { --page: #15181b; --ink: #e4e7ea; --soft: #a3acb5; --line: #394047;
  --link: #82b8f5; --mark: #5a4300; --edge: #e5ac45; --bad: #ff9a91; --bad-page: #3a1b19; --warn-page: #33290f; } }
* { box-sizing: border-box; }
body { margin: 0 auto; max-width: 46rem; padding: 2rem 1.25rem 4rem; background: var(--page); color: var(--ink);
  font: 1rem/1.6 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; overflow-wrap: anywhere; }
h1 { font-size: 1.7rem; line-height: 1.25; margin: 0 0 1rem; }
h2 { font-size: 1.25rem; margin: 2.5rem 0 .75rem; }
h3 { font-size: 1.05rem; margin: 0; }
a { color: var(--link); }
p { margin: 0 0 .75rem; }
dl { display: grid; grid-template-columns: max-content 1fr; gap: .2rem 1rem; margin: 0 0 1.25rem; }
dt, .soft { color: var(--soft); }
dd { margin: 0; }
.note { border: 1px solid var(--edge); border-radius: 6px; background: var(--warn-page); padding: .8rem 1rem; margin: 0 0 1rem; }
.note.bad { border: 2px solid var(--bad); background: var(--bad-page); }
.note.bad strong { color: var(--bad); }
.note p, .note ul { margin: .3rem 0 0; }
.note ul { padding-left: 1.2rem; }
.flags { list-style: none; margin: 0; padding: 0; }
.flags li { border-top: 1px solid var(--line); padding: 1rem 0; }
.flags blockquote { margin: .4rem 0; font-size: 1.08rem; }
.flags p { margin: .3rem 0 0; }
table { border-collapse: collapse; margin: 0 0 .75rem; }
th, td { text-align: left; padding: .35rem 1.25rem .35rem 0; border-bottom: 1px solid var(--line); }
td { font-variant-numeric: tabular-nums; }
.transcript p { margin: 0 0 1rem; }
.time { color: var(--soft); font-size: .85rem; font-variant-numeric: tabular-nums; margin-right: .5rem; }
mark { background: var(--mark); color: inherit; border-bottom: 2px solid var(--edge); padding: .05em 0; }
.ref { font-size: .75rem; font-weight: 700; vertical-align: super; line-height: 1; padding: 0 .2em; }
:target { outline: 2px solid var(--link); outline-offset: 3px; }
:focus-visible { outline: 3px solid var(--link); outline-offset: 2px; }
footer { border-top: 1px solid var(--line); margin-top: 2.5rem; padding-top: 1rem; font-size: .9rem; color: var(--soft); }
@media print {
  :root { color-scheme: light; --page: #fff; --ink: #000; --soft: #444; --line: #bbb; --link: #0b4a8a; --mark: #ffe9a8;
    --edge: #a86500; --bad: #b3261e; --bad-page: #fdeeed; --warn-page: #fff6e0; }
  @page { margin: 18mm; }
  body { max-width: none; padding: 0; font-size: 10.5pt; }
  mark, .note { print-color-adjust: exact; -webkit-print-color-adjust: exact; }
  .flags li, .note { break-inside: avoid; }
  h2, h3 { break-after: avoid; }
  p { orphans: 3; widows: 3; }
  .jump { display: none; }
}
"""


def build_report(data: dict) -> str:
    """The page. All text in data is escaped."""
    flags = data.get("flags") or []
    transcript, placed = _transcript(data.get("transcript") or [], flags)
    source = data.get("video_url") or data.get("source")
    facts = [("Source", _address(source) if source else ""), ("Checked", _text(data.get("date"))),
             ("Model", _text(data.get("model")))]
    shown = "".join(f"<dt>{name}</dt><dd>{value}</dd>\n" for name, value in facts if value)
    found = "".join(_flag(number, flag, number in placed) for number, flag in enumerate(flags, 1))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fallacy report{": " + _text(source) if source else ""}</title>
<style>{_CSS}</style>
</head>
<body>
<header>
<h1>Fallacy report</h1>
<dl>
{shown}</dl>
{_status(data, len(flags))}
<p class="soft">Each flag is a language model’s judgement and can be wrong: it may flag a fair argument or miss a real fallacy. Read the passage in context before you rely on it.</p>
</header>
<main>
{f'<h2>Flags</h2>{chr(10)}<ol class="flags" role="list">{chr(10)}{found}</ol>' if found else ""}
{f'<h2>Transcript</h2>{chr(10)}<div class="transcript">{chr(10)}{transcript}</div>' if transcript else ""}
{_speakers(data)}
</main>
<footer>Made with <a href="{PROJECT_URL}" rel="noreferrer">Fallacy Detector</a>.</footer>
</body>
</html>
"""


def _text(value: object) -> str:
    return escape(str(value or ""))


def _address(value: object) -> str:
    """Text, as a link only if it is a web address."""
    text = _text(value)
    return f'<a href="{text}" rel="noreferrer">{text}</a>' if text.startswith(("https://", "http://")) else text


def _status(data: dict, count: int) -> str:
    warnings, errors = data.get("warnings") or [], data.get("errors") or []
    complete = data.get("complete") is True and not errors
    total = f"{count} flag{'' if count == 1 else 's'}"
    boxes = ""
    if not complete:
        boxes += _note("note bad", "Incomplete: part of this was not checked.",
                       f"{total} in what was checked. The rest may hold more.", errors)
    elif count or warnings:
        boxes += f"<p><strong>{total}</strong></p>\n"
    else:
        boxes += "<p><strong>No fallacies found.</strong></p>\n"
    if warnings:
        boxes += _note("note", "Something may be missing.", "", warnings)
    return boxes


def _note(kind: str, title: str, text: str, items: list) -> str:
    text = f"<p>{text}</p>" if text else ""
    items = "<ul>" + "".join(f"<li>{_text(item)}</li>" for item in items) + "</ul>" if items else ""
    return f'<div class="{kind}"><strong>{title}</strong>{text}{items}</div>\n'


def _speakers(data: dict) -> str:
    speakers = data.get("speakers") or []
    flagged = [flag.get("speakers") or [] for flag in data.get("flags") or []]
    notes = summary_lines(speakers, flagged, data.get("complete") is True and not data.get("errors"))[len(speakers):]
    if not speakers:
        return ""
    rows = "".join(f"<tr><th scope=\"row\">{_text(row['name'])}</th><td>{row['flags']}</td><td>{row['words']:,}</td></tr>\n"
                   for row in speakers)
    return (f'<h2>By speaker</h2>\n<table>\n<tr><th scope="col">Speaker</th><th scope="col">Flags</th>'
            f'<th scope="col">Words spoken</th></tr>\n{rows}</table>\n'
            + "".join(f'<p class="soft">{_text(note.strip())}</p>\n' for note in notes))


def _flag(number: int, flag: dict, placed: bool) -> str:
    which = f"flag {number}, {_text(flag.get('fallacy'))}"  # a link on its own says which flag it belongs to
    speakers = flag.get("speakers") or []
    said = ""
    if speakers:
        who = " / ".join(map(str, speakers))
        said = f'<p>{"Said by" if len(speakers) == 1 else "Runs across speakers:"} <strong>{_text(who)}</strong></p>\n'
    about = [f"confidence {float(flag.get('confidence') or 0):.2f}"]
    if flag.get("start") is not None:
        time, link = clock(flag["start"]), str(flag.get("link") or "")
        if link.startswith("https://"):
            time = f'<a href="{escape(link)}" rel="noreferrer" aria-label="{time}: {which}, in the video">{time}</a>'
        about.append(f"at {time}")
    jump = f'<span class="jump"> · <a href="#passage-{number}" aria-label="in the transcript: {which}">in the transcript</a></span>' if placed else ""
    reason = f"<p>{_text(flag['reason'])}</p>\n" if flag.get("reason") else ""
    return (f'<li id="flag-{number}">\n<h3>{number}. {_text(flag.get("fallacy"))}</h3>\n'
            f'<blockquote dir="auto">“{_text(flag.get("quote"))}”</blockquote>\n{said}{reason}'
            f'<p class="soft">{" · ".join(about)}{jump}</p>\n</li>\n')


def _transcript(segments: list[dict], flags: list[dict]) -> tuple[str, set[int]]:
    """The paragraphs with the flagged passages marked, and the numbers of the flags marked in them."""
    text = " ".join(segment["text"] for segment in segments)
    spans = [(number, *flag["span"]) for number, flag in enumerate(flags, 1) if flag.get("span")]
    placed: set[int] = set()
    out = ""
    for start, end, time in _paragraphs(segments):
        inside = [s for s in spans if s[1] < end and s[2] > start]
        cuts = sorted({start, end, *(cut for s in inside for cut in s[1:] if start < cut < end)})
        body = ""
        for a, b in pairwise(cuts):
            for number, first, _ in inside:
                if first == a:
                    placed.add(number)
                    body += (f'<a class="ref" id="passage-{number}" href="#flag-{number}" '
                             f'aria-label="Flag {number}, {_text(flags[number - 1].get("fallacy"))}">{number}</a>')
            piece = escape(text[a:b])
            body += f"<mark>{piece}</mark>" if any(s[1] <= a and b <= s[2] for s in inside) else piece
        label = f'<span class="time">{clock(time)}</span>' if time is not None else ""
        out += f'<p dir="auto">{label}{body}</p>\n'
    return out, placed


def _paragraphs(segments: list[dict]) -> list[tuple[int, int, float | None]]:
    """(start, end, time) of each paragraph: a line of plain text, or a few captions together."""
    found = []
    begins = at = 0
    time = None

    def close(end: int) -> None:
        if end > begins:
            found.append((begins, end, time))

    for segment in segments:
        if at == begins:
            time = segment.get("start")
        lines = segment["text"].split("\n")
        for line in lines[:-1]:
            at += len(line)
            close(at)
            at += 1
            begins, time = at, segment.get("start")
        at += len(lines[-1])
        length = at - begins
        ended = lines[-1].rstrip("\"'”’)]").endswith((".", "?", "!"))
        if length > _LONGEST_PARAGRAPH_CHARS or (length > _PARAGRAPH_CHARS and ended):
            close(at)
            begins = at + 1
        at += 1
    close(at - 1)
    return found
