"""Pruebas automáticas de Pagos Fijos.

Abren la app en un navegador real (Chromium, con Playwright) y prueban lo importante:
datos, pagos, comprobantes, lector sin señal, respaldo, restaurar y el código de bloqueo.

Uso:  python3 tests/run_tests.py
Necesita: pip install playwright && playwright install chromium
"""
import asyncio, http.server, json, os, socketserver, sys, threading
from playwright.async_api import async_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, 'tests', 'fixtures')
PORT = 8799
URL = f'http://localhost:{PORT}/index.html'
STATE = json.load(open(os.path.join(FIX, 'estado.json'), encoding='utf-8'))
results = []


def serve():
    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k): super().__init__(*a, directory=ROOT, **k)
        def log_message(self, *a): pass
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.ThreadingTCPServer(('localhost', PORT), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()


def check(name, ok, info=''):
    results.append((name, bool(ok)))
    print(('  OK   ' if ok else '  FALLA') + ' ' + name + (f'  ({info})' if info and not ok else ''))


async def new_page(browser, seed=None, offline_ext=True):
    ctx = await browser.new_context(viewport={'width': 393, 'height': 852}, accept_downloads=True, service_workers='block')
    pg = await ctx.new_page()
    await pg.clock.install(time='2026-12-04T10:00:00')
    pg.errs = []
    pg.ext = []
    pg.on('pageerror', lambda e: pg.errs.append(str(e)))
    def on_req(r):
        if 'localhost' not in r.url and not r.url.startswith(('data:', 'blob:')):
            pg.ext.append(r.url)
    pg.on('request', on_req)
    if offline_ext:  # sin internet: cualquier pedido fuera de la app falla
        await ctx.route(lambda u: 'localhost' not in u, lambda r: r.abort())
    if seed is not None:
        await pg.goto(f'http://localhost:{PORT}/tests/fixtures/estado.json')
        await pg.evaluate("""async s=>{await new Promise((res,rej)=>{const q=indexedDB.open('pagosfijos',1);
            q.onupgradeneeded=()=>q.result.createObjectStore('kv');
            q.onsuccess=()=>{const t=q.result.transaction('kv','readwrite');t.objectStore('kv').put(s,'state');t.oncomplete=()=>{q.result.close();res()};t.onerror=rej};q.onerror=rej})}""", seed)
    await pg.goto(URL)
    await pg.wait_for_timeout(700)
    return ctx, pg


async def idb_state(pg):
    return await pg.evaluate("""()=>new Promise(r=>{const q=indexedDB.open('pagosfijos');q.onsuccess=()=>{const db=q.result;
        const t=db.transaction(['kv','files'],'readonly');const a=t.objectStore('kv').get('state'),f=t.objectStore('files').getAll(),u=t.objectStore('kv').get('copia-antes-de-v3');
        t.oncomplete=()=>{r({state:a.result,files:(f.result||[]).map(x=>({id:x.id,payId:x.payId,type:x.type,size:x.blob&&x.blob.size})),v3:!!u.result});db.close()}}})""")


async def open_bill(pg, bid):
    await pg.click(f'#v-home .item[data-bill="{bid}"]')
    await pg.wait_for_timeout(250)


async def main():
    serve()
    async with async_playwright() as p:
        br = await p.chromium.launch()

        print('1. Primer uso sin internet')
        ctx, pg = await new_page(br)
        check('Pide escoger el modo', await pg.is_visible('#picker'))
        check('No pide nada fuera de la app (letras incluidas)', not pg.ext, pg.ext)
        check('Las letras cargan desde la app', await pg.evaluate("document.fonts.ready.then(()=>document.fonts.check('600 16px Inter')&&document.fonts.check('700 20px \"Space Grotesk\"'))"))
        await pg.click('[data-pick="classic"]')
        check('App nueva: sin logo del diner', await pg.is_hidden('#brandLogo'))
        check('Sin errores', not pg.errs, pg.errs)
        await ctx.close()

        print('2. Pasar los comprobantes viejos a archivos aparte')
        seed = json.loads(json.dumps(STATE))
        seed['mode'] = 'classic'
        img = 'data:image/jpeg;base64,' + __import__('base64').b64encode(open(os.path.join(FIX, 'recibo.jpg'), 'rb').read()).decode()
        for x in seed['pays']:
            if x['id'] == 'int_2026-12':
                x['photo'] = img; x['photoHash'] = 'abc123'; x['ref'] = 'OLD-1'
        ctx, pg = await new_page(br, seed)
        st = await idb_state(pg)
        pay = next(x for x in st['state']['pays'] if x['id'] == 'int_2026-12')
        check('El pago ya no guarda la foto adentro', 'photo' not in pay)
        check('La foto quedó como archivo aparte', len(pay.get('files', [])) == 1 and any(f['payId'] == 'int_2026-12' and f['size'] > 1000 for f in st['files']))
        check('Guardó una copia antes de mover', st['v3'])
        check('Quien ya usaba la app conserva el logo del diner', await pg.is_visible('#brandLogo'))
        await open_bill(pg, 'int')
        await pg.wait_for_timeout(300)
        check('El detalle muestra el comprobante', await pg.locator('#panel [data-files] img').count() == 1)
        await pg.click('#panel [data-fview]')
        await pg.wait_for_timeout(300)
        check('Se puede ver en grande', await pg.is_visible('#vwBody img'))
        await pg.click('#vwClose')
        await pg.click('#panel [data-act="close"]')

        print('3. Pagar y que se quede guardado')
        await pg.click('[data-act="quickPay"][data-id="bas"]')
        await pg.wait_for_timeout(300)
        await pg.reload(); await pg.wait_for_timeout(700)
        st = await idb_state(pg)
        check('El pago de Basura sigue después de recargar', any(x['id'] == 'bas_2026-12' for x in st['state']['pays']))

        print('4. Comprobantes: foto, PDF con texto y PDF escaneado; lector sin internet')
        await open_bill(pg, 'bas')
        await pg.click('#panel [data-act="receipt"]')
        await pg.set_input_files('#rcFile', [os.path.join(FIX, 'factura.pdf'), os.path.join(FIX, 'escaneo.pdf')])
        await pg.wait_for_function("document.querySelectorAll('#rcFiles .fitem').length===2", timeout=20000)
        check('Acepta PDF (2 agregados)', True)
        await pg.click('#rcScan')
        await pg.wait_for_function("document.querySelector('#rcRef').value!==''", timeout=90000)
        ref = await pg.input_value('#rcRef'); inv = await pg.input_value('#rcInv')
        cands = await pg.locator('#rcCands [data-ref]').all_inner_texts()
        check('Lee el número de confirmación del PDF', ref == '7KQ2-88ZT', ref)
        check('Lee el número de factura del PDF', inv == 'INV-20931', inv)
        check('El PDF escaneado también se lee (como foto)', 'QX7731-B' in cands, cands)
        await pg.fill('#rcNotes', 'Pagado con la tarjeta del negocio')
        await pg.click('#panel [data-act="saveReceipt"]')
        await pg.wait_for_timeout(400)
        st = await idb_state(pg)
        pay = next(x for x in st['state']['pays'] if x['id'] == 'bas_2026-12')
        check('Guarda 2 archivos, la nota y los números', len(pay['files']) == 2 and pay['note'].startswith('Pagado') and pay['ref'] == '7KQ2-88ZT')
        check('Los PDF se guardan completos', all(f['type'] == 'application/pdf' for f in st['files'] if f['payId'] == 'bas_2026-12'))
        await open_bill(pg, 'bas')
        await pg.wait_for_timeout(600)
        check('El detalle muestra las 2 miniaturas', await pg.locator('#panel [data-files] img').count() == 2)
        await pg.click('#panel [data-fview] >> nth=0')
        await pg.wait_for_function("document.querySelectorAll('#vwBody img').length>0", timeout=20000)
        check('Abre el PDF en grande', True)
        await pg.click('#vwClose')
        await pg.click('#panel [data-act="close"]')

        print('5. Foto de comprobante y aviso de duplicado')
        await open_bill(pg, 'int')
        await pg.click('#panel [data-act="receipt"]')
        await pg.set_input_files('#rcFile', os.path.join(FIX, 'factura.pdf'))
        await pg.wait_for_timeout(1500)
        check('Avisa que el archivo ya está en otro pago', await pg.is_visible('#rcWarn'))
        await pg.click('#panel [data-act="close"]')

        print('6. Copia completa, restaurar con confirmación y deshacer')
        await pg.click('.tab[data-view="set"]'); await pg.wait_for_timeout(150); await pg.click('.setr[data-t="Respaldo en un archivo"]'); await pg.wait_for_timeout(350)
        async with pg.expect_download() as dl:
            await pg.click('#backupBtn')
        path = await (await dl.value).path()
        bk = json.load(open(path, encoding='utf-8'))
        check('La copia trae los comprobantes', bk['v'] == 3 and len(bk['files']) == 3, len(bk.get('files', [])))
        small = {'app': 'pagosfijos', 'v': 3, 'bills': [STATE['bills'][0]], 'pays': [], 'files': []}
        open('/tmp/pf-copia-chica.json', 'w').write(json.dumps(small))
        await pg.set_input_files('#restoreFile', '/tmp/pf-copia-chica.json')
        await pg.wait_for_timeout(300)
        check('Pregunta antes de restaurar', await pg.is_visible('#rsGo'))
        await pg.click('#panel [data-act="close"]')
        st = await idb_state(pg)
        check('Cancelar no cambia nada', len(st['state']['bills']) == len(STATE['bills']))
        await pg.set_input_files('#restoreFile', '/tmp/pf-copia-chica.json')
        await pg.wait_for_timeout(300)
        await pg.click('#rsGo'); await pg.wait_for_timeout(800)
        st = await idb_state(pg)
        check('Restaura la copia', len(st['state']['bills']) == 1 and not st['files'])
        check('Ofrece deshacer', await pg.is_visible('#undoRestore'))
        await pg.click('#undoRestore'); await pg.click('#undoRestore'); await pg.wait_for_timeout(800)
        st = await idb_state(pg)
        check('Deshacer vuelve a todo lo de antes, con comprobantes', len(st['state']['bills']) == len(STATE['bills']) and len(st['files']) == 3)

        print('7. Marcar no pagado borra sus comprobantes')
        await pg.click('.tab[data-view="home"]')
        await open_bill(pg, 'bas')
        await pg.click('#panel button[data-act="month"][data-month="2026-12"]')
        await pg.click('#panel [data-act="mUnpaid"]'); await pg.click('#panel [data-act="mUnpaid"]')
        await pg.wait_for_timeout(400)
        st = await idb_state(pg)
        check('Se borraron los 2 archivos de Basura', not any(f['payId'] == 'bas_2026-12' for f in st['files']))
        await pg.click('#panel [data-act="close"]')

        print('8. Nombre del negocio y código para abrir')
        await pg.click('.tab[data-view="set"]'); await pg.wait_for_timeout(150); await pg.click('.setr[data-t="Tu negocio"]'); await pg.wait_for_timeout(350)
        await pg.click('#bizDel')
        await pg.fill('#bizName', 'Mi Diner'); await pg.press('#bizName', 'Tab')
        await pg.evaluate('dismissSheet()'); await pg.wait_for_timeout(500); await pg.click('.tab[data-view="home"]')
        check('Sin logo sale el nombre del negocio', (await pg.inner_text('#brandName')) == 'Mi Diner' and await pg.is_visible('#brandName'))
        await pg.click('.tab[data-view="set"]'); await pg.wait_for_timeout(150); await pg.click('.setr[data-t="Código para abrir la app"]'); await pg.wait_for_timeout(350)
        await pg.click('#pinSet')
        await pg.fill('#pinA', '2580'); await pg.fill('#pinB', '2580'); await pg.click('#pinGo')
        await pg.wait_for_timeout(500)
        await pg.reload(); await pg.wait_for_timeout(700)
        check('Al abrir pide el código', await pg.is_visible('#lock'))
        for k in '1111':
            await pg.click(f'#lockKeys [data-k="{k}"]')
        await pg.wait_for_timeout(400)
        check('Código equivocado: no entra', await pg.is_visible('#lock') and 'incorrecto' in await pg.inner_text('#lockMsg'))
        for k in '2580':
            await pg.click(f'#lockKeys [data-k="{k}"]')
        await pg.wait_for_timeout(400)
        check('Código correcto: entra', await pg.is_hidden('#lock'))
        check('Nunca guarda el código en claro', '2580' not in await pg.evaluate("localStorage.getItem('pf-lock')"))
        check('Sin errores en toda la prueba', not pg.errs, pg.errs)
        check('No pidió nada fuera de la app', not pg.ext, pg.ext)
        await ctx.close()
        await br.close()

    bad = [n for n, ok in results if not ok]
    print(f'\n{len(results) - len(bad)} de {len(results)} pruebas pasaron.')
    sys.exit(1 if bad else 0)

asyncio.run(main())
