"""Pruebas de la etapa 2: avisos en el teléfono y respaldo automático cifrado.

Corre la app y una copia local del servidor (server/test/dev-server.mjs, con KV en memoria).
El permiso de avisos y la suscripción del teléfono se simulan; el cifrado real del aviso
se comprueba aparte en server/test/verify_push.py.

Uso:  python3 tests/run_tests_etapa2.py
"""
from datetime import datetime
from zoneinfo import ZoneInfo
import asyncio, base64, http.server, json, os, socketserver, subprocess, sys, threading, time, urllib.request
from playwright.async_api import async_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, 'tests', 'fixtures')
PORT, API = 8799, 8790
URL = f'http://localhost:{PORT}/index.html'
STATE = json.load(open(os.path.join(FIX, 'estado.json'), encoding='utf-8'))
results = []
NY = ZoneInfo('America/New_York')
hm = lambda ms: datetime.fromtimestamp(ms / 1000, NY).strftime('%H:%M')

STUB = """
Notification.requestPermission=async()=>'granted';
try{Object.defineProperty(Notification,'permission',{get:()=>'granted'})}catch(e){}
(()=>{let cur=null;const b=x=>btoa(String.fromCharCode(...x)).replace(/\\+/g,'-').replace(/\\//g,'_').replace(/=+$/,'');
 PushManager.prototype.subscribe=async function(o){const kp=await crypto.subtle.generateKey({name:'ECDH',namedCurve:'P-256'},true,['deriveBits']);
   const pub=new Uint8Array(await crypto.subtle.exportKey('raw',kp.publicKey)),auth=crypto.getRandomValues(new Uint8Array(16));
   cur={endpoint:'https://web.push.apple.com/prueba-'+Math.random().toString(36).slice(2),options:o,toJSON(){return{endpoint:this.endpoint,keys:{p256dh:b(pub),auth:b(auth)}}},unsubscribe:async()=>{cur=null;return true}};return cur};
 PushManager.prototype.getSubscription=async function(){return cur};})();
localStorage.setItem('pf-api','http://localhost:%d');
""" % API


def serve():
    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k): super().__init__(*a, directory=ROOT, **k)
        def log_message(self, *a): pass
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.ThreadingTCPServer(('localhost', PORT), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()


def server_state():
    return json.loads(urllib.request.urlopen(f'http://localhost:{API}/__state').read())


def cron(ahead_ms):
    return json.loads(urllib.request.urlopen(f'http://localhost:{API}/__cron?ahead={int(ahead_ms)}').read())['n']


def check(name, ok, info=''):
    results.append((name, bool(ok)))
    print(('  OK   ' if ok else '  FALLA') + ' ' + name + (f'  ({info})' if info and not ok else ''))


async def device(br, seed=None):
    ctx = await br.new_context(viewport={'width': 393, 'height': 852}, timezone_id='America/New_York')
    await ctx.add_init_script(STUB)
    pg = await ctx.new_page()
    pg.errs = []
    pg.on('pageerror', lambda e: pg.errs.append(str(e)))
    if seed is not None:
        await pg.goto(f'http://localhost:{PORT}/tests/fixtures/estado.json')
        await pg.evaluate("""async s=>{await new Promise((res,rej)=>{const q=indexedDB.open('pagosfijos',1);
            q.onupgradeneeded=()=>q.result.createObjectStore('kv');
            q.onsuccess=()=>{const t=q.result.transaction('kv','readwrite');t.objectStore('kv').put(s,'state');t.oncomplete=()=>{q.result.close();res()};t.onerror=rej};q.onerror=rej})}""", seed)
    await pg.goto(URL)
    await pg.evaluate("navigator.serviceWorker.ready.then(()=>1)")
    await pg.wait_for_timeout(600)
    return ctx, pg


async def main():
    serve()
    srv = subprocess.Popen(['node', os.path.join(ROOT, 'server', 'test', 'dev-server.mjs'), str(API)], stdout=subprocess.PIPE)
    srv.stdout.readline()
    try:
        async with async_playwright() as p:
            br = await p.chromium.launch()
            seed = json.loads(json.dumps(STATE)); seed['mode'] = 'classic'
            img = 'data:image/jpeg;base64,' + base64.b64encode(open(os.path.join(FIX, 'recibo.jpg'), 'rb').read()).decode()
            for x in seed['pays']:
                if x['id'] == 'int_2026-12': x['photo'] = img

            print('1. Avisos en el teléfono')
            ctx, pg = await device(br, seed)
            await pg.click('.tab[data-view="set"]'); await pg.wait_for_timeout(200)
            await pg.click('.setr[data-t="Avisos en el teléfono"]'); await pg.wait_for_timeout(400)
            check('Muestra el botón para activar', await pg.is_visible('#pushOn'))
            await pg.click('#pushOn')
            await pg.wait_for_selector('#pushOpts:not([hidden])', timeout=10000)
            st = server_state()
            rec = next((v for k, v in st['kv'].items() if k.startswith('p:')), None)
            check('El servidor recibió los avisos', rec and len(rec['items']) > 3, rec and len(rec['items']))
            titles = [i['title'] for i in rec['items']]
            check('Incluye "vence en N días" y "vence hoy"', any('vence en' in t for t in titles) and any('vence hoy' in t for t in titles), titles[:6])
            check('Nada para lo ya pagado (Internet de diciembre)', not any(i['tag'].startswith('int_2026-12') for i in rec['items']))
            check('Todos a las 9:00 a. m. (hora de Nueva York)', all(hm(i['at']) == '09:00' for i in rec['items']))
            check('Dice cuándo es el próximo aviso', 'Próximo aviso' in await pg.inner_text('#pushNote'))
            await pg.select_option('#pushHour', '7')
            await pg.wait_for_timeout(5000)
            rec = next(v for k, v in server_state()['kv'].items() if k.startswith('p:'))
            check('Cambiar la hora actualiza el servidor', all(hm(i['at']) == '07:00' for i in rec['items']))
            await pg.uncheck('#pushAmt'); await pg.wait_for_timeout(5000)
            rec = next(v for k, v in server_state()['kv'].items() if k.startswith('p:'))
            check('Sin montos si lo desactivas', not any('$' in i['body'] for i in rec['items']))
            await pg.evaluate('dismissSheet()'); await pg.wait_for_timeout(500); await pg.click('.tab[data-view="home"]')
            await pg.click('[data-act="quickPay"][data-id="bas"]')
            await pg.wait_for_timeout(5000)
            rec = next(v for k, v in server_state()['kv'].items() if k.startswith('p:'))
            check('Al pagar, se quitan los avisos de ese pago', not any(i['tag'].startswith('bas_2026-12') for i in rec['items']))
            first = rec['items'][0]['at']
            n = cron(first - time.time() * 1000 + 60e3)
            st = server_state()
            check('A su hora el servidor manda los avisos', n > 0 and len(st['sent']) == n, n)
            await pg.click('.tab[data-view="set"]'); await pg.wait_for_timeout(150); await pg.click('.setr[data-t="Avisos en el teléfono"]'); await pg.wait_for_timeout(350)
            await pg.click('#pushOff'); await pg.wait_for_timeout(800)
            check('Desactivar borra los avisos del servidor', not any(k.startswith('p:') for k in server_state()['kv']))
            check('Sin errores', not pg.errs, pg.errs)

            print('2. Respaldo automático cifrado')
            await pg.evaluate("setOpen('Respaldo automático')"); await pg.wait_for_timeout(400)
            await pg.click('#vaultOn')
            key = (await pg.inner_text('#vkText')).strip()
            check('Da una clave de recuperación', len(key.replace('-', '')) == 28, key)
            check('No deja activar sin confirmar que la guardó', await pg.is_disabled('#vkGo'))
            await pg.check('#vkOk'); await pg.click('#vkGo')
            await pg.wait_for_selector('#vaultOpts:not([hidden])', timeout=20000)
            kv = server_state()['kv']
            meta = next(v for k, v in kv.items() if k.startswith('b:') and k.endswith(':m'))
            check('Subió los datos y el comprobante', meta['at'] > 0 and len(meta['files']) == 1)
            blobs = [k for k in kv if k.startswith('b:') and ':f:' in k]
            raw = urllib.request.urlopen(f'http://localhost:{API}/api/vault/' + blobs[0].split(':')[1] + '/state').read()
            check('En el servidor todo está cifrado (no se lee "Internet")', b'Internet' not in raw and b'pagosfijos' not in raw)
            check('Dice la hora del último respaldo', 'Último respaldo' in await pg.inner_text('#vaultNote'))
            await ctx.close()

            print('3. Recuperar en otro teléfono con la clave')
            ctx, pg = await device(br)
            await pg.click('[data-pick="classic"]')
            await pg.click('.tab[data-view="set"]'); await pg.wait_for_timeout(150); await pg.click('.setr[data-t="Respaldo automático"]'); await pg.wait_for_timeout(350)
            await pg.click('#vaultGet')
            await pg.fill('#vgKey', 'AAAA-BBBB-CCCC-DDDD-EEEE-FFFF-GGGG')
            await pg.click('#vgGo'); await pg.wait_for_timeout(800)
            check('Con una clave equivocada no encuentra nada', 'No encontré' in await pg.inner_text('#vgNote'))
            await pg.fill('#vgKey', key.lower().replace('-', ' '))
            await pg.click('#vgGo')
            await pg.wait_for_selector('#rsGo', timeout=10000)
            check('Muestra qué trae el respaldo antes de restaurar', '7' in await pg.inner_text('#panel .card'))
            await pg.click('#rsGo'); await pg.wait_for_timeout(1500)
            got = await pg.evaluate("""()=>new Promise(r=>{const q=indexedDB.open('pagosfijos');q.onsuccess=()=>{const t=q.result.transaction(['kv','files']);const a=t.objectStore('kv').get('state'),f=t.objectStore('files').getAll();t.oncomplete=()=>r({bills:a.result.bills.length,pays:a.result.pays.length,files:f.result.map(x=>x.blob.size)})}})""")
            check('Recupera pagos, registros y el comprobante', got['bills'] == 7 and got['pays'] == 12 and len(got['files']) == 1 and got['files'][0] > 1000, got)
            check('Queda con el respaldo automático activado', await pg.is_visible('#vaultOpts'))
            check('Sin errores', not pg.errs, pg.errs)
            await ctx.close()
            await br.close()
    finally:
        srv.terminate()
    bad = [n for n, ok in results if not ok]
    print(f'\n{len(results) - len(bad)} de {len(results)} pruebas pasaron.')
    sys.exit(1 if bad else 0)

asyncio.run(main())
