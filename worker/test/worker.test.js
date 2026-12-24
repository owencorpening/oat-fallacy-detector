// Worker tests with Claude stubbed out: no network, no key, no money. Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { handle, settings, cost, estimatePart } from "../src/index.js";
import { Budget } from "../src/budget.js";
import { chunks, parseReply, buildPrompt, MAX_CHARS } from "../src/analyze.js";

const SAMPLE = `MODERATOR: Tonight's question is whether the city should add a protected bike lane on Main Street.

RAY: So Dana wants to ban cars from downtown and make everyone ride a bicycle to work.

RAY: Dana doesn't even own a car, so why should anyone listen to her about traffic?

RAY: Either we protect our local businesses or we cater to a handful of cyclists. Those are the choices.`;
const ANSWER = [
  { fallacy: "Straw Man", confidence: 0.9, quote: "So Dana wants to ban cars from downtown", why: "Twists her proposal." },
  { fallacy: "Ad Hominem", confidence: 0.85, quote: "Dana doesn't even own a car", why: "Attacks her, not the idea." },
  { fallacy: "false dichotomy", confidence: 0.8, quote: "Either we protect our local businesses or we cater to a handful of cyclists", why: "Only two options." },
  { fallacy: "Made Up", confidence: 0.9, quote: "Tonight's question", why: "x" },
  { fallacy: "Red Herring", confidence: 0.5, quote: "this is not in the text", why: "x" },
];

// In-memory stand-in for Durable Object storage (get/put/delete/list with the same shapes).
class MemStorage {
  constructor() { this.m = new Map(); }
  async get(k) { if (Array.isArray(k)) return new Map(k.filter((x) => this.m.has(x)).map((x) => [x, this.m.get(x)])); return this.m.get(k); }
  async put(k, v) { if (typeof k === "object" && Object.keys(k).length > 128) throw new RangeError("at most 128 keys"); if (typeof k === "object") for (const [a, b] of Object.entries(k)) this.m.set(a, b); else this.m.set(k, v); }
  async delete(k) { if ([].concat(k).length > 128) throw new RangeError("at most 128 keys"); for (const x of [].concat(k)) this.m.delete(x); }
  async list({ prefix }) { return new Map([...this.m].filter(([k]) => k.startsWith(prefix))); }
}
function makeEnv(vars = {}) {
  const obj = new Budget({ storage: new MemStorage() }, {});
  // Requests are handled one at a time, like a Durable Object's input gate.
  let chain = Promise.resolve();
  const stub = { fetch: (url, init) => (chain = chain.then(() => obj.fetch(new Request("https://budget/", init)))) };
  return { obj, env: { ANTHROPIC_API_KEY: "test-key", STATS_TOKEN: "s3cret", BUDGET: { idFromName: () => "id", get: () => stub }, ...vars } };
}
// Fake Anthropic Messages API.
function fakeClaude({ answer = ANSWER, raw, status = 200, usage = { input_tokens: 1500, output_tokens: 400 }, stop = "end_turn", failWhen = null } = {}) {
  const calls = [];
  const fetch = async (url, init) => {
    const body = JSON.parse(init.body);
    calls.push({ url: String(url), body, headers: init.headers });
    if (failWhen && failWhen(body.messages[0].content.split("<<<\n")[1].split("\n>>>")[0])) return new Response(JSON.stringify({ type: "error", error: { type: "overloaded_error", message: "x" } }), { status: 529, headers: { "content-type": "application/json" } });
    if (status !== 200) return new Response(JSON.stringify({ type: "error", error: { type: "authentication_error", message: "x" } }), { status, headers: { "content-type": "application/json" } });
    const text = raw ?? JSON.stringify(answer);
    return new Response(JSON.stringify({ id: "msg_1", type: "message", role: "assistant", model: body.model, content: [{ type: "text", text }], stop_reason: stop, usage }), { status: 200, headers: { "content-type": "application/json" } });
  };
  return { fetch, calls };
}
const ORIGIN = "https://owensappliedthinking.com";
const post = (text, { origin = ORIGIN, ip = "203.0.113.5", body } = {}) =>
  new Request("https://w.example/analyze", { method: "POST", headers: { origin, "content-type": "application/json", "cf-connecting-ip": ip }, body: body ?? JSON.stringify({ text }) });
const at = (iso) => () => new Date(iso);

const LONG = Array.from({ length: 400 }, (_, i) => `Paragraph ${i}: ` + SAMPLE.split("\n\n")[1 + (i % 3)]).join("\n\n").slice(0, MAX_CHARS);

test("chunking: contiguous parts, none over 6,000 characters", () => {
  const long = LONG;
  assert.equal(long.length, MAX_CHARS);
  const cs = chunks(long);
  assert.equal(cs[0].start, 0);
  assert.equal(cs.at(-1).end, long.length);
  cs.forEach((c, i) => { if (i) assert.equal(c.start, cs[i - 1].end); assert.ok(c.end - c.start <= 6000); });
  assert.ok(cs.length >= 5 && cs.length <= 9);
});

// The same reply shapes as tests/test_batch.py, so the Worker and the CLI can't drift apart.
const ONE = JSON.stringify(ANSWER[0]);
const READABLE = [
  ["a clean array", `[${ONE}]`, 1, false],
  ["code fences", "```json\n[" + ONE + "," + ONE + "]\n```", 2, false],
  ["text around a fenced array", "Here you go:\n```\n[" + ONE + "]\n```\nHope that helps.", 1, false],
  ["an object holding the array", `{"fallacies": [${ONE}]}`, 1, false],
  ["one bare entry", ONE, 1, false],
  ["one bare entry with an empty list in it", '{"fallacy": "Red Herring", "tags": []}', 1, false],
  ["cut off after two entries", `[${ONE},${ONE},{"fallacy":"Ad Hom`, 2, true],
  ["fenced and cut off", "```json\n[" + ONE + ',{"fal', 1, true],
  ["cut off, with braces inside a quote", '[{"fallacy":"Red Herring","quote":"a {b} \\"c","why":"} here"},{"fall', 1, true],
  ["an unusable entry beside a good one", `["x", null, ${ONE}]`, 1, false],
  ["an empty array", "[]", 0, false],
  ["a fenced empty array", "```json\n[]\n```", 0, false],
  ["text around an empty array", "No fallacies: []", 0, false],
];
for (const [name, raw, count, partial] of READABLE) {
  test(`reply shape, readable: ${name}`, () => {
    const got = parseReply(raw);
    assert.deepEqual([got.items.length, got.partial], [count, partial]);
  });
}

const UNREADABLE = [
  "", "  \n", null, undefined, "null", "```", "No fallacies here.", "Sorry, I can't.", "[", "[1, 2", '[{"fallacy": "Stra',
  "See note [1].", '["Straw Man"]', '[{"name": "Straw Man"}]', "[null]", "[{}]", '{"error": "overloaded"}',
];
for (const raw of UNREADABLE) {
  test(`reply shape, unreadable: ${JSON.stringify(raw)}`, async () => {
    assert.throws(() => parseReply(raw), { code: "invalid_json" });
    const { env } = makeEnv();
    const r = await handle(post(SAMPLE), env, { fetch: fakeClaude({ raw: raw ?? "" }).fetch, now: at("2026-12-03T17:00:00Z") });
    assert.equal(r.status, 502, "never a clean result");
    assert.deepEqual(await r.json(), { error: "unavailable", reason: "unreadable_answer" });
  });
}

test("analyze: finds the planted flags, sends Haiku the demo prompt, key in header only", async () => {
  const { env } = makeEnv();
  const claude = fakeClaude();
  const r = await handle(post(SAMPLE), env, { fetch: claude.fetch, now: at("2026-12-03T17:00:00Z") });
  assert.equal(r.status, 200);
  assert.equal(r.headers.get("access-control-allow-origin"), ORIGIN);
  const body = await r.json();
  assert.deepEqual(body.flags.map((f) => f.fallacy), ["Straw Man", "Ad Hominem", "False Dichotomy"]);
  for (const f of body.flags) assert.ok(SAMPLE.slice(f.start, f.end).length > 4);
  assert.equal(body.used, undefined, "cost is not sent to the page");
  assert.equal(claude.calls.length, 1);
  assert.equal(claude.calls[0].body.model, "claude-haiku-4-5");
  assert.equal(claude.calls[0].body.max_tokens, 2048);
  assert.ok(claude.calls[0].body.messages[0].content.startsWith("You are a logical fallacy detector."));
  assert.ok(!JSON.stringify(body).includes("test-key"));
});

test("long text: 30,000 characters go out in parts, 3 at a time at most; a failing part is reported", async () => {
  const { env } = makeEnv();
  const long = LONG;
  let inFlight = 0, most = 0;
  const base = fakeClaude({ failWhen: (t) => t.includes("Paragraph 100:") }); // one part keeps failing, retries included
  const fetch = async (u, i) => { inFlight++; most = Math.max(most, inFlight); await new Promise((r) => setTimeout(r, 5)); try { return await base.fetch(u, i); } finally { inFlight--; } };
  const r = await handle(post(long), env, { fetch, now: at("2026-12-03T17:00:00Z") });
  const body = await r.json();
  assert.equal(r.status, 200);
  assert.equal(body.parts, chunks(long).length);
  assert.ok(most <= 3);
  assert.equal(body.failed.length, 1);
  assert.equal(body.failed[0].reason, "busy");
  assert.ok(body.flags.length > 0);
});

test("server-side 30,000-character cap, empty text, bad JSON, wrong origin", async () => {
  const { env } = makeEnv();
  const claude = fakeClaude();
  const d = { fetch: claude.fetch };
  assert.equal((await handle(post("x".repeat(MAX_CHARS + 1)), env, d)).status, 413);
  assert.equal((await handle(post("   "), env, d)).status, 400);
  assert.equal((await handle(post(null, { body: "{nope" }), env, d)).status, 400);
  const bad = await handle(post(SAMPLE, { origin: "https://evil.example" }), env, d);
  assert.equal(bad.status, 403);
  assert.equal(bad.headers.get("access-control-allow-origin"), null);
  assert.equal(claude.calls.length, 0, "nothing reached Claude");
  const pre = await handle(new Request("https://w.example/analyze", { method: "OPTIONS", headers: { origin: ORIGIN } }), env, d);
  assert.equal(pre.status, 204);
  assert.equal(pre.headers.get("access-control-allow-methods"), "POST, OPTIONS");
});

test("daily cap: runs stop once the next one could pass $0.25, and stats show it", async () => {
  const { env } = makeEnv({ VISITOR_RUNS_PER_HOUR: "1000", VISITOR_RUNS_PER_DAY: "1000" });
  const claude = fakeClaude();
  const cfg = settings(env);
  let ok = 0, refusedWith = null;
  for (let i = 0; i < 200 && !refusedWith; i++) {
    const r = await handle(post(SAMPLE), env, { fetch: claude.fetch, now: at("2026-12-03T17:00:00Z") });
    if (r.status === 200) ok++; else refusedWith = (await r.json()).error;
  }
  assert.equal(refusedWith, "daily_limit");
  const perRun = cost(1500, 400, cfg);
  assert.equal(perRun, 3500); // $0.0035 at $1/$5 per million tokens
  assert.ok(ok * perRun <= cfg.dayCap, "never spends past the cap");
  assert.ok((ok + 1) * perRun + estimatePart(buildPrompt(SAMPLE, { start: 0, end: SAMPLE.length }), cfg) > cfg.dayCap - perRun);
  const st = await (await handle(new Request("https://w.example/stats", { headers: { authorization: "Bearer s3cret" } }), env, { now: at("2026-12-03T18:00:00Z") })).json();
  assert.equal(st.today_runs, ok);
  assert.equal(st.today_turned_away, 1);
  assert.equal(st.today_cap_hit, true);
  assert.equal(st.today_spent_usd, (ok * perRun) / 1e6);
  // A new UTC day starts fresh; the month keeps counting.
  const next = await handle(post(SAMPLE), env, { fetch: claude.fetch, now: at("2026-12-04T00:05:00Z") });
  assert.equal(next.status, 200);
  const st2 = await (await handle(new Request("https://w.example/stats", { headers: { authorization: "Bearer s3cret" } }), env, { now: at("2026-12-04T00:06:00Z") })).json();
  assert.equal(st2.today_runs, 1);
  assert.equal(st2.month_runs, ok + 1);
});

test("monthly cap: refused even on a fresh day once the month total is near $3", async () => {
  const { env } = makeEnv({ MONTHLY_CAP_USD: "0.02", VISITOR_RUNS_PER_HOUR: "1000", VISITOR_RUNS_PER_DAY: "1000" });
  const claude = fakeClaude();
  const codes = [];
  for (let d = 1; d <= 6; d++) codes.push((await handle(post(SAMPLE), env, { fetch: claude.fetch, now: at(`2026-12-0${d}T12:00:00Z`) })).status);
  assert.ok(codes.includes(429));
  const r = await handle(post(SAMPLE), env, { fetch: claude.fetch, now: at("2026-12-09T12:00:00Z") });
  assert.equal((await r.json()).error, "monthly_limit");
  const jan = await handle(post(SAMPLE), env, { fetch: claude.fetch, now: at("2027-01-01T00:01:00Z") });
  assert.equal(jan.status, 200, "a new month starts fresh");
});

test("in-flight runs can't overshoot: the worst case is held before calling Claude", async () => {
  const { env } = makeEnv({ DAILY_CAP_USD: "0.05", VISITOR_RUNS_PER_HOUR: "1000", VISITOR_RUNS_PER_DAY: "1000" });
  const slow = fakeClaude({ usage: { input_tokens: 2000, output_tokens: 2048 } }); // each run costs its full estimate-ish
  const fetch = async (u, i) => { await new Promise((r) => setTimeout(r, 20)); return slow.fetch(u, i); };
  const rs = await Promise.all(Array.from({ length: 10 }, (_, i) => handle(post(SAMPLE, { ip: "198.51.100." + i }), env, { fetch, now: at("2026-12-03T17:00:00Z") })));
  const st = await (await handle(new Request("https://w.example/stats", { headers: { authorization: "Bearer s3cret" } }), env, { now: at("2026-12-03T17:01:00Z") })).json();
  assert.ok(rs.some((r) => r.status === 429));
  assert.ok(st.today_spent_usd <= 0.05, `spent ${st.today_spent_usd}`);
});

test("per-visitor limit: 10 an hour, then refused with minutes to wait; another visitor is fine", async () => {
  const { env } = makeEnv();
  const claude = fakeClaude();
  const d = { fetch: claude.fetch, now: at("2026-12-03T17:40:00Z") };
  for (let i = 0; i < 10; i++) assert.equal((await handle(post(SAMPLE), env, d)).status, 200);
  const r = await handle(post(SAMPLE), env, d);
  assert.equal(r.status, 429);
  assert.deepEqual(await r.json(), { error: "visitor_hour", retry_after_minutes: 20 });
  assert.equal((await handle(post(SAMPLE, { ip: "198.51.100.9" }), env, d)).status, 200);
  assert.equal((await handle(post(SAMPLE), env, { ...d, now: at("2026-12-03T18:01:00Z") })).status, 200, "next hour is fine");
});

test("visitors are stored only as hashes, and day data is wiped at midnight UTC", async () => {
  const { env, obj } = makeEnv();
  const claude = fakeClaude();
  await handle(post(SAMPLE, { ip: "203.0.113.77" }), env, { fetch: claude.fetch, now: at("2026-12-03T17:00:00Z") });
  const dump = JSON.stringify([...obj.storage.m]);
  assert.ok(!dump.includes("203.0.113.77"));
  assert.ok(!dump.includes("Dana"), "no transcript text stored");
  await handle(new Request("https://w.example/stats", { headers: { authorization: "Bearer s3cret" } }), env, { now: at("2026-12-04T00:00:01Z") });
  assert.equal([...obj.storage.m.keys()].filter((k) => k.startsWith("v:")).length, 0);
});

test("Claude unavailable or key wrong: 502 so the page shows the copy-the-prompt fallback; the estimate is counted", async () => {
  const { env } = makeEnv();
  const r = await handle(post(SAMPLE), env, { fetch: fakeClaude({ status: 401 }).fetch, now: at("2026-12-03T17:00:00Z") });
  assert.equal(r.status, 502);
  assert.deepEqual(await r.json(), { error: "unavailable", reason: "key_problem" });
  const st = await (await handle(new Request("https://w.example/stats", { headers: { authorization: "Bearer s3cret" } }), env, { now: at("2026-12-03T17:01:00Z") })).json();
  assert.ok(st.today_spent_usd > 0, "an unknown cost is counted at the estimate");
});

test("unreadable answer and cut-off answer", async () => {
  const { env } = makeEnv();
  const junk = await handle(post(SAMPLE), env, { fetch: fakeClaude({ raw: "Sorry, I can't." }).fetch, now: at("2026-12-03T17:00:00Z") });
  assert.equal(junk.status, 502);
  assert.equal((await junk.json()).reason, "unreadable_answer");
  const cut = await handle(post(SAMPLE, { ip: "198.51.100.1" }), env, { fetch: fakeClaude({ raw: JSON.stringify(ANSWER).slice(0, 200), stop: "max_tokens" }).fetch, now: at("2026-12-03T17:00:00Z") });
  const body = await cut.json();
  assert.equal(cut.status, 200);
  assert.deepEqual(body.cut_off, [1]);
  assert.equal(body.flags.length, 1);
});

test("stats need the token; health needs nothing and calls nobody", async () => {
  const { env } = makeEnv();
  assert.equal((await handle(new Request("https://w.example/stats"), env)).status, 404);
  assert.equal((await handle(new Request("https://w.example/stats", { headers: { authorization: "Bearer wrong" } }), env)).status, 404);
  const h = await handle(new Request("https://w.example/health"), env);
  assert.deepEqual(await h.json(), { ok: true, model: "claude-haiku-4-5" });
});

// --- counts for /stats ---

const stats = async (env, iso) =>
  (await handle(new Request("https://w.example/stats", { headers: { authorization: "Bearer s3cret" } }), env, { now: at(iso) })).json();
const ask = async (env, iso, ip) => (await handle(post(SAMPLE, { ip }), env, { fetch: fakeClaude().fetch, now: at(iso) })).status;

test("visitors: each counted once a day, refused ones too; refusals split by kind", async () => {
  const { env } = makeEnv({ VISITOR_RUNS_PER_HOUR: "2", DAILY_CAP_USD: "0.03" });
  const day = "2026-12-03T17:00:00Z";
  for (let i = 0; i < 4; i++) await ask(env, day, "203.0.113.1"); // 2 runs, 2 refused by the visitor limit
  let st = await stats(env, day);
  assert.deepEqual([st.today_runs, st.today_visitors, st.today_rate_limited, st.today_cap_refused, st.today_turned_away], [2, 1, 2, 0, 2]);
  const codes = [];
  for (let i = 2; i < 12; i++) codes.push(await ask(env, day, "203.0.113." + i));
  const refused = codes.filter((c) => c === 429).length;
  assert.ok(refused > 1);
  await ask(env, day, "203.0.113.11"); // refused before, and again: still one visitor
  st = await stats(env, day);
  assert.deepEqual([st.today_visitors, st.today_rate_limited, st.today_cap_refused], [11, 2, refused + 1]);
  assert.equal(st.today_turned_away, st.today_rate_limited + st.today_cap_refused);
});

test("history: 7 full days plus today, zeros for quiet days, nothing older, no hashes", async () => {
  const { env, obj } = makeEnv();
  await ask(env, "2026-12-26T10:00:00Z", "203.0.113.1");
  await ask(env, "2026-12-26T23:59:59Z", "203.0.113.2");
  await ask(env, "2026-12-29T10:00:00Z", "203.0.113.1");
  let h = (await stats(env, "2027-01-02T09:00:00Z")).history; // over a gap, a month and a year
  assert.deepEqual(h.map((x) => [x.date, x.runs, x.visitors]), [
    ["2026-12-26", 2, 2], ["2026-12-27", 0, 0], ["2026-12-28", 0, 0], ["2026-12-29", 1, 1],
    ["2026-12-30", 0, 0], ["2026-12-31", 0, 0], ["2027-01-01", 0, 0], ["2027-01-02", 0, 0]]);
  assert.deepEqual(Object.keys(h[0]), ["date", "runs", "visitors", "rate_limited", "cap_refused", "turned_away"]);
  assert.equal([...obj.storage.m.keys()].filter((k) => k.startsWith("v:")).length, 0);
  h = (await stats(env, "2027-01-03T09:00:00Z")).history;
  assert.equal(h.length, 8);
  assert.equal(h[0].date, "2026-12-27");
  assert.ok(!JSON.stringify([...obj.storage.m]).includes('"date":"2026-12-26"'), "older days are deleted, not just hidden");
  h = (await stats(env, "2027-03-01T09:00:00Z")).history; // a long gap
  assert.equal(h.length, 8);
  assert.ok(h.every((x) => x.runs === 0));
  assert.deepEqual(obj.storage.m.get("history"), []);
});

test("storage written by the version before this one: today's visitors are counted, old totals kept", async () => {
  const old = () => ({
    day: "2026-12-24", month: "2026-12", daySpent: 7000, dayRuns: 3, dayRefused: 4, monthSpent: 90000, monthRuns: 30,
    "v:aaa:d": 2, "v:aaa:h09": 1, "v:aaa:h10": 1, "v:bbb:d": 1, "v:bbb:h10": 1,
  });
  const a = makeEnv();
  await a.obj.storage.put(old());
  let st = await stats(a.env, "2026-12-24T11:00:00Z");
  assert.deepEqual([st.today_runs, st.today_visitors, st.today_turned_away, st.today_rate_limited, st.month_runs], [3, 2, 4, 0, 30]);
  assert.deepEqual(st.history.map((h) => h.date), ["2026-12-24"], "days before counting began are left out");
  await ask(a.env, "2026-12-24T11:00:00Z", "203.0.113.1");
  assert.equal((await stats(a.env, "2026-12-24T11:00:00Z")).today_visitors, 3);

  const b = makeEnv(); // first request comes after a gap
  await b.obj.storage.put(old());
  st = await stats(b.env, "2026-12-26T11:00:00Z");
  assert.deepEqual(st.history.map((h) => [h.date, h.runs, h.visitors, h.turned_away]), [["2026-12-24", 3, 2, 4], ["2026-12-25", 0, 0, 0], ["2026-12-26", 0, 0, 0]]);
  assert.equal(st.month_runs, 30);
});

test("a busy day: more visitor keys than one delete call takes are still wiped at midnight", async () => {
  const { env, obj } = makeEnv({ DAILY_CAP_USD: "100", MONTHLY_CAP_USD: "100" });
  for (let i = 0; i < 200; i++) await ask(env, "2026-12-03T17:00:00Z", "ip" + i);
  assert.equal(await ask(env, "2026-12-04T00:00:01Z", "ip0"), 200);
  assert.equal([...obj.storage.m.keys()].filter((k) => k.startsWith("v:")).length, 2);
  assert.equal((await stats(env, "2026-12-04T00:01:00Z")).history[0].visitors, 200);
});

test("requests out of order at midnight don't lose the day's counts", async () => {
  const { env } = makeEnv();
  await ask(env, "2026-12-03T23:59:58Z", "203.0.113.1");
  await ask(env, "2026-12-04T00:00:00Z", "203.0.113.2");
  await ask(env, "2026-12-03T23:59:59Z", "203.0.113.3");
  await ask(env, "2026-12-04T00:00:01Z", "203.0.113.4");
  assert.equal((await stats(env, "2026-12-05T00:00:01Z")).history.reduce((a, h) => a + h.runs, 0), 4);
});

test("counting visitors doesn't list the keys on every request", async () => {
  const { env, obj } = makeEnv();
  await ask(env, "2026-12-03T17:00:00Z", "203.0.113.1");
  obj.storage.list = () => assert.fail("listed the keys");
  assert.equal(await ask(env, "2026-12-03T17:00:01Z", "203.0.113.2"), 200);
  assert.equal((await stats(env, "2026-12-03T17:00:02Z")).today_visitors, 2);
});
