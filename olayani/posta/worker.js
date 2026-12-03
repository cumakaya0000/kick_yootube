// Olay Anı posta kutusu. Kick webhook'unu alır, bilgisayar bağlıysa anında iletir, değilse bekletir.
import { DurableObject } from "cloudflare:workers";

const YOL = "/kick/webhook";
const AZAMI_GOVDE = 64 * 1024;
const BASLIKLAR = ["Kick-Event-Message-Id", "Kick-Event-Message-Timestamp", "Kick-Event-Signature", "Kick-Event-Type", "Kick-Event-Version", "Kick-Event-Subscription-Id"];
const ANAHTAR_URL = "https://api.kick.com/public/v1/public-key";
let anahtar = null, anahtarPem = null, sonTazeleme = 0;

async function iceAl(pem) {
  const ham = Uint8Array.from(atob(pem.replace(/-----[^-]+-----/g, "").replace(/\s+/g, "")), (c) => c.charCodeAt(0));
  return crypto.subtle.importKey("spki", ham, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
}

async function imzaDogru(env, b, govde) {
  let imza;
  try { imza = Uint8Array.from(atob(b["Kick-Event-Signature"]), (c) => c.charCodeAt(0)); } catch { return false; }
  const on = new TextEncoder().encode(`${b["Kick-Event-Message-Id"]}.${b["Kick-Event-Message-Timestamp"]}.`);
  const veri = new Uint8Array(on.length + govde.byteLength);
  veri.set(on); veri.set(new Uint8Array(govde), on.length);
  if (!anahtar) { anahtarPem = env.KICK_ANAHTAR; anahtar = await iceAl(anahtarPem); }
  if (await crypto.subtle.verify("RSASSA-PKCS1-v1_5", anahtar, imza, veri)) return true;
  if (Date.now() - sonTazeleme < 600000) return false;      // Kick anahtarı değişmiş olabilir: en çok 10 dk'da bir tazele
  sonTazeleme = Date.now();
  try {
    const p = (await (await fetch(env.ANAHTAR_URL || ANAHTAR_URL)).json()).data.public_key;
    if (p === anahtarPem) return false;
    anahtar = await iceAl(p); anahtarPem = p;
    return await crypto.subtle.verify("RSASSA-PKCS1-v1_5", anahtar, imza, veri);
  } catch { return false; }
}

async function esit(a, b) {
  const o = new TextEncoder(), [x, y] = await Promise.all([a, b].map((s) => crypto.subtle.digest("SHA-256", o.encode(s))));
  return crypto.subtle.timingSafeEqual(x, y);
}

export default {
  async fetch(istek, env) {
    const u = new URL(istek.url);
    const kutu = () => env.KUTU.get(env.KUTU.idFromName("tek"));
    if (u.pathname === "/baglan") {
      const g = (istek.headers.get("Authorization") || "").replace(/^Bearer /, "");
      if (!g || !(await esit(g, env.GIZLI))) return new Response(null, { status: 401 });
      if (istek.headers.get("Upgrade") !== "websocket") return new Response(null, { status: 426 });
      return kutu().fetch(istek);
    }
    if (u.pathname !== YOL) return new Response(null, { status: 404 });
    if (istek.method === "GET") return new Response("ok");
    if (istek.method !== "POST") return new Response(null, { status: 405 });
    const b = {};
    for (const ad of BASLIKLAR) { const v = istek.headers.get(ad); if (v) b[ad] = v; }
    if (!b["Kick-Event-Signature"] || !b["Kick-Event-Message-Id"]) return new Response(null, { status: 400 });
    if (Number(istek.headers.get("Content-Length") || 0) > AZAMI_GOVDE) return new Response(null, { status: 413 });
    const govde = await istek.arrayBuffer();
    if (govde.byteLength > AZAMI_GOVDE) return new Response(null, { status: 413 });
    if (!(await imzaDogru(env, b, govde))) return new Response(null, { status: 401 });
    await kutu().al({ b, g: new TextDecoder("utf-8", { ignoreBOM: true }).decode(govde) });
    return new Response(null, { status: 200 });
  },
};

const YAZ_MS = 5000, SAKLA_MS = 36 * 3600 * 1000, AZAMI_DB = 300 * 1024 * 1024, CANLI_MS = 70000, SAYFA = 10, PARCA = 100;

export class Kutu extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.bekleyen = [];       // onaylanmamış, henüz diske yazılmamış [{s, b, g}]
    this.sayac = 0;
    this.zamanli = null;
    ctx.storage.sql.exec("CREATE TABLE IF NOT EXISTS paket(son INTEGER PRIMARY KEY, zaman INTEGER, veri TEXT)");
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong"));
  }

  sira() { const t = Date.now() * 1000; this.sayac = t > this.sayac ? t : this.sayac + 1; return this.sayac; }

  soket() {      // canlı bağlantı: son 70 sn içinde ping atmış ya da yeni bağlanmış
    for (const ws of this.ctx.getWebSockets()) {
      const p = this.ctx.getWebSocketAutoResponseTimestamp(ws), ek = ws.deserializeAttachment() || {};
      if (Date.now() - Math.max(p ? p.getTime() : 0, ek.bas || 0) < CANLI_MS) return ws;
      try { ws.close(4000, "sessiz"); } catch {}
    }
    return null;
  }

  async al(m) {
    m.s = this.sira();
    this.bekleyen.push(m);
    const ws = this.soket();
    if (ws && !(ws.deserializeAttachment() || {}).birikim) { try { ws.send(JSON.stringify({ t: "m", l: [m] })); } catch {} }
    if (!this.zamanli) this.zamanli = setTimeout(() => this.diske(), YAZ_MS);
  }

  diske() {      // 5 sn içinde onaylanmayanlar diske (bağlantı sağlıklıyken hiç satır yazılmaz)
    this.zamanli = null;
    while (this.bekleyen.length) {
      let n = 0, boy = 0;       // satır ≤ ~400 KB (SQLite satırı ve WebSocket iletisi sınırlarının altında)
      while (n < this.bekleyen.length && n < PARCA && (n === 0 || boy + this.bekleyen[n].g.length < 130000)) boy += this.bekleyen[n++].g.length + 900;
      const l = this.bekleyen.splice(0, n);
      this.ctx.storage.sql.exec("INSERT OR REPLACE INTO paket VALUES(?,?,?)", l[l.length - 1].s, Date.now(), JSON.stringify(l));
    }
    const sinir = Date.now() - SAKLA_MS;
    this.ctx.storage.sql.exec("DELETE FROM paket WHERE son < ?", sinir * 1000);
    if (this.ctx.storage.sql.databaseSize > AZAMI_DB)
      this.ctx.storage.sql.exec("DELETE FROM paket WHERE son IN (SELECT son FROM paket ORDER BY son LIMIT 200)");
  }

  birikimGonder(ws) {      // diskteki birikim, sayfa sayfa (her onayda sonraki sayfa)
    const ek = ws.deserializeAttachment() || {};
    const r = this.ctx.storage.sql.exec("SELECT son, veri FROM paket WHERE son > ? ORDER BY son LIMIT ?", ek.son || 0, SAYFA).toArray();
    if (!r.length) {
      const yeni = this.bekleyen.filter((m) => m.s > (ek.son || 0));
      ws.serializeAttachment({ ...ek, birikim: false });
      for (const m of yeni) ws.send(JSON.stringify({ t: "m", l: [m] }));
      ws.send(JSON.stringify({ t: "hazir" }));
      return;
    }
    ws.serializeAttachment({ ...ek, birikim: true, son: r[r.length - 1].son });
    for (const x of r) ws.send(`{"t":"m","l":${x.veri}}`);
    ws.send(JSON.stringify({ t: "sayfa" }));
  }

  async fetch() {
    for (const ws of this.ctx.getWebSockets()) { try { ws.close(4001, "yeni baglanti"); } catch {} }
    const [c, s] = Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(s);
    s.serializeAttachment({ bas: Date.now(), birikim: true, son: 0 });
    this.diske();
    this.birikimGonder(s);
    return new Response(null, { status: 101, webSocket: c });
  }

  async webSocketMessage(ws, mesaj) {
    let j; try { j = JSON.parse(mesaj); } catch { return; }
    if (!(j.onay > 0)) return;
    this.bekleyen = this.bekleyen.filter((m) => m.s > j.onay);
    this.ctx.storage.sql.exec("DELETE FROM paket WHERE son <= ?", j.onay);
    const ek = ws.deserializeAttachment() || {};
    if (ek.birikim && j.sayfa) this.birikimGonder(ws);
  }
  async webSocketClose(ws) { try { ws.close(); } catch {} }
  async webSocketError() {}
}
