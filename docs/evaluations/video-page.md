# Playing the video with the flags beside it

Checked 2026-12-24, from YouTube's own pages and in Chrome, signed out.

**The short version:** YouTube's player needs a page served from this computer, and
nothing may be drawn over it. So `--watch` runs a small local server and puts the
flags beside or under the player.

## A file or a server?

YouTube's player must be told which page is asking, in the HTTP Referer header
([required functionality](https://developers.google.com/youtube/terms/required-minimum-functionality), updated 2026-12-03).
A page opened as a file sends none. Tried in Chrome:

- **Opened as a file:** "Video player configuration error", error 153.
- **Served from http://127.0.0.1:** plays, and jumps to a flag.

## YouTube's rules, and what the page does

| Rule | The page |
|---|---|
| No overlays, frames or other elements in front of any part of the player ([required functionality](https://developers.google.com/youtube/terms/required-minimum-functionality)) | Flags are beside or under it, also when they come up by themselves. Only a local video gets them over the picture |
| At least 200 x 200 pixels (same page) | At least 200 pixels high, also on a phone |
| Link YouTube's terms, and have users agree to a privacy policy first ([developer policies](https://developers.google.com/youtube/terms/developer-policies), updated 2026-11-06) | Nothing loads from YouTube until you press a button that says this |
| Look up whether each video is "Made for Kids", and turn off tracking if so (same page) | **Not looked up.** The page always uses YouTube's youtube-nocookie.com player |
| Get audiovisual content only through YouTube's API services (same page) | The page does. The check itself reads captions and audio with yt-dlp, as before |

## What was tried in Chrome

- Made-up flags on generated MP4 and MP3 files: highlighting, clicking, the timeline, the keyboard, 360 pixels wide, dark mode.
- An AC-3 file, which Chrome can't play: a clear message, and the list stays.
- One YouTube video, a video id that doesn't exist, and YouTube's script blocked. The missing video gives error 150, the code YouTube also uses when the owner doesn't allow embedding. A real video with embedding turned off wasn't tried.
- Firefox and Safari weren't tried.

Flags that come up by themselves, 2026-12-27, in Chromium and Firefox without a window:
a made-up MP4 (also 360 pixels wide) and MP3, and a stand-in for YouTube's script, not
the real player. Tried: on and off, dismissing by button and Escape, jumping back,
two flags at once, and keyboard focus. No real screen reader was used. Safari wasn't tried.
