# Web demo Worker

The Fallacy Detector page on owensappliedthinking.com sends the visitor's text to a small Cloudflare Worker
([`worker/`](../worker/)). The Worker asks Claude Haiku on my Anthropic key and sends back the flags. The key lives
only in the Worker. When the free budget is used up, or anything fails, the page hands the visitor a ready-made
prompt to paste into their own Claude or ChatGPT instead, so it never just breaks.

- Worker: `https://fallacy-detector.owencorpening.workers.dev` (deployed 2026-12-03)
- Same 10 fallacies, prompt and answer shape as the CLI and the browser demo ([`worker/src/analyze.js`](../worker/src/analyze.js))
- Routes: `POST /analyze` (from the site only), `GET /stats` (needs the stats token), `GET /health`

A reply the Worker can't read comes back as `unreadable_answer`, never as "no fallacies", and the page says "The check
didn't finish, please try again." The Worker reads replies by the same rules as the CLI (`parse_batch_reply` in
`fallacy_detector/core/classifier.py`); change both together. An unreadable reply still counts at its real cost.

## How the money is capped

Three layers, from tightest to the one that can't fail:

1. **The Worker's own caps:** $0.25 per UTC day and $3 per calendar month. Before each check it holds the worst-case
   cost (every token at list price, rounded up), and refuses the check if that would cross either cap. Afterwards it
   swaps the hold for the real cost. One visitor (IP address) also gets at most 10 checks an hour and 30 a day.
2. **The Console spend limit:** a monthly limit set on Anthropic's side.
3. **Prepaid credit with auto-reload off:** the real bill can't go past what's loaded, whatever the code does.

The Worker's numbers are estimates from token counts, so they normally run slightly high. One rare case runs low: if the
connection drops partway through Claude's answer, the Anthropic SDK (1.17.0 and later) sends that part again, and
Anthropic bills both calls while the Worker counts only the one it receives, so that check is undercounted by one
part's cost (under a cent). The Console spend limit and the prepaid credit still cap the real bill. At the assumed prices
(below) the sample debate costs about $0.004 and a full 30,000-character text about $0.04, so $0.25 a day is roughly
60 sample-sized checks, or 6 full-length ones.

**Price assumptions:** Claude Haiku 4.5 at $1 per million input tokens and $5 per million output tokens, set in
`worker/wrangler.toml` (`PRICE_IN_PER_MTOK`, `PRICE_OUT_PER_MTOK`). They match Anthropic's price
list (https://platform.claude.com/docs/en/about-claude/pricing, checked 2026-12-24); change them if it changes.

## Secrets

Two Worker secrets, never in `wrangler.toml` or this repo. Cloudflare never shows a secret again once it's set; to
change one, set it again.

- `ANTHROPIC_API_KEY`: an Anthropic Console key named `fallacy-detector-demo`.
- `STATS_TOKEN`: a long random password. It unlocks `/stats`, and the Worker also uses it as the secret salt when it
  hashes visitor IPs for the per-visitor limits, so it must be set even if you never check `/stats`. Changing it only
  restarts that day's per-visitor counts; the spending caps are unaffected.

The stats token is kept in the desktop keyring (service `fallacy-detector`, account `stats-token`, label "Fallacy
Detector stats token"), like the stats dashboard's keys, so `fd-stats` can read it and nobody has to copy it around.
To see it: `secret-tool lookup service fallacy-detector account stats-token`, or the Passwords and Keys app.

To replace it (lost, or seen somewhere it shouldn't be), in `worker/`:

```sh
TOKEN=$(openssl rand -hex 24)
printf %s "$TOKEN" | secret-tool store --label="Fallacy Detector stats token" service fallacy-detector account stats-token
printf %s "$TOKEN" | npx wrangler secret put STATS_TOKEN
fd-stats
```

The value goes through stdin both times, so it never shows on screen or in shell history. `fd-stats` should print the
spend figures; `{"error":"not_found"}` means the keyring and the Worker hold different values, so run the four lines
again.

## Watch the spending

```sh
fd-stats
```

`fd-stats` is a shell function in the dotfiles repo (`zshrc`). It reads the token from the keyring and runs:

```sh
curl -s https://fallacy-detector.owencorpening.workers.dev/stats \
  -H "Authorization: Bearer $(secret-tool lookup service fallacy-detector account stats-token)" | jq .
```

It shows today's and this month's estimated spend, how many checks ran, how many were turned away, and whether either
cap is hit. Days are UTC. The counts:

- `today_visitors`: different visitors (IP addresses) who asked for a check. Someone who was refused counts too, so on a
  day when the cap is hit it still shows how many people came. Pressing Analyze again doesn't add to it.
- `today_rate_limited`: checks refused by the per-visitor limits. `today_cap_refused`: checks refused by the daily or
  monthly spending cap. `today_turned_away` is the two together.
- `history`: one entry per day for the last 7 full days and then today, each with `date`, `runs`, `visitors`,
  `rate_limited`, `cap_refused` and `turned_away`. A day nobody came shows zeros. Days before this version was
  deployed are left out, and anything older than 7 days is deleted.

On the day this version is first deployed, checks refused earlier that day are in `turned_away` only, because the old
version didn't record why.

**What is kept about visitors:** a salted hash of the IP address with that day's counts, wiped by the first request after
midnight UTC. The history holds only the numbers above. No text or IP address is stored or logged. Without the right token it answers `{"error":"not_found"}`. Check the Anthropic Console's **Usage** page now
and then too: that's the real bill, and it should sit at or a little under what `/stats` says.

## Changing or stopping it

All from `worker/` (`npm ci` once first):

- **Change a cap:** edit `DAILY_CAP_USD` or `MONTHLY_CAP_USD` in `wrangler.toml`, then `npx wrangler deploy`.
- **Pause the free checks** (the page then always offers the copy-the-prompt mode): set `DAILY_CAP_USD = "0"` and deploy.
- **Emergency stop:** delete the key in the Anthropic Console. Nothing can be charged after that.
- **Another site address:** the Worker answers only pages from `ALLOWED_ORIGINS` (`https://owensappliedthinking.com`).
  If the site is also served from `www.`, add it there (comma-separated) and deploy.
- **Cheaper model:** Claude Haiku 5.5 is listed at $0.10/$0.50 per million tokens (checked 2026-12-24). To try it,
  set `MODEL = "claude-haiku-5-5"`, `PRICE_IN_PER_MTOK = "0.1"`, `PRICE_OUT_PER_MTOK = "0.5"` and deploy, then run the
  sample check below and compare the flags before keeping it. Its flags haven't been tested.

## Tests

```sh
cd worker && npm ci && npm test
```

Tests with Claude stubbed out (no network, no key, no money): chunking, every reply shape, the caps, in-flight holds,
per-visitor limits, hashing, failures, `/stats` and its history, and storage left by the version before. They aren't in CI.

## Setting it up from scratch

Only needed on a new Cloudflare or Anthropic account. Node.js 18 or newer.

1. **Anthropic Console** (https://console.anthropic.com, separate from claude.ai): buy a small prepaid credit with
   auto-reload off; set a monthly spend limit a little above the Worker's cap (for example $5); create a key named
   `fallacy-detector-demo`.
2. **Cloudflare** (free plan): open **Workers & Pages** once so Cloudflare sets up the `*.workers.dev` subdomain.
3. In `worker/`: `npm ci`, `npm test`, `npx wrangler login`, then `npx wrangler deploy`. Deploy prints the Worker URL.
4. Set both secrets: `npx wrangler secret put ANTHROPIC_API_KEY`, then the stats token as above.
5. Check it:
   ```sh
   curl -s https://fallacy-detector.<subdomain>.workers.dev/health
   # {"ok":true,"model":"claude-haiku-4-5"}
   curl -s -X POST https://fallacy-detector.<subdomain>.workers.dev/analyze -H "Origin: https://owensappliedthinking.com" -H "content-type: application/json" -d '{"text":"Ray: Dana does not even own a car, so why should anyone listen to her about traffic? Everybody I talk to is against it, so the whole town is against it."}'
   ```
   Expect `"flags":[...]` with an Ad Hominem and a Hasty Generalization or Bandwagon (costs well under a cent).
   `"reason":"key_problem"` means the key is wrong or the credit hasn't landed. The same command without the Origin
   header must give `{"error":"origin_not_allowed"}`.
6. Point the site page's `WORKER_URL` at the new address.
