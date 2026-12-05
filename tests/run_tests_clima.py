"""Pruebas de la sección Clima (modo Dinámico) y de que Pagos y el modo Clásico siguen igual.

Simula las fuentes externas (Open-Meteo, BigDataCloud, National Weather Service, radar y noticias)
para probar sin internet. Uso:  python3 tests/run_tests_clima.py  [carpeta para capturas]
"""
import asyncio, base64, http.server, json, os, socketserver, subprocess, sys, threading, time
from playwright.async_api import async_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, 'tests', 'fixtures')
PORT = 8799
URL = f'http://localhost:{PORT}/index.html'
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
STATE = json.load(open(os.path.join(FIX, 'estado.json'), encoding='utf-8'))
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==')
results = []
now = int(time.time())
METEO = {'current': {'temperature_2m': 55, 'weather_code': 3, 'rain': 0, 'showers': 0, 'snowfall': 0, 'precipitation': 0, 'is_day': 0, 'apparent_temperature': 51, 'relative_humidity_2m': 93, 'wind_speed_10m': 12, 'wind_direction_10m': 60, 'wind_gusts_10m': 20, 'dew_point_2m': 52, 'uv_index': 0, 'surface_pressure': 1006, 'visibility': 8000},
         'hourly': {'time': [now + i * 3600 for i in range(48)], 'temperature_2m': [55 - i * .2 for i in range(48)], 'weather_code': [63] * 12 + [3] * 36, 'precipitation_probability': [90] * 12 + [10] * 36, 'is_day': [0] * 48},
         'daily': {'time': [now + i * 86400 for i in range(7)], 'temperature_2m_max': [59, 66, 53, 64, 50, 48, 55], 'temperature_2m_min': [45, 47, 39, 40, 36, 33, 41], 'precipitation_probability_max': [100, 95, 75, 95, 10, 0, 30], 'weather_code': [63, 61, 61, 63, 3, 0, 2], 'sunrise': [now - 9 * 3600] * 7, 'sunset': [now - 3600] * 7, 'uv_index_max': [1] * 7, 'precipitation_sum': [.42] * 7}}
ALERTS = {'features': [{'properties': {'id': 'urn:1', 'event': 'Flood Watch', 'headline': 'Flood Watch issued for Queens', 'severity': 'Moderate', 'ends': '2026-12-06T18:00:00-05:00'}}]}
NEWS = {'ok': True, 'items': [
    {'title': 'Rain returns followed by potential record warmth', 'url': 'https://pix11.com/weather/a/', 't': now * 1000 - 3600e3, 'desc': 'Showers tonight', 'img': 'https://pix11.com/i.jpg', 'src': 'PIX11', 'lang': 'en'},
    {'title': 'Fuertes lluvias en Queens', 'url': 'https://www.telemundo47.com/a/', 't': now * 1000 - 7200e3, 'desc': '', 'img': '', 'src': 'Telemundo 47', 'lang': 'es'}]}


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


async def router(route):
    u = route.request.url
    if 'open-meteo.com/v1/forecast' in u: return await route.fulfill(json=METEO, headers={'Access-Control-Allow-Origin': '*'})
    if 'geocoding-api.open-meteo.com' in u: return await route.fulfill(json={'results': [{'name': 'Flushing', 'admin1': 'New York', 'country_code': 'US', 'latitude': 40.7675, 'longitude': -73.8331}]}, headers={'Access-Control-Allow-Origin': '*'})
    if 'bigdatacloud' in u: return await route.fulfill(json={'locality': 'Flushing', 'principalSubdivisionCode': 'US-NY'}, headers={'Access-Control-Allow-Origin': '*'})
    if 'api.weather.gov/points' in u: return await route.fulfill(json={'properties': {'observationStations': 'https://api.weather.gov/gridpoints/OKX/37,38/stations'}}, headers={'Access-Control-Allow-Origin': '*'})
    if 'api.weather.gov/gridpoints' in u: return await route.fulfill(json={'features': [{'properties': {'stationIdentifier': 'KLGA', 'name': 'New York, La Guardia Airport'}}]}, headers={'Access-Control-Allow-Origin': '*'})
    if 'observations/latest' in u: return await route.fulfill(json={'properties': {'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime()), 'textDescription': 'Light Rain', 'presentWeather': [{'weather': 'rain', 'intensity': 'light'}]}}, headers={'Access-Control-Allow-Origin': '*'})
    if 'api.weather.gov' in u: return await route.fulfill(json=ALERTS, headers={'Access-Control-Allow-Origin': '*'})
    if '/api/live' in u: return await route.fulfill(json={'ok': True, 'ch': {'UCRwA1NUcUnwsly35ikGhp0A': {'v': 'abcDEF12345', 'live': True, 'embed': True}, 'UCUsm-fannqOY02PNN67C0KA': {'v': '', 'live': False, 'embed': True}, 'UC1FbPiXx59_ltnFVx7IxWow': {'v': 'fwFWfwFW123', 'live': True, 'embed': True}}}, headers={'Access-Control-Allow-Origin': '*'})
    if '/api/news' in u: return await route.fulfill(json=NEWS, headers={'Access-Control-Allow-Origin': '*'})
    if u.endswith('.png') or u.endswith('.jpg'): return await route.fulfill(body=PNG, content_type='image/png')
    if 'youtube.com' in u or 'arcgisonline' in u: return await route.fulfill(body=PNG if 'arcgis' in u else '<html></html>', content_type='image/png' if 'arcgis' in u else 'text/html')
    if 'localhost' in u: return await route.continue_()
    return await route.abort()


async def main():
    serve()
    async with async_playwright() as p:
        br = await p.chromium.launch()
        ctx = await br.new_context(viewport={'width': 393, 'height': 852}, device_scale_factor=2, has_touch=True, service_workers='block',
                                   geolocation={'latitude': 40.7675, 'longitude': -73.8331}, permissions=['geolocation'])
        st = json.loads(json.dumps(STATE)); st['mode'] = 'dynamic'
        await ctx.add_init_script("localStorage.setItem('pagosfijos-v1',%s);localStorage.setItem('pf-api','http://localhost:8790')" % json.dumps(json.dumps(st)))
        await ctx.route('**/*', router)
        pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(URL); await pg.wait_for_timeout(900)

        print('1. Pagos limpio')
        check('Sin cielo animado en Pagos', await pg.is_hidden('#sky'))
        check('Sin recuadro del clima en Pagos', await pg.locator('#v-home .wxw2').count() == 0)
        check('Sin botones Negocio/Personal arriba; hay puntitos', await pg.is_hidden('#pills') and await pg.is_visible('#kdots'))
        check('Barra de abajo: Pagos, Clima, micrófono y Ajustes', await pg.is_visible('.tab[data-view=wx]') and await pg.is_hidden('.tab[data-view=cal]'))
        if SHOTS: await pg.screenshot(path=f'{SHOTS}/c1_pagos.png')
        await pg.evaluate("""(()=>{const el=document.querySelector('#v-home .hero, #wxHero')||document.querySelector('#v-home');const mk=(type,x)=>{const t=new Touch({identifier:1,target:el,clientX:x,clientY:300});el.dispatchEvent(new TouchEvent(type,{touches:type==='touchend'?[]:[t],changedTouches:[t],bubbles:true}))};mk('touchstart',320);mk('touchend',120)})()""")
        await pg.wait_for_timeout(400)
        check('Deslizar a la izquierda cambia a Personal', (await pg.inner_text('#kname')).lower() == 'personal')
        if SHOTS: await pg.screenshot(path=f'{SHOTS}/c2_personal.png')
        await pg.click('#kdots [data-k=negocio]'); await pg.wait_for_timeout(300)
        check('Tocar el puntito regresa a Negocio', (await pg.inner_text('#kname')).lower() != 'personal')

        print('2. Sección Clima')
        await pg.click('.tab[data-view=wx]'); await pg.wait_for_timeout(500)
        check('Abre Clima y pide elegir ubicación (sin pedir permiso solo)', await pg.is_visible('#v-wx') and 'Elige dónde' in await pg.inner_text('#wxPane'))
        await pg.click('#wxPane [data-act=wxHere]'); await pg.wait_for_timeout(1500)
        check('Con ubicación: temperatura grande y sensación', '55°' in await pg.inner_text('#wxPane .dial') and 'Sensación 51°' in await pg.inner_text('#wxPane .dial'))
        check('Dice qué reporta la estación', 'La Guardia' in await pg.inner_text('#wxPane') and 'Light Rain' in await pg.inner_text('#wxPane'))
        check('Nombre de la zona', 'Flushing' in await pg.inner_text('#wxPlace'))
        check('Cielo animado solo aquí', await pg.is_visible('#sky'))
        check('Si la estación reporta lluvia aunque el pronóstico diga nublado, muestra lluvia', 'Lluvia' in await pg.inner_text('#wxPane .dial'))
        check('Alerta oficial del NWS', 'Flood Watch' in await pg.inner_text('#wxAlerts'))
        check('Pronóstico por horas y 7 días', await pg.locator('#wxPane .hours > div').count() > 5 and await pg.locator('#wxPane .dtabs button').count() == 7)
        check('Ícono del clima en la barra', await pg.locator('#wxTabIcon svg').count() == 1)
        if SHOTS: await pg.screenshot(path=f'{SHOTS}/c3_resumen.png', full_page=True)
        await pg.click('[data-wt=live]'); await pg.wait_for_timeout(300)
        check('En vivo del Clima: solo clima (FOX Weather)', await pg.locator('#wxPane .tvc').count() == 2 and 'FOX Weather' in await pg.inner_text('#wxPane'))
        check('Nada se reproduce solo', await pg.locator('#wxPane iframe').count() == 0)
        await pg.click('#wxTv .tvph'); await pg.wait_for_timeout(300)
        src = await pg.get_attribute('#wxTv iframe', 'src') or ''
        check('FOX Weather se ve dentro de la app (video en vivo real)', 'youtube.com/embed/fwFWfwFW123' in src or 'live_stream?channel=UC1FbPiXx59_ltnFVx7IxWow' in src)
        print('TV en vivo')
        await pg.click('#tvTab'); await pg.wait_for_timeout(400)
        names = await pg.eval_on_selector_all('#tvList .tvc b', 'a=>a.map(x=>x.textContent)')
        check('Pestaña TV con canales en español', 'Noticias Telemundo' in names and 'ABC News Live' not in names and 'Telemundo 47' in names)
        check('Sin video hasta que tocas un canal', await pg.locator('#tvPlayer iframe').count() == 0)
        await pg.click('#tvList .tvc[data-i="0"]'); await pg.wait_for_timeout(300)
        check('Canal se reproduce dentro de la app', 'embed/abcDEF12345' in (await pg.get_attribute('#tvPlayer iframe', 'src') or '') and 'Noticias Telemundo' in await pg.inner_text('#tvNow'))
        check('Marca el canal que no transmite ahora', await pg.locator('#tvList .tvc.off').count() == 1)
        await pg.click('.tab[data-view=home]'); await pg.wait_for_timeout(300)
        check('Al salir de TV se detiene el video', await pg.locator('#tvPlayer iframe').count() == 0)
        await pg.evaluate("__S().lang='en';__S().view='tv';render()"); await pg.wait_for_timeout(300)
        names = await pg.eval_on_selector_all('#tvList .tvc b', 'a=>a.map(x=>x.textContent)')
        check('En inglés: ABC, CBS, NBC, LiveNOW, FOX Weather', all(n in names for n in ['ABC News Live','CBS News 24/7','NBC News NOW','LiveNOW from FOX','FOX Weather']) and 'Noticias Telemundo' not in names)
        await pg.evaluate("__S().lang='es';__S().view='wx';render()"); await pg.wait_for_timeout(300)
        await pg.click('[data-wt=live]'); await pg.wait_for_timeout(300)
        if SHOTS: await pg.screenshot(path=f'{SHOTS}/c4_envivo.png')
        await pg.click('[data-wt=news]'); await pg.wait_for_timeout(500)
        check('Noticias sin botones de idioma (usa Ajustes)', await pg.locator('[data-nlang]').count() == 0)
        await pg.evaluate("__S().lang='all';renderWx()"); await pg.wait_for_timeout(800)
        txt = await pg.inner_text('#newsList')
        check('Noticias en ambos idiomas', 'PIX11' in txt and 'Telemundo 47' in txt)
        check('Traducción automática para las de inglés', await pg.locator('#newsList a[href*="translate.google.com"]').count() == 1)
        await pg.evaluate("__S().lang='es';renderWx()"); await pg.wait_for_timeout(600)
        if SHOTS: await pg.screenshot(path=f'{SHOTS}/c5_noticias.png')
        await pg.click('[data-wt=radar]'); await pg.wait_for_timeout(600)
        imgs = await pg.eval_on_selector_all('#rmap img', 'a=>a.map(x=>x.src)')
        check('Radar: mapa y radar NOAA real', any('World_Dark_Gray_Base' in s for s in imgs) and any('nexrad-n0q' in s for s in imgs))
        await pg.click('[data-act=rZoom][data-z="1"]'); await pg.wait_for_timeout(300)
        imgs2 = await pg.eval_on_selector_all('#rmap img', 'a=>a.map(x=>x.src)')
        check('Acercar cambia el zoom', any('/8/' in s for s in imgs2))
        await pg.click('#rPlayBtn'); await pg.wait_for_timeout(1600)
        check('Animación de los últimos 50 min', 'Hace' in await pg.inner_text('#rTime') or 'Ahora' in await pg.inner_text('#rTime'))
        if SHOTS: await pg.screenshot(path=f'{SHOTS}/c6_radar.png')
        await pg.click('#v-wx [data-act=wxClose]'); await pg.wait_for_timeout(400)
        check('Cerrar regresa a Pagos', await pg.is_visible('#v-home') and await pg.is_hidden('#sky'))

        print('3. Lo demás sigue igual')
        await pg.click('.tab[data-view=set]'); await pg.wait_for_timeout(150); await pg.click('.setr[data-t="Modo de la app"]'); await pg.wait_for_timeout(350); await pg.click('[data-mode=classic]'); await pg.wait_for_timeout(300)
        await pg.evaluate('dismissSheet()'); await pg.wait_for_timeout(500); await pg.click('.tab[data-view=home]'); await pg.wait_for_timeout(300)
        check('Clásico: botones Negocio/Personal y sin pestaña Clima', await pg.is_visible('#pills') and await pg.is_hidden('.tab[data-view=wx]') and await pg.is_visible('.tab[data-view=cal]'))
        check('Sin errores', not errs, errs)
        await br.close()
    bad = [n for n, ok in results if not ok]
    print(f'\n{len(results) - len(bad)} de {len(results)} pruebas pasaron.')
    sys.exit(1 if bad else 0)

if __name__ == "__main__":
    asyncio.run(main())
