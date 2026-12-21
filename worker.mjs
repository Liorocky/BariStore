// Bind a D1 database as DB. Keep BMC_SIGNING_SECRET and COFFEE_READ_TOKEN in Secrets.
const encoder = new TextEncoder();
const schema = `CREATE TABLE IF NOT EXISTS coffee (
  id INTEGER PRIMARY KEY, stamp INTEGER, amount TEXT, currency TEXT,
  refunded INTEGER NOT NULL, anonymous INTEGER NOT NULL)`;
const reply = (status, data) => Response.json(data, {status, headers:{"Cache-Control":"no-store"}});
const bad = () => reply(400, {error:"invalid event"});
const denied = () => reply(401, {error:"unauthorized"});
const positive = n => Number.isSafeInteger(n) && n > 0;

async function validSignature(raw, secret, hex) {
  if (!/^[0-9a-f]{64}$/i.test(hex || "")) return false;
  const key = await crypto.subtle.importKey("raw", encoder.encode(secret),
    {name:"HMAC",hash:"SHA-256"}, false, ["verify"]);
  return crypto.subtle.verify("HMAC", key, Uint8Array.from(hex.match(/../g), s => parseInt(s,16)), raw);
}

async function receive(request, env) {
  if (!env.BMC_SIGNING_SECRET) return reply(503,{error:"missing signing secret"});
  if (Number(request.headers.get("Content-Length")) > 65536) return bad();
  if (!request.headers.get("x-signature-sha256")) return denied();
  const reader = request.body?.getReader();
  if (!reader) return bad();
  const bytes = new Uint8Array(65536);
  let n = 0;
  for (;;) {
    const {done,value} = await reader.read();
    if (done) break;
    if (n + value.length > bytes.length) { await reader.cancel(); return bad(); }
    bytes.set(value,n);
    n += value.length;
  }
  const raw = bytes.subarray(0,n);
  if (!await validSignature(raw,env.BMC_SIGNING_SECRET,request.headers.get("x-signature-sha256"))) return denied();
  let e;
  try { e = JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw)); } catch { return bad(); }
  if (typeof e?.live_mode !== "boolean") return bad();
  if (!e.live_mode) return reply(200,{test:true});
  if (!["donation.created","donation.refunded"].includes(e.type)) return reply(200,{ignored:true});
  const d = e.data;
  if (d?.object !== "payment" || !positive(d.id)) return bad();
  const refund = e.type === "donation.refunded" || d.status === "refunded" || ["true",true].includes(d.refunded);
  await env.DB.prepare(schema).run();
  const privateReceipt = ["private","is_private"].some(k => k in d && ![false,"false",0,"0"].includes(d[k]));
  if (refund || privateReceipt) {
    // A refund remains final even if delivery order is reversed.
    await env.DB.prepare("INSERT OR REPLACE INTO coffee(id,refunded,anonymous) VALUES(?,1,1)").bind(d.id).run();
  } else {
    if (d.status !== "succeeded" || !["false",false].includes(d.refunded) ||
        !positive(d.created_at) || d.created_at > Math.floor(Date.now()/1000)+300 ||
        !Number.isFinite(d.amount) || d.amount <= 0 || !/^[A-Z]{3}$/.test(d.currency)) return bad();
    const name = typeof d.supporter_name === "string" ? d.supporter_name.trim() : "";
    const anonymous = !name || /@|^(anonymous|someone|guest)$/i.test(name) ||
      d.supporter_name_type !== "default" || ![false,"false"].includes(d.note_hidden) ||
      ["anonymous","is_anonymous","support_is_anonymous"].some(
        k => k in d && ![false,"false",0,"0"].includes(d[k]));
    // No personal fields, messages or raw events are retained.
    await env.DB.prepare("INSERT OR IGNORE INTO coffee VALUES(?,?,?,?,0,?)")
      .bind(d.id,d.created_at,String(d.amount),d.currency,Number(anonymous)).run();
  }
  return reply(200,{received:true});
}

async function serve(request,env) {
  const url = new URL(request.url);
  if (url.pathname === "/webhook" && request.method === "POST") {
    if (!env.DB) return reply(503,{error:"missing DB"});
    if (!request.headers.has("x-signature-sha256")) return denied();
    return receive(request,env);
  }
  if (url.pathname === "/receipts" && request.method === "GET") {
    if (!env.BMC_SIGNING_SECRET || !env.DB) return reply(503,{error:"not ready"});
    if (!env.COFFEE_READ_TOKEN || env.COFFEE_READ_TOKEN.length < 32 ||
        env.COFFEE_READ_TOKEN === env.BMC_SIGNING_SECRET ||
        request.headers.get("Authorization") !== "Bearer "+env.COFFEE_READ_TOKEN) return denied();
    const after = Number(url.searchParams.get("after") || 0);
    if (!Number.isSafeInteger(after) || after < 0) return bad();
    await env.DB.prepare(schema).run();
    const {results} = await env.DB.prepare("SELECT * FROM coffee WHERE id > ? ORDER BY id LIMIT 200").bind(after).all();
    return reply(200,{schema:1,receipts:results});
  }
  if (url.pathname === "/health" && request.method === "GET") {
    const ready = Boolean(env.DB && env.BMC_SIGNING_SECRET && env.COFFEE_READ_TOKEN?.length >= 32 &&
      env.COFFEE_READ_TOKEN !== env.BMC_SIGNING_SECRET);
    return reply(ready ? 200 : 503,{ready});
  }
  return reply(404,{error:"not found"});
}

export default {
  async fetch(request, env) {
    try { return await serve(request,env); }
    catch { return reply(503,{error:"unavailable"}); }
  }
};
