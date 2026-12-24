import { expect, test } from '@playwright/test';
import { simularApi, sinScrollHorizontal } from './ayudas';

async function sinScrollHorizontalBodyYDoc(page) {
  await sinScrollHorizontal(page);
  const { docW, docClient, bodyW, bodyClient } = await page.evaluate(() => ({
    docW: document.documentElement.scrollWidth,
    docClient: document.documentElement.clientWidth,
    bodyW: document.body.scrollWidth,
    bodyClient: document.body.clientWidth,
  }));
  expect(docW, 'scroll horizontal en documentElement').toBeLessThanOrEqual(docClient + 1);
  expect(bodyW, 'scroll horizontal en body').toBeLessThanOrEqual(bodyClient + 1);
}

const STATS_DASHBOARD_COMPLETO = {
  periodo_escolar: '2026-2027',
  total_activos: 420,
  inactivos: 12,
  becados: 20,
  solventes: 340,
  morosos: 60,
  base_cobrable: 400,
  porcentaje_solvencia: 85.0,
  pagos_hoy_count: 8,
  cobrado_hoy_total_usd: 1240.5,
  cobrado_hoy_ves_puro: 45200.0,
  tasa_bcv: 36.5,
  tasa_bcv_fecha: '2026-10-07',
  tasa_bcv_fuente: 'BCV',
  recaudacion_mes: {
    mes: 10,
    anio: 2026,
    exigible_usd: 20000.0,
    cobrado_devengo_usd: 16500.0,
    cumplimiento_pct: 82.5,
    caja_usd: 17100.0,
    caja_mes_anterior_usd: 15000.0,
    variacion_caja_pct: 14.0,
  },
  cartera: {
    vencida_usd: 4320.0,
    vencida_cuotas: 95,
    vencida_alumnos: 60,
    por_vencer_30d_usd: 3100.0,
    por_vencer_5d_alumnos: 18,
    por_vencer_5d_usd: 900.0,
    mora_mayor_30d_usd: 2150.0,
    mora_mayor_30d_alumnos: 22,
  },
  pendientes_operativos: {
    comprobantes_por_revisar: 7,
    comprobantes_monto_usd: 640.0,
    comprobantes_mas_antiguo_dias: 3,
    pagos_en_revision: 1,
  },
  top_grados_mora: [
    { grado: '3er Año A', morosos: 12, total_alumnos: 35, solvencia_pct: 65.7, monto_vencido_usd: 980.0 },
    { grado: '5to Grado B', morosos: 8, total_alumnos: 30, solvencia_pct: 73.3, monto_vencido_usd: 610.0 },
  ],
};

const STATS_CERO_REAL = {
  ...STATS_DASHBOARD_COMPLETO,
  solventes: 400,
  morosos: 0,
  porcentaje_solvencia: 100.0,
  pagos_hoy_count: 0,
  cobrado_hoy_total_usd: 0,
  cobrado_hoy_ves_puro: 0,
  cartera: {
    vencida_usd: 0,
    vencida_cuotas: 0,
    vencida_alumnos: 0,
    por_vencer_30d_usd: 0,
    por_vencer_5d_alumnos: 0,
    por_vencer_5d_usd: 0,
    mora_mayor_30d_usd: 0,
    mora_mayor_30d_alumnos: 0,
  },
  pendientes_operativos: {
    comprobantes_por_revisar: 0,
    comprobantes_monto_usd: 0,
    comprobantes_mas_antiguo_dias: 0,
    pagos_en_revision: 0,
  },
  top_grados_mora: [],
};

const TENDENCIA_RECAUDACION = {
  meses: 6,
  serie: [
    { etiqueta: 'May 2026', exigible_usd: 18000, cobrado_devengo_usd: 15200, caja_usd: 15500, cumplimiento_pct: 84.4, pagos_count: 310 },
    { etiqueta: 'Jun 2026', exigible_usd: 18500, cobrado_devengo_usd: 15900, caja_usd: 16100, cumplimiento_pct: 85.9, pagos_count: 325 },
    { etiqueta: 'Jul 2026', exigible_usd: 19000, cobrado_devengo_usd: 16000, caja_usd: 16300, cumplimiento_pct: 84.2, pagos_count: 330 },
    { etiqueta: 'Ago 2026', exigible_usd: 19200, cobrado_devengo_usd: 16100, caja_usd: 16200, cumplimiento_pct: 83.9, pagos_count: 332 },
    { etiqueta: 'Sep 2026', exigible_usd: 19800, cobrado_devengo_usd: 16400, caja_usd: 15000, cumplimiento_pct: 82.8, pagos_count: 338 },
    { etiqueta: 'Oct 2026', exigible_usd: 20000, cobrado_devengo_usd: 16500, caja_usd: 17100, cumplimiento_pct: 82.5, pagos_count: 340 },
  ],
};

const MOROSIDAD_SERIE = {
  granularidad: 'mes',
  modo: 'alumnos',
  resumen: { actual_pct: 15.0, variacion_pp: -1.2, en_mora: 60, total: 400 },
  serie: [
    { etiqueta: 'Ago 2026', indice_morosidad_pct: 17.5, en_mora: 70, al_dia: 330, total: 400, monto_vencido_usd: 4900, monto_facturado_usd: 19200 },
    { etiqueta: 'Sep 2026', indice_morosidad_pct: 16.2, en_mora: 65, al_dia: 335, total: 400, monto_vencido_usd: 4600, monto_facturado_usd: 19800 },
    { etiqueta: 'Oct 2026', indice_morosidad_pct: 15.0, en_mora: 60, al_dia: 340, total: 400, monto_vencido_usd: 4320, monto_facturado_usd: 20000 },
  ],
};

const SOLVENCIA_MENSUAL = {
  periodo_escolar: '2026-2027',
  meses: [
    { mes: 10, anio: 2026, etiqueta: 'Octubre 2026', solventes: 340, total_alumnos: 400, porcentaje: 85.0 },
  ],
  por_grado: [
    {
      grado_seccion: '1er Grado A',
      meses: [{ mes: 10, anio: 2026, solventes: 28, total_alumnos: 30, porcentaje: 93.3 }],
    },
    {
      grado_seccion: '3er Año A',
      meses: [{ mes: 10, anio: 2026, solventes: 23, total_alumnos: 35, porcentaje: 65.7 }],
    },
  ],
};

const INSCRIPCIONES_STATS = {
  visible: true,
  periodo_escolar: '2026-2027',
  total_inscritos: 420,
  por_tipo_ingreso: { nuevo_ingreso: 84, regular: 336 },
  documentos_pendientes: 14,
  mes_actual: { mes: 'Octubre', cantidad: 19, variacion_pct: 12.5 },
  ocupacion: {
    global_pct: 84,
    por_grado: [
      { grado_seccion: '1er Grado A', inscritos: 30, cupos_maximos: 35, cupos_disponibles: 5, pct: 85.7, sin_cupos: false },
    ],
  },
};

const AGING_CARTERA = {
  total_vencido_usd: 4320.0,
  total_vencido_alumnos: 60,
  total_vencido_cuotas: 95,
  por_vencer_30d_usd: 3100.0,
  buckets: [
    { clave: 'por_vencer_5d', etiqueta: 'Por vencer (≤5d)', cuotas: 20, alumnos: 18, saldo_usd: 900.0, pct_cartera: 17.2 },
    { clave: '1_15_dias', etiqueta: '1–15 días', cuotas: 30, alumnos: 20, saldo_usd: 1200.0, pct_cartera: 23.0 },
    { clave: '16_30_dias', etiqueta: '16–30 días', cuotas: 22, alumnos: 18, saldo_usd: 970.0, pct_cartera: 18.6 },
    { clave: '31_60_dias', etiqueta: '31–60 días', cuotas: 25, alumnos: 12, saldo_usd: 1150.0, pct_cartera: 22.0 },
    { clave: 'mas_60_dias', etiqueta: '+60 días', cuotas: 18, alumnos: 10, saldo_usd: 1000.0, pct_cartera: 19.2 },
  ],
};

const MULTISEDE_CONSOLIDADO = {
  totales: {
    alumnos_activos: 620,
    base_cobrable: 590,
    becados: 30,
    morosos: 85,
    deuda_total_usd: 6490.0,
    pagos_mes_actual: 29500.0,
    exigible_mes_usd: 35000.0,
    cumplimiento_mes_pct: 84.3,
    tasa_morosidad_pct: 14.4,
    comprobantes_pendientes: 9,
  },
  sedes: [
    {
      id: 1,
      nombre: 'Sede Norte',
      codigo: 'SN',
      municipio: 'Chacao',
      estado: 'Miranda',
      alumnos_activos: 320,
      base_cobrable: 300,
      becados: 20,
      morosos: 60,
      deuda_total_usd: 4500.0,
      pagos_mes_actual: 15000.0,
      exigible_mes_usd: 18000.0,
      tasa_morosidad_pct: 20.0,
      deuda_por_alumno_usd: 15.0,
      recaudacion_por_alumno_usd: 50.0,
      cumplimiento_mes_pct: 83.3,
      comprobantes_pendientes: 6,
    },
    {
      id: 2,
      nombre: 'Sede Sur',
      codigo: 'SS',
      municipio: 'Baruta',
      estado: 'Miranda',
      alumnos_activos: 300,
      base_cobrable: 290,
      becados: 10,
      morosos: 25,
      deuda_total_usd: 1990.0,
      pagos_mes_actual: 14500.0,
      exigible_mes_usd: 17000.0,
      tasa_morosidad_pct: 8.6,
      deuda_por_alumno_usd: 6.86,
      recaudacion_por_alumno_usd: 50.0,
      cumplimiento_mes_pct: 85.3,
      comprobantes_pendientes: 3,
    },
  ],
};

const MULTISEDE_DETALLE_1 = {
  mes: 10,
  anio: 2026,
  sede: { id: 1, nombre: 'Sede Norte', codigo: 'SN', municipio: 'Chacao', estado: 'Miranda' },
  metricas: {
    alumnos_activos: 320,
    base_cobrable: 300,
    becados: 20,
    morosos: 60,
    deuda_total_usd: 4500.0,
    pagos_mes_actual: 15000.0,
    exigible_mes_usd: 18000.0,
    tasa_morosidad_pct: 20.0,
    deuda_por_alumno_usd: 15.0,
    recaudacion_por_alumno_usd: 50.0,
    cumplimiento_mes_pct: 83.3,
  },
  ultimos_pagos: [
    {
      id: 501,
      fecha_pago: '2026-10-07',
      alumno: 'Ana Álvarez',
      monto_usd: 75.0,
      metodo_pago: 'Transferencia',
      estado: 'pagado',
    },
  ],
  alumnos_por_grado: [
    { grado_seccion: '1er Grado A', total: 32 },
    { grado_seccion: '3er Año A', total: 35 },
  ],
  morosos_detalle: [
    {
      cedula: 'V-30123456',
      nombre: 'Bruno',
      apellido: 'Bello',
      grado_seccion: '3er Año A',
      deuda_usd: 150.0,
    },
  ],
};

function mockBaseDashboard(ruta, stats = STATS_DASHBOARD_COMPLETO) {
  if (ruta === 'cobranza/stats/') return stats;
  if (ruta === 'cobranza/dashboard/tendencia-recaudacion/') return TENDENCIA_RECAUDACION;
  if (ruta === 'cobranza/dashboard/morosidad/') return MOROSIDAD_SERIE;
  if (ruta === 'cobranza/solvencia-mensual/') return SOLVENCIA_MENSUAL;
  if (ruta === 'secretaria/inscripciones/stats/') return INSCRIPCIONES_STATS;
  if (ruta === 'cobranza/dashboard/recargos/') return { activo: false };
  if (ruta === 'multisede/sedes/') return [];
  return undefined;
}

test.describe('Dashboards administrativos renovados', () => {
  test('/dashboard (director): cabecera, 4 KPIs, sin bloques eliminados, enlaces operativos y layout limpio', async ({ page }) => {
    const errores = await simularApi(page, 'director', (ruta) => {
      if (ruta === 'cobranza/comprobantes/' || ruta === 'cobranza/morosos/') return { count: 0, results: [] };
      return mockBaseDashboard(ruta);
    });

    await page.goto('/dashboard');

    const main = page.getByRole('main');
    await expect(main.getByRole('heading', { name: 'Panel de control' })).toBeVisible();
    await expect(main.getByText(/Período 2026-2027 · Todas las sedes · Consultado \d{2}:\d{2}/)).toBeVisible();

    // 4 KPIs prioritarios
    await expect(main.getByText('Recaudación del mes')).toBeVisible();
    await expect(main.getByText('Cartera vencida')).toBeVisible();
    await expect(main.getByText('Solvencia', { exact: true })).toBeVisible();
    await expect(main.getByText('340 de 400 cobrables (excl. becados)')).toBeVisible();
    await expect(main.getByText('Matrícula activa')).toBeVisible();

    // Bloques eliminados no deben existir
    await expect(main.getByText(/Lectura asistida/i)).toHaveCount(0);
    await expect(main.getByText(/Solicitar revisión humana/i)).toHaveCount(0);
    await expect(main.getByText(/Distribución por género/i)).toHaveCount(0);

    await sinScrollHorizontalBodyYDoc(page);

    // Pendientes operativos enlazan a /comprobantes/revision y /morosos
    await main.getByRole('button', { name: /Comprobantes por revisar/i }).click();
    await expect(page).toHaveURL(/\/comprobantes\/revision/);

    await page.goto('/dashboard');
    await expect(main.getByRole('heading', { name: 'Panel de control' })).toBeVisible();
    await main.getByRole('button', { name: /Mora mayor a 30 días/i }).click();
    await expect(page).toHaveURL(/\/morosos/);

    expect(errores).toEqual([]);
  });

  test('/dashboard (director): estado cero real (0 pagos hoy, 0 pendientes)', async ({ page }) => {
    const errores = await simularApi(page, 'director', (ruta) => mockBaseDashboard(ruta, STATS_CERO_REAL));

    await page.goto('/dashboard');

    const main = page.getByRole('main');
    await expect(main.getByRole('heading', { name: 'Panel de control' })).toBeVisible();
    await expect(main.getByText('Sin pagos hoy')).toBeVisible();
    await expect(main.getByText('Sin pendientes hoy')).toBeVisible();
    await sinScrollHorizontalBodyYDoc(page);

    expect(errores).toEqual([]);
  });

  test('/dashboard (director): degradación limpia cuando tendencia-recaudacion devuelve 404', async ({ page }) => {
    const errores = await simularApi(page, 'director', (ruta) => {
      if (ruta === 'cobranza/dashboard/tendencia-recaudacion/') {
        return { __respuestaHttp: true, status: 404, body: { detail: 'Not found.' } };
      }
      return mockBaseDashboard(ruta);
    });

    await page.goto('/dashboard');

    const main = page.getByRole('main');
    await expect(main.getByRole('heading', { name: 'Panel de control' })).toBeVisible();
    await expect(main.getByText('Recaudación del mes')).toBeVisible();
    await expect(main.getByRole('tab', { name: 'Morosidad' })).toHaveAttribute('aria-selected', 'true');
    await sinScrollHorizontalBodyYDoc(page);

    const erroresInesperados = errores.filter((e) => !/status of 404/.test(e));
    expect(erroresInesperados).toEqual([]);
  });

  test('/cobranza/dashboard (cobranza): vencida vs pendiente, aging con TablaScroll, cola y buscador por clic', async ({ page }) => {
    const errores = await simularApi(page, 'cobranza', (ruta) => {
      if (ruta === 'cobranza/stats/') return STATS_DASHBOARD_COMPLETO;
      if (ruta === 'cobranza/dashboard/aging/') return AGING_CARTERA;
      if (ruta === 'cobranza/dashboard/tendencia-recaudacion/') return TENDENCIA_RECAUDACION;
      if (ruta === 'cobranza/inteligente/dashboard/') {
        return {
          efectividad: { cobrado_al_vencimiento_pct: 78.4 },
          recuperado: { atribuido_usd: 1850.0 },
        };
      }
      if (ruta === 'cobranza/inteligente/bandeja/') {
        return {
          count: 1,
          results: [
            {
              representante: { id: 42, nombre: 'Carla Castro', cedula: 'V-12345678' },
              puntaje: 85,
              saldo_total_usd: '220.00',
              dias_mora_max: 45,
              accion_sugerida: { codigo: 'llamar', texto: 'Llamar al representante' },
            },
          ],
        };
      }
      if (ruta === 'cobranza/buscar/V-12345678/') {
        return {
          monto_total_deuda: 150.0,
          alumnos: [
            {
              id: 77,
              nombre_completo: 'Diego Díaz',
              grado: '4to Grado A',
              estatus: 'moroso',
              mensualidades_pendientes: [
                { id: 901, mes: 'Septiembre', anio: 2026, monto_usd: 75.0 },
                { id: 902, mes: 'Octubre', anio: 2026, monto_usd: 75.0 },
              ],
            },
          ],
        };
      }
      return undefined;
    });

    await page.goto('/cobranza/dashboard');

    await expect(page.getByRole('heading', { name: 'Tablero de Cobranza' })).toBeVisible();
    await expect(page.getByText('Cartera vencida (en mora)')).toBeVisible();
    await expect(page.getByText('Cartera pendiente (por vencer ≤30d)')).toBeVisible();

    // Tabla de aging dentro de TablaScroll
    const tablaAging = page.locator('table').first();
    await expect(tablaAging).toBeVisible();
    await expect(tablaAging.getByText('Por vencer (≤5d)')).toBeVisible();
    await expect(tablaAging.getByText('1–15 días')).toBeVisible();
    await expect(tablaAging.getByText('+60 días')).toBeVisible();

    // Cola de trabajo con CI activa
    await expect(page.getByText('Cola priorizada de gestión')).toBeVisible();
    await expect(page.getByText('Carla Castro')).toBeVisible();

    // Buscador rápido haciendo clic explícito en "Buscar"
    await page.getByLabel('Buscar cédula de representante o alumno').fill('V-12345678');
    await page.getByRole('button', { name: 'Buscar', exact: true }).click();
    await expect(page.getByText('Deuda total encontrada')).toBeVisible();
    await expect(page.getByText('Diego Díaz')).toBeVisible();

    await sinScrollHorizontalBodyYDoc(page);
    expect(errores).toEqual([]);
  });

  test('/cobranza/dashboard (director): degrada a morosos cuando Cobranza Inteligente responde 409 apagada', async ({ page }) => {
    const errores = await simularApi(page, 'director', (ruta) => {
      if (ruta === 'cobranza/stats/') return STATS_DASHBOARD_COMPLETO;
      if (ruta === 'cobranza/dashboard/aging/') return AGING_CARTERA;
      if (ruta === 'cobranza/dashboard/tendencia-recaudacion/') return TENDENCIA_RECAUDACION;
      if (ruta === 'cobranza/inteligente/dashboard/' || ruta === 'cobranza/inteligente/bandeja/') {
        return { __respuestaHttp: true, status: 409, body: { apagada: true } };
      }
      if (ruta === 'cobranza/morosos/') {
        return {
          count: 1,
          results: [
            {
              id: 19,
              nombre_completo: 'Elena Esté',
              grado_seccion: '2do Año B',
              deuda_total_usd: 180.0,
              dias_atraso: 38,
              representante_cedula: 'V-87654321',
            },
          ],
        };
      }
      return undefined;
    });

    await page.goto('/cobranza/dashboard');

    const main = page.getByRole('main');
    await expect(main.getByRole('heading', { name: 'Tablero de Cobranza' })).toBeVisible();
    await expect(main.getByText('Alumnos con mayor atraso')).toBeVisible();
    await expect(main.getByText('Cobranza Inteligente inactiva — mostrando morosos prioritarios')).toBeVisible();
    await expect(main.getByText('Elena Esté')).toBeVisible();
    await expect(main.getByRole('button', { name: 'Cobranza Inteligente' })).toHaveCount(0);

    await sinScrollHorizontalBodyYDoc(page);
    const erroresInesperados = errores.filter((e) => !/status of 409/.test(e));
    expect(erroresInesperados).toEqual([]);
  });

  test('/multisede y /multisede/1 (directivo_red): KPIs globales, comparativa normalizada, toggle Tabla y detalle', async ({ page }) => {
    const errores = await simularApi(page, 'directivo_red', (ruta) => {
      if (ruta === 'multisede/dashboard/') return MULTISEDE_CONSOLIDADO;
      if (ruta === 'multisede/dashboard/1/') return MULTISEDE_DETALLE_1;
      if (ruta === 'multisede/sedes/') return MULTISEDE_CONSOLIDADO.sedes;
      return undefined;
    });

    await page.goto('/multisede');

    await expect(page.getByRole('heading', { name: 'Dashboard Multi-Sede' })).toBeVisible();
    await expect(page.getByText('Matrícula activa')).toBeVisible();
    await expect(page.getByText('Recaudado del mes')).toBeVisible();
    await expect(page.getByText('Cartera vencida')).toBeVisible();
    await expect(page.getByText('Comprobantes y alertas')).toBeVisible();
    await expect(page.getByText(/Comparativa normalizada por tamaño/)).toBeVisible();

    await sinScrollHorizontalBodyYDoc(page);

    // Cambiar a vista Tabla con TablaScroll y métricas normalizadas
    await page.getByRole('button', { name: 'Tabla', exact: true }).click();
    const tabla = page.locator('table').first();
    await expect(tabla).toBeVisible();
    await expect(tabla.getByRole('columnheader', { name: '% Morosidad' })).toBeVisible();
    await expect(tabla.getByRole('columnheader', { name: 'Deuda / alumno' })).toBeVisible();
    await expect(tabla.getByText('Sede Norte')).toBeVisible();
    await sinScrollHorizontalBodyYDoc(page);

    // Entrar al detalle /multisede/1
    await tabla.locator('tr', { hasText: 'Sede Norte' }).getByRole('button', { name: /Ver detalle/i }).click();
    await expect(page).toHaveURL(/\/multisede\/1/);
    await expect(page.getByRole('heading', { name: 'Sede Norte' })).toBeVisible();
    await expect(page.getByText(/\$15,00 \/ alumno/)).toBeVisible();
    await expect(page.getByText(/20,0%/)).toBeVisible();
    await expect(page.locator('text=Ana Álvarez >> visible=true').first()).toBeVisible();
    await expect(page.locator('text=Bruno Bello >> visible=true').first()).toBeVisible();

    await sinScrollHorizontalBodyYDoc(page);
    expect(errores).toEqual([]);
  });

  test('autorización: rol secretaria es redirigido a /inscripciones sin mostrar datos financieros', async ({ page }) => {
    const errores = await simularApi(page, 'secretaria', (ruta) => {
      if (ruta === 'secretaria/inscripciones/stats/') return INSCRIPCIONES_STATS;
      if (ruta === 'secretaria/grados/') return [];
      if (ruta === 'secretaria/inscripciones/') return { count: 0, results: [] };
      return undefined;
    });

    for (const rutaRestringida of ['/dashboard', '/cobranza/dashboard', '/multisede']) {
      await page.goto(rutaRestringida);
      await expect(page).toHaveURL(/\/inscripciones/);
      await expect(page.getByText('Recaudación del mes')).toHaveCount(0);
      await expect(page.getByText('Tablero de Cobranza')).toHaveCount(0);
      await expect(page.getByText('Dashboard Multi-Sede')).toHaveCount(0);
    }

    expect(errores).toEqual([]);
  });
});
