// Budget: one Durable Object that keeps the spending caps and the per-visitor limits.
//
// Why a Durable Object and not KV: every request goes through this one object, one at a time, and its storage is
// strongly consistent. Two visitors pressing Analyze at the same moment can't both slip under the cap. KV is
// eventually consistent (two reads can see the same old total) and allows only about one write per second per key,
// so a KV counter can undercount exactly when traffic spikes, which is when the cap matters.
//
// Money is kept in micro-dollars (1 = $0.000001), always rounded up. Visitors are kept only as a salted hash of
// their IP address, and the per-visitor counts are wiped at the start of each UTC day. No transcript text ever
// reaches this object.
//
// The daily history is numbers only: how many runs, visitors and refusals each day had. It is only for /stats;
// nothing in reserve() reads it to decide anything.

const HISTORY_DAYS = 7; // full days kept, besides today
const MAX_KEYS = 128; // most keys Durable Object storage deletes in one call
const DAY_KEYS = ["dayRuns", "dayVisitors", "dayRateLimited", "dayCapRefused", "dayRefused"];

const daysBefore = (day, n) => new Date(Date.parse(day) - n * 86400000).toISOString().slice(0, 10);
const tally = (date, s) => ({
  date, runs: s?.get("dayRuns") || 0, visitors: s?.get("dayVisitors") || 0,
  rate_limited: s?.get("dayRateLimited") || 0, cap_refused: s?.get("dayCapRefused") || 0, turned_away: s?.get("dayRefused") || 0,
});

export class Budget {
  constructor(state, env) {
    this.storage = state.storage;
    this.env = env;
  }

  async fetch(request) {
    const msg = await request.json();
    if (msg.op === "reserve") return json(await this.reserve(msg));
    if (msg.op === "settle") return json(await this.settle(msg));
    if (msg.op === "stats") return json(await this.stats(msg));
    return json({ error: "unknown op" }, 400);
  }

  // Start a new day or month when the date has moved on. Day keys (spend, runs, visitor counts) are wiped, and the
  // day's totals go to the history; the month total is kept until the month changes.
  async roll(day, month) {
    const [d, m, visitors] = await Promise.all([this.storage.get("day"), this.storage.get("month"), this.storage.get("dayVisitors")]);
    // Storage written before visitors were counted: count today's once, from the keys the limits use.
    if (d && visitors === undefined) {
      const seen = await this.storage.list({ prefix: "v:" });
      await this.storage.put("dayVisitors", [...seen.keys()].filter((k) => k.endsWith(":d")).length);
    }
    if (d !== day) {
      const old = [...(await this.storage.list({ prefix: "v:" })).keys()];
      const s = await this.storage.get([...DAY_KEYS, "history", "historyFrom"]);
      const oldest = daysBefore(day, HISTORY_DAYS);
      const history = (s.get("history") || []).filter((h) => h.date >= oldest);
      if (d && d >= oldest) {
        const done = tally(d, s);
        // Two requests either side of midnight can arrive in the wrong order and end the same day twice: add up.
        const same = history.find((h) => h.date === d);
        if (same) for (const k of Object.keys(done)) { if (k !== "date") same[k] += done[k]; }
        else history.push(done);
      }
      for (let i = 0; i < old.length; i += MAX_KEYS) await this.storage.delete(old.slice(i, i + MAX_KEYS));
      await this.storage.put({
        day, daySpent: 0, dayRuns: 0, dayRefused: 0, dayVisitors: 0, dayRateLimited: 0, dayCapRefused: 0,
        history, historyFrom: s.get("historyFrom") || d || day,
      });
    }
    if (m !== month) await this.storage.put({ month, monthSpent: 0, monthRuns: 0 });
  }

  // Hold the worst-case cost of one run before any call is made, so runs in flight together can't overshoot.
  async reserve({ day, month, hour, visitor, estimate, dayCap, monthCap, perHour, perDay }) {
    await this.roll(day, month);
    const s = await this.storage.get(["daySpent", "monthSpent", "dayRefused", "dayVisitors", "dayRateLimited", "dayCapRefused", `v:${visitor}:d`, `v:${visitor}:h${hour}`, `v:${visitor}:s`]);
    const daySpent = s.get("daySpent") || 0, monthSpent = s.get("monthSpent") || 0;
    const vDay = s.get(`v:${visitor}:d`) || 0, vHour = s.get(`v:${visitor}:h${hour}`) || 0;
    // For /stats only. A refused visitor counts too, once: they asked.
    const isNew = !vDay && !s.get(`v:${visitor}:s`);
    const visitors = (s.get("dayVisitors") || 0) + (isNew ? 1 : 0);
    const refuse = async (reason) => {
      const kind = reason.startsWith("visitor_") ? "dayRateLimited" : "dayCapRefused";
      await this.storage.put({
        dayRefused: (s.get("dayRefused") || 0) + 1,
        [kind]: (s.get(kind) || 0) + 1,
        ...(isNew ? { dayVisitors: visitors, [`v:${visitor}:s`]: 1 } : {}),
      });
      return { ok: false, reason };
    };
    if (monthSpent + estimate > monthCap) return refuse("monthly_limit");
    if (daySpent + estimate > dayCap) return refuse("daily_limit");
    if (vDay >= perDay) return refuse("visitor_day");
    if (vHour >= perHour) return refuse("visitor_hour");
    const runs = await this.storage.get(["dayRuns", "monthRuns"]);
    await this.storage.put({
      daySpent: daySpent + estimate,
      monthSpent: monthSpent + estimate,
      dayRuns: (runs.get("dayRuns") || 0) + 1,
      monthRuns: (runs.get("monthRuns") || 0) + 1,
      dayVisitors: visitors,
      [`v:${visitor}:d`]: vDay + 1,
      [`v:${visitor}:h${hour}`]: vHour + 1,
    });
    return { ok: true };
  }

  // Swap the held estimate for what the run actually cost. Never lowers below what was really used.
  async settle({ day, month, estimate, actual }) {
    const diff = actual - estimate;
    const s = await this.storage.get(["day", "month", "daySpent", "monthSpent"]);
    const put = {};
    if (s.get("day") === day) put.daySpent = Math.max(0, (s.get("daySpent") || 0) + diff);
    if (s.get("month") === month) put.monthSpent = Math.max(0, (s.get("monthSpent") || 0) + diff);
    if (Object.keys(put).length) await this.storage.put(put);
    return { ok: true };
  }

  async stats({ day, month, dayCap, monthCap, minRun = 0 }) {
    // "cap hit" means even the smallest run would now be turned away.
    await this.roll(day, month);
    const s = await this.storage.get(["daySpent", ...DAY_KEYS, "monthSpent", "monthRuns", "history", "historyFrom"]);
    // Oldest first, today last. A day nobody came shows zeros; days before counting began are left out.
    const from = s.get("historyFrom") || day;
    const history = Array.from({ length: HISTORY_DAYS }, (_, i) => daysBefore(day, HISTORY_DAYS - i))
      .filter((date) => date >= from)
      .map((date) => (s.get("history") || []).find((h) => h.date === date) || tally(date));
    const usd = (micro) => Math.ceil(micro || 0) / 1e6;
    return {
      day, today_spent_usd: usd(s.get("daySpent")), today_cap_usd: usd(dayCap), today_runs: s.get("dayRuns") || 0,
      today_turned_away: s.get("dayRefused") || 0, today_cap_hit: (s.get("daySpent") || 0) + minRun > dayCap,
      today_visitors: s.get("dayVisitors") || 0, today_rate_limited: s.get("dayRateLimited") || 0, today_cap_refused: s.get("dayCapRefused") || 0,
      month, month_spent_usd: usd(s.get("monthSpent")), month_cap_usd: usd(monthCap), month_runs: s.get("monthRuns") || 0,
      month_cap_hit: (s.get("monthSpent") || 0) + minRun > monthCap,
      history: [...history, tally(day, s)],
    };
  }
}

const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
