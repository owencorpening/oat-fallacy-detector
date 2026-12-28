"""One batch result as a page that plays the recording with the flags beside it (--watch).

build_watch_page takes the data core/report.py takes, plus "title", the video's own.
The page needs watch_server.py: YouTube's player refuses a page opened as a file.

YouTube's rules, which this page has to keep: nothing in front of the player or changed
in it (so a flag comes up over a local video, but under YouTube's player), at least 200 x 200 pixels, its terms linked, and no player before the viewer
agrees. Sources and dates: docs/evaluations/video-page.md.
"""
import base64
import hashlib
from html import escape
from importlib import resources
from urllib.parse import parse_qs, urlsplit

from fallacy_detector.core.fallacies import clock
from fallacy_detector.core.report import _CSS, PROJECT_URL, _speakers, _status, _text

_FILES = resources.files("fallacy_detector.core")
TURNS = _FILES.joinpath("watch_turns.js").read_text(encoding="utf-8")
SCRIPT = TURNS + _FILES.joinpath("watch.js").read_text(encoding="utf-8")

# A flag stays highlighted until the caption after it, but at least this long, so it can be seen.
_LEAST_SECONDS = 5.0

# One Tab stop for all the marks: the arrow keys go from flag to flag (watch.js).
TOOLBAR = ' role="toolbar" aria-label="Timeline: arrow keys go from flag to flag, Enter plays from there"'

_PAGE_CSS = """
body { max-width: 80rem; padding-top: 1.25rem; }
h1 { font-size: 1.4rem; margin-bottom: .5rem; }
[hidden] { display: none !important; }
#stage { aspect-ratio: 16 / 9; min-height: 200px; width: 100%; background: #000; }
#stage.sound { aspect-ratio: auto; min-height: 0; background: none; }
#stage.sound video { height: 3.5rem; }
#stage video, #stage iframe { display: block; width: 100%; height: 100%; border: 0; }
#ask { height: 100%; display: flex; flex-direction: column; justify-content: center; align-items: center; gap: .75rem;
  padding: 1rem; text-align: center; background: var(--page); border: 1px solid var(--line); font-size: .9rem; }
#ask p { margin: 0; max-width: 32rem; }
button { font: inherit; color: inherit; }
#load { background: var(--link); color: var(--page); border: 0; border-radius: 6px; padding: .6rem 1.1rem; font-weight: 600; cursor: pointer; }
#load:disabled { opacity: .6; cursor: default; }
#timeline { position: relative; height: 2rem; margin: .75rem 0 .25rem; cursor: pointer; }
#timeline::before { content: ""; position: absolute; inset: .85rem 0; background: var(--line); border-radius: 2px; }
#timeline > * { position: absolute; top: .3rem; bottom: .3rem; width: 4px; margin-left: -2px; background: var(--edge); border-radius: 2px; }
#timeline button { border: 0; padding: 0; cursor: pointer; }
#timeline button.on { top: 0; bottom: 0; width: 8px; margin-left: -4px; }
#timeline #playhead { top: .1rem; bottom: .1rem; width: 2px; margin-left: -1px; background: var(--ink); }
.still #timeline { cursor: default; }
.still #playhead { display: none; }
#now { min-height: 1.6em; margin: 0; }
#frame { position: relative; }
.choice { display: inline-flex; gap: .5rem; align-items: baseline; padding: .35rem 0; cursor: pointer; }
#pop { display: flex; gap: .5rem; align-items: flex-start; justify-content: space-between; margin-top: .5rem; min-height: 5.5rem; padding: .5rem .5rem .5rem .75rem;
  background: var(--mark); color: var(--ink); border-left: 4px solid var(--edge); font-size: .9rem; line-height: 1.35; }
#pop.empty { visibility: hidden; }
#pop p { margin: 0; overflow: hidden; overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
#popname { font-weight: 700; }
#close { flex: none; min-width: 2rem; min-height: 2rem; padding: 0 .5rem; background: var(--page); color: var(--ink); border: 1px solid var(--edge); border-radius: 6px; cursor: pointer; }
/* Over a picture: the top part only, as the player's controls are at the bottom, and clicks go through to it. */
#pop.on-picture { position: absolute; top: 0; left: 0; right: 0; margin: 0; min-height: 0; max-height: calc(50% - 1.75rem); overflow: hidden; pointer-events: none; }
#pop.on-picture #close { pointer-events: auto; }
.unseen { position: absolute; width: 1px; height: 1px; margin: 0; overflow: hidden; clip-path: inset(50%); }
#message { margin-top: .75rem; }
#message:empty { padding: 0; border: 0; margin: 0; }
.flags li { padding: .9rem .75rem; border-left: 4px solid transparent; }
body:not(.still) .flags li[data-start]:not([aria-current]):hover { background: color-mix(in srgb, var(--mark) 25%, transparent); }
.flags li[aria-current] { background: var(--mark); border-left-color: var(--edge); }
.flags li[aria-current] .soft { color: inherit; }
.jump { background: none; border: 0; padding: .25rem 0; margin: 0; font-weight: 700; text-align: left; color: var(--link);
  text-decoration: underline; cursor: pointer; }
.flags li[aria-current] .jump { color: inherit; }
button.jump:disabled { color: inherit; text-decoration: none; cursor: default; }
@media (min-width: 60rem) {
  .side { display: grid; grid-template-columns: minmax(0, 3fr) minmax(20rem, 2fr); gap: 2rem; align-items: start; }
  .side h2 { margin-top: 0; }
  #flags { max-height: calc(100vh - 9rem); min-height: 20rem; overflow-y: auto; }
  #player { position: sticky; top: 1rem; }
}
@media (max-width: 59.99rem) and (min-height: 36rem) {
  html { scroll-padding-top: calc(min(56.25vw, 45vh) + 7rem); }
  #stage { max-height: max(200px, 45vh); }
  #player { position: sticky; top: 0; z-index: 1; background: var(--page); padding-bottom: .5rem; }
}
@media (forced-colors: active) { #timeline::before { background: GrayText; } #timeline button { background: ButtonText; } #timeline #playhead { background: Highlight; } }
@media print {
  .side { display: block; }
  #stage, #pop, .choice, #timeline, #now, #message { display: none; }
  #player { position: static; }
  #flags { max-height: none; min-height: 0; overflow: visible; }
  .flags li, .flags li[aria-current] { padding-left: 0; border-left: 0; background: none; }
  .flags .jump, .flags li[aria-current] .jump { display: inline; color: inherit; text-decoration: none; }
}
"""


# The flag that comes up by itself. #said is for screen readers: it must be on the page before its text is.
_POP = """<div id="pop" class="empty" hidden><div><p id="popname"></p><p id="popquote" dir="auto"></p></div>
<button id="close" type="button" aria-label="Dismiss this flag">✕</button></div>
<p id="said" class="unseen" role="status"></p>
"""


def video_id(video_url: str | None) -> str | None:
    """The id in the watch address transport/youtube.py makes."""
    if not video_url:
        return None
    return (parse_qs(urlsplit(video_url).query).get("v") or [None])[0]


def content_policy(youtube: bool) -> str:
    """What the page may load: its own script and recording, and YouTube's player only for a YouTube video."""
    own = "'sha256-" + base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode() + "'"
    return "; ".join([
        "default-src 'none'", "style-src 'unsafe-inline'", "base-uri 'none'", "form-action 'none'", "frame-ancestors 'none'",
        *([f"script-src {own} https://www.youtube.com", "frame-src https://www.youtube-nocookie.com https://www.youtube.com"]
          if youtube else [f"script-src {own}", "media-src 'self'"])])


def build_watch_page(data: dict, media: str | None = None) -> str:
    """The page. media is the local recording's address on this server; without it, the YouTube video is used.

    All text in data is escaped.
    """
    flags = data.get("flags") or []
    segments = data.get("transcript") or []
    video = None if media else video_id(data.get("video_url"))
    title = data.get("title") or data.get("source") or "Recording"
    timed = [(number, flag) for number, flag in enumerate(flags, 1) if flag.get("start") is not None]
    times = [s["start"] for s in segments if s.get("start") is not None]
    length = max([1.0, *times, *(flag["start"] for _, flag in timed)]) + _LEAST_SECONDS  # until the player knows better
    marks = "".join(f'<button type="button" data-flag="flag-{number}" tabindex="{-1 if place else 0}" aria-label="{name}" title="{name}"></button>'
                    for place, (number, flag) in enumerate(sorted(timed, key=lambda one: one[1]["start"]))
                    for name in [f'{number}. {_text(flag.get("fallacy"))} at {clock(flag["start"])}'])
    found = "".join(_flag(number, flag, _until(flag, segments), bool(video)) for number, flag in enumerate(flags, 1))
    facts = " · ".join(f"{name} {_text(data[key])}" for name, key in (("Checked", "date"), ("Model:", "model")) if data.get(key))
    origin = (f'<p class="soft">Video from YouTube: <a href="{escape(data["video_url"])}" target="_blank" rel="noopener">'
              f'{_text(data["video_url"])}</a></p>' if video else "")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_text(title)}: flags</title>
<style>{_CSS}{_PAGE_CSS}</style>
</head>
<body>
<header>
<h1 dir="auto">{_text(title)}</h1>
<p class="soft">{facts}</p>
{_status(data, len(flags))}
</header>
<main class="side">
<div id="player">
<div id="frame">
{_stage(media, video, title)}
{_POP if timed and (media or video) else ""}</div>
<div id="message" class="note" role="status" tabindex="-1"></div>
<div id="timeline" data-length="{length}"{TOOLBAR if timed else ""}>{marks}<span id="playhead" aria-hidden="true"></span></div>
<p id="now" class="soft"></p>
{_choice(bool(media)) if timed and (media or video) else ""}{origin}
</div>
<div>
<h2>Flags</h2>
<p class="soft">Each flag is a language model’s judgement and can be wrong. Listen to the passage before you rely on it.</p>
{f'<ol id="flags" class="flags" role="list">{chr(10)}{found}</ol>' if found else '<div id="flags"></div>'}
{_speakers(data)}
</div>
</main>
<footer>Made with <a href="{PROJECT_URL}" target="_blank" rel="noopener">Fallacy Detector</a>. This page is served from your computer and closes with the command.</footer>
<script>{SCRIPT}</script>
</body>
</html>
"""


def _choice(local: bool) -> str:
    where = "over the video" if local else "under the player"
    why = "" if local else '<p class="soft">YouTube doesn’t allow anything over its player.</p>\n'
    return f'<label class="choice"><input id="over" type="checkbox"> <span id="where">Show each flag {where} at its time</span></label>\n{why}'


def _stage(media: str | None, video: str | None, title: str) -> str:
    if media:
        return f'<div id="stage"><video id="media" controls preload="metadata" aria-label="{_text(title)}" data-src="{escape(media)}"></video></div>'
    if video:
        return f"""<div id="stage"><div id="youtube"></div><div id="ask">
<button id="load" type="button" data-video="{escape(video)}">Load the YouTube player</button>
<p>This contacts YouTube, which sees your address and what you play. By loading it you agree to the
<a href="https://www.youtube.com/t/terms" target="_blank" rel="noopener">YouTube Terms of Service</a>;
<a href="https://www.google.com/policies/privacy" target="_blank" rel="noopener">Google’s Privacy Policy</a> applies.
This page itself collects nothing.</p>
</div></div>"""
    return '<div id="stage" hidden></div>\n<div class="note">This recording can’t be played here. The flags are below.</div>'


def _flag(number: int, flag: dict, until: float | None, youtube: bool) -> str:
    name = f'{number}. {_text(flag.get("fallacy"))}'
    place = ""
    if flag.get("start") is not None:
        start = float(flag["start"])
        label = f"{name} at {clock(start)}"
        link = str(flag.get("link") or "")
        name = (f'<a class="jump" href="{escape(link)}" target="_blank" rel="noopener">{label}</a>'
                if youtube and link.startswith("https://") else f'<button class="jump" type="button">{label}</button>')
        end = max(until or 0.0, start + _LEAST_SECONDS)
        place = f' data-start="{start}" data-until="{end}" data-name="{_text(flag.get("fallacy"))}"'
    speakers = flag.get("speakers") or []
    said = f'<p>{"Said by" if len(speakers) == 1 else "Runs across speakers:"} <strong>{_text(" / ".join(speakers))}</strong></p>\n' if speakers else ""
    reason = f"<p>{_text(flag['reason'])}</p>\n" if flag.get("reason") else ""
    return (f'<li id="flag-{number}"{place}>\n<h3>{name}</h3>\n<blockquote dir="auto">“{_text(flag.get("quote"))}”</blockquote>\n'
            f'{said}{reason}<p class="soft">confidence {float(flag.get("confidence") or 0):.2f}</p>\n</li>\n')


def _until(flag: dict, segments: list[dict]) -> float | None:
    """When the caption after the quote begins."""
    if not flag.get("span"):
        return None
    at = 0
    for segment in segments:
        if at >= flag["span"][1] and segment.get("start") is not None:
            return segment["start"]
        at += len(segment["text"]) + 1
    return None
