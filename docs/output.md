# Output

Flags go to stdout; progress, warnings and errors go to stderr.

## Text (the default)

```
[STRAW MAN 0.87] "so you're saying we should just ban everything"
  at 12:34  https://www.youtube.com/watch?v=VIDEO_ID&t=754s
  said by: Ann
  why: Turns a call for tighter rules into a call for a total ban.
```

The `[NAME 0.87] "quote"` line always comes first and always has this form, so
`grep '^\['` gives one line per flag. The indented lines are there only when the
time, the speaker or the reason is known.

## JSON

`--format json` writes one object when the run ends:

```json
{
  "complete": true,
  "flags": [
    {
      "fallacy": "Straw Man",
      "confidence": 0.87,
      "quote": "so you're saying we should just ban everything",
      "speakers": ["Ann"],
      "reason": "Turns a call for tighter rules into a call for a total ban.",
      "start": 754.0,
      "link": "https://www.youtube.com/watch?v=VIDEO_ID&t=754s"
    }
  ],
  "speakers": [
    {"name": "Ann", "flags": 1, "words": 412},
    {"name": "Bob", "flags": 0, "words": 1630}
  ],
  "warnings": [],
  "errors": []
}
```

- **`complete`** is `false` if any part of the transcript wasn't checked. `errors` says which, and the exit status isn't 0. Check it before you treat an empty `flags` as a clean result.
- **`warnings`** lists what was checked but may be missing something, such as a reply that was cut off.
- **`speakers`** says who spoke. In a flag it is empty when that isn't clear, and has two or more names when the quote runs from one speaker into the next. At the top it is the summary described [below](#who-said-it), empty when the transcript names nobody.
- **`start`** is in seconds. `reason`, `start` and `link` are left out when they aren't known.
- If the command can't start (a missing key or file), stdout is empty, the message is on stderr and the exit status isn't 0.

With `--realtime` there is one object per line, written as it happens:

```json
{"type": "flag", "fallacy": "Straw Man", "confidence": 0.87, "quote": "...", "speakers": [], "reason": "...", "start": 45.0}
{"type": "error", "message": "HTTP 500 from ...", "start": 60.0}
{"type": "end", "complete": false}
```

`speakers` is always empty here: audio names nobody.

An `error` line is a chunk that wasn't checked. The last line is always `end`; if
there isn't one, the run was killed. Lines can be slightly out of order, because
chunks are checked side by side.

## Who said it

If the transcript names its speakers, each flag says who was speaking, and a
summary on stderr (in the JSON and the `--html` page too) gives each speaker's flags
and words:

```
By speaker:
  Ann  1 flag in 412 words
  Bob  0 flags in 1,630 words
  A flag is a model's judgement of one passage and can be wrong. These counts are not a score of anyone.
```

Names are read from:

- **WebVTT voice tags** (`<v Ann>`). A tag names the speaker of its own caption only.
- **`NAME:` at the start of lines** in `.txt`, `.srt` and `.vtt`: `ANN:`, `Dr. Smith:`, `Speaker 1:`, `[00:12] Ann:`, `**Ann:**`. At least two names must come back; in a short exchange one is enough, if at least half the lines have a name and every label looks like one. In plain text they must also head at least 30% of the lines, so an article with "The cost:" in it isn't read as a debate.

A wrong name blames the wrong person, so when it isn't clear nobody is named:

- "Note:", "Q:", a time such as 10:30, or a name in the middle of a line isn't a speaker.
- After a label that may or may not be a name, nobody is named until the next clear one.
- A quote that runs across speakers lists them all and counts for none of them. If part of it is by someone unknown, it names nobody.

It can still be fooled, for example by a list that compares "Texas:" and "Ohio:" line
by line. Names never change what the model is sent. Recordings name nobody:
[speaker labels for audio](evaluations/speaker-labels.md) has been measured, not built.

## A page to share

`--html FILE` also writes the result to one HTML file; stdout is the same as without it, as text or JSON.

- **What's in it:** the source, date and model, each flag with its quote, reason, confidence and time (a link for YouTube), and the transcript with each flagged passage marked and numbered.
- **Failures:** if part of the recording or transcript wasn't checked, the page opens with a red "Incomplete" box naming the parts, and the exit status is 1 as usual. Warnings get their own box. A run you stop, or one that fails partway, still writes its page, marked incomplete.
- **Private by design:** no scripts, no fonts or images from the network, no tracking. A file is shown by its name without the folders, and a stream's address without any password or `?` part. The whole transcript is in the page.
- **PDF:** open it in a browser and use Print, Save as PDF.
- **Existing files** are left alone unless you add `--force`. That and a missing folder are checked before the model is asked. If the page can't be written at the end, the flags are still printed and the exit status is 1.
- **Not with `--realtime`**, which has no finished result to write.

The page is built by `build_report` in `fallacy_detector/core/report.py` from plain data. It also takes a saved `--format json` result, but that has no transcript, source, date or model in it, so the page shows only the flags, warnings and errors.

## How exact the times are

| Source | `start` is |
| ------ | ---------- |
| `.srt`, `.vtt`, YouTube captions | the start of the caption the quote begins in |
| Audio file, YouTube audio | the start of the phrase the quote begins in, as Whisper timed it, usually a few seconds long. A speech model that gives no times, such as OpenAI's `gpt-transcribe`: the start of the piece, up to a minute early. With `--realtime`, the start of the audio chunk, so up to `chunk_seconds` early (15 seconds by default) |
| Plain text | left out |
| Microphone, phone, HTTP stream, live YouTube video | left out: there is no recording to look it up in |

A quote that runs over two captions, phrases or chunks gets the earlier time. If the same
words occur more than once, the model is asked to quote enough to tell them
apart and to list flags in order. If it still quotes only the repeated words,
the time is that of the first place after the flag before it, which can be the
wrong one.

Only YouTube flags get a link, and it is the same link whichever form of the
address you gave.

## What reasons cost

An estimate at 4 characters per token, not a measured bill: asking for a reason
adds about 50 input tokens per request, and each flag's answer is about 45 output
tokens longer. At Claude Haiku 4.5's
[list price](https://platform.claude.com/docs/en/about-claude/pricing) ($1 per
million input tokens, $5 per million output, checked 2026-12-24) that is about
half a cent for an hour of speech with 20 flags.

## Watch with the flags

`--watch` works with `--source youtube` and `--source file`, not with `--realtime`.
stdout is the same as without it. After the check it opens a page in your browser and
runs until Ctrl+C; the exit status is still the check's.

- **Local files** are played from where they are, not copied or uploaded. If the browser can't play the format, the page says so and the list still works.
- **YouTube** is contacted only after you press "Load the YouTube player". If the video can't play on other pages, the times in the list open it on YouTube.
- **Private to this computer:** the server listens on 127.0.0.1, under an address nobody can guess, and serves only the page and that one file.
- **Failed parts** are named at the top of the page.
- **Flags over the video:** tick "Show each flag over the video at its time". A flag comes up at the top of the picture for 8 seconds, or at least 4 if others follow closely, so in a burst the later ones come a little late. The ✕ button or Escape dismisses it. A screen reader reads it out, and the list stays as it is. In the player's own full screen the flags don't show.
- **For YouTube and for sound files** the same box shows the flag right under the player. YouTube doesn't allow anything over its player.
- **By keyboard:** Tab goes to the player, the timeline and each flag. On the timeline the arrow keys go from flag to flag, and Enter plays from there. Flags that pass during playback are read out only if you tick the box above. [What was checked](evaluations/video-page.md#keyboard-screen-readers-and-contrast).

Why it needs a server, and YouTube's rules: [evaluations/video-page.md](evaluations/video-page.md).
