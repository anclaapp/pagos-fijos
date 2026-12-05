// Pruebas del servidor sin Cloudflare: KV y fetch falsos. Uso: node server/test/server.test.mjs
import worker, { runDue } from '../worker.js';
import { writeFileSync } from 'node:fs';
let pass = 0, fail = 0;
const ok = (name, c, info = '') => { c ? pass++ : fail++; console.log((c ? '  OK   ' : '  FALLA ') + name + (c ? '' : '  ' + info)); };
class KV { constructor() { this.m = new Map(); }
  async get(k, t) { if (!this.m.has(k)) return null; const v = this.m.get(k); if (t === 'json') return JSON.parse(v); if (t === 'arrayBuffer') return v instanceof ArrayBuffer ? v : new TextEncoder().encode(v).buffer; return v; }
  async put(k, v) { this.m.set(k, v instanceof ArrayBuffer ? v.slice(0) : v); }
  async delete(k) { this.m.delete(k); }
  async list({ prefix }) { return { keys: [...this.m.keys()].filter(k => k.startsWith(prefix)).map(name => ({ name })), list_complete: true }; } }
const env = { PF: new KV() };
const O = 'https://anclaapp.github.io';
const call = (method, path, body, headers = {}) => worker.fetch(new Request('https://x.workers.dev' + path, { method, headers: { Origin: O, 'Content-Type': 'application/json', ...headers }, body: body == null ? undefined : (body instanceof Uint8Array ? body : JSON.stringify(body)) }), env);
const b64u = b => Buffer.from(b).toString('base64url');

// suscripción falsa de un teléfono
const ua = await crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, true, ['deriveBits']);
const uaPub = new Uint8Array(await crypto.subtle.exportKey('raw', ua.publicKey));
const auth = crypto.getRandomValues(new Uint8Array(16));
const sub = { endpoint: 'https://web.push.apple.com/abc123', keys: { p256dh: b64u(uaPub), auth: b64u(auth) } };
const sent = [];
globalThis.fetch = async (url, init) => { sent.push({ url, init }); return new Response(null, { status: 201 }); };

console.log('Servidor');
let r = await call('GET', '/api/vapid'); let j = await r.json();
ok('Crea la llave pública VAPID', j.ok && Buffer.from(j.key, 'base64url').length === 65);
ok('CORS solo para la app', r.headers.get('Access-Control-Allow-Origin') === O);
const id = 'a'.repeat(32), token = 'b'.repeat(40), now = Date.now();
r = await call('POST', '/api/push/save', { id, token, sub, items: [{ at: now - 60e3, title: 'Basura vence hoy', body: '$85.00', tag: 'bas' }, { at: now + 864e5, title: 'Luz', body: 'mañana', tag: 'luz' }, { at: now + 400 * 864e5, title: 'lejos' }] });
j = await r.json(); ok('Guarda los avisos (descarta los muy lejanos)', j.ok && j.items === 2, JSON.stringify(j));
r = await call('POST', '/api/push/save', { id, token: 'c'.repeat(40), sub, items: [] });
ok('Otro token no puede cambiarlos', r.status === 403);
const n = await runDue(env, now);
ok('A la hora manda solo el aviso que toca', n === 1 && sent.length === 1);
const rec = JSON.parse(env.PF.m.get('p:' + id));
ok('Quita el aviso enviado y deja el otro', rec.items.length === 1 && rec.items[0].tag === 'luz');
const req0 = sent[0];
writeFileSync('/tmp/pf-push.json', JSON.stringify({ body: Buffer.from(req0.init.body).toString('base64'), auth: req0.init.headers.Authorization,
  uaPriv: (await crypto.subtle.exportKey('jwk', ua.privateKey)), authSecret: b64u(auth), vapidPub: JSON.parse(env.PF.m.get('vapid')).pub, endpoint: sub.endpoint }));
ok('Encabezados de Web Push', req0.init.headers['Content-Encoding'] === 'aes128gcm' && /^vapid t=.+, k=/.test(req0.init.headers.Authorization));
globalThis.fetch = async () => new Response(null, { status: 410 });
await call('POST', '/api/push/save', { id, token, sub, items: [{ at: now - 1000, title: 'x' }] });
await runDue(env, now);
ok('Si el teléfono quitó el permiso, borra su registro', !env.PF.m.has('p:' + id));

console.log('Respaldo');
const v = 'd'.repeat(32), wt = 'e'.repeat(64);
r = await call('PUT', `/api/vault/${v}/file/f1`, new Uint8Array([1, 2, 3, 4]), { 'X-Token': wt, 'Content-Type': 'application/octet-stream' });
ok('Sube un comprobante cifrado', (await r.json()).ok);
r = await call('PUT', `/api/vault/${v}/state`, new Uint8Array([9, 9, 9]), { 'X-Token': wt, 'Content-Type': 'application/octet-stream' });
ok('Sube los datos cifrados', (await r.json()).ok);
r = await call('PUT', `/api/vault/${v}/state`, new Uint8Array([0]), { 'X-Token': 'f'.repeat(64), 'Content-Type': 'application/octet-stream' });
ok('Otro token no puede sobrescribir', r.status === 403);
j = await (await call('GET', `/api/vault/${v}/index`)).json();
ok('Índice con el comprobante', j.ok && j.files.join() === 'f1' && j.at > 0);
const st = new Uint8Array(await (await call('GET', `/api/vault/${v}/state`)).arrayBuffer());
ok('Devuelve los datos tal cual', st.join() === '9,9,9');
await call('POST', `/api/vault/${v}/prune`, { keep: [] }, { 'X-Token': wt });
j = await (await call('GET', `/api/vault/${v}/index`)).json();
ok('Limpia comprobantes que ya no existen', j.files.length === 0);
r = await call('GET', `/api/vault/NO-ES-ID/state`);
ok('Rechaza un id inválido', r.status === 400);
console.log('Noticias');
const now2 = new Date();
const rssEn = `<rss><channel><item><title>Rain returns to NY &amp; NJ</title><link>https://pix11.com/weather/a/</link><pubDate>${now2.toUTCString()}</pubDate><description><![CDATA[<p>Showers tonight</p>]]></description><enclosure url="https://pix11.com/img.jpg" type="image/jpeg"/></item><item><title>Old</title><link>https://pix11.com/old/</link><pubDate>Mon, 01 Jan 2024 10:00:00 +0000</pubDate></item></channel></rss>`;
const d2 = now2.toLocaleString('en-US', { weekday: 'short', month: 'short', day: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true, timeZone: 'America/New_York' }).replace(/,/g, '').replace(/^(\w+) /, '$1, ');
const rssEs = `<rss><channel><item><title>Fuertes lluvias e inundaciones en Queens</title><link>https://www.telemundo47.com/a/</link><pubDate>${d2}</pubDate><description>texto que no corresponde</description><media:content url="https://www.telemundo47.com/i.jpg"/></item><item><title>Robo en El Bronx</title><link>https://www.telemundo47.com/b/</link><pubDate>${d2}</pubDate></item></channel></rss>`;
globalThis.fetch = async u => new Response(String(u).includes('pix11') ? rssEn : rssEs, { status: 200 });
j = await (await call('GET', '/api/news?lang=all')).json();
ok('Junta noticias en inglés y español', j.ok && j.items.some(n => n.lang === 'en') && j.items.some(n => n.lang === 'es'), JSON.stringify(j).slice(0, 300));
ok('En español solo las del clima', j.items.filter(n => n.lang === 'es').length === 1 && j.items.find(n => n.lang === 'es').title.includes('lluvias'));
ok('No muestra noticias viejas', !j.items.some(n => n.title === 'Old'));
ok('Título, fecha, imagen, medio y enlace', j.items.every(n => n.title && n.t && n.src && /^https:/.test(n.url)) && j.items.find(n => n.lang === 'en').img === 'https://pix11.com/img.jpg');
ok('No usa descripciones que no corresponden (Telemundo)', j.items.find(n => n.lang === 'es').desc === '');
globalThis.fetch = async () => { throw new Error('caído'); };
j = await (await call('GET', '/api/news?lang=all')).json();
ok('Si las fuentes fallan, usa lo guardado', j.ok && j.items.length === 2);
console.log('TV en vivo');
globalThis.fetch = async u => { const s = String(u); if (s.includes('UCRwA1NUcUnwsly35ikGhp0A')) return new Response('<link rel="canonical" href="https://www.youtube.com/watch?v=abcDEF12345">"isLiveNow":true "playableInEmbed":true', { status: 200 }); if (s.includes('UC1FbPiXx59_ltnFVx7IxWow')) return new Response('<link rel="canonical" href="https://www.youtube.com/watch?v=zzzzzzzzzzz">"isLiveNow":true "playableInEmbed":false', { status: 200 }); return new Response('<link rel="canonical" href="https://www.youtube.com/channel/x">', { status: 200 }); };
j = await (await call('GET', '/api/live')).json();
ok('Dice qué canal transmite y su video', j.ok && j.ch.UCRwA1NUcUnwsly35ikGhp0A.live && j.ch.UCRwA1NUcUnwsly35ikGhp0A.v === 'abcDEF12345');
ok('Marca si no se puede ver dentro de la app', j.ch.UC1FbPiXx59_ltnFVx7IxWow.live && j.ch.UC1FbPiXx59_ltnFVx7IxWow.embed === false);
globalThis.fetch = async u => new Response('<link rel="canonical" href="https://www.youtube.com/watch?v=blockBLOCK1">"isLiveNow":true "playabilityStatus":{"status":"UNPLAYABLE","reason":"not available in your country"}', { status: 200 });
await env.PF.delete('live');
const jb = await (await call('GET', '/api/live')).json();
ok('Si el video está bloqueado, lo marca apagado', jb.ch.UCRwA1NUcUnwsly35ikGhp0A.live === false && !jb.ch.UCRwA1NUcUnwsly35ikGhp0A.v);
ok('Los que no transmiten quedan apagados', j.ch.UCBi2mrWuNuyYy4gbM6fU18Q.live === false && !j.ch.UCBi2mrWuNuyYy4gbM6fU18Q.v);
console.log(`\n${pass} de ${pass + fail} pruebas del servidor pasaron.`);
process.exit(fail ? 1 : 0);
