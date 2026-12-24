// Ejecutar después de npm run build: node e2e/migracion-cache-sw.mjs
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { chromium, expect } from '@playwright/test';

const dist = new URL('../dist/', import.meta.url);
const workerNuevo = await readFile(new URL('sw.js', dist));
const workerViejo = `
  const precache = 'workbox-precache-v2-' + self.registration.scope;
  self.addEventListener('install', event => {
    event.waitUntil(Promise.all([
      caches.open('app-assets-on-demand').then(cache =>
        cache.put('/assets/pago-viejo.js', new Response('<html>HTML obsoleto</html>'))
      ),
      caches.open(precache).then(cache =>
        cache.put('/index.html?__WB_REVISION__=viejo', new Response(
          '<input aria-label="Monto" value="viejo">', {headers: {'Content-Type': 'text/html'}}
        ))
      ),
    ]));
  });
  self.addEventListener('fetch', event => {
    if (event.request.mode === 'navigate') {
      event.respondWith(caches.open(precache).then(cache =>
        cache.match('/index.html?__WB_REVISION__=viejo')
      ));
    }
  });
`;

let publicado = false;
const servidor = createServer(async (request, response) => {
  const path = new URL(request.url, 'http://localhost').pathname;
  response.setHeader('Cache-Control', 'no-store');
  if (path === '/sw.js') {
    response.setHeader('Content-Type', 'application/javascript');
    response.end(publicado ? workerNuevo : workerViejo);
    return;
  }
  if (/^\/(?:login)?$/.test(path)) {
    response.setHeader('Content-Type', 'text/html; charset=utf-8');
    response.end('<p>Versión nueva desde el servidor</p>');
    return;
  }
  try {
    response.setHeader('Content-Type', path.endsWith('.js') ? 'application/javascript' : 'image/svg+xml');
    response.end(await readFile(new URL('.' + path, dist)));
  } catch {
    response.writeHead(404).end();
  }
});

await new Promise(resolve => servidor.listen(0, '127.0.0.1', resolve));
let navegador;
try {
  navegador = await chromium.launch({ executablePath: process.env.OCTOPUS_CHROMIUM || undefined });
  const contexto = await navegador.newContext();
  const url = `http://127.0.0.1:${servidor.address().port}/login`;
  const cobro = await contexto.newPage();
  await cobro.goto(url);
  await cobro.evaluate(async () => {
    await navigator.serviceWorker.register('/sw.js');
    await navigator.serviceWorker.ready;
    localStorage.setItem('borrador-prueba', 'conservar');
  });
  await cobro.reload();
  await cobro.getByLabel('Monto').fill('125.50');
  const otraPestana = await contexto.newPage();
  await otraPestana.goto(url);
  await otraPestana.getByLabel('Monto').fill('90.00');
  publicado = true;
  await cobro.evaluate(async () => {
    const registro = await navigator.serviceWorker.getRegistration();
    await registro.update();
  });
  await expect.poll(() => cobro.evaluate(async () =>
    Boolean((await navigator.serviceWorker.getRegistration()).waiting)
  )).toBe(true);

  // Simula el botón de recarga que seguía presente en la interfaz vieja.
  await cobro.evaluate(async () => {
    const registro = await navigator.serviceWorker.getRegistration();
    const estado = await new Promise(resolve => {
      navigator.serviceWorker.addEventListener('controllerchange', () => resolve('cambio'), { once: true });
      registro.waiting.postMessage({ type: 'SKIP_WAITING' });
      // Detectar también una activación que se haya iniciado sin reclamar clientes.
      setTimeout(() => resolve(registro.waiting?.state), 500);
    });
    if (estado !== 'installed') throw new Error('El worker dejó de esperar con cobros abiertos');
  });
  await expect(cobro.getByLabel('Monto')).toHaveValue('125.50');
  await expect(otraPestana.getByLabel('Monto')).toHaveValue('90.00');
  await otraPestana.close();
  await cobro.close();

  await expect.poll(async () => {
    const nueva = await contexto.newPage();
    try {
      await nueva.goto(url);
      const estado = await nueva.evaluate(async () => ({
        nueva: document.body.textContent.includes('Versión nueva desde el servidor'),
        cacheVieja: await caches.has('app-assets-on-demand'),
        htmlViejo: Boolean(await caches.match('/index.html?__WB_REVISION__=viejo')),
        borrador: localStorage.getItem('borrador-prueba'),
      }));
      return estado;
    } finally {
      await nueva.close();
    }
  }).toEqual({ nueva: true, cacheVieja: false, htmlViejo: false, borrador: 'conservar' });
  assert.equal(contexto.pages().length, 0);
  console.log('Migración verificada: versión nueva, caché vieja retirada y cobros abiertos intactos.');
} finally {
  await navegador?.close();
  await new Promise(resolve => servidor.close(resolve));
}
