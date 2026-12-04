// Servidor de prueba local: corre worker.js con un KV en memoria y guarda los avisos "enviados".
// Uso: node server/test/dev-server.mjs 8790
import http from 'node:http';
import worker, { runDue } from '../worker.js';
const port = Number(process.argv[2] || 8790);
const m = new Map();
const env = { PF: {
  async get(k, t) { if (!m.has(k)) return null; const v = m.get(k); if (t === 'json') return JSON.parse(v); if (t === 'arrayBuffer') return typeof v === 'string' ? new TextEncoder().encode(v).buffer : v; return v; },
  async put(k, v) { m.set(k, v instanceof ArrayBuffer ? v.slice(0) : v); },
  async delete(k) { m.delete(k); },
  async list({ prefix }) { return { keys: [...m.keys()].filter(k => k.startsWith(prefix)).map(name => ({ name })), list_complete: true }; } } };
const sent = [];
globalThis.fetch = async (url, init) => { sent.push({ url, size: init.body.length }); return new Response(null, { status: 201 }); };
http.createServer(async (q, s) => {
  const chunks = []; for await (const c of q) chunks.push(c); const body = Buffer.concat(chunks);
  if (q.url === '/__cron') { const n = await runDue(env, Date.now() + Number(new URL(q.url, 'http://x').searchParams.get('ahead') || 0)); s.end(JSON.stringify({ n })); return; }
  if (q.url.startsWith('/__cron?')) { const ahead = Number(new URL(q.url, 'http://x').searchParams.get('ahead') || 0); const n = await runDue(env, Date.now() + ahead); s.end(JSON.stringify({ n })); return; }
  if (q.url === '/__state') { const out = {}; for (const [k, v] of m) out[k] = typeof v === 'string' ? JSON.parse(v) : { bytes: v.byteLength }; s.setHeader('Access-Control-Allow-Origin', '*'); s.end(JSON.stringify({ kv: out, sent })); return; }
  const req = new Request('http://localhost:' + port + q.url, { method: q.method, headers: q.headers, body: ['GET', 'HEAD', 'OPTIONS'].includes(q.method) ? undefined : body });
  const r = await worker.fetch(req, env);
  s.writeHead(r.status, Object.fromEntries(r.headers)); s.end(Buffer.from(await r.arrayBuffer()));
}).listen(port, () => console.log('servidor de prueba en', port));
