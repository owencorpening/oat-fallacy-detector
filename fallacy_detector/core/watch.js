// The page made by core/watch.py: keeps the player, the timeline and the list in step.
// Everything it needs is in data attributes, and it only ever writes text, never HTML.
(() => {
  "use strict";
  const byId = (id) => document.getElementById(id);
  const [bar, head, now, message, stage, list] = ["timeline", "playhead", "now", "message", "stage", "flags"].map(byId);
  const media = byId("media"), load = byId("load");
  const flags = [...document.querySelectorAll("li[data-start]")].map((item) => ({
    item, start: Number(item.dataset.start), until: Number(item.dataset.until), name: item.dataset.name,
    mark: document.querySelector(`#timeline [data-flag="${item.id}"]`),
  }));
  let length = Number(bar.dataset.length);
  let player = null; // { time(), length(), jump(seconds) } once something can play
  let wanted = null; // the flag picked before the player was there
  let current = "";
  // The flag that comes up by itself, if the viewer asks for it. Missing where nothing can play or nothing has a time.
  const [over, pop, close, said] = ["over", "pop", "close", "said"].map(byId);
  const order = turns(flags);
  let up = null, dismissed = null;

  const clock = (seconds) => {
    const s = Math.floor(seconds), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
    const two = (n) => String(n).padStart(2, "0");
    return h ? `${h}:${two(m)}:${two(s % 60)}` : `${m}:${two(s % 60)}`;
  };
  const say = (text) => { message.textContent = text; };

  function placeMarks() {
    for (const { mark, start } of flags) mark.style.left = `${Math.min(100, (100 * start) / length)}%`;
  }

  function showTurn(turn) {
    if (turn === up) return;
    up = turn;
    pop.classList.toggle("empty", !turn);
    const quote = turn ? turn.flag.item.querySelector("blockquote").textContent : "";
    const name = turn ? `${turn.flag.name} at ${clock(turn.flag.start)}` : "";
    byId("popname").textContent = name;
    byId("popquote").textContent = quote;
    said.textContent = turn ? `${name}: ${quote}` : "";
  }

  function popUp(time) {
    if (!over || !over.checked) return;
    const turn = turnAt(order, time);
    if (turn !== dismissed) dismissed = null; // played again later, it comes up again
    // It doesn't go away under someone's finger or keyboard focus.
    if (up && (document.activeElement === close || close.matches(":hover"))) return;
    showTurn(turn === dismissed ? null : turn);
  }

  function dismiss() {
    if (!up) return;
    const focused = document.activeElement === close;
    dismissed = up;
    showTurn(null);
    if (focused) over.focus(); // the button is gone, and focus would be lost with it
  }

  function choose() {
    pop.hidden = !over.checked;
    dismissed = null;
    showTurn(null);
    tick();
  }

  function tick() {
    if (!player) return;
    const time = player.time() || 0, full = player.length();
    popUp(time);
    if (full > 0 && Number.isFinite(full) && full !== length) { length = full; placeMarks(); }
    head.style.left = `${Math.min(100, (100 * time) / length)}%`;
    const playing = flags.filter((f) => f.start <= time && time < f.until);
    const next = flags.filter((f) => f.start > time).sort((a, b) => a.start - b.start)[0];
    now.textContent = playing.length ? `Now: ${playing.map((f) => f.name).join(", ")}`
      : next ? `Next: ${next.name} at ${clock(next.start)}` : flags.length ? "No more flags." : "";
    const ids = playing.map((f) => f.item.id).join(" ");
    if (ids === current) return;
    current = ids;
    for (const f of flags) {
      const on = playing.includes(f);
      if (on) f.item.setAttribute("aria-current", "true"); else f.item.removeAttribute("aria-current");
      f.mark.classList.toggle("on", on);
    }
    // Where the list scrolls by itself, follow along, unless someone is reading in it.
    if (playing.length && list.scrollHeight > list.clientHeight && !list.matches(":hover") && !list.querySelector(":focus-visible")) {
      const box = list.getBoundingClientRect(), it = playing[0].item.getBoundingClientRect();
      if (it.top < box.top || it.bottom > box.bottom) list.scrollTop += it.top - box.top;
    }
  }

  function pick(flag) {
    if (player) {
      player.jump(flag.start);
    } else if (load && !load.disabled) {
      wanted = flag;
      say(`Load the player to start at ${clock(flag.start)}.`);
      load.focus();
    }
  }

  // The player can't be used. The list stays; on YouTube its links open the video at the right time.
  function giveUp(text) {
    player = null;
    // What is hidden or disabled here would take the keyboard focus with it.
    const focused = document.activeElement;
    const lost = stage.contains(focused) || focused.matches("#message, #timeline button, button.jump, #over, #close");
    stage.hidden = true;
    if (over) {
      over.checked = false;
      over.closest("label").hidden = pop.hidden = true;
      showTurn(null);
    }
    document.body.classList.add("still");
    now.textContent = "";
    if (load) load.disabled = true;
    for (const button of document.querySelectorAll("button.jump, #timeline button")) button.disabled = true;
    say(text);
    if (lost) message.focus();
  }

  for (const flag of flags) {
    flag.item.addEventListener("click", (event) => {
      const link = event.target.closest("a, button");
      if (link && !link.classList.contains("jump")) return;
      if (event.ctrlKey || event.metaKey || event.shiftKey) return; // a new tab, or selecting text
      if (!player && !(load && !load.disabled)) return; // the link itself works
      if (!link && String(getSelection())) return;
      event.preventDefault();
      pick(flag);
    });
  }
  // One mark can be reached with Tab. The arrow keys, Home and End go to the others, in order of time.
  const marks = [...bar.querySelectorAll("button")];
  function goTo(mark) {
    for (const other of marks) other.tabIndex = other === mark ? 0 : -1;
    mark.focus();
  }
  bar.addEventListener("keydown", (event) => {
    const at = marks.indexOf(event.target);
    const to = { ArrowRight: at + 1, ArrowDown: at + 1, ArrowLeft: at - 1, ArrowUp: at - 1, Home: 0, End: marks.length - 1 }[event.key];
    if (at < 0 || to === undefined || event.ctrlKey || event.metaKey || event.altKey) return;
    event.preventDefault();
    goTo(marks[Math.min(marks.length - 1, Math.max(0, to))]);
  });
  bar.addEventListener("click", (event) => {
    const own = flags.find((f) => f.mark === event.target);
    if (own) {
      for (const other of marks) other.tabIndex = other === own.mark ? 0 : -1;
      pick(own);
      return;
    }
    const box = bar.getBoundingClientRect(), at = ((event.clientX - box.left) / box.width) * length;
    const near = flags.reduce((a, b) => (a && Math.abs(a.start - at) <= Math.abs(b.start - at) ? a : b), null);
    if (near) pick(near);
  });

  if (media) {
    player = {
      time: () => media.currentTime,
      length: () => media.duration,
      jump: (seconds) => { media.currentTime = seconds; media.play().catch(() => {}); },
    };
    media.addEventListener("loadedmetadata", () => {
      const picture = media.videoWidth > 0;
      stage.classList.toggle("sound", !picture);
      if (!over) return;
      pop.classList.toggle("on-picture", picture);
      byId("where").textContent = `Show each flag ${picture ? "over the video" : "under the player"} at its time`;
    });
    media.addEventListener("error", () => giveUp(media.error && media.error.code === MediaError.MEDIA_ERR_NETWORK
      ? "The recording stopped loading. Is fallacy-detector still running?"
      : "This browser can’t play this file, or the file is no longer there. The flags and their times are still right: open the file in another player to hear them. Most browsers play MP4 (H.264), WebM, MP3 and WAV."));
    media.src = media.dataset.src; // set here, so an error can't come before someone listens
  }

  if (load) {
    // YouTube gives the same code for a video that doesn't exist.
    const blocked = "YouTube won’t play this video here: its owner may not allow that, or it is gone.";
    const why = {
      2: "YouTube doesn’t know this video.",
      5: "YouTube’s player failed.",
      100: "This video was removed or is private.",
      101: blocked,
      150: blocked,
      153: "YouTube refused, because the browser didn’t say which page is asking.",
    };
    const elsewhere = " The times in the list open it on YouTube.";
    load.addEventListener("click", () => {
      say("Loading…");
      message.focus(); // the button is about to go
      load.disabled = true;
      const slow = setTimeout(() => say("YouTube hasn’t answered yet." + elsewhere), 15000);
      const fail = (text) => { clearTimeout(slow); giveUp(text + elsewhere); };
      window.onYouTubeIframeAPIReady = () => {
        byId("ask").hidden = true;
        const video = new YT.Player("youtube", {
          host: "https://www.youtube-nocookie.com",
          videoId: load.dataset.video,
          width: "100%",
          height: "100%",
          playerVars: { playsinline: 1, origin: location.origin },
          events: {
            onReady: () => {
              clearTimeout(slow);
              if (stage.hidden) return; // it failed first
              if (document.activeElement === message) video.getIframe().focus();
              say("");
              player = {
                time: () => video.getCurrentTime(),
                length: () => video.getDuration(),
                jump: (seconds) => { video.seekTo(seconds, true); video.playVideo(); },
              };
              if (wanted) pick(wanted);
            },
            onError: (event) => fail(why[event.data] || `YouTube’s player failed (error ${event.data}).`),
          },
        });
      };
      const script = document.createElement("script");
      script.src = "https://www.youtube.com/iframe_api";
      script.onerror = () => fail("YouTube’s player couldn’t be loaded.");
      document.head.append(script);
    });
  }

  if (over) {
    over.addEventListener("change", choose);
    close.addEventListener("click", dismiss);
    document.addEventListener("keydown", (event) => { if (event.key === "Escape") dismiss(); });
    choose(); // a reload can keep the box ticked
  }
  if (!media && !load) for (const button of document.querySelectorAll("button.jump, #timeline button")) button.disabled = true; // nothing to play
  placeMarks();
  setInterval(tick, 250);
})();
