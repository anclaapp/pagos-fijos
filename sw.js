// Guarda la app en el teléfono para que abra aunque no haya señal.
const CACHE = 'pagosfijos-v2';
const LIB = 'pagosfijos-lib-1'; // lector de comprobantes (12 MB): se guarda aparte y no se borra al actualizar la app
const FILES = ['./', 'index.html', 'manifest.json', 'logo.webp', 'apple-touch-icon.png', 'icon-192.png', 'icon-512.png', 'fonts/Inter.woff2', 'fonts/SpaceGrotesk.woff2'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== CACHE && k !== LIB).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET') return;
  const url = new URL(e.request.url);
  const same = url.origin === location.origin;
  // Letras y lector: no cambian, así que se usan desde el teléfono (más rápido y sin señal)
  if (same && /\/(lib|fonts)\//.test(url.pathname)) {
    const lib = /\/lib\//.test(url.pathname);
    e.respondWith(
      caches.match(e.request).then(hit => hit || fetch(e.request).then(r => {
        if (r.ok) { const copy = r.clone(); caches.open(lib ? LIB : CACHE).then(c => c.put(e.request, copy)); }
        return r;
      }))
    );
    return;
  }
  // Lo demás: primero la red (para recibir actualizaciones); si no hay señal, la copia guardada.
  e.respondWith(
    fetch(e.request)
      .then(r => {
        if (r.ok && same) {
          const copy = r.clone();
          caches.open(CACHE).then(c => c.put(e.request, copy));
        }
        return r;
      })
      .catch(() => caches.match(e.request).then(r => r || caches.match('index.html')))
  );
});
