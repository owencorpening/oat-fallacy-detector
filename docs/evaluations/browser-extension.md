# A browser extension

Checked 2026-12-25. Research only: no extension was built, and no paid key was used.

**Recommendation: later, and take "on the way" off the web page now.** Three ways would cost us nothing. But two depend on small models, and the one we could test isn't good enough. The third makes each user pay for their own key. Measure the accuracy first ([#30](https://github.com/owencorpening/oat-fallacy-detector/issues/30)).

If one is wanted sooner, start with a right-click that opens our web page with the text already in it. It needs no new model, key or server.

## What the others do

| | [BetweenArguments](https://chromewebstore.google.com/detail/betweenarguments/jjbagcdcffjecdilhopbjjnhdkohidno) | [Parallax](https://chromewebstore.google.com/detail/parallax/nlabbfjnjgfjkdofpgefkpblnmomeanl) | [Logic Lens](https://chromewebstore.google.com/detail/logic-lens-beta/eanejgdkpopkodmfccjfnmppjicokdkh) |
|---|---|---|---|
| Version | 0.1.0, December 5, 2026 | 1.6, May 13, 2026 | 1.2.3.99, December 4, 2026 |
| Users and ratings | No user count, no ratings | 130 users, 4.8 from 16 | 221 users, 4.9 from 7 |
| How you use it | Select text and right-click, or pick a paragraph. A card appears beside it | Click the icon or right-click. Highlights in the page and a sidebar | Works as you browse, with source ratings and page changes |
| YouTube | Not in the extension's listing | Yes, from the transcript, with timestamps | Yes, "live fact check" |
| Price | Free for short texts; paid plans for longer ones | 3 scans a month free, 30 for $3.99 a month, unlimited for $8.99 | [15 a day and 100 a month free](https://thelogiclens.com/faq/); paid plans above that |
| Permissions | The tab you click in, menus, storage. **All sites only if you turn on an extra** | Runs on **every page**; also YouTube, its own server and an analytics service | Runs on **every page**, and reads your tabs |
| Data it says it handles | Sign-in details, page content | Personal details, messages, web history, activity, page content | Web history, page content |
| Where the text goes | Its server | Its server | Its server, from the address in its manifest |

Permissions come from each extension's own `manifest.json`, downloaded from the store. The rest is from the store pages.

None has many users. A new one from us would be the fourth or later in a small field.

## Who could pay for the model

100 users, 20 checks each a month, is 2,000 checks. A check of about 500 words is roughly 1,550 tokens in and 250 out, estimated from our prompt's length. That is $0.003 on Claude Haiku 4.5, at [$1 and $5 per million tokens](https://platform.claude.com/docs/en/about-claude/pricing).

| Way | Cost to us | Cost to users | What they must set up | Where the text goes |
|---|---|---|---|---|
| **1. Their own API key** | $0 | About $0.06 a month each | An Anthropic Console account, prepaid credit, a key pasted into the extension | Anthropic |
| **2. Ollama** | $0 | $0, and a fairly strong computer | Install Ollama, download 2 GB or more, **change a setting and restart it** | Stays on their computer |
| **3. Chrome's built-in model** | $0 | $0 | Nothing, if the computer qualifies: [22 GB free, and over 4 GB of video memory or 16 GB of RAM](https://developer.chrome.com/docs/ai/prompt-api). Chrome downloads the model once | [Stays on their computer](https://developer.chrome.com/docs/ai/prompt-api) |
| **4. Our Worker, at today's limit** | Up to $3 a month, already capped | $0 | Nothing | Our Worker, then Anthropic. We don't store it |

- **1:** Anthropic advises [caution with keys in other people's tools](https://support.claude.com/en/articles/9767949-api-key-best-practices-keeping-your-keys-safe-and-secure), and its SDK [turns browser use off by default](https://platform.claude.com/docs/en/api/sdks/typescript). Few people who want a right-click have a key.
- **3:** in Chrome since version 138 for extensions. Not on phones, Firefox or Safari; [a preview in Edge](https://learn.microsoft.com/en-us/microsoft-edge/web-platform/prompt-api). It can be held to a [fixed answer format](https://developer.chrome.com/docs/ai/structured-output-for-prompt-api).
- **4:** 2,000 checks would cost about $5.60. The $3 cap covers about 1,070 a month and the $0.25 daily cap about 89 a day, **shared with the web page**. After that everyone gets the "paste this prompt" fallback. On Claude Haiku 5.5, a tenth of the price, 2,000 checks would be about $0.56. Its flags haven't been tested.

## How good each would be

| Model | Used by | Fallacies found | Sound passages wrongly flagged |
|---|---|---|---|
| Claude Haiku 4.5 | 1 and 4 | **Not measured** | **Not measured** |
| llama3.2, 3B | 2 | 20 of 30 | **20 of 30** |
| llama3.2, 1B | 2, on a weak computer | 2 of 22 | **7 of 25** |
| Gemini Nano | 3 | **Not measured** | **Not measured** |

The 1B run is new (2026-12-25, about 21 s a passage). It flags less that is sound, but only because it finds almost nothing: 20 of its 21 flags say Straw Man, and 13 of 60 replies couldn't be read, so they aren't scored. [All its numbers](../accuracy.md#llama32-1b-on-our-own-passages).

- Gemini Nano is Google's small on-device model. I'd expect trouble like the other small ones, but that is a guess: measure it before promising anything.
- A larger local model may do better. `llama3:8b` is installed here, but this computer had about 3 GB of memory free and the model is 4.7 GB, so I didn't run it.
- [BetweenArguments says](https://betweenarguments.com/benchmark) its check left 56 of 57 sound texts alone. It's their own test, but that is the bar.

An extension makes wrong flags worse. On our page people paste an argument they already wonder about. With a right-click they check a friend's comment and may reply with the answer.

## Can an extension reach Ollama?

**Yes, but not until the user changes a setting.** Ollama accepts requests from pages on the same computer and refuses the rest. [Its FAQ](https://docs.ollama.com/faq) says extensions must be added to `OLLAMA_ORIGINS`.

I asked the Ollama on this computer (0.30.10, default settings) as different callers:

| Caller | Answer |
|---|---|
| `chrome-extension://…` | 403, refused |
| `moz-extension://…` | 403, refused |
| `https://example.com` | 403, refused |
| `http://localhost:3000` | 200, allowed |

What the user would do, with our extension's ID:

| System | Steps |
|---|---|
| Linux | `systemctl edit ollama.service`, add `Environment="OLLAMA_ORIGINS=chrome-extension://<our id>"` under `[Service]`, then `systemctl daemon-reload` and `systemctl restart ollama` |
| macOS | `launchctl setenv OLLAMA_ORIGINS "chrome-extension://<our id>"`, then restart Ollama |
| Windows | Quit Ollama, add `OLLAMA_ORIGINS` to your account's environment variables, start it again |

The FAQ also shows `chrome-extension://*`. Don't recommend it: any extension could then use their Ollama.

The extension also needs permission for `http://localhost:11434`. **Not settled:** since version 142, Chrome [asks before a site may reach the user's own computer](https://developer.chrome.com/blog/local-network-access). I found no official word on whether an extension with that permission is exempt, so try it first.

## The smallest useful version

### A. Right-click opens our page (about a day)

Select text, right-click, **Check for fallacies**. Our web page opens with the text filled in, and the person presses Analyze.

- **Cost:** nothing new. It uses the page's limit and its fallback, and the Worker doesn't change.
- **Permission:** the menu only. It can't read any page; Chrome hands it the selected text.
- **Work:** about 30 lines, plus a change to the page so it takes text from the part of the address after `#`, which browsers don't send to the server.
- **Even smaller:** a bookmarklet does the same with no store, but some sites block them.

### B. Flags in a side panel (about a week)

The same right-click, with the flags, quotes and reasons in Chrome's side panel. The user picks Chrome's own model, Ollama or a key.

**Shared with today's code:** all of `worker/src/analyze.js`. It has no dependencies, and holds the ten fallacies, the prompt, splitting long text, reading the reply and finding each quote. The Python version follows the same rules, so a third copy would have to stay in step: import the file, don't copy it.

**New:** the manifest, menu, panel and settings; one small connection for each model; a privacy page; the store listing. Chrome's model [doesn't run in web workers](https://developer.chrome.com/docs/ai/prompt-api), so the call belongs in the panel.

**Left out:** YouTube captions, highlights in the page, automatic checks. The page promises YouTube captions, the hardest part: it needs access to YouTube's pages and breaks when they change.

**Owen's part, for A or B:** the store upload and its privacy answers.

## Recommendation

1. **Now:** change the web page's words.
2. **Next:** the accuracy run for Claude Haiku 4.5 (#30), and Haiku 5.5 with it, since the price decides what the Worker can carry.
3. **Then A**, if the numbers are good.
4. **B only if people use A**, and Chrome's model passes the same 60 passages.

**What would change the answer:** a small model that leaves at least 27 of the 30 sound passages alone, or users asking for it.

### The words for the web page

Today:

> A Chrome extension that flags fallacies in YouTube captions is on the way.

Instead:

> There's no browser extension yet. For a YouTube video, use the [command-line tool](https://pypi.org/project/fallacy-detector/), which takes a link, or paste the transcript here.

**A separate job, in oat-tools:** the footer of `tools/site/static/tools/fallacy-detector/index.html`.

## What was tried and what was only read

**Tried:** the 1B model on our 60 passages, and Ollama's answers above. **Read:** store pages, three manifests, Chrome's, Ollama's and Anthropic's documentation. No extension was installed, and Chrome's model wasn't tried.
