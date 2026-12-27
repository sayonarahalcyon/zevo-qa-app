// ZEVO House Rules collector. One Supabase Edge Function with no dependencies,
// so it can be pasted into the dashboard editor. Turn "Verify JWT" OFF for it.
//
//   Slack events  -> records new announcements and reactions as they happen
//   Sweep (cron)  -> POST with header x-sweep-secret; catches anything missed
//
// Secrets to add: SLACK_BOT_TOKEN, SLACK_SIGNING_SECRET, SWEEP_SECRET.
// It only reads from Slack. It never posts, reacts or changes anything there.

const CUSTOMER_CARE_GROUP = "S0A4R7VHPPC"; // @customer-care
const DEADLINE_HOURS = 72;
const DEFAULT_LOOKBACK_DAYS = 4;
const MAX_REACTION_CHECKS = 90; // per sweep, inside Slack's per-minute limit

declare const Deno: any;
declare const EdgeRuntime: any;
const env = (k: string): string => Deno.env.get(k) ?? "";

type Row = Record<string, any>;

// ---------- database (PostgREST) ----------
function serviceKey(): string {
  const named = env("SUPABASE_SECRET_KEYS");
  if (named) {
    try {
      const k = JSON.parse(named)["default"];
      if (k) return k;
    } catch (_) { /* fall back to the legacy key */ }
  }
  return env("SUPABASE_SERVICE_ROLE_KEY");
}

async function db(method: string, path: string, body?: unknown, prefer?: string): Promise<any> {
  const key = serviceKey();
  const headers: Record<string, string> = { apikey: key, "Content-Type": "application/json" };
  if (key.startsWith("eyJ")) headers.Authorization = `Bearer ${key}`;
  if (prefer) headers.Prefer = prefer;
  const res = await fetch(`${env("SUPABASE_URL")}/rest/v1/${path}`, {
    method, headers, body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await res.text();
  if (!res.ok) throw new Error(`database ${method} ${path.split("?")[0]}: ${res.status} ${text.slice(0, 200)}`);
  return text ? JSON.parse(text) : null;
}
const insertNew = (table: string, conflict: string, rows: Row[]) =>
  rows.length ? db("POST", `${table}?on_conflict=${conflict}`, rows, "resolution=ignore-duplicates,return=minimal") : null;

// ---------- Slack ----------
class SlackError extends Error {
  constructor(public code: string, method: string) { super(`Slack ${method}: ${code}`); }
}

async function slack(method: string, params: Record<string, string> = {}, tries = 0): Promise<any> {
  const res = await fetch(`https://slack.com/api/${method}?${new URLSearchParams(params)}`, {
    headers: { Authorization: `Bearer ${env("SLACK_BOT_TOKEN")}` },
  });
  if (res.status === 429 && tries < 2) {
    const wait = Math.min(Number(res.headers.get("retry-after") || "5"), 30);
    await new Promise((r) => setTimeout(r, wait * 1000));
    return slack(method, params, tries + 1);
  }
  const data = await res.json();
  if (!data.ok) throw new SlackError(data.error || String(res.status), method);
  return data;
}

async function pages(method: string, params: Record<string, string>, key: string): Promise<any[]> {
  const out: any[] = [];
  let cursor = "";
  do {
    const data = await slack(method, cursor ? { ...params, cursor } : params);
    out.push(...(data[key] || []));
    cursor = data.response_metadata?.next_cursor || "";
  } while (cursor);
  return out;
}

// ---------- what counts ----------
const toIso = (ts: string) => new Date(Math.round(Number(ts) * 1000)).toISOString();

function preview(msg: any): string {
  const shared = (msg.attachments || []).map((a: any) => a.text || a.fallback || "").find(Boolean) || "";
  const text = msg.text || shared || (msg.files?.length ? "(file)" : "");
  return text.replace(/\s+/g, " ").trim().slice(0, 160);
}

export function classify(msg: any, rule: string, leaders: Set<string>): { kind: string; status: string } | null {
  if (!msg.ts) return null;
  if (msg.thread_ts && msg.thread_ts !== msg.ts) return null; // thread replies never count
  const sub = msg.subtype || "";
  const normal = sub === "" || sub === "file_share" || sub === "me_message";
  if (!normal && !(sub === "bot_message" && rule === "all")) return null; // joins, topic changes, etc.
  if (rule === "all") return { kind: "all", status: "counted" };
  if (leaders.has(msg.user)) return { kind: "leader", status: "counted" };
  if (rule === "tagged" && JSON.stringify([msg.text, msg.blocks]).includes(CUSTOMER_CARE_GROUP)) {
    return { kind: "tagged", status: "review" }; // collected, not scored until a manager counts it
  }
  return null;
}

async function loadRules() {
  const channels: Row[] = await db("GET", "slack_channels?select=*&active=is.true");
  const authors: Row[] = await db("GET", "slack_authors?select=user_id");
  return { channels, leaders: new Set<string>(authors.map((a) => a.user_id)) };
}

async function record(channel: Row, msg: any, leaders: Set<string>, members?: string[]): Promise<boolean> {
  const c = classify(msg, channel.rule, leaders);
  if (!c) return false;
  const id = `channel_id=eq.${channel.id}&ts=eq.${msg.ts}`;
  const known = await db("GET", `slack_announcements?select=ts&${id}`);
  if (!known.length) {
    let link = "";
    try {
      link = (await slack("chat.getPermalink", { channel: channel.id, message_ts: msg.ts })).permalink;
    } catch (_) { /* the post is still recorded */ }
    const posted = toIso(msg.ts);
    await insertNew("slack_announcements", "channel_id,ts", [{
      channel_id: channel.id, ts: msg.ts, author_id: msg.user || msg.bot_id || null, posted_at: posted,
      deadline: new Date(Date.parse(posted) + DEADLINE_HOURS * 3600_000).toISOString(),
      excerpt: preview(msg), link, kind: c.kind, status: c.status,
    }]);
  }
  const have = await db("GET", `slack_required?select=user_id&${id}&limit=1`);
  if (!have.length) {
    const who = members || await pages("conversations.members", { channel: channel.id, limit: "200" }, "members");
    await insertNew("slack_required", "channel_id,ts,user_id",
      who.filter((u) => u !== msg.user).map((u) => ({ channel_id: channel.id, ts: msg.ts, user_id: u })));
  }
  return !known.length;
}

async function rosterAccounts(): Promise<Set<string>> {
  const rows: Row[] = await db("GET", "slack_identities?select=user_id");
  return new Set(rows.map((r) => r.user_id));
}

// ---------- live events ----------
async function onEvent(ev: any): Promise<void> {
  if (ev.type === "reaction_added") {
    if (ev.item?.type !== "message") return;
    const id = `channel_id=eq.${ev.item.channel}&ts=eq.${ev.item.ts}`;
    if (!(await rosterAccounts()).has(ev.user)) return;
    if (!(await db("GET", `slack_announcements?select=ts&${id}`)).length) return;
    const row = { channel_id: ev.item.channel, ts: ev.item.ts, user_id: ev.user, emoji: ev.reaction, reacted_at: toIso(ev.event_ts) };
    await insertNew("slack_reactions", "channel_id,ts,user_id", [row]);
    // If the sweep saw it first, add the exact time.
    await db("PATCH", `slack_reactions?${id}&user_id=eq.${ev.user}&reacted_at=is.null`,
      { reacted_at: row.reacted_at }, "return=minimal");
  } else if (ev.type === "message") {
    const { channels, leaders } = await loadRules();
    const channel = channels.find((c) => c.id === ev.channel);
    if (channel) await record(channel, ev, leaders);
  }
}

// ---------- sweep ----------
async function syncUsers(): Promise<void> {
  const users = (await pages("users.list", { limit: "200" }, "members"))
    .filter((u) => !u.deleted && !u.is_bot && u.id !== "USLACKBOT")
    .map((u) => ({ user_id: u.id, name: u.profile?.real_name || u.real_name || u.name, display: u.profile?.display_name || "" }));
  if (!users.length) return;
  await db("POST", "slack_users?on_conflict=user_id", users.map((u) => ({ user_id: u.user_id, name: u.name })),
    "resolution=merge-duplicates,return=minimal");

  // Link roster members whose name matches exactly one Slack account. Others are linked by hand in the hub.
  const roster: Row[] = await db("GET", "scorecard_roster?select=id,name,qa_aliases&active=is.true");
  const linked: Row[] = await db("GET", "slack_identities?select=roster_id,user_id");
  const haveRoster = new Set(linked.map((l) => l.roster_id));
  const haveUser = new Set(linked.map((l) => l.user_id));
  const norm = (s: string) => (s || "").trim().toLowerCase();
  const add: Row[] = [];
  for (const m of roster) {
    if (haveRoster.has(m.id)) continue;
    const names = new Set([m.name, ...String(m.qa_aliases || "").split(",")].map(norm).filter(Boolean));
    const hits = users.filter((u) => names.has(norm(u.name)) || names.has(norm(u.display)));
    if (hits.length === 1 && !haveUser.has(hits[0].user_id)) {
      add.push({ roster_id: m.id, user_id: hits[0].user_id });
      haveUser.add(hits[0].user_id);
    }
  }
  await insertNew("slack_identities", "roster_id", add);
  // Newly linked people need recent posts checked again.
  if (add.length) {
    await db("PATCH", `slack_announcements?posted_at=gte.${new Date(Date.now() - 40 * 86400_000).toISOString()}`,
      { checked_at: null }, "return=minimal");
  }
}

async function checkReactions(a: Row, accounts: Set<string>): Promise<void> {
  const id = `channel_id=eq.${a.channel_id}&ts=eq.${a.ts}`;
  const started = new Date().toISOString();
  let message: any;
  try {
    message = (await slack("reactions.get", { channel: a.channel_id, timestamp: a.ts, full: "true" })).message;
  } catch (e) {
    if (e instanceof SlackError && e.code === "message_not_found") {
      await db("PATCH", `slack_announcements?${id}`,
        { status: "excluded", status_note: "Post was deleted in Slack", checked_at: started }, "return=minimal");
      return;
    }
    throw e;
  }
  const first = new Map<string, string>();
  for (const r of message?.reactions || []) {
    for (const u of r.users || []) if (accounts.has(u) && !first.has(u)) first.set(u, r.name);
  }
  await insertNew("slack_reactions", "channel_id,ts,user_id",
    [...first].map(([user_id, emoji]) => ({ channel_id: a.channel_id, ts: a.ts, user_id, emoji, first_seen_at: started })));
  await db("PATCH", `slack_announcements?${id}`, { checked_at: started }, "return=minimal");
}

export async function sweep(days = DEFAULT_LOOKBACK_DAYS) {
  const summary = { new_announcements: 0, reaction_checks: 0, channels: {} as Record<string, string> };
  const { channels, leaders } = await loadRules();
  try {
    await syncUsers();
  } catch (e) {
    summary.channels["users"] = String((e as Error).message);
  }
  const oldest = String(Math.floor(Date.now() / 1000) - days * 86400);
  for (const channel of channels) {
    const mark = (fields: Row) => db("PATCH", `slack_channels?id=eq.${channel.id}`, fields, "return=minimal");
    try {
      const info = (await slack("conversations.info", { channel: channel.id })).channel;
      if (info.is_ext_shared) {
        await mark({ active: false, last_error: "Shared with another organization, so it is not tracked" });
        summary.channels[channel.name] = "skipped: shared with another organization";
        continue;
      }
      const messages = await pages("conversations.history", { channel: channel.id, oldest, limit: "200" }, "messages");
      let members: string[] | undefined;
      for (const msg of messages) {
        if (!classify(msg, channel.rule, leaders)) continue;
        members ??= await pages("conversations.members", { channel: channel.id, limit: "200" }, "members");
        if (await record(channel, msg, leaders, members)) summary.new_announcements++;
      }
      await mark({ last_synced_at: new Date().toISOString(), last_error: null });
      summary.channels[channel.name] = "ok";
    } catch (e) {
      const code = e instanceof SlackError ? e.code : "";
      const why = ["not_in_channel", "channel_not_found"].includes(code)
        ? "The app has not been invited to this channel" : String((e as Error).message);
      await mark({ last_error: why });
      summary.channels[channel.name] = why;
    }
  }

  // Check reactions on every post until one check has happened after its deadline.
  const posts: Row[] = await db("GET",
    "slack_announcements?select=channel_id,ts,deadline,checked_at&status=neq.excluded" +
    `&posted_at=gte.${new Date(Date.now() - 40 * 86400_000).toISOString()}&order=checked_at.asc.nullsfirst&limit=1000`);
  const due = posts.filter((p) => !p.checked_at || Date.parse(p.checked_at) < Date.parse(p.deadline));
  const accounts = await rosterAccounts();
  const trackable = new Set(channels.map((c) => c.id));
  for (const a of due.filter((p) => trackable.has(p.channel_id)).slice(0, MAX_REACTION_CHECKS)) {
    try {
      await checkReactions(a, accounts);
      summary.reaction_checks++;
    } catch (e) {
      summary.channels["reactions"] = String((e as Error).message);
    }
  }
  return summary;
}

// ---------- request handling ----------
async function validSignature(req: Request, raw: string): Promise<boolean> {
  const secret = env("SLACK_SIGNING_SECRET");
  const ts = req.headers.get("x-slack-request-timestamp") || "";
  const given = req.headers.get("x-slack-signature") || "";
  if (!secret || !ts || Math.abs(Date.now() / 1000 - Number(ts)) > 300) return false;
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const mac = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(`v0:${ts}:${raw}`));
  const expected = "v0=" + [...new Uint8Array(mac)].map((b) => b.toString(16).padStart(2, "0")).join("");
  if (expected.length !== given.length) return false;
  let diff = 0;
  for (let i = 0; i < expected.length; i++) diff |= expected.charCodeAt(i) ^ given.charCodeAt(i);
  return diff === 0;
}

export async function handle(req: Request): Promise<Response> {
  if (req.method !== "POST") return new Response("ZEVO House Rules collector", { status: 200 });
  const raw = await req.text();
  let body: any = {};
  try { body = raw ? JSON.parse(raw) : {}; } catch (_) { return new Response("bad request", { status: 400 }); }

  const sweepSecret = req.headers.get("x-sweep-secret");
  if (sweepSecret !== null) {
    if (!env("SWEEP_SECRET") || sweepSecret !== env("SWEEP_SECRET")) return new Response("forbidden", { status: 403 });
    const days = Math.min(Math.max(Number(body.days) || DEFAULT_LOOKBACK_DAYS, 1), 45);
    try {
      return Response.json(await sweep(days));
    } catch (e) {
      return Response.json({ error: String((e as Error).message) }, { status: 500 });
    }
  }

  // Slack checks the address when the app is created, before its signing secret
  // exists here. Echoing the challenge reveals and changes nothing.
  if (body.type === "url_verification" && !env("SLACK_SIGNING_SECRET")) {
    return Response.json({ challenge: body.challenge });
  }
  if (!(await validSignature(req, raw))) return new Response("bad signature", { status: 401 });
  if (body.type === "url_verification") return Response.json({ challenge: body.challenge });

  if (body.type === "event_callback" && body.event) {
    // Slack wants an answer within 3 seconds, so finish the work afterwards.
    const work = onEvent(body.event).catch((e) => console.error(String(e)));
    if (typeof EdgeRuntime !== "undefined") EdgeRuntime.waitUntil(work);
    else await work;
  }
  return new Response("ok");
}

if (typeof Deno !== "undefined" && Deno.serve) Deno.serve(handle);
