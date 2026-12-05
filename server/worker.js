// Servidor de Pagos Fijos (Cloudflare Worker).
// Hace dos cosas y nada más:
//  1. Avisos: guarda cuándo avisar a cada teléfono y, a esa hora, le manda la notificación (Web Push).
//  2. Respaldo automático: guarda copias CIFRADAS en el teléfono. El servidor nunca tiene la clave
//     y no puede leer los datos ni los comprobantes.
// Almacenamiento: KV (binding "PF"). Las llaves VAPID se crean solas la primera vez.

const ORIGINS = ['https://anclaapp.github.io', 'https://pagos-fijos-prueba.scorpionblue780.workers.dev', 'http://localhost:8765', 'http://localhost:8799'];
const MAX_ITEMS = 300;          // avisos guardados por teléfono
const MAX_FILE = 24 * 1024 * 1024;   // KV acepta hasta 25 MiB por valor
const MAX_VAULT = 300 * 1024 * 1024; // total por respaldo
const SUBJECT = 'https://anclaapp.github.io/pagos-fijos/';

// ---------- utilidades ----------
const enc = new TextEncoder();
const b64u = buf => { let s = ''; const b = new Uint8Array(buf); for (let i = 0; i < b.length; i++) s += String.fromCharCode(b[i]); return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''); };
const unb64u = str => { const s = atob(String(str).replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((String(str).length + 3) % 4)); const b = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) b[i] = s.charCodeAt(i); return b; };
const cat = (...arrs) => { const n = arrs.reduce((s, a) => s + a.length, 0); const o = new Uint8Array(n); let i = 0; for (const a of arrs) { o.set(a, i); i += a.length; } return o; };
const hex = buf => [...new Uint8Array(buf)].map(x => x.toString(16).padStart(2, '0')).join('');
const sha256 = async data => new Uint8Array(await crypto.subtle.digest('SHA-256', typeof data === 'string' ? enc.encode(data) : data));
async function hmac(key, data) { const k = await crypto.subtle.importKey('raw', key, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']); return new Uint8Array(await crypto.subtle.sign('HMAC', k, data)); }
const okId = s => typeof s === 'string' && /^[a-f0-9]{32,64}$/.test(s);
const okFileId = s => typeof s === 'string' && /^[A-Za-z0-9_-]{1,64}$/.test(s);

function cors(req) {
  const o = req.headers.get('Origin') || '';
  return { 'Access-Control-Allow-Origin': ORIGINS.includes(o) ? o : ORIGINS[0], 'Access-Control-Allow-Methods': 'GET,POST,PUT,DELETE,OPTIONS', 'Access-Control-Allow-Headers': 'Content-Type,X-Token', 'Access-Control-Max-Age': '86400', 'Vary': 'Origin' };
}
const json = (req, data, status = 200) => new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json', ...cors(req) } });
const fail = (req, msg, status = 400) => json(req, { ok: false, error: msg }, status);

// ---------- llaves VAPID (se crean una vez y se guardan en KV) ----------
async function vapid(env) {
  let v = await env.PF.get('vapid', 'json');
  if (!v) {
    const kp = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, true, ['sign', 'verify']);
    const pub = new Uint8Array(await crypto.subtle.exportKey('raw', kp.publicKey));
    const jwk = await crypto.subtle.exportKey('jwk', kp.privateKey);
    v = { pub: b64u(pub), jwk };
    await env.PF.put('vapid', JSON.stringify(v));
  }
  return v;
}

async function vapidAuth(env, endpoint) {
  const v = await vapid(env);
  const aud = new URL(endpoint).origin;
  const head = b64u(enc.encode(JSON.stringify({ typ: 'JWT', alg: 'ES256' })));
  const body = b64u(enc.encode(JSON.stringify({ aud, exp: Math.floor(Date.now() / 1000) + 12 * 3600, sub: SUBJECT })));
  const key = await crypto.subtle.importKey('jwk', v.jwk, { name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign']);
  const sig = new Uint8Array(await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, key, enc.encode(head + '.' + body)));
  return `vapid t=${head}.${body}.${b64u(sig)}, k=${v.pub}`;
}

// ---------- cifrado del aviso (RFC 8291, aes128gcm) ----------
export async function encryptPayload(sub, text) {
  const uaPub = unb64u(sub.keys.p256dh), auth = unb64u(sub.keys.auth);
  const local = await crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, true, ['deriveBits']);
  const asPub = new Uint8Array(await crypto.subtle.exportKey('raw', local.publicKey));
  const uaKey = await crypto.subtle.importKey('raw', uaPub, { name: 'ECDH', namedCurve: 'P-256' }, false, []);
  const shared = new Uint8Array(await crypto.subtle.deriveBits({ name: 'ECDH', public: uaKey }, local.privateKey, 256));
  const prkKey = await hmac(auth, shared);
  const ikm = await hmac(prkKey, cat(enc.encode('WebPush: info\0'), uaPub, asPub, new Uint8Array([1])));
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const prk = await hmac(salt, ikm);
  const cek = (await hmac(prk, cat(enc.encode('Content-Encoding: aes128gcm\0'), new Uint8Array([1])))).slice(0, 16);
  const nonce = (await hmac(prk, cat(enc.encode('Content-Encoding: nonce\0'), new Uint8Array([1])))).slice(0, 12);
  const key = await crypto.subtle.importKey('raw', cek, 'AES-GCM', false, ['encrypt']);
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv: nonce }, key, cat(enc.encode(text), new Uint8Array([2]))));
  const rs = new Uint8Array([0, 0, 16, 0]); // 4096
  return cat(salt, rs, new Uint8Array([asPub.length]), asPub, ct);
}

async function sendPush(env, sub, msg) {
  const body = await encryptPayload(sub, JSON.stringify(msg));
  const r = await fetch(sub.endpoint, {
    method: 'POST',
    headers: { 'Authorization': await vapidAuth(env, sub.endpoint), 'Content-Encoding': 'aes128gcm', 'Content-Type': 'application/octet-stream', 'TTL': '86400', 'Urgency': 'normal', 'Topic': String(msg.tag || 'pf').replace(/[^A-Za-z0-9_-]/g, '').slice(0, 32) || 'pf' },
    body
  });
  return r.status;
}

// ---------- avisos ----------
// Registro por teléfono en "p:<id>": { th: huella del token, sub, items: [{at, title, body, tag}] }
async function pushSave(req, env) {
  const d = await req.json().catch(() => null);
  if (!d || !okId(d.id) || typeof d.token !== 'string' || d.token.length < 32) return fail(req, 'datos');
  const k = 'p:' + d.id, th = hex(await sha256('pf-push' + d.token));
  const old = await env.PF.get(k, 'json');
  if (old && old.th !== th) return fail(req, 'token', 403);
  if (d.off) { await env.PF.delete(k); return json(req, { ok: true }); }
  const sub = d.sub;
  if (!sub || typeof sub.endpoint !== 'string' || !/^https:\/\//.test(sub.endpoint) || !sub.keys || !sub.keys.p256dh || !sub.keys.auth) return fail(req, 'sub');
  const now = Date.now();
  const items = (Array.isArray(d.items) ? d.items : []).filter(x => x && Number(x.at) > now - 3600e3 && Number(x.at) < now + 120 * 864e5)
    .slice(0, MAX_ITEMS).map(x => ({ at: Number(x.at), title: String(x.title || '').slice(0, 80), body: String(x.body || '').slice(0, 180), tag: String(x.tag || '').slice(0, 64) }))
    .sort((a, b) => a.at - b.at);
  await env.PF.put(k, JSON.stringify({ th, sub: { endpoint: sub.endpoint, keys: { p256dh: sub.keys.p256dh, auth: sub.keys.auth } }, items, upd: now }));
  return json(req, { ok: true, items: items.length });
}

async function pushTest(req, env) {
  const d = await req.json().catch(() => null);
  if (!d || !okId(d.id) || typeof d.token !== 'string') return fail(req, 'datos');
  const rec = await env.PF.get('p:' + d.id, 'json');
  if (!rec || rec.th !== hex(await sha256('pf-push' + d.token))) return fail(req, 'token', 403);
  const st = await sendPush(env, rec.sub, { title: 'Pagos Fijos', body: 'Así te van a llegar los avisos de tus pagos.', tag: 'prueba' });
  return json(req, { ok: st >= 200 && st < 300, status: st });
}

// Cada hora: manda los avisos que ya tocan
export async function runDue(env, now = Date.now()) {
  let cursor, sent = 0;
  do {
    const page = await env.PF.list({ prefix: 'p:', cursor });
    for (const { name } of page.keys) {
      const rec = await env.PF.get(name, 'json');
      if (!rec || !rec.items || !rec.items.length || rec.items[0].at > now) continue;
      const due = rec.items.filter(x => x.at <= now), rest = rec.items.filter(x => x.at > now);
      let gone = false;
      for (const x of due) {
        if (now - x.at > 24 * 3600e3) continue; // muy viejo: no molestar
        const st = await sendPush(env, rec.sub, { title: x.title, body: x.body, tag: x.tag }).catch(() => 0);
        if (st === 404 || st === 410) { gone = true; break; } // el teléfono quitó el permiso
        if (st >= 200 && st < 300) sent++;
      }
      if (gone) await env.PF.delete(name); else await env.PF.put(name, JSON.stringify({ ...rec, items: rest }));
    }
    cursor = page.list_complete ? null : page.cursor;
  } while (cursor);
  return sent;
}

// ---------- respaldo cifrado ----------
// "b:<vault>:m" = { wh: huella del token de escritura, files: {id: tamaño}, at, size }
// "b:<vault>:s" = datos cifrados; "b:<vault>:f:<id>" = cada comprobante cifrado
async function vaultMeta(env, v) { return (await env.PF.get('b:' + v + ':m', 'json')) || null; }
async function canWrite(req, env, v, meta) {
  const t = req.headers.get('X-Token') || '';
  if (t.length < 32) return false;
  const h = hex(await sha256('pf-w' + t));
  return !meta || meta.wh === h ? h : false;
}

async function vault(req, env, parts) {
  const [v, what, id] = parts;
  if (!okId(v)) return fail(req, 'id');
  const meta = await vaultMeta(env, v);
  if (req.method === 'GET') {
    if (!meta) return fail(req, 'no existe', 404);
    if (what === 'index') return json(req, { ok: true, at: meta.at || 0, files: Object.keys(meta.files || {}), size: meta.size || 0 });
    const key = what === 'state' ? 'b:' + v + ':s' : (what === 'file' && okFileId(id) ? 'b:' + v + ':f:' + id : null);
    if (!key) return fail(req, 'ruta', 404);
    const data = await env.PF.get(key, 'arrayBuffer');
    if (!data) return fail(req, 'no existe', 404);
    return new Response(data, { headers: { 'Content-Type': 'application/octet-stream', ...cors(req) } });
  }
  const wh = await canWrite(req, env, v, meta);
  if (!wh) return fail(req, 'token', 403);
  const m = meta || { wh, files: {}, at: 0, size: 0 };
  if (req.method === 'PUT' && (what === 'file' || what === 'state')) {
    if (what === 'file' && !okFileId(id)) return fail(req, 'id');
    const buf = await req.arrayBuffer();
    if (!buf.byteLength || buf.byteLength > MAX_FILE) return fail(req, 'tamaño', 413);
    const prev = what === 'file' ? (m.files[id] || 0) : (m.state || 0);
    if (m.size - prev + buf.byteLength > MAX_VAULT) return fail(req, 'lleno', 507);
    await env.PF.put(what === 'file' ? 'b:' + v + ':f:' + id : 'b:' + v + ':s', buf);
    if (what === 'file') m.files[id] = buf.byteLength; else { m.state = buf.byteLength; m.at = Date.now(); }
    m.size = m.size - prev + buf.byteLength;
    await env.PF.put('b:' + v + ':m', JSON.stringify(m));
    return json(req, { ok: true, at: m.at });
  }
  if (req.method === 'POST' && what === 'prune') { // borra comprobantes que ya no están en el teléfono
    const d = await req.json().catch(() => null);
    const keep = new Set(Array.isArray(d && d.keep) ? d.keep : []);
    for (const fid of Object.keys(m.files)) if (!keep.has(fid)) { await env.PF.delete('b:' + v + ':f:' + fid); m.size -= m.files[fid]; delete m.files[fid]; }
    await env.PF.put('b:' + v + ':m', JSON.stringify(m));
    return json(req, { ok: true });
  }
  if (req.method === 'DELETE' && !what) {
    for (const fid of Object.keys(m.files)) await env.PF.delete('b:' + v + ':f:' + fid);
    await env.PF.delete('b:' + v + ':s'); await env.PF.delete('b:' + v + ':m');
    return json(req, { ok: true });
  }
  return fail(req, 'ruta', 404);
}

// ---------- noticias del clima ----------
// Solo titulares, fecha, imagen y enlace de los canales RSS públicos de cada medio (hechos para lectores de noticias).
export const FEEDS = {
  en: [{ src: 'PIX11', url: 'https://pix11.com/weather/feed/', all: true }],
  es: [{ src: 'Telemundo 47', url: 'https://www.telemundo47.com/noticias/local/feed/', all: false, noDesc: true }]
};
const KW_ES = /(clima|tiempo|lluvi|nieve|nevad|torment|viento|inundaci|calor|fr[ií]o|temperatura|hurac[aá]n|granizo|pron[oó]stico|alerta meteorol|ola de|helad|neblina|tornado)/i;
const unx = t => String(t || '').replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, '$1').replace(/<[^>]+>/g, ' ').replace(/&#(\d+);/g, (m, n) => String.fromCharCode(+n)).replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/&#039;|&apos;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&nbsp;/g, ' ').replace(/\s+/g, ' ').trim();
const tag = (x, n) => { const m = x.match(new RegExp('<' + n + '(?:\\s[^>]*)?>([\\s\\S]*?)</' + n + '>', 'i')); return m ? m[1] : ''; };
function parseDate(t) { t = unx(t); let d = Date.parse(t); if (isNaN(d)) d = Date.parse(t.replace(/^\w+,\s*/, '') + ' EST'); return isNaN(d) ? 0 : d; }
export function parseFeed(xml, f, lang) {
  return (String(xml).match(/<item[\s>][\s\S]*?<\/item>/gi) || []).map(it => {
    const img = (it.match(/<enclosure[^>]+url="([^"]+)"[^>]*type="image/i) || it.match(/<media:content[^>]+url="([^"]+)"/i) || it.match(/<media:thumbnail[^>]+url="([^"]+)"/i) || [])[1] || '';
    const link = unx(tag(it, 'link')) || unx(tag(it, 'guid'));
    return { title: unx(tag(it, 'title')).slice(0, 200), url: link, t: parseDate(tag(it, 'pubDate')), desc: f.noDesc ? '' : unx(tag(it, 'description')).slice(0, 220), img: /^https:\/\//.test(img) ? img.replace(/&amp;/g, '&') : '', src: f.src, lang };
  }).filter(n => n.title && /^https:\/\//.test(n.url) && (f.all || KW_ES.test(n.title)));
}
async function news(req, env, lang) {
  const langs = lang === 'all' ? ['es', 'en'] : (lang === 'en' ? ['en'] : ['es']), key = 'news:' + langs.join(''), now = Date.now();
  const cached = await env.PF.get(key, 'json');
  if (cached && now - cached.t < 20 * 6e4) return json(req, { ok: true, t: cached.t, items: cached.items });
  let items = [], okAny = false;
  for (const l of langs) for (const f of FEEDS[l]) {
    try { const r = await fetch(f.url, { headers: { 'User-Agent': 'PagosFijos/1.0 (+https://anclaapp.github.io/pagos-fijos/)', Accept: 'application/rss+xml, application/xml' }, cf: { cacheTtl: 600 } }); if (!r.ok) continue; items = items.concat(parseFeed(await r.text(), f, l)); okAny = true; } catch (e) {}
  }
  if (!okAny) return cached ? json(req, { ok: true, t: cached.t, items: cached.items, stale: true }) : fail(req, 'sin noticias', 502);
  const seen = new Set();
  items = items.filter(n => n.t && now - n.t < 10 * 864e5 && n.t < now + 36e5 && !seen.has(n.url) && seen.add(n.url)).sort((a, b) => b.t - a.t).slice(0, 30);
  await env.PF.put(key, JSON.stringify({ t: now, items }));
  return json(req, { ok: true, t: now, items });
}

// ---------- TV en vivo: qué canales oficiales de YouTube están transmitiendo ahora ----------
// Solo canales de la lista (nunca uno que mande el teléfono). Se revisa como mucho cada 10 minutos.
const LIVE_CH = ['UCRwA1NUcUnwsly35ikGhp0A', 'UCUsm-fannqOY02PNN67C0KA', 'UCBi2mrWuNuyYy4gbM6fU18Q', 'UC8p1vwvWtl6T73JiExfWs1g', 'UCeY0bbntWzzVIaj2z3QigXg', 'UCJg9wBPyKMNA5sRDnvzmkdg', 'UC1FbPiXx59_ltnFVx7IxWow'];
function parseLive(html) {
  const v = (String(html).match(/<link rel="canonical" href="https:\/\/www\.youtube\.com\/watch\?v=([\w-]{11})"/) || [])[1] || '';
  const live = !!v && /"isLiveNow":true|"isLive":true/.test(html);
  const embed = !/"playableInEmbed":false/.test(html);
  // si YouTube dice que no se puede ver (bloqueado por país, requiere cuenta, etc.), se trata como apagado
  const blocked = /"playabilityStatus":\{"status":"(UNPLAYABLE|LOGIN_REQUIRED|ERROR|CONTENT_CHECK_REQUIRED)"/.test(html);
  return { v: live && !blocked ? v : '', live: live && !blocked, embed };
}
async function liveNow(req, env) {
  const now = Date.now(), cached = await env.PF.get('live', 'json');
  if (cached && now - cached.t < 10 * 6e4) return json(req, { ok: true, t: cached.t, ch: cached.ch });
  const ch = {};
  await Promise.all(LIVE_CH.map(async id => {
    try {
      const r = await fetch('https://www.youtube.com/channel/' + id + '/live', { headers: { 'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15', 'Accept-Language': 'en-US,en;q=0.8', Cookie: 'CONSENT=YES+1' } });
      ch[id] = r.ok ? parseLive(await r.text()) : { v: '', live: false, embed: true };
    } catch (e) { ch[id] = (cached && cached.ch[id]) || { v: '', live: false, embed: true }; }
  }));
  await env.PF.put('live', JSON.stringify({ t: now, ch }));
  return json(req, { ok: true, t: now, ch });
}

export default {
  async fetch(req, env) {
    if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors(req) });
    const url = new URL(req.url), p = url.pathname.replace(/\/+$/, '').split('/').filter(Boolean);
    try {
      if (p[0] !== 'api') return new Response('Pagos Fijos', { headers: cors(req) });
      if (p[1] === 'vapid' && req.method === 'GET') return json(req, { ok: true, key: (await vapid(env)).pub });
      if (p[1] === 'push' && p[2] === 'save' && req.method === 'POST') return pushSave(req, env);
      if (p[1] === 'push' && p[2] === 'test' && req.method === 'POST') return pushTest(req, env);
      if (p[1] === 'vault') return vault(req, env, p.slice(2));
      if (p[1] === 'ping') return json(req, { ok: true, v: 1 });
      if (p[1] === 'live' && req.method === 'GET') return liveNow(req, env);
      if (p[1] === 'news' && req.method === 'GET') return news(req, env, url.searchParams.get('lang') || 'all');
      return fail(req, 'ruta', 404);
    } catch (e) {
      return fail(req, 'error', 500);
    }
  },
  async scheduled(event, env, ctx) {
    ctx.waitUntil(runDue(env));
  }
};
