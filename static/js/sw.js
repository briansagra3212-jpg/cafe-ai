/* Service worker de Café AI (se sirve en /sw.js para controlar todo el sitio).
   - Guarda los archivos estáticos (estilos, scripts, íconos) para que la aplicación abra rápido y sin internet.
   - Las páginas siempre se piden a la red (tienen datos privados y no se guardan); si no hay conexión con el
     servidor de Café AI se muestra la página «sin conexión».
   - Nunca guarda fotos ni respuestas de los formularios.
   - Si el almacenamiento del navegador falla (modo privado, disco lleno), todo sigue funcionando desde la red. */
const VERSION = 'cafe-ai-v3';
const BASICOS = ['/offline/', '/static/css/styles.css', '/static/css/shell.css', '/static/css/movil.css',
  '/static/img/app/icono-192.png', '/static/manifest.webmanifest'];

async function abrirCache() {
  try {
    return await caches.open(VERSION);
  } catch (e) {
    return null;
  }
}

self.addEventListener('install', (evento) => {
  evento.waitUntil((async () => {
    const cache = await abrirCache();
    if (cache) await Promise.all(BASICOS.map((url) => cache.add(url).catch(() => {})));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (evento) => {
  evento.waitUntil((async () => {
    try {
      const claves = await caches.keys();
      await Promise.all(claves.filter((c) => c !== VERSION).map((c) => caches.delete(c)));
    } catch (e) { /* sin almacenamiento: nada que limpiar */ }
    await self.clients.claim();
  })());
});

async function paginaSinConexion(pedido) {
  try {
    return await fetch(pedido);
  } catch (e) {
    const cache = await abrirCache();
    const guardada = cache && await cache.match('/offline/').catch(() => null);
    return guardada || new Response('Sin conexión con Café AI. Conéctate a la misma red Wi-Fi que el computador e inténtalo de nuevo.',
      { status: 503, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
  }
}

async function estatico(pedido) {
  const cache = await abrirCache();
  const guardado = cache && await cache.match(pedido).catch(() => null);
  const red = fetch(pedido).then((r) => {
    if (cache && r.ok) cache.put(pedido, r.clone()).catch(() => {});
    return r;
  });
  if (guardado) {
    red.catch(() => {});  // se actualiza en segundo plano; si no hay red, sirve lo guardado
    return guardado;
  }
  return red;
}

self.addEventListener('fetch', (evento) => {
  const pedido = evento.request;
  if (pedido.method !== 'GET') return;
  const url = new URL(pedido.url);
  if (url.origin !== self.location.origin) return;
  if (pedido.mode === 'navigate') {
    evento.respondWith(paginaSinConexion(pedido));
  } else if (url.pathname.startsWith('/static/')) {
    evento.respondWith(estatico(pedido));
  }
});
