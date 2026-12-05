import { expect, test } from '@playwright/test';
import { alAlcance, simularApi, sinScrollHorizontal } from './ayudas';

const PERIODO = { id: 1, nombre: '2026-2027', estado: 'activo' };
const GRADOS = [{ id: 10, nombre: '3er Año A', codigo: '3A', activo: true }];
const LAPSOS = [{ id: 7, nombre: '1er Lapso', periodo_escolar: '2026-2027', periodo: 1, activo: false }];

function crearEstadoInicial() {
  return {
    lote: {
      id: 60,
      sede_id: 1,
      periodo_id: 1,
      periodo_nombre: '2026-2027',
      grado_id: 10,
      grado_nombre: '3er Año A',
      lapso_id: 7,
      lapso_nombre: '1er Lapso',
      nivel: 'media_general',
      estado: 'listo',
      version_actual: 0,
      total_estudiantes: 1,
      incluidos_count: 1,
      excluidos_count: 0,
      creado_por_nombre: 'Director Prueba',
      creado_en: '2026-12-04T21:00:00-04:00',
      actualizado_en: '2026-12-04T21:05:00-04:00',
      aprobado_por_nombre: null,
      aprobado_en: null,
      publicado_por_nombre: null,
      publicado_en: null,
      estudiantes: [
        {
          id: 1,
          alumno_id: 20,
          alumno_nombre: 'Mateo Silva',
          cedula_escolar: '11231111222',
          cedula: 'V-31.111.222',
          incluido: true,
          motivo_exclusion: '',
          excluido_por_nombre: null,
          excluido_en: null,
        },
      ],
      checklist: {
        listo_para_boletin: true,
        notas: { total_requeridas: 1, completas: 1, con_excepcion_ne: 0, faltantes_count: 0, faltantes: [] },
        observaciones: { total_estudiantes: 1, listas: 1, en_borrador: 0, faltantes_count: 0, faltantes: [] },
        excepciones_activas_count: 0,
      },
    },
    versiones: [],
    auditoria: [
      {
        id: 1,
        accion: 'creado',
        usuario_nombre: 'Director Prueba',
        motivo: '',
        version_numero: null,
        detalle: {},
        creado_en: '2026-12-04T21:00:00-04:00',
      },
    ],
  };
}

test('Fase 4: Director aprueba, publica, reabre y audita versiones en los 4 viewports', async ({ page }) => {
  const estado = crearEstadoInicial();

  const errores = await simularApi(page, 'director', (ruta, req) => {
    if (ruta.startsWith('academico/periodos-escolares/')) return [PERIODO];
    if (ruta.startsWith('academico/secciones/')) return GRADOS;
    if (ruta.startsWith('academico/lapsos/')) return LAPSOS;

    if (ruta === 'academico/boletines/lotes/') {
      return { lotes: [estado.lote] };
    }
    if (ruta === 'academico/boletines/lotes/60/') {
      return estado.lote;
    }
    if (ruta === 'academico/boletines/lotes/60/aprobar/' && req.method() === 'POST') {
      estado.lote.version_actual += 1;
      estado.lote.estado = 'aprobado';
      estado.lote.aprobado_por_nombre = 'Director Prueba';
      estado.lote.aprobado_en = '2026-12-04T21:15:00-04:00';
      estado.versiones.unshift({
        id: 100 + estado.lote.version_actual,
        numero_version: estado.lote.version_actual,
        publicada: false,
        aprobado_por_nombre: 'Director Prueba',
        aprobado_en: '2026-12-04T21:15:00-04:00',
        publicada_por_nombre: null,
        publicada_en: null,
        suspendida_por_nombre: null,
        suspendida_en: null,
        motivo_reapertura: '',
        total_estudiantes: 1,
      });
      estado.auditoria.unshift({
        id: 10 + estado.auditoria.length,
        accion: 'aprobado',
        usuario_nombre: 'Director Prueba',
        motivo: '',
        version_numero: estado.lote.version_actual,
        detalle: {},
        creado_en: '2026-12-04T21:15:00-04:00',
      });
      return estado.lote;
    }
    if (ruta === 'academico/boletines/lotes/60/publicar/' && req.method() === 'POST') {
      estado.lote.estado = 'publicado';
      estado.lote.publicado_por_nombre = 'Director Prueba';
      estado.lote.publicado_en = '2026-12-04T21:20:00-04:00';
      estado.versiones[0].publicada = true;
      estado.versiones[0].publicada_por_nombre = 'Director Prueba';
      estado.versiones[0].publicada_en = '2026-12-04T21:20:00-04:00';
      estado.auditoria.unshift({
        id: 10 + estado.auditoria.length,
        accion: 'publicado',
        usuario_nombre: 'Director Prueba',
        motivo: '',
        version_numero: estado.lote.version_actual,
        detalle: {},
        creado_en: '2026-12-04T21:20:00-04:00',
      });
      return estado.lote;
    }
    if (ruta === 'academico/boletines/lotes/60/reabrir/' && req.method() === 'POST') {
      const body = req.postDataJSON();
      estado.lote.estado = 'reabierto';
      estado.versiones.forEach((v) => {
        if (v.publicada) {
          v.publicada = false;
          v.suspendida_por_nombre = 'Director Prueba';
          v.suspendida_en = '2026-12-04T21:25:00-04:00';
          v.motivo_reapertura = body.motivo;
        }
      });
      estado.auditoria.unshift({
        id: 10 + estado.auditoria.length,
        accion: 'reabierto',
        usuario_nombre: 'Director Prueba',
        motivo: body.motivo,
        version_numero: estado.lote.version_actual,
        detalle: {},
        creado_en: '2026-12-04T21:25:00-04:00',
      });
      return estado.lote;
    }
    if (ruta === 'academico/boletines/lotes/60/versiones/') {
      return {
        lote_id: 60,
        estado: estado.lote.estado,
        version_actual: estado.lote.version_actual,
        versiones: estado.versiones,
        auditoria: estado.auditoria,
      };
    }
    return undefined;
  });

  await page.goto('/boletines/lotes');
  const tarjetaLote = page.getByRole('button', { name: /3er Año A/i });
  await expect(tarjetaLote).toBeVisible();
  await tarjetaLote.click();
  await expect(page.getByText('Mateo Silva')).toBeVisible();
  await sinScrollHorizontal(page);

  // 1. Aprobar lote (Director)
  const btnAprobar = page.getByRole('button', { name: /Aprobar lote/i });
  await btnAprobar.scrollIntoViewIfNeeded();
  await alAlcance(page, btnAprobar);
  await btnAprobar.click();

  let dialog = page.getByRole('dialog');
  await expect(dialog.getByText(/snapshot inmutable/i)).toBeVisible();
  const btnConfirmarAprobar = dialog.getByRole('button', { name: /Confirmar aprobación/i });
  await alAlcance(page, btnConfirmarAprobar);
  await btnConfirmarAprobar.click();
  await page.locator('.Toastify__toast').evaluateAll((els) => els.forEach((el) => el.click()));
  await expect(page.locator('.Toastify__toast')).toHaveCount(0);

  // 2. Publicar para representantes (Director)
  const btnPublicar = page.getByRole('button', { name: /Publicar para representantes/i });
  await btnPublicar.scrollIntoViewIfNeeded();
  await alAlcance(page, btnPublicar);
  await btnPublicar.click();

  dialog = page.getByRole('dialog');
  await expect(dialog.getByText(/representantes vinculados/i)).toBeVisible();
  const btnConfirmarPub = dialog.getByRole('button', { name: /Confirmar publicación/i });
  await alAlcance(page, btnConfirmarPub);
  await btnConfirmarPub.click();
  await page.locator('.Toastify__toast').evaluateAll((els) => els.forEach((el) => el.click()));
  await expect(page.locator('.Toastify__toast')).toHaveCount(0);

  // 3. Reabrir lote con motivo obligatorio (Director)
  const btnReabrir = page.getByRole('button', { name: /Reabrir lote/i });
  await btnReabrir.scrollIntoViewIfNeeded();
  await alAlcance(page, btnReabrir);
  await btnReabrir.click();

  dialog = page.getByRole('dialog');
  await expect(dialog.getByText(/suspenderá de inmediato/i)).toBeVisible();
  await dialog.getByLabel(/Motivo de reapertura/i).fill('Corrección de nota solicitada en consejo.');
  const btnConfirmarReabrir = dialog.getByRole('button', { name: /Confirmar reapertura/i });
  await alAlcance(page, btnConfirmarReabrir);
  await btnConfirmarReabrir.click();
  await page.locator('.Toastify__toast').evaluateAll((els) => els.forEach((el) => el.click()));
  await expect(page.locator('.Toastify__toast')).toHaveCount(0);

  // 4. Verificar pestaña Versiones y auditoría
  await page.getByRole('tab', { name: /Versiones y auditoría/i }).click();
  await expect(page.getByText('v1').first()).toBeVisible();
  await expect(page.getByText('Corrección de nota solicitada en consejo.').first()).toBeVisible();
  await sinScrollHorizontal(page);

  expect(errores).toEqual([]);
});

test('Fase 4: Secretaría no ve botones de aprobación, publicación ni reapertura en los 4 viewports', async ({ page }) => {
  const estado = crearEstadoInicial();

  const errores = await simularApi(page, 'secretaria', (ruta) => {
    if (ruta.startsWith('academico/periodos-escolares/')) return [PERIODO];
    if (ruta.startsWith('academico/secciones/')) return GRADOS;
    if (ruta.startsWith('academico/lapsos/')) return LAPSOS;
    if (ruta === 'academico/boletines/lotes/') return { lotes: [estado.lote] };
    if (ruta === 'academico/boletines/lotes/60/') return estado.lote;
    return undefined;
  });

  await page.goto('/boletines/lotes');
  await page.getByRole('button', { name: /3er Año A/i }).click();
  await expect(page.getByText('Mateo Silva')).toBeVisible();

  await expect(page.getByRole('button', { name: /Aprobar lote/i })).toHaveCount(0);
  await expect(page.getByRole('button', { name: /Publicar para representantes/i })).toHaveCount(0);
  await expect(page.getByRole('button', { name: /Reabrir lote/i })).toHaveCount(0);
  await expect(page.getByText(/exclusivas de Dirección/i)).toBeVisible();
  await sinScrollHorizontal(page);
  expect(errores).toEqual([]);
});
