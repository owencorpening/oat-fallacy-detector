// Fallacy Detector Worker: the page sends a transcript, this asks Claude Haiku where the fallacies are, and sends
// back the flags. The Anthropic key stays here as a Worker secret and never reaches the page.
//
// Spending is capped per UTC day and per calendar month (Budget Durable Object), each visitor is limited per hour and
// per day, and texts over 30,000 characters are refused. Transcripts are never logged or stored: no console calls,
// and only money totals, daily counts and (until midnight UTC) hashed visitor counts are written.
//
// Routes:
//   POST /analyze  {"text": "..."}         from the page (Origin must be in ALLOWED_ORIGINS)
//   GET  /stats    Authorization: Bearer <STATS_TOKEN>   today's and this month's estimated spend, and a 7-day history of counts
//   GET  /health                           {"ok": true} without calling Claude

import Anthropic from "@anthropic-ai/sdk";
import { MAX_CHARS, chunks, buildPrompt, parseReply, toFlags, dedupe } from "./analyze.js";
export { Budget } from "./budget.js";

const MAX_TOKENS = 2048; // answer room per part; unused room is never billed
const CHARS_PER_TOKEN = 3; // deliberately low, so the input estimate runs high
const CONCURRENCY = 3; // parts asked at once

const num = (v, d) => (v === undefined || v === "" || Number.isNaN(Number(v)) ? d : Number(v));

export function settings(env) {
  return {
    model: env.MODEL || "claude-haiku-4-5",
    effort: env.EFFORT || "",
    priceIn: num(env.PRICE_IN_PER_MTOK, 1), // dollars per million input tokens
    priceOut: num(env.PRICE_OUT_PER_MTOK, 5), // dollars per million output tokens
    dayCap: Math.floor(num(env.DAILY_CAP_USD, 0.25) * 1e6), // micro-dollars
    monthCap: Math.floor(num(env.MONTHLY_CAP_USD, 3) * 1e6),
    perHour: num(env.VISITOR_RUNS_PER_HOUR, 10),
    perDay: num(env.VISITOR_RUNS_PER_DAY, 30),
    origins: String(env.ALLOWED_ORIGINS || "https://owensappliedthinking.com").split(",").map((s) => s.trim()).filter(Boolean),
  };
}

// Micro-dollars, rounded up. With prices in $/million tokens, tokens x price is already micro-dollars.
export const cost = (inTok, outTok, cfg) => Math.ceil(inTok * cfg.priceIn + outTok * cfg.priceOut);
export const estimatePart = (prompt, cfg) => cost(Math.ceil(prompt.length / CHARS_PER_TOKEN) + 50, MAX_TOKENS, cfg);

function stamp(now) {
  const iso = now.toISOString();
  return { day: iso.slice(0, 10), month: iso.slice(0, 7), hour: iso.slice(11, 13) };
}

async function sha256(s) {
  const b = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
}

function reply(body, status, cors) {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", "cache-control": "no-store", ...cors } });
}

function corsFor(origin, cfg) {
  if (!origin || !cfg.origins.includes(origin)) return null;
  return { "access-control-allow-origin": origin, "access-control-allow-methods": "POST, OPTIONS", "access-control-allow-headers": "content-type", "access-control-max-age": "86400", vary: "Origin" };
}

async function budget(env, msg) {
  const stub = env.BUDGET.get(env.BUDGET.idFromName("global"));
  const r = await stub.fetch("https://budget/", { method: "POST", body: JSON.stringify(msg) });
  return r.json();
}

function reasonOf(e) {
  if (e && e.code === "invalid_json") return "unreadable_answer";
  if (e && e.code === "refused") return "refused";
  if (e instanceof Anthropic.RateLimitError) return "busy";
  if (e instanceof Anthropic.AuthenticationError || e instanceof Anthropic.PermissionDeniedError) return "key_problem";
  if (e instanceof Anthropic.APIConnectionTimeoutError) return "timeout";
  if (e instanceof Anthropic.APIConnectionError) return "network";
  if (e instanceof Anthropic.APIError && (e.status >= 500 || e.status === 529)) return "busy";
  if (e instanceof Anthropic.APIError && e.status === 402) return "out_of_credit";
  return "error";
}

// Ask Claude about one part. Returns flags plus what it actually cost (micro-dollars).
async function askPart(client, cfg, s, c) {
  const prompt = buildPrompt(s, c);
  const params = { model: cfg.model, max_tokens: MAX_TOKENS, messages: [{ role: "user", content: prompt }] };
  if (cfg.effort) params.output_config = { effort: cfg.effort };
  const msg = await client.messages.create(params);
  const used = cost(msg.usage?.input_tokens || 0, msg.usage?.output_tokens || 0, cfg);
  if (msg.stop_reason === "refusal") throw Object.assign({ code: "refused" }, { used });
  const text = msg.content.filter((b) => b.type === "text").map((b) => b.text).join("");
  let parsed;
  try { parsed = parseReply(text); } catch (e) { throw Object.assign(e, { used }); }
  return { flags: toFlags(s, c, parsed.items), partial: parsed.partial || msg.stop_reason === "max_tokens", used };
}

export async function analyze(text, env, cfg, deps = {}) {
  const client = new Anthropic({ apiKey: env.ANTHROPIC_API_KEY, baseURL: env.ANTHROPIC_BASE_URL || undefined, maxRetries: 1, timeout: 60000, fetch: deps.fetch });
  const parts = chunks(text);
  const results = new Array(parts.length);
  let next = 0;
  const worker = async () => {
    while (next < parts.length) {
      const k = next++;
      const est = estimatePart(buildPrompt(text, parts[k]), cfg);
      try { results[k] = { ok: true, ...(await askPart(client, cfg, text, parts[k])) }; }
      catch (e) { results[k] = { ok: false, reason: reasonOf(e), used: typeof e?.used === "number" ? e.used : est }; } // unknown cost: count the estimate
    }
  };
  await Promise.all(Array.from({ length: Math.min(CONCURRENCY, parts.length) }, worker));
  return {
    flags: dedupe(results.filter((r) => r.ok).flatMap((r) => r.flags)),
    parts: parts.length,
    failed: results.map((r, k) => (r.ok ? null : { part: k + 1, reason: r.reason })).filter(Boolean),
    cut_off: results.map((r, k) => (r.ok && r.partial ? k + 1 : null)).filter(Boolean),
    used: results.reduce((a, r) => a + r.used, 0),
  };
}

export async function handle(request, env, deps = {}) {
  const cfg = settings(env);
  const url = new URL(request.url);
  const now = deps.now ? deps.now() : new Date();
  const { day, month, hour } = stamp(now);
  const origin = request.headers.get("origin");
  const cors = corsFor(origin, cfg);

  if (url.pathname === "/health" && request.method === "GET") return reply({ ok: true, model: cfg.model }, 200, {});

  if (url.pathname === "/stats" && request.method === "GET") {
    const want = env.STATS_TOKEN || "";
    const got = (request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
    if (!want || (await sha256(got)) !== (await sha256(want))) return reply({ error: "not_found" }, 404, {});
    const minRun = estimatePart(buildPrompt("x".repeat(200), { start: 0, end: 200 }), cfg);
    const st = await budget(env, { op: "stats", day, month, dayCap: cfg.dayCap, monthCap: cfg.monthCap, minRun });
    return reply({ ...st, model: cfg.model, price_per_million_tokens_usd: { input: cfg.priceIn, output: cfg.priceOut } }, 200, {});
  }

  if (url.pathname !== "/analyze") return reply({ error: "not_found" }, 404, {});
  if (!cors) return reply({ error: "origin_not_allowed" }, 403, {});
  if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: cors });
  if (request.method !== "POST") return reply({ error: "method_not_allowed" }, 405, cors);

  if (Number(request.headers.get("content-length") || 0) > 300000) return reply({ error: "too_long", max_chars: MAX_CHARS }, 413, cors);
  const raw = await request.text();
  if (raw.length > 300000) return reply({ error: "too_long", max_chars: MAX_CHARS }, 413, cors);
  let text;
  try { text = JSON.parse(raw).text; } catch { return reply({ error: "bad_request" }, 400, cors); }
  if (typeof text !== "string" || !text.trim()) return reply({ error: "empty" }, 400, cors);
  if (text.length > MAX_CHARS) return reply({ error: "too_long", max_chars: MAX_CHARS }, 413, cors);

  // Hold the worst case before calling Claude.
  const estimate = chunks(text).reduce((a, c) => a + estimatePart(buildPrompt(text, c), cfg), 0);
  const visitor = (await sha256(`${day}|${request.headers.get("cf-connecting-ip") || "unknown"}|${env.STATS_TOKEN || ""}`)).slice(0, 20);
  const held = await budget(env, { op: "reserve", day, month, hour, visitor, estimate, dayCap: cfg.dayCap, monthCap: cfg.monthCap, perHour: cfg.perHour, perDay: cfg.perDay });
  if (!held.ok) {
    const minutesLeft = 60 - now.getUTCMinutes();
    return reply({ error: held.reason, retry_after_minutes: held.reason === "visitor_hour" ? minutesLeft : undefined }, 429, cors);
  }

  let out;
  try { out = await analyze(text, env, cfg, deps); }
  catch { out = null; }
  await budget(env, { op: "settle", day, month, estimate, actual: out ? out.used : estimate });
  if (!out || out.failed.length === out.parts) {
    return reply({ error: "unavailable", reason: out?.failed[0]?.reason || "error" }, 502, cors);
  }
  const { used, ...body } = out;
  return reply(body, 200, cors);
}

export default { fetch: (request, env) => handle(request, env) };
