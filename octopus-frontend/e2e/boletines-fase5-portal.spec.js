import { expect, test } from '@playwright/test';
import { alAlcance, sinScrollHorizontal, tokenDePrueba } from './ayudas';

const HIJOS = [
  { id: 20, nombre: 'Mateo', apellido: 'Silva', grado_seccion: '3er Año A', cedula_escolar: '11231111222' },
  { id: 21, nombre: 'Sofía', apellido: 'Silva', grado_seccion: '1er Año B', cedula_escolar: '11231111333' },
];

const DASHBOARD_PORTAL = {
  representante: { id: 1, nombre: 'Laura', apellido: 'Silva' },
  alumnos: HIJOS,
  resumen_financiero: { deuda_total_usd: '0.00', saldo_pendiente_usd: '0.00', al_dia: true, vencidas_count: 0 },
  facturas_vencidas: [],
  proximos_vencimientos: [],
  notificaciones: [],
};

const BOLETINES_PUBLICADOS = {
  tiene_boletines: true,
  boletines: [
    {
      version_id: 15,
      numero_version: 1,
      lote_id: 60,
      alumno_id: 20,
      alumno_nombre: 'Mateo Silva',
      grado_nombre: '3er Año A',
      periodo_nombre: '2026-2027',
      lapso_id: 7,
      lapso_nombre: '1er Lapso',
      lapso_numero: 1,
      promedio_estudiante: '18.50',
      publicada_en: '2026-12-04T21:20:00-04:00',
      estado: 'publicado',
    },
    {
      version_id: 16,
      numero_version: 2,
      lote_id: 61,
      alumno_id: 21,
      alumno_nombre: 'Sofía Silva',
      grado_nombre: '1er Año B',
      periodo_nombre: '2026-2027',
      lapso_id: 7,
      lapso_nombre: '1er Lapso',
      lapso_numero: 1,
      promedio_estudiante: '19.00',
      publicada_en: '2026-12-04T21:30:00-04:00',
      estado: 'publicado',
    },
  ],
};

function detalleBoletin(alumnoId, nombre, grado, promedio) {
  return {
    lote: {
      id: 60,
      version_id: alumnoId === 20 ? 15 : 16,
      numero_version: alumnoId === 20 ? 1 : 2,
      periodo_nombre: '2026-2027',
      grado_nombre: grado,
      lapso_nombre: '1er Lapso',
      lapso_numero: 1,
    },
    colegio: { nombre_colegio: 'U.E. Colegio Octopus', rif: 'J-12345678-9', direccion_colegio: 'Av. Principal' },
    configuracion: {
      titulo_encabezado: 'BOLETÍN INFORMATIVO',
      subtitulo_encabezado: 'Educación Media General',
      pie_pagina: 'Documento oficial.',
      firmante: { cargo: 'Director(a)', nombres: 'María', apellidos: 'Pérez', cedula: 'V-12.345.678' },
      indicadores: {
        mostrar_inasistencias: true,
        mostrar_retardos: false,
        mostrar_observaciones: true,
        mostrar_posicion_seccion: true,
        mostrar_promedio_seccion: true,
      },
    },
    lapsos: [
      { numero: 1, id: 7, nombre: '1er Lapso', futuro: false },
      { numero: 2, id: 8, nombre: '2do Lapso', futuro: true },
      { numero: 3, id: 9, nombre: '3er Lapso', futuro: true },
    ],
    resumen_seccion: { total_incluidos: 20, promedio_seccion: '17.40' },
    estudiantes: [
      {
        alumno_id: alumnoId,
        nombre_completo: nombre,
        cedula: 'V-31.000.000',
        cedula_escolar: '11231111222',
        grado_nombre: grado,
        promedio_estudiante: promedio,
        posicion: 1,
        asistencia: { inasistencias: 0, retardos: 0, dias_presentes: 45, total_dias: 45 },
        observacion: 'Excelente lapso.',
        materias: [
          {
            materia_id: 41,
            codigo: 'MAT',
            nombre: 'Matemática',
            tipo_evaluacion: 'numerica',
            cuenta_para_promedio: true,
            lapso_1: '19',
            lapso_2: '',
            lapso_3: '',
            definitiva: '19',
            es_no_evaluado: false,
          },
        ],
      },
    ],
  };
}

async function simularPortal(page, boletinesResp, onDetalle) {
  const errores = [];
  page.on('pageerror', (e) => errores.push(`pageerror: ${e.message}`));
  page.on('console', (m) => { if (m.type() === 'error') errores.push(`console: ${m.text()}`); });

  const token = tokenDePrueba('representante');
  await page.addInitScript((t) => {
    window.localStorage.setItem('portal_token', t);
    window.localStorage.removeItem('portal_alumno_activo_id');
  }, token);

  await page.route('**/mock-api/api/**', (route) => {
    const req = route.request();
    const ruta = new URL(req.url()).pathname.replace(/^\/mock-api\/api\//, '');
    if (ruta === 'portal/token/refresh/') return route.fulfill({ json: { access: token } });
    if (ruta === 'portal/dashboard/') return route.fulfill({ json: DASHBOARD_PORTAL });
    if (ruta.startsWith('portal/avisos')) return route.fulfill({ json: { no_leidos: 0, resultados: [] } });
    if (ruta.startsWith('portal/config')) return route.fulfill({ json: { nombre_colegio: 'U.E. Colegio Octopus' } });
    if (ruta === 'portal/academico/boletines/') return route.fulfill({ json: boletinesResp });
    const matchDetalle = ruta.match(/^portal\/academico\/boletines\/(\d+)\/alumno\/(\d+)\/$/);
    if (matchDetalle && onDetalle) {
      return route.fulfill({ json: onDetalle(Number(matchDetalle[1]), Number(matchDetalle[2])) });
    }
    return route.fulfill({ json: [] });
  });
  return errores;
}

test('Fase 5: navegación del portal NO muestra Boletines cuando no hay boletines publicados', async ({ page }) => {
  const errores = await simularPortal(page, { tiene_boletines: false, boletines: [] });

  await page.goto('/portal');
  await expect(page.getByRole('link', { name: 'Inicio' }).first()).toBeVisible();
  await sinScrollHorizontal(page);

  // En móvil abrir menú "Más" si existe para comprobar que tampoco está ahí
  const btnMas = page.getByRole('button', { name: /Más/i });
  if (await btnMas.isVisible()) {
    await btnMas.click();
  }
  await expect(page.getByRole('link', { name: /^Boletines$/i })).toHaveCount(0);
  expect(errores).toEqual([]);
});

test('Fase 5: portal multi-hijo muestra Boletines condicionales, cambia de hijo y descarga PDF en los 4 viewports', async ({ page }) => {
  const descargasSolicitadas = [];
  const errores = await simularPortal(page, BOLETINES_PUBLICADOS, (versionId, alumnoId) => {
    descargasSolicitadas.push({ versionId, alumnoId });
    return alumnoId === 20
      ? detalleBoletin(20, 'Mateo Silva', '3er Año A', '18.50')
      : detalleBoletin(21, 'Sofía Silva', '1er Año B', '19.00');
  });

  await page.goto('/portal');
  await expect(page.getByRole('link', { name: 'Inicio' }).first()).toBeVisible();

  // Navegar a Boletines vía menú móvil "Más" o riel lateral desktop
  const btnMas = page.getByRole('button', { name: /Más/i });
  if (await btnMas.isVisible()) {
    await btnMas.click();
  }
  const linkBoletines = page.getByRole('link', { name: /Boletines/i }).first();
  await expect(linkBoletines).toBeVisible();
  await linkBoletines.click();
  await expect(page).toHaveURL(/\/portal\/boletines$/);

  // Hijo 1 (Mateo)
  await expect(page.getByText('3er Año A · Mateo Silva')).toBeVisible();
  await expect(page.getByText('18.50')).toBeVisible();
  await sinScrollHorizontal(page);

  const btnDescargar1 = page.getByRole('button', { name: /Descargar PDF/i }).first();
  await btnDescargar1.scrollIntoViewIfNeeded();
  await alAlcance(page, btnDescargar1);
  await btnDescargar1.click();
  await expect.poll(() => descargasSolicitadas.length).toBe(1);
  expect(descargasSolicitadas[0]).toEqual({ versionId: 15, alumnoId: 20 });

  // Cambiar a Hijo 2 (Sofía) usando EstudianteSelector
  await page.getByRole('button', { name: /Sofía Silva/i }).click();
  await expect(page.getByText('1er Año B · Sofía Silva')).toBeVisible();
  await expect(page.getByText('19.00')).toBeVisible();
  await sinScrollHorizontal(page);

  const btnDescargar2 = page.getByRole('button', { name: /Descargar PDF/i }).first();
  await btnDescargar2.scrollIntoViewIfNeeded();
  await alAlcance(page, btnDescargar2);
  await btnDescargar2.click();
  await expect.poll(() => descargasSolicitadas.length).toBe(2);
  expect(descargasSolicitadas[1]).toEqual({ versionId: 16, alumnoId: 21 });

  expect(errores).toEqual([]);
});
