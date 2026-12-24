import { expect, test } from '@playwright/test';
import { simularApi, sinScrollHorizontal } from './ayudas';

const NOMBRE_REPRESENTANTE_LARGO = 'María Guadalupe de la Santísima Trinidad';
const APELLIDO_REPRESENTANTE_LARGO = 'González Montenegro';

const portalToken = [
  Buffer.from(JSON.stringify({ alg: 'none', typ: 'JWT' })).toString('base64url'),
  Buffer.from(JSON.stringify({
    exp: 4102444800,
    nombre: NOMBRE_REPRESENTANTE_LARGO,
    apellido: APELLIDO_REPRESENTANTE_LARGO,
    representante_id: 7,
  })).toString('base64url'),
  'firma',
].join('.');

const CALCULADO_ISO = '2026-10-07T14:30:00Z';

/** Filtra errores de consola esperados cuando un test provoca intencionalmente HTTP 500. */
const filtrarErrores500Esperados = (errores) =>
  errores.filter((e) => !/status of 500|Request failed with status code 500/i.test(e));

/** Verifica que los controles principales sean visibles, clicables y cumplan touch target >= 44px. */
async function verificarControlesTouchTarget(controles) {
  for (const { nombre, locator, exigirAncho = false } of controles) {
    await expect(locator, `Control "${nombre}" debe ser visible`).toBeVisible();
    await expect(locator, `Control "${nombre}" debe estar habilitado`).toBeEnabled();
    const box = await locator.boundingBox();
    expect(box, `Control "${nombre}" debe tener caja de renderizado`).not.toBeNull();
    expect(
      box.height,
      `Control "${nombre}" debe tener alto >= 44px (actual: ${Math.round(box.height)}px)`,
    ).toBeGreaterThanOrEqual(44);
    if (exigirAncho) {
      expect(
        box.width,
        `Control "${nombre}" debe tener ancho >= 44px (actual: ${Math.round(box.width)}px)`,
      ).toBeGreaterThanOrEqual(44);
    }
  }
}

/* ═══════════════════════════════════════════════════════════════════════════
 * 1. PORTAL DE REPRESENTANTES (/portal)
 * ═══════════════════════════════════════════════════════════════════════════ */

const dashboardPortalCompleto = {
  representante: {
    nombre: NOMBRE_REPRESENTANTE_LARGO,
    apellido: APELLIDO_REPRESENTANTE_LARGO,
  },
  calculado_en: CALCULADO_ISO,
  tasa_bcv: 45.2,
  tasa_bcv_fecha: '2026-10-07',
  saldo_familiar_ves: 671253.9,
  composicion_saldo_familiar: {
    deuda_vencida_usd: 10250.5,
    deuda_por_vencer_usd: 3100.25,
    cuotas_especiales_usd: 1500.0,
    total_saldo_familiar_usd: 14850.75,
    cuotas_especiales_detalle: [
      { id: 91, concepto: 'Proyecto de inversión tecnológica institucional', monto_usd: '1500.00' },
    ],
  },
  comprobantes_pendientes_resumen: {
    cantidad: 2,
    monto_total_usd: '2500.00',
    afecta_saldo: false,
    nota: 'Estos pagos están en revisión y aún no se descuentan de tu saldo hasta ser aprobados.',
  },
  alumnos: [
    { id: 1, nombre: 'Alejandra de los Ángeles', apellido: 'Rodríguez Montenegro', grado_seccion: '5.º Año A' },
    { id: 2, nombre: 'Maximiliano José del Valle', apellido: 'Rodríguez Montenegro', grado_seccion: '2.º Grado B' },
  ],
  resumen_financiero: {
    total_deuda_usd: 14850.75,
    deuda_por_alumno: [
      { alumno_id: 1, alumno_nombre: 'Alejandra de los Ángeles Rodríguez Montenegro', deuda_usd: 9350.5 },
      { alumno_id: 2, alumno_nombre: 'Maximiliano José del Valle Rodríguez Montenegro', deuda_usd: 4000.25 },
    ],
    tasa_bcv: { valor: '45.20', fecha: '2026-10-07' },
    mensualidades_vencidas: [
      {
        id: 101,
        alumno_id: 1,
        alumno_nombre: 'Alejandra de los Ángeles Rodríguez Montenegro',
        mes_nombre: 'Septiembre',
        anio: 2026,
        monto_usd: '5100.00',
        monto_recargo: '250.50',
        nombre_recargo: 'recargo por mora',
        monto_total: '5350.50',
        dias_mora: 25,
      },
      {
        id: 102,
        alumno_id: 1,
        alumno_nombre: 'Alejandra de los Ángeles Rodríguez Montenegro',
        mes_nombre: 'Octubre',
        anio: 2026,
        monto_usd: '4000.00',
        monto_total: '4000.00',
        dias_mora: 2,
      },
      {
        id: 103,
        alumno_id: 2,
        alumno_nombre: 'Maximiliano José del Valle Rodríguez Montenegro',
        mes_nombre: 'Octubre',
        anio: 2026,
        monto_usd: '4000.25',
        monto_total: '4000.25',
        dias_mora: 2,
      },
    ],
    proximos_vencimientos: [
      {
        id: 104,
        alumno_id: 1,
        alumno_nombre: 'Alejandra de los Ángeles Rodríguez Montenegro',
        mes_nombre: 'Noviembre',
        anio: 2026,
        monto_usd: '3100.25',
        monto_total: '3100.25',
        fecha_vencimiento: '2026-11-30',
      },
    ],
    otros_conceptos_pendientes: [
      {
        id: 91,
        tipo: 'cuota_especial',
        concepto: 'Proyecto de inversión tecnológica institucional',
        alumno_id: null,
        alumno_nombre: null,
        monto_usd: '1500.00',
      },
    ],
  },
  ultimos_pagos: [
    {
      id: 501,
      fecha_pago: '2026-09-05',
      monto_usd: '4000.00',
      metodo_pago_display: 'Transferencia',
      referencia: 'REF-9988776655',
      concepto: 'Agosto 2026 · Alejandra de los Ángeles Rodríguez Montenegro',
    },
  ],
};

const comprobantesPortalCompleto = [
  {
    id: 301,
    mensualidad: 102,
    mensualidad_ids: [102],
    mes_nombre: 'Octubre',
    anio: 2026,
    alumno_nombre: 'Alejandra de los Ángeles Rodríguez Montenegro',
    estatus: 'pendiente',
    estatus_display: 'En revisión',
    fecha_subida: '2026-10-07T12:15:00Z',
  },
  {
    id: 302,
    mensualidad: 101,
    mensualidad_ids: [101],
    mes_nombre: 'Septiembre',
    anio: 2026,
    alumno_nombre: 'Alejandra de los Ángeles Rodríguez Montenegro',
    estatus: 'rechazado',
    estatus_display: 'Rechazado',
    fecha_subida: '2026-10-05T09:00:00Z',
    observaciones: 'La imagen del comprobante no permite leer el número de referencia completo.',
  },
];

const dashboardPortalSolvente = {
  representante: { nombre: 'María', apellido: 'González' },
  calculado_en: CALCULADO_ISO,
  tasa_bcv: 45.2,
  tasa_bcv_fecha: '2026-10-07',
  saldo_familiar_ves: 0,
  composicion_saldo_familiar: {
    deuda_vencida_usd: 0,
    deuda_por_vencer_usd: 0,
    cuotas_especiales_usd: 0,
    total_saldo_familiar_usd: 0,
    cuotas_especiales_detalle: [],
  },
  comprobantes_pendientes_resumen: {
    cantidad: 0,
    monto_total_usd: '0.00',
    afecta_saldo: false,
  },
  alumnos: [
    { id: 1, nombre: 'Sofía', apellido: 'González', grado_seccion: '5.º A' },
  ],
  resumen_financiero: {
    total_deuda_usd: 0,
    deuda_por_alumno: [{ alumno_id: 1, alumno_nombre: 'Sofía González', deuda_usd: 0 }],
    tasa_bcv: { valor: '45.20', fecha: '2026-10-07' },
    mensualidades_vencidas: [],
    proximos_vencimientos: [],
    otros_conceptos_pendientes: [],
  },
  ultimos_pagos: [],
};

async function simularPortalApi(page, { dashboardHandler, comprobantes = [] }) {
  const errores = [];
  page.on('pageerror', (e) => errores.push(`pageerror: ${e.message}`));
  page.on('console', (m) => { if (m.type() === 'error') errores.push(`console: ${m.text()}`); });

  await page.addInitScript((accessToken) => {
    localStorage.setItem('portal_token', accessToken);
  }, portalToken);

  await page.route('**/mock-api/**', async (route) => {
    const path = new URL(route.request().url()).pathname;

    if (path.endsWith('/dashboard/')) {
      const resp = typeof dashboardHandler === 'function' ? dashboardHandler(route.request()) : dashboardHandler;
      if (resp?.__respuestaHttp) {
        return route.fulfill({ status: resp.status, contentType: 'application/json', body: JSON.stringify(resp.body) });
      }
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(resp) });
    }

    let body = {};
    if (path.endsWith('/config-colegio/')) {
      body = { nombre_colegio: 'Colegio Octopus', color_primario: '#0fa3b1', color_secundario: '#1f3864' };
    } else if (path.endsWith('/comprobante/')) {
      body = comprobantes;
    } else if (path.endsWith('/academico/boletines/')) {
      body = { tiene_boletines: false, boletines: [] };
    } else if (path.endsWith('/comunicacion/circulares/')) {
      body = [];
    } else if (path.includes('/academico/rendimiento/')) {
      body = { por_lapso: [] };
    } else if (path.endsWith('/avisos/')) {
      body = { no_leidos: 0, resultados: [] };
    }

    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  });

  return errores;
}

test.describe('Portal de representantes (/portal)', () => {
  test('datos completos: nombres/montos largos, tasa BCV + fecha, composición priorizada y comprobantes en revisión', async ({ page }) => {
    const errores = await simularPortalApi(page, {
      dashboardHandler: dashboardPortalCompleto,
      comprobantes: comprobantesPortalCompleto,
    });

    await page.goto('/portal');

    await expect(page.getByRole('heading', { level: 1, name: /Hola,/ })).toBeVisible();
    await expect(page.getByText(/Deuda vencida prioritaria: REF\. 10\.250,50/)).toBeVisible();
    await expect(page.getByText(/Tasa BCV: Bs\. 45,20 · Act\. 07\/10\/2026/)).toBeVisible();

    const seccionFinanciera = page.locator('section[aria-labelledby="resumen-financiero"]');
    await expect(seccionFinanciera.getByText('Composición del saldo familiar')).toBeVisible();
    await expect(seccionFinanciera.getByText('Deuda vencida')).toBeVisible();
    await expect(seccionFinanciera.getByText('Prioridad de pago')).toBeVisible();
    await expect(seccionFinanciera.getByText(/2 comprobantes en revisión · REF\. 2\.500,00/)).toBeVisible();
    await expect(seccionFinanciera.getByText(/aún no se descuentan de tu saldo/i)).toBeVisible();

    const filtro = page.getByRole('group', { name: 'Filtrar deuda por estudiante' });
    await verificarControlesTouchTarget([
      { nombre: 'Actualizar estado de cuenta', locator: page.getByRole('button', { name: 'Actualizar estado de cuenta' }) },
      { nombre: 'Filtro Toda la familia', locator: filtro.getByRole('button', { name: /Toda la familia/ }) },
      { nombre: 'Filtro Alejandra', locator: filtro.getByRole('button', { name: /Alejandra de los Ángeles/ }) },
      { nombre: 'Enviar de nuevo', locator: seccionFinanciera.getByRole('button', { name: 'Enviar de nuevo' }).first() },
      { nombre: 'Reportar pago', locator: seccionFinanciera.getByRole('button', { name: 'Reportar pago' }).first() },
      { nombre: 'Subir nuevo comprobante', locator: page.getByRole('button', { name: 'Subir nuevo comprobante' }).first() },
    ]);

    // Filtra por un estudiante y verifica que no aparezca el otro en el detalle financiero.
    await filtro.getByRole('button', { name: /Alejandra de los Ángeles/ }).click();
    await expect(filtro.getByRole('button', { name: /Alejandra de los Ángeles/ })).toHaveAttribute('aria-pressed', 'true');
    await expect(seccionFinanciera.getByText(/Maximiliano José del Valle/)).toHaveCount(0);

    await sinScrollHorizontal(page);
    expect(errores, 'No debe haber errores en consola ni pageerror').toEqual([]);
  });

  test('respuesta vacía / solvente ($0 deuda)', async ({ page }) => {
    const errores = await simularPortalApi(page, {
      dashboardHandler: dashboardPortalSolvente,
      comprobantes: [],
    });

    await page.goto('/portal');

    await expect(page.getByText('Todo está al día')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Solvente: al día con los pagos' })).toBeVisible();
    await expect(page.getByText(/Tasa BCV: Bs\. 45,20 \(07\/10\/2026\)/)).toBeVisible();

    await verificarControlesTouchTarget([
      { nombre: 'Actualizar estado de cuenta', locator: page.getByRole('button', { name: 'Actualizar estado de cuenta' }) },
      { nombre: 'Escribir a un docente', locator: page.getByRole('link', { name: 'Escribir a un docente' }) },
      { nombre: 'Ver mis pagos', locator: page.getByRole('link', { name: 'Ver mis pagos' }) },
    ]);

    await sinScrollHorizontal(page);
    expect(errores, 'No debe haber errores en consola ni pageerror').toEqual([]);
  });

  test('error 500 en /dashboard/ muestra error con Reintentar sin ceros falsos', async ({ page }) => {
    let intentos = 0;
    const errores = await simularPortalApi(page, {
      dashboardHandler: () => {
        intentos += 1;
        if (intentos === 1) {
          return { __respuestaHttp: true, status: 500, body: { detail: 'Error interno del servidor' } };
        }
        return dashboardPortalSolvente;
      },
      comprobantes: [],
    });

    await page.goto('/portal');

    await expect(page.getByText('No pudimos cargar tu saldo')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'No se pudo cargar tu estado financiero' })).toBeVisible();
    await expect(page.getByText('Todo está al día')).toHaveCount(0);
    await expect(page.getByText('Solvente: al día con los pagos')).toHaveCount(0);

    const btnReintentar = page.locator('section[aria-labelledby="resumen-financiero-error"]').getByRole('button', { name: 'Reintentar' });
    await verificarControlesTouchTarget([
      { nombre: 'Reintentar en hero', locator: page.locator('.portal-hero').getByRole('button', { name: 'Reintentar' }) },
      { nombre: 'Reintentar en resumen financiero', locator: btnReintentar },
    ]);

    await sinScrollHorizontal(page);

    // Al pulsar Reintentar, la segunda petición responde 200 y recupera el estado real.
    await btnReintentar.click();
    await expect(page.getByText('Todo está al día')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Solvente: al día con los pagos' })).toBeVisible();

    await sinScrollHorizontal(page);
    expect(filtrarErrores500Esperados(errores), 'Sin errores inesperados fuera del 500 provocado').toEqual([]);
  });
});

/* ═══════════════════════════════════════════════════════════════════════════
 * 2. PORTAL DOCENTE (/portal-docente)
 * ═══════════════════════════════════════════════════════════════════════════ */

const docenteMockBase = (ruta) => {
  if (ruta === 'config-colegio/') {
    return { nombre_colegio: 'Colegio Octopus', color_primario: '#0fa3b1', color_secundario: '#1f3864' };
  }
  if (ruta === 'academico/docente/mis-materias/') {
    return [
      { id: 10, nombre: 'Matemática Aplicada y Razonamiento Lógico', grado_seccion: '5.º Año A', codigo: 'MAT-5A', cantidad_alumnos: 32, porcentaje_aprobados: 78 },
      { id: 11, nombre: 'Física Experimental y Laboratorio', grado_seccion: '4.º Año B', codigo: 'FIS-4B', cantidad_alumnos: 28, porcentaje_aprobados: 64 },
    ];
  }
  if (ruta === 'academico/docente/mi-horario/') {
    return [
      {
        id: 201,
        dia_semana_label: 'Miércoles',
        hora_inicio: '08:00:00',
        hora_fin: '09:30:00',
        aula: 'Aula 204',
        materia: { id: 10, nombre: 'Matemática Aplicada y Razonamiento Lógico' },
      },
      {
        id: 202,
        dia_semana_label: 'Jueves',
        hora_inicio: '10:00:00',
        hora_fin: '11:30:00',
        aula: 'Lab. Ciencias',
        materia: { id: 11, nombre: 'Física Experimental y Laboratorio' },
      },
    ];
  }
  if (ruta === 'academico/docente/alertas-riesgo/') {
    return [
      {
        id: 301,
        alumno_id: 1,
        alumno_nombre: 'Alejandra de los Ángeles Rodríguez Montenegro',
        materia_id: 10,
        materia_nombre: 'Matemática Aplicada y Razonamiento Lógico',
        promedio_actual: '9.4',
        lapso_id: 1,
      },
    ];
  }
  if (ruta === 'academico/docente/radar-cierre-lapso/') {
    return {
      calculado_en: CALCULADO_ISO,
      dias_para_cierre: 4,
      lapso: { id: 1, nombre: 'Lapso 1' },
      items_vencidos: [
        { id: 401, materia_id: 10, materia_nombre: 'Matemática Aplicada y Razonamiento Lógico' },
      ],
      materias_sin_plan: [],
    };
  }
  if (ruta === 'academico/lapsos/') {
    return [{ id: 1, nombre: '1er Lapso 2026-2027', activo: true }];
  }
  if (ruta === 'academico/notas/') {
    return {
      calculado_en: CALCULADO_ISO,
      progreso: { evaluados: 24, esperados: 32, porcentaje: 75 },
      calificaciones: [],
    };
  }
  if (ruta === 'academico/incidentes/') {
    return [
      {
        id: 501,
        alumno_nombre: 'Maximiliano José del Valle Rodríguez Montenegro',
        descripcion: 'Llegada tardía reiterada al laboratorio de física sin pase.',
        severidad: 'L',
        severidad_label: 'Leve',
        fecha: '2026-10-06T10:00:00Z',
      },
    ];
  }
  if (ruta === 'academico/eventos-calendario/') {
    return [];
  }
  if (ruta === 'comunicacion/mensajes/') {
    return [
      {
        id: 601,
        alumno_id: 1,
        alumno_nombre: 'Alejandra de los Ángeles Rodríguez Montenegro',
        cuerpo: 'Buenos días profesora, consulto por la fecha del examen recuperativo.',
        fecha: '2026-10-07T11:00:00Z',
        leido: false,
        es_propio: false,
      },
    ];
  }
  return undefined;
};

test.describe('Portal docente (/portal-docente)', () => {
  test('datos normales y fecha de sincronización visible', async ({ page }) => {
    const errores = await simularApi(page, 'docente', docenteMockBase);

    await page.goto('/portal-docente');

    await expect(page.getByRole('heading', { level: 1, name: /Hola, Usuario Prueba/ })).toBeVisible();
    await expect(page.getByText(/Última sincronización:/)).toBeVisible();
    await expect(page.getByText(/Sincronizado:/).first()).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Pendientes de hoy' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Próximas clases' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Progreso de notas' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Mis materias' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Mensajes recientes' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Incidentes recientes' })).toBeVisible();

    await verificarControlesTouchTarget([
      { nombre: 'Registrar incidente', locator: page.getByRole('link', { name: 'Registrar incidente' }) },
      { nombre: 'Enviar mensaje', locator: page.getByRole('link', { name: 'Enviar mensaje' }) },
      { nombre: 'Cargar notas', locator: page.getByRole('link', { name: 'Cargar notas' }) },
      { nombre: 'Marcar asistencia (próxima clase)', locator: page.getByRole('link', { name: 'Marcar asistencia' }).first(), exigirAncho: true },
      { nombre: 'Mes anterior (calendario)', locator: page.getByRole('button', { name: 'Mes anterior' }), exigirAncho: true },
      { nombre: 'Mes siguiente (calendario)', locator: page.getByRole('button', { name: 'Mes siguiente' }), exigirAncho: true },
      { nombre: 'Agregar evento (calendario)', locator: page.getByRole('button', { name: 'Agregar evento' }), exigirAncho: true },
    ]);

    await sinScrollHorizontal(page);
    expect(errores, 'No debe haber errores en consola ni pageerror').toEqual([]);
  });

  test('error parcial: falla 1 widget con 500 y el resto del dashboard sigue visible y funcional', async ({ page }) => {
    let intentosHorario = 0;
    const errores = await simularApi(page, 'docente', (ruta) => {
      if (ruta === 'academico/docente/mi-horario/') {
        intentosHorario += 1;
        if (intentosHorario === 1) {
          return { __respuestaHttp: true, status: 500, body: { detail: 'Error cargando horario' } };
        }
      }
      return docenteMockBase(ruta);
    });

    await page.goto('/portal-docente');

    // El widget fallido muestra error + botón Reintentar.
    const alertaHorario = page.locator('section[role="alert"]', { hasText: 'Próximas clases' });
    await expect(alertaHorario).toBeVisible();
    await expect(alertaHorario.getByText('No se pudo cargar tu horario.')).toBeVisible();

    const btnReintentar = alertaHorario.getByRole('button', { name: 'Reintentar' });
    await verificarControlesTouchTarget([
      { nombre: 'Reintentar Próximas clases', locator: btnReintentar },
    ]);

    // El resto del dashboard sigue visible y funcional.
    await expect(page.getByRole('heading', { name: 'Pendientes de hoy' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Progreso de notas' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Mis materias' })).toBeVisible();
    await expect(page.getByText('Matemática Aplicada y Razonamiento Lógico').first()).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Mensajes recientes' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Incidentes recientes' })).toBeVisible();

    await sinScrollHorizontal(page);

    // Al pulsar Reintentar, el widget se recupera sin recargar toda la página.
    await btnReintentar.click();
    await expect(alertaHorario).toHaveCount(0);
    await expect(page.getByText('Aula 204')).toBeVisible();

    await sinScrollHorizontal(page);
    expect(filtrarErrores500Esperados(errores), 'Sin errores inesperados fuera del 500 provocado').toEqual([]);
  });
});
