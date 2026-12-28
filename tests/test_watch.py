"""--watch: the page that plays the recording, and the server behind it. Fake speech and replies only.

What the script does in a browser isn't run here; docs/evaluations/video-page.md says how it was checked.
"""
import base64
import hashlib
import http.client
import json
import re
import shutil
import subprocess
import threading

import pytest

from fallacy_detector import cli, watch_server
from fallacy_detector.core.transcript import Cue, Transcript
from fallacy_detector.core import watch
from fallacy_detector.core.watch import SCRIPT, build_watch_page, content_policy, video_id
from fallacy_detector.watch_server import WatchServer, byte_range
from tests.test_output import HEARD, LLM, WATCH, Audio, entry, run  # noqa: F401 (run is a fixture)

EVIL = "</script><img src=x onerror=alert(1)>\"'"
FLAG = {"fallacy": "Straw Man", "confidence": 0.9, "quote": "ban all cars", "speakers": [], "reason": "No.",
        "start": 754.2, "link": f"{WATCH}&t=754s", "span": [4, 16]}
DATA = {"complete": True, "source": WATCH, "video_url": WATCH, "date": "2026-12-24 10:00", "model": "m", "flags": [FLAG],
        "transcript": [{"start": 754.2, "text": "Yes ban all cars."}, {"start": 770.0, "text": "Fine."}]}


# --- the page ---

def test_youtube_page():
    page = build_watch_page(DATA)
    assert '<li id="flag-1" data-start="754.2" data-until="770.0" data-name="Straw Man">' in page
    assert f'<a class="jump" href="{WATCH}&amp;t=754s" target="_blank" rel="noopener">1. Straw Man at 12:34</a>' in page
    assert 'data-video="dQw4w9WgXcQ"' in page and "https://www.youtube.com/t/terms" in page and "https://www.google.com/policies/privacy" in page
    assert "model’s judgement" in page and "<video" not in page and "Incomplete" not in page


def test_nothing_is_loaded_from_youtube_before_the_button():
    page = build_watch_page(DATA).replace(SCRIPT, "")
    assert not re.search(r"<(script|iframe|img|link)[^>]*(src|href)=", page)


def test_local_page():
    page = build_watch_page({**DATA, "video_url": None, "source": "a & b.mp3"}, media="/x/recording")
    assert '<video id="media" controls preload="metadata" aria-label="a &amp; b.mp3" data-src="/x/recording">' in page and "<h1 dir=\"auto\">a &amp; b.mp3</h1>" in page
    assert '<button class="jump" type="button">1. Straw Man at 12:34</button>' in page
    assert "youtube" not in page.replace(SCRIPT, "").lower()


def test_a_flag_is_shown_long_enough_and_one_without_a_time_does_not_jump():
    flags = [{**FLAG, "start": 769.0}, {k: v for k, v in FLAG.items() if k not in ("start", "link")}]
    page = build_watch_page({**DATA, "flags": flags})
    assert 'data-start="769.0" data-until="774.0"' in page
    assert '<li id="flag-2">\n<h3>2. Straw Man</h3>' in page and 'data-flag="flag-2"' not in page


def test_everything_is_escaped():
    flag = {**FLAG, "fallacy": EVIL, "quote": EVIL, "reason": EVIL, "speakers": [EVIL], "link": "javascript:alert(1)"}
    page = build_watch_page({**DATA, "title": EVIL, "model": EVIL, "complete": False, "errors": [EVIL], "flags": [flag],
                             "speakers": [{"name": EVIL, "flags": 1, "words": 2}]})
    assert "<img" not in page and "javascript:" not in page and page.count("</script>") == 1


def test_a_failed_part_is_on_the_page():
    page = build_watch_page({**DATA, "complete": False, "errors": ["not transcribed: 0:20 to 0:44"]})
    assert "Incomplete: part of this was not checked." in page and "0:20 to 0:44" in page


def test_no_flags_and_nothing_to_play():
    page = build_watch_page({"complete": True, "source": "x", "transcript": [{"text": "a"}]})
    assert "No fallacies found." in page and "can’t be played here" in page and 'id="flags"' in page


def test_the_timeline_names_each_mark_in_order_of_time_with_one_tab_stop():
    flags = [{**FLAG, "start": 90.0, "fallacy": "Red Herring"}, {k: v for k, v in FLAG.items() if k != "start"}, {**FLAG, "start": 5.0}]
    page = build_watch_page({**DATA, "flags": flags})
    timeline = re.search(r'<div id="timeline".*?</div>', page, re.S)[0]
    assert re.findall(r'tabindex="(-?\d)" aria-label="([^"]*)"', timeline) == [("0", "3. Straw Man at 0:05"), ("-1", "1. Red Herring at 1:30")]
    assert 'role="toolbar" aria-label="Timeline' in timeline and '<span id="playhead" aria-hidden="true">' in timeline
    assert "toolbar" not in build_watch_page({**DATA, "flags": []}).replace(SCRIPT, "").split("</style>")[1]


def test_playing_past_a_flag_is_read_out_only_if_asked():
    page = build_watch_page(DATA).split("</style>")[1]
    assert "if (!over || !over.checked) return;" in SCRIPT and 'type="checkbox">' in page  # not ticked
    assert re.findall(r'<(\w+) id="(\w+)"[^>]*(?:role="(?:status|alert)"|aria-live)', page) == [("p", "said"), ("div", "message")]
    assert '<p id="now" class="soft">' in page


def test_a_printed_page_keeps_the_names_of_the_flags():
    style = build_watch_page(DATA).split("</style>")[0]
    assert style.rindex(".jump { display: none; }") < style.rindex(".flags .jump, .flags li[aria-current] .jump { display: inline;")


def test_the_policy_lets_only_this_script_run():
    page = build_watch_page(DATA)
    inline = re.search(r"<script>(.*)</script>", page, re.S)[1]
    digest = base64.b64encode(hashlib.sha256(inline.encode()).digest()).decode()
    assert f"script-src 'sha256-{digest}' https://www.youtube.com;" in content_policy(True)
    assert "youtube" not in content_policy(False) and "media-src 'self'" in content_policy(False)
    assert "innerHTML" not in SCRIPT


def test_a_flag_can_come_up_over_a_local_video_but_only_under_youtubes_player():
    local = build_watch_page({**DATA, "video_url": None}, media="/x/recording").replace(SCRIPT, "")
    youtube = build_watch_page(DATA).replace(SCRIPT, "")
    assert "Show each flag over the video at its time" in local and "Show each flag under the player at its time" in youtube
    assert "YouTube doesn’t allow anything over its player" in youtube and "YouTube" not in local
    for page in (local, youtube):
        assert '<input id="over" type="checkbox">' in page, "off until it is asked for"
        assert '<div id="pop" class="empty" hidden>' in page
        assert '<p id="said" class="unseen" role="status"></p>' in page and 'aria-label="Dismiss this flag"' in page
        assert '<li id="flag-1"' in page, "the list is still there"
        assert "on-picture" not in page.split("</style>")[1], "only the script puts it over a picture, once it knows there is one"
    assert SCRIPT.count("on-picture") == 1 and SCRIPT.index("if (media)") < SCRIPT.index("on-picture") < SCRIPT.index("if (load) {\n    // YouTube")


def test_no_choice_without_a_player_or_a_time():
    untimed = {k: v for k, v in FLAG.items() if k != "start"}
    for page in (build_watch_page({**DATA, "video_url": None}), build_watch_page({**DATA, "flags": [untimed]}), build_watch_page({**DATA, "flags": []})):
        assert 'id="over"' not in page and 'id="pop"' not in page


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
@pytest.mark.parametrize("starts, expected", [
    ([], []),
    ([10], [(10, 10, 18)]),
    ([30, 10], [(10, 10, 18), (30, 30, 38)]),  # in order of time, whatever the list's order
    ([10, 15], [(10, 10, 15), (15, 15, 23)]),  # the next one takes over
    ([10, 10, 11], [(10, 10, 14), (10, 14, 18), (11, 18, 26)]),  # close together: each gets its four seconds
    ([0], [(0, 0, 8)])])
def test_when_each_flag_is_up(starts, expected):
    code = watch.TURNS + "console.log(JSON.stringify(turns(JSON.parse(process.argv[1]).map((start) => ({ start }))).map((t) => [t.flag.start, t.from, t.to])))"
    out = subprocess.run(["node", "-e", code, "--", json.dumps(starts)], capture_output=True, text=True, encoding="utf-8", check=True).stdout
    assert [tuple(t) for t in json.loads(out)] == expected


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_the_flag_that_is_up_at_a_time():
    code = watch.TURNS + "const t = turns([{ start: 10 }, { start: 12 }]); console.log(JSON.stringify([9.9, 10, 13.9, 14, 21.9, 22].map((s) => { const u = turnAt(t, s); return u && u.flag.start; })))"
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, encoding="utf-8", check=True).stdout
    assert json.loads(out) == [None, 10, 10, 12, 12, None]


@pytest.mark.parametrize("url, expected", [(WATCH, "dQw4w9WgXcQ"), (None, None), ("https://example.org/", None)])
def test_video_id(url, expected):
    assert video_id(url) == expected


# --- the server ---

@pytest.fixture
def served(tmp_path):
    path = tmp_path / "a talk.mp3"
    path.write_bytes(bytes(range(100)))
    server = WatchServer(lambda media: f"page {media}", "default-src 'none'", str(path))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def ask(where, method="GET", **headers):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        connection.request(method, where, headers=headers)
        reply = connection.getresponse()
        body = reply.read()
        connection.close()
        return reply.status, body, reply.headers
    yield server, ask, path
    server.shutdown()
    server.server_close()


def test_serves_the_page_and_the_recording_only(served):
    server, ask, _ = served
    assert server.server_address[0] == "127.0.0.1"
    status, body, headers = ask(server.home)
    assert (status, body) == (200, f"page {server.media}".encode())
    assert headers["Content-Security-Policy"] == "default-src 'none'" and headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    status, body, headers = ask(server.media)
    assert (status, body, headers["Content-Type"]) == (200, bytes(range(100)), "audio/mpeg")
    for where in ("/", "/recording", f"{server.home}a%20talk.mp3", f"{server.home}../../etc/passwd", f"{server.media}?x"):
        assert ask(where)[0] == 404
    assert ask(server.home, "POST")[0] == 501


def test_refuses_another_sites_name(served):
    server, ask, _ = served
    assert ask(server.media, Host="evil.test")[:2] == (403, b"")


def test_parts_of_the_recording(served):
    server, ask, path = served
    status, body, headers = ask(server.media, Range="bytes=10-19")
    assert (status, body, headers["Content-Range"]) == (206, bytes(range(10, 20)), "bytes 10-19/100")
    assert ask(server.media, "HEAD", Range="bytes=0-")[:2] == (206, b"")
    status, _, headers = ask(server.media, Range="bytes=100-")
    assert (status, headers["Content-Range"]) == (416, "bytes */100")
    path.unlink()
    assert ask(server.media)[0] == 404


@pytest.mark.parametrize("header, expected", [
    (None, (0, 100)), ("bytes=0-", (0, 100)), ("bytes=5-5", (5, 6)), ("bytes=90-500", (90, 100)), ("bytes=-10", (90, 100)),
    ("bytes=-500", (0, 100)), ("bytes=-", None), ("bytes=-0", None), ("bytes=9-3", None), ("lines=1-2", None), ("bytes=0-1,4-5", None)])
def test_byte_range(header, expected):
    assert byte_range(header, 100) == expected


def test_stops_with_ctrl_c(served, monkeypatch, capsys):
    server = WatchServer(lambda media: "", "")

    def stop():
        raise KeyboardInterrupt
    monkeypatch.setattr(server, "serve_forever", stop)
    monkeypatch.setattr(watch_server.webbrowser, "open", lambda url: False)
    watch_server.serve(server)
    err = capsys.readouterr().err
    assert server.url in err and "No browser opened" in err and "Stopped." in err and server.socket.fileno() == -1


# --- the command ---

@pytest.fixture
def shown(monkeypatch):
    """The servers --watch would have started."""
    servers = []
    monkeypatch.setattr(watch_server, "serve", lambda server: (servers.append(server), server.server_close()))
    return servers


def test_watch_a_file(run, shown, tmp_path):  # noqa: F811
    (tmp_path / "debate.mp3").write_bytes(b"x")
    status, out, _ = run(LLM(entry("So you want to ban all cars")), "--source", "file", "--file", "debate.mp3", "--watch", "--format", "json",
                         "--html", "r.html", audio=Audio(HEARD))
    [server] = shown
    page = server.html.decode()
    assert status == 0 and len(json.loads(out)["flags"]) == 1 and (tmp_path / "r.html").exists()
    assert server.media_path == str(tmp_path / "debate.mp3") and server.media in page and "Straw Man at 0:" in page
    assert "youtube" not in server.policy


def test_watch_youtube_with_a_failed_part(run, shown, monkeypatch):  # noqa: F811
    transcript = Transcript("ban all cars", [Cue(3.0, "ban all cars")], WATCH, "A <title>")
    monkeypatch.setattr(cli, "read_youtube_captions", lambda url: transcript)
    status, _, _ = run(LLM(reply=RuntimeError("no")), "--source", "youtube", "--url", WATCH, "--watch", text="")
    page = shown[0].html.decode()
    assert status == 1 and "Incomplete" in page and "A &lt;title&gt;" in page and shown[0].media is None and "youtube.com" in shown[0].policy


@pytest.mark.parametrize("args, message", [
    (["--source", "text", "--file", "x.txt"], "needs a recording"), (["--source", "mic"], "needs a recording"),
    (["--source", "file", "--file", "gone.mp3"], "no such file"), (["--source", "youtube", "--url", WATCH, "--realtime"], "--realtime")])
def test_watch_is_refused_before_anything_is_paid_for(run, shown, args, message):  # noqa: F811
    llm = LLM(reply=AssertionError("asked"))
    status, _, err = run(llm, *args, "--watch", text="")
    assert status == 1 and message in err and not shown
