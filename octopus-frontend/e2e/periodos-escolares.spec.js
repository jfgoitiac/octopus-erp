import { test, expect } from '@playwright/test';
import { alAlcance, simularApi, sinScrollHorizontal, tokenDePrueba } from './ayudas';

const SEDE = { id: 1, nombre: 'Sede Principal', activa: true };
const PERIODOS = [
  { id: 2, sede: 1, sede_nombre: 'Sede Principal', nombre: '2027-2028', fecha_inicio: '2027-09-15', fecha_fin: '2028-07-31', estado: 'planificado' },
  { id: 1, sede: 1, sede_nombre: 'Sede Principal', nombre: '2026-2027', fecha_inicio: '2026-09-15', fecha_fin: '2027-07-31', estado: 'activo' },
];

async function preparar(page) {
  await page.addInitScript(token => {
    sessionStorage.setItem('octopus_access_token', token);
    localStorage.setItem('sede_activa_id', '1');
  }, tokenDePrueba('director'));
  const errores = await simularApi(page, 'director', (ruta, req) => {
    if (ruta.startsWith('multisede/sedes')) return [SEDE];
    if (ruta === 'academico/periodos-escolares/' && req.method() === 'GET') return PERIODOS;
    if (ruta === 'academico/periodos-escolares/1/resumen-cierre/') return {
      periodo: PERIODOS[1], resumen: { grados: 8, materias: 42, lapsos: 3, lapsos_abiertos: 1, notas: 640 }, puede_cerrar: false,
    };
    return undefined;
  });
  await page.goto('/configuracion/periodos-escolares');
  await expect(page.getByRole('main').getByRole('heading', { name: 'Períodos escolares' })).toBeVisible();
  return errores;
}

test('administra períodos sin contenido inalcanzable', async ({ page }, info) => {
  const errores = await preparar(page);
  await expect(page.getByRole('heading', { name: '2026-2027' })).toBeVisible();
  await expect(page.getByText('Activo', { exact: true })).toBeVisible();
  await sinScrollHorizontal(page);
  await page.screenshot({ path: `.impeccable/review/periodos-${info.project.name}.png`, fullPage: true });

  const nuevo = page.getByRole('button', { name: /Nuevo período/ }).filter({ visible: true }).first();
  await alAlcance(page, nuevo);
  await nuevo.click();
  await expect(page.getByRole('heading', { name: 'Nuevo período escolar' })).toBeVisible();
  await alAlcance(page, page.getByRole('button', { name: 'Guardar período' }));
  await sinScrollHorizontal(page);
  await page.screenshot({ path: `.impeccable/review/periodos-modal-${info.project.name}.png` });
  await page.getByRole('button', { name: 'Cancelar' }).click();

  await page.getByRole('button', { name: 'Revisar cierre' }).click();
  await expect(page.getByText(/Hay 1 lapso/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Cerrar período' })).toBeDisabled();
  await alAlcance(page, page.getByRole('button', { name: 'Cancelar' }));
  await sinScrollHorizontal(page);
  await info.attach('periodos-escolares', { body: await page.screenshot(), contentType: 'image/png' });
  expect(errores).toEqual([]);
});

test('permite recuperarse si falla la carga inicial', async ({ page }) => {
  await page.addInitScript(token => {
    sessionStorage.setItem('octopus_access_token', token);
    localStorage.setItem('sede_activa_id', '1');
  }, tokenDePrueba('director'));
  let intentos = 0;
  await simularApi(page, 'director', (ruta) => {
    if (ruta.startsWith('multisede/sedes')) return [SEDE];
    if (ruta === 'academico/periodos-escolares/') {
      intentos += 1;
      if (intentos === 1) return {
        __respuestaHttp: true,
        status: 500,
        body: { error: 'Falla simulada' },
      };
      return PERIODOS;
    }
    return undefined;
  });

  await page.goto('/configuracion/periodos-escolares');
  await expect(page.getByRole('heading', { name: 'No pudimos cargar los períodos' })).toBeVisible();
  await page.getByRole('button', { name: 'Reintentar' }).click();
  await expect(page.getByRole('heading', { name: '2026-2027' })).toBeVisible();
  await sinScrollHorizontal(page);
});
