"""Pruebas del calendario: fondo y festivos del mes, solo el lado elegido, cumpleaños y recordatorios.
Uso:  python3 tests/run_tests_calendario.py  [carpeta para capturas]
"""
import asyncio, json, os, sys
from playwright.async_api import async_playwright
sys.path.insert(0, os.path.dirname(__file__))
import run_tests_clima as C

SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
check = C.check


async def main():
    C.PORT = 8798; C.URL = f'http://localhost:{C.PORT}/index.html'
    C.serve()
    async with async_playwright() as p:
        br = await p.chromium.launch()
        ctx = await br.new_context(viewport={'width': 393, 'height': 852}, device_scale_factor=2, has_touch=True, service_workers='block')
        st = json.loads(json.dumps(C.STATE)); st['mode'] = 'dynamic'; st['kind'] = 'personal'
        await ctx.add_init_script("localStorage.setItem('pagosfijos-v1',%s)" % json.dumps(json.dumps(st)))
        await ctx.route('**/*', C.router)
        pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(C.URL); await pg.wait_for_timeout(900)
        print('1. Festivos y fondo')
        h = await pg.evaluate("[holidays(2026,11).map(x=>x.d+' '+x.n),holidays(2026,10).find(x=>/Gracias/.test(x.n)).d,holidays(2026,4).find(x=>/Madres \\(EE/.test(x.n)).d,holidays(2026,5).find(x=>/Padre/.test(x.n)).d,holidays(2026,8).map(x=>x.n).join('|'),holidays(2026,2)[0].n,holidays(2026,3).find(x=>x.n==='Pascua').d]")
        check('Diciembre: Navidad el 25', '25 Navidad' in h[0])
        check('Acción de Gracias 2026 = 26 nov', h[1] == 26)
        check('Día de las Madres 2026 = 10 may', h[2] == 10)
        check('Día del Padre 2026 = 21 jun', h[3] == 21)
        check('Septiembre: independencias', 'México' in h[4] and 'Centroamérica' in h[4])
        check('Marzo: San Patricio', h[5] == 'San Patricio')
        check('Pascua 2026 = 5 abr', h[6] == 5)
        check('Fondo animado del mes en el calendario', await pg.locator('#calTile canvas.sfx').count() == 1)
        check('Próximo festivo en la tarjeta', 'Navidad' in await pg.inner_text('#calTile') or 'Guadalupe' in await pg.inner_text('#calTile') or 'Nochebuena' in await pg.inner_text('#calTile'))
        if SHOTS: await pg.screenshot(path=f'{SHOTS}/k1_pagos.png', full_page=True)
        print('2. Solo el lado elegido')
        await pg.click('#calTile'); await pg.wait_for_timeout(500)
        check('Título dice Personal', 'Personal' in await pg.inner_text('#sheetTitle'))
        check('Sin botones Todo/Negocio/Personal', await pg.locator('#panel [data-calkind]:visible').count() == 0)
        check('Festivos del mes listados', 'Navidad' in await pg.inner_text('#calHol'))
        print('3. Cumpleaños')
        await pg.click('#panel [data-act=evNew]'); await pg.wait_for_timeout(300)
        await pg.fill('#evName', 'Rosa'); await pg.fill('#evDate', '2026-12-05'); await pg.fill('#evYear', '1985')
        await pg.click('[data-act=evSave]'); await pg.wait_for_timeout(500)
        ev = await pg.evaluate('__S().events')
        check('Se guarda en Personal, cada año', len(ev) == 1 and ev[0]['kind'] == 'personal' and ev[0]['m'] == 11 and ev[0]['d'] == 5 and ev[0]['y'] == 1985)
        await pg.evaluate("__S().calSel=new Date(2026,11,5);__S().calMonth=new Date(2026,11,1);openWin(()=>winView('cal'))"); await pg.wait_for_timeout(400)
        check('Aparece en el calendario con su punto', await pg.locator('#calGrid .d-ev').count() >= 1 and 'Rosa' in await pg.inner_text('#calList'))
        await pg.click('#calList .evi'); await pg.wait_for_timeout(400)
        check('Ventana con animación de globos', await pg.locator('.bday .bl').count() == 7)
        t1 = await pg.input_value('#bdTxt')
        check('Mensaje listo con el nombre y la edad', 'Rosa' in t1)
        await pg.click('[data-act=bdOther]'); t2 = await pg.input_value('#bdTxt')
        check('Otro mensaje', t2 != t1 and 'Rosa' in t2)
        if SHOTS: await pg.screenshot(path=f'{SHOTS}/k2_cumple.png')
        await pg.evaluate('dismissSheet()'); await pg.wait_for_timeout(500)
        await pg.evaluate("setKind('negocio')"); await pg.wait_for_timeout(300)
        check('No sale en Negocio', await pg.evaluate("evOn('negocio',new Date(2026,11,5)).length") == 0)
        await pg.evaluate("location.reload()"); await pg.wait_for_timeout(1200)
        check('Sigue guardado al reabrir', await pg.evaluate('__S().events.length') == 1)
        print('3b. Deslizar entre opciones')
        await pg.evaluate("evForm(null,new Date(2026,11,9))"); await pg.wait_for_timeout(400)
        await pg.evaluate('''(()=>{const el=document.querySelector('#panel .note');const mk=(type,x)=>{const t=new Touch({identifier:1,target:el,clientX:x,clientY:300});el.dispatchEvent(new TouchEvent(type,{bubbles:true,touches:type==='touchend'?[]:[t],changedTouches:[t]}))};mk('touchstart',300);mk('touchend',120)})()''')
        await pg.wait_for_timeout(300)
        check('Deslizar a la izquierda pasa a Recordatorio', await pg.get_attribute('[data-evt=yr]', 'aria-pressed') == 'true' and await pg.is_hidden('#evYearL'))
        await pg.evaluate('dismissSheet()'); await pg.wait_for_timeout(500)
        print('4. Buscar fecha')
        await pg.evaluate("setKind('personal')"); await pg.wait_for_timeout(200)
        await pg.click('#calTile'); await pg.wait_for_timeout(500)
        await pg.click('#calTitleBtn'); await pg.wait_for_timeout(300)
        await pg.click('[data-act=pickY][data-d="-1"]'); await pg.click('[data-act=pickY][data-d="-1"]'); await pg.wait_for_timeout(200)
        await pg.click('[data-act=pickM][data-m="2"]'); await pg.wait_for_timeout(900)
        check('Ir a marzo de 2024', 'Marzo 2024' in await pg.inner_text('#calTitle'))
        check('Botón Volver a hoy', await pg.is_visible('#calHoy'))
        await pg.click('#calHoy'); await pg.wait_for_timeout(300)
        check('Vuelve al mes de hoy', '2026' in await pg.inner_text('#calTitle') and await pg.is_hidden('#calHoy'))
        check('Sin errores', not errs, '; '.join(errs[:3]))
        await br.close()
    ok = sum(1 for _, r in C.results if r)
    print(f'\n{ok} de {len(C.results)} pruebas pasaron.'); sys.exit(0 if ok == len(C.results) else 1)

asyncio.run(main())
