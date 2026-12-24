# Output

Flags go to stdout; progress, warnings and errors go to stderr.

## Text (the default)

```
[STRAW MAN 0.87] "so you're saying we should just ban everything"
  at 12:34  https://www.youtube.com/watch?v=VIDEO_ID&t=754s
  why: Turns a call for tighter rules into a call for a total ban.
```

The `[NAME 0.87] "quote"` line always comes first and always has this form, so
`grep '^\['` gives one line per flag. The indented lines are there only when the
time or the reason is known.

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
      "reason": "Turns a call for tighter rules into a call for a total ban.",
      "start": 754.0,
      "link": "https://www.youtube.com/watch?v=VIDEO_ID&t=754s"
    }
  ],
  "warnings": [],
  "errors": []
}
```

- **`complete`** is `false` if any part of the transcript wasn't checked. `errors` says which, and the exit status isn't 0. Check it before you treat an empty `flags` as a clean result.
- **`warnings`** lists what was checked but may be missing something, such as a reply that was cut off.
- **`start`** is in seconds. `reason`, `start` and `link` are left out when they aren't known.
- If the command can't start (a missing key or file), stdout is empty, the message is on stderr and the exit status isn't 0.

With `--realtime` there is one object per line, written as it happens:

```json
{"type": "flag", "fallacy": "Straw Man", "confidence": 0.87, "quote": "...", "reason": "...", "start": 45.0}
{"type": "error", "message": "HTTP 500 from ...", "start": 60.0}
{"type": "end", "complete": false}
```

An `error` line is a chunk that wasn't checked. The last line is always `end`; if
there isn't one, the run was killed. Lines can be slightly out of order, because
chunks are checked side by side.

## How exact the times are

| Source | `start` is |
| ------ | ---------- |
| `.srt`, `.vtt`, YouTube captions | the start of the caption the quote begins in |
| Audio file, YouTube audio | the start of the phrase the quote begins in, as Whisper timed it, usually a few seconds long. With `--realtime`, the start of the audio chunk, so up to `chunk_seconds` early (15 seconds by default) |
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
