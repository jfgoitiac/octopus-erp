import { expect, test } from '@playwright/test';
import { simularApi, sinScrollHorizontal } from './ayudas';

const esMovilOTablet = (page) => (page.viewportSize()?.width ?? 1366) <= 1024;

/** Verifica que los controles visibles sean clicables y cumplan touch target >= 44px en móvil/tablet. */
async function verificarTouchTargets(page, locators) {
  const validarTouch = esMovilOTablet(page);
  for (const { nombre, locator } of locators) {
    await expect(locator, `Control "${nombre}" debe ser visible`).toBeVisible();
    const box = await locator.boundingBox();
    expect(box, `Control "${nombre}" debe tener caja de renderizado`).not.toBeNull();
    expect(box.width, `Control "${nombre}" debe tener ancho > 0`).toBeGreaterThan(0);
    expect(box.height, `Control "${nombre}" debe tener alto > 0`).toBeGreaterThan(0);
    if (validarTouch) {
      expect(
        box.height,
        `Control "${nombre}" debe cumplir touch target >= 44px en móvil/tablet (actual: ${Math.round(box.height)}px)`,
      ).toBeGreaterThanOrEqual(44);
    }
  }
}

/** Filtra errores de consola esperados cuando un test provoca intencionalmente HTTP 500. */
const filtrarErrores500Esperados = (errores) =>
  errores.filter((e) => !/status of 500|Request failed with status code 500/i.test(e));

/* ═══════════════════════════════════════════════════════════════════════════
 * 1. DASHBOARD MULTI-SEDE (/multisede)
 * ═══════════════════════════════════════════════════════════════════════════ */

const MULTISEDE_MOCK = {
  fecha_corte: '2026-10-20T18:00:00Z',
  calculado_en: '2026-10-20T18:05:00Z',
  meta: {
    calculado_en: '2026-10-20T18:05:00Z',
    timezone: 'America/Caracas',
    periodo: '2026-10',
    universo: 'Todas las sedes activas',
  },
  totales: {
    alumnos_activos: 1450,
    alumnos_cobrables: 1320,
    alumnos_becados: 130,
    morosos: 165,
    porcentaje_morosidad: 12.5,
    recaudacion_por_alumno_usd: 148.75,
    pagos_mes_actual: 196350.5,
    pagos_mes_anterior: 175200.0,
    variacion_pagos_pct: 12.1,
    deuda_total_usd: 142890.25,
  },
  sedes: [
    {
      id: 1,
      nombre: 'Unidad Educativa Colegio Metropolitano Bolivariano Sede Norte Principal',
      activa: true,
      alumnos_activos: 680,
      alumnos_cobrables: 620,
      alumnos_becados: 60,
      morosos: 31,
      porcentaje_morosidad: 5.0,
      recaudacion_por_alumno_usd: 165.4,
      pagos_mes_actual: 102548.0,
      pagos_mes_anterior: 91200.0,
      variacion_pagos_pct: 12.4,
      deuda_total_usd: 24500.75,
    },
    {
      id: 2,
      nombre: 'Sede Sur Industrial — Extensión Bachillerato y Media Técnica',
      activa: true,
      alumnos_activos: 470,
      alumnos_cobrables: 420,
      alumnos_becados: 50,
      morosos: 92,
      porcentaje_morosidad: 21.9,
      recaudacion_por_alumno_usd: 124.25,
      pagos_mes_actual: 52185.0,
      pagos_mes_anterior: null,
      variacion_pagos_pct: null,
      deuda_total_usd: 86390.5,
    },
    {
      id: 3,
      nombre: 'Sede Este Valencia',
      activa: false,
      alumnos_activos: 300,
      alumnos_cobrables: 280,
      alumnos_becados: 20,
      morosos: 42,
      porcentaje_morosidad: 15.0,
      recaudacion_por_alumno_usd: 148.63,
      pagos_mes_actual: 41617.5,
      pagos_mes_anterior: 45100.0,
      variacion_pagos_pct: -7.7,
      deuda_total_usd: 31999.0,
    },
  ],
};

test.describe('Dashboard Multi-sede (/multisede)', () => {
  test('datos con varias sedes, trazabilidad, ordenamiento y cambio Tarjetas/Tabla sin desborde', async ({ page }) => {
    const errores = await simularApi(page, 'directivo_red', (ruta) => {
      if (ruta === 'multisede/dashboard/') return MULTISEDE_MOCK;
      if (ruta === 'sedes/' || ruta === 'multisede/sedes/') return MULTISEDE_MOCK.sedes;
      return undefined;
    });

    await page.goto('/multisede');

    await expect(page.getByRole('heading', { name: 'Dashboard Multi-Sede' })).toBeVisible();
    await expect(page.getByText(/Fecha de corte común:/i)).toBeVisible();
    await expect(page.getByText(/Período: 2026-10/i)).toBeVisible();

    // Resumen global: matrícula, % morosidad, recaudación/alumno, variación
    await expect(page.getByText('Matrícula total')).toBeVisible();
    await expect(page.getByText('% Morosidad').first()).toBeVisible();
    await expect(page.getByText('Recaud. / alumno').first()).toBeVisible();
    await expect(page.getByText('vs mes anterior: +12,1%')).toBeVisible();

    // Tarjetas: nombres largos, variación positiva, negativa y null como —
    await expect(page.getByText('Unidad Educativa Colegio Metropolitano Bolivariano Sede Norte Principal')).toBeVisible();
    await expect(page.getByText(/vs mes ant\.: \+12,4%/)).toBeVisible();
    await expect(page.getByText(/vs mes ant\.: —/)).toBeVisible();
    await expect(page.getByText(/vs mes ant\.: -7,7%/)).toBeVisible();

    // Orden por defecto: porcentaje_morosidad desc -> Sede Sur (21,9%) primero
    const tarjetasInicial = page.locator('article');
    await expect(tarjetasInicial.first()).toContainText('Sede Sur Industrial');

    // Selector de ordenamiento accesible con label y botón de dirección
    const selectOrden = page.getByLabel('Ordenar por');
    await expect(selectOrden).toBeVisible();

    const btnDireccion = page.getByRole('button', { name: /Cambiar orden a/i });
    const btnTarjetas = page.getByRole('button', { name: 'Tarjetas' });
    const btnTabla = page.getByRole('button', { name: 'Tabla' });
    const btnActualizar = page.getByRole('button', { name: 'Actualizar datos' });
    const btnVerDetalle = page.getByRole('button', { name: /Ver detalle de/i }).first();

    await verificarTouchTargets(page, [
      { nombre: 'Actualizar', locator: btnActualizar },
      { nombre: 'Ordenar por', locator: selectOrden },
      { nombre: 'Dirección orden', locator: btnDireccion },
      { nombre: 'Vista Tarjetas', locator: btnTarjetas },
      { nombre: 'Vista Tabla', locator: btnTabla },
      { nombre: 'Ver detalle (tarjeta)', locator: btnVerDetalle },
    ]);

    // Cambiar ordenamiento a Matrícula -> Sede Norte (680) primero
    await selectOrden.selectOption('alumnos_activos');
    await expect(tarjetasInicial.first()).toContainText('Sede Norte Principal');

    // Cambiar dirección a Asc -> Sede Este (300) primero
    await btnDireccion.click();
    await expect(tarjetasInicial.first()).toContainText('Sede Este Valencia');

    await sinScrollHorizontal(page);

    // Cambiar a vista Tabla comparativa (contenida en TablaScroll sin desborde del documento)
    await btnTabla.click();
    await expect(btnTabla).toHaveAttribute('aria-pressed', 'true');
    const tabla = page.getByRole('table');
    await expect(tabla).toBeVisible();
    await expect(tabla).toContainText('Sede Sur Industrial');
    await expect(tabla).toContainText('—');

    // Verificar touch target del botón "Ver detalle" dentro de la tabla
    await verificarTouchTargets(page, [
      { nombre: 'Ver detalle (tabla)', locator: tabla.getByRole('button', { name: 'Ver detalle' }).first() },
    ]);

    await sinScrollHorizontal(page);

    // Volver a vista Tarjetas
    await btnTarjetas.click();
    await expect(btnTarjetas).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByRole('table')).toHaveCount(0);

    await sinScrollHorizontal(page);
    expect(errores).toEqual([]);
  });

  test('error 500 muestra estado de error con Reintentar y sin ceros falsos', async ({ page }) => {
    let llamadas = 0;
    const errores = await simularApi(page, 'directivo_red', (ruta) => {
      if (ruta === 'multisede/dashboard/') {
        llamadas += 1;
        return { __respuestaHttp: true, status: 500, body: { detail: 'Error consolidando sedes' } };
      }
      if (ruta === 'sedes/' || ruta === 'multisede/sedes/') return [];
      return undefined;
    });

    await page.goto('/multisede');

    const alerta = page.getByRole('alert').filter({ hasText: 'No se pudo cargar' });
    await expect(alerta).toBeVisible();

    // No deben renderizarse KPIs ni ceros falsos
    await expect(page.getByText('Matrícula total')).toHaveCount(0);
    await expect(page.getByText('Deuda total USD')).toHaveCount(0);

    const btnReintentar = alerta.getByRole('button', { name: 'Reintentar' });
    await verificarTouchTargets(page, [
      { nombre: 'Reintentar', locator: btnReintentar },
      { nombre: 'Actualizar', locator: page.getByRole('button', { name: 'Actualizar datos' }) },
    ]);

    const llamadasAntes = llamadas;
    await btnReintentar.click();
    await expect.poll(() => llamadas).toBeGreaterThan(llamadasAntes);

    await sinScrollHorizontal(page);
    expect(filtrarErrores500Esperados(errores)).toEqual([]);
  });
});

/* ═══════════════════════════════════════════════════════════════════════════
 * 2. PANEL DE AUDITORÍA DE CANTINA (/auditoria-cantina/panel)
 * ═══════════════════════════════════════════════════════════════════════════ */

const PANEL_AUDITORIA_MOCK = {
  calculado_en: '2026-10-15T14:05:00-04:00',
  periodo: { fecha_inicio: '2026-10-01', fecha_fin: '2026-10-15' },
  ventas: {
    hoy: { total_usd: '12480.50', cantidad: 312, variacion_pct: '14.25' },
    semana: { total_usd: '64940.00', cantidad: 1812, variacion_pct: '-3.10' },
    mes: { total_usd: '243820.75', cantidad: 8101, variacion_pct: null },
  },
  rendicion: {
    ventas: { total_usd: '243820.75', cantidad: 8101 },
    por_area: [
      { area: 'cantina', total_usd: '162510.25', cantidad: 5450, consumo_recargas_usd: '49800.00' },
      { area: 'libreria', total_usd: '81310.50', cantidad: 2651, consumo_recargas_usd: '24400.00' },
    ],
    por_metodo: [
      { metodo: 'tarjeta_prepago', etiqueta: 'Tarjeta prepago', total_usd: '74200.00', cantidad: 3940 },
      { metodo: 'pago_movil', etiqueta: 'Pago móvil', total_usd: '91100.75', cantidad: 2510 },
      { metodo: 'efectivo', etiqueta: 'Efectivo divisas', total_usd: '48000.00', cantidad: 1130 },
      { metodo: 'punto_de_venta', etiqueta: 'Punto de venta', total_usd: '30520.00', cantidad: 521 },
    ],
    recargas: {
      captado_periodo_usd: '81800.00',
      captado_periodo_cantidad: 622,
      consumido_periodo_usd: '74200.00',
      consumido_periodo_cantidad: 3940,
      captado_historico_usd: '412800.00',
      consumido_historico_usd: '380740.00',
      saldo_disponible_usd: '32060.00',
      saldo_neto_usd: '31988.25',
      tarjetas_con_saldo: 484,
      por_metodo: [
        { metodo: 'pago_movil', etiqueta: 'Pago móvil', total_usd: '51100.00', cantidad: 374 },
        { metodo: 'efectivo', etiqueta: 'Efectivo divisas', total_usd: '30700.00', cantidad: 248 },
      ],
    },
    por_dia: [
      {
        fecha: '2026-10-14',
        total_usd: '14278.50',
        cantidad: 341,
        por_metodo: [
          { metodo: 'tarjeta_prepago', etiqueta: 'Tarjeta prepago', total_usd: '6130.00', cantidad: 176 },
          { metodo: 'pago_movil', etiqueta: 'Pago móvil', total_usd: '5098.50', cantidad: 100 },
        ],
      },
      {
        fecha: '2026-10-15',
        total_usd: '12480.50',
        cantidad: 312,
        por_metodo: [
          { metodo: 'tarjeta_prepago', etiqueta: 'Tarjeta prepago', total_usd: '5070.00', cantidad: 131 },
          { metodo: 'efectivo', etiqueta: 'Efectivo divisas', total_usd: '3040.00', cantidad: 85 },
        ],
      },
    ],
    cajas: [
      {
        apertura_id: 41,
        area: 'cantina',
        cajero: { id: 7, nombre: 'Alejandra de los Ángeles Rodríguez Montenegro' },
        inicio: '2026-10-14T07:02:00-04:00',
        fin: '2026-10-14T12:30:00-04:00',
        estado: 'cerrada',
        total_usd: '12480.50',
        cantidad: 312,
        por_metodo: [
          { metodo: 'tarjeta_prepago', etiqueta: 'Tarjeta prepago', total_usd: '5070.00', cantidad: 131 },
          { metodo: 'pago_movil', etiqueta: 'Pago móvil', total_usd: '4370.50', cantidad: 96 },
        ],
      },
      {
        apertura_id: 42,
        area: 'libreria',
        cajero: { id: 8, nombre: 'Maximiliano de la Santísima Trinidad' },
        inicio: '2026-10-14T12:31:00-04:00',
        fin: '2026-10-14T17:45:00-04:00',
        estado: 'cerrada',
        total_usd: '6096.00',
        cantidad: 142,
        por_metodo: [
          { metodo: 'punto_de_venta', etiqueta: 'Punto de venta', total_usd: '6096.00', cantidad: 142 },
        ],
      },
    ],
  },
  caja_hoy: {
    esperado_usd: '12480.00',
    reportado_usd: '12477.50',
    diferencia_usd: '-2.50',
    cajas_abiertas: 1,
    cierres_realizados: 2,
  },
  diferencias_pendientes: {
    cantidad: 2,
    monto_total_usd: '-6.75',
    cierres: [
      {
        id: 88,
        fecha: '2026-10-14',
        cajero: { id: 7, nombre: 'Alejandra de los Ángeles Rodríguez Montenegro' },
        diferencia_usd: '-4.00',
        estado_revision: 'pendiente',
      },
      {
        id: 85,
        fecha: '2026-10-13',
        cajero: { id: 8, nombre: 'Luis Rondón' },
        diferencia_usd: '-2.75',
        estado_revision: 'observado',
      },
    ],
  },
  top_productos: [
    { producto_id: 3, nombre: 'Empanada de carne mechada artesanal', cantidad: 410, total_usd: '820.00' },
    { producto_id: 9, nombre: 'Jugo natural de parchita 500 ml', cantidad: 360, total_usd: '540.00' },
    { producto_id: 4, nombre: 'Tequeños de queso blanco (ración 3 u.)', cantidad: 220, total_usd: '330.00' },
  ],
  bajo_inventario: [
    { producto_id: 9, nombre: 'Jugo natural de parchita 500 ml', stock_actual: 2, stock_minimo: 5, area: 'cantina' },
    { producto_id: 31, nombre: 'Cuaderno empastado doble línea 100 hojas', stock_actual: 0, stock_minimo: 4, area: 'libreria' },
  ],
  alertas: {
    abiertas: 2,
    recientes: [
      {
        id: 12,
        tipo: 'exceso_anulaciones',
        severidad: 'advertencia',
        titulo: 'Alejandra de los Ángeles Rodríguez anuló 5 ventas hoy',
        fecha: '2026-10-15',
      },
      {
        id: 11,
        tipo: 'diferencia_caja',
        severidad: 'critica',
        titulo: 'Cierre #88 con faltante de $4.00',
        fecha: '2026-10-14',
      },
    ],
  },
};

test.describe('Panel de auditoría de cantina (/auditoria-cantina/panel)', () => {
  test('datos normales, calculado_en visible, sin banner de mocks y sin desborde horizontal', async ({ page }) => {
    const errores = await simularApi(page, 'director', (ruta) => {
      if (ruta === 'cantina/auditoria/panel/') return PANEL_AUDITORIA_MOCK;
      if (ruta === 'sedes/') return [];
      return undefined;
    });

    await page.goto('/auditoria-cantina/panel');

    await expect(page.getByRole('heading', { name: 'Panel ejecutivo' })).toBeVisible();
    await expect(page.getByText(/Calculado el /i)).toBeVisible();

    // No debe mostrarse el banner de mocks cuando VITE_AUDITORIA_MOCK no está activo
    await expect(page.getByText(/Datos simulados/i)).toHaveCount(0);
    await expect(page.getByText(/VITE_AUDITORIA_MOCK/i)).toHaveCount(0);

    // Bloques principales visibles
    await expect(page.getByText('Ventas de hoy')).toBeVisible();
    await expect(page.getByText('Sin referencia')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Rendición de cuentas' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Caja de hoy' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Diferencias pendientes' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Top productos del mes' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Bajo inventario' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Alertas' })).toBeVisible();

    // Botones principales, filtros y enlaces de bloque: visibles, clicables y touch targets >= 44px
    await verificarTouchTargets(page, [
      { nombre: 'Filtro Todas', locator: page.getByRole('radio', { name: 'Todas' }) },
      { nombre: 'Filtro Cantina', locator: page.getByRole('radio', { name: 'Cantina' }) },
      { nombre: 'Filtro Librería', locator: page.getByRole('radio', { name: 'Librería' }) },
      { nombre: 'Actualizar', locator: page.getByRole('button', { name: 'Actualizar' }) },
      { nombre: 'Fecha Desde', locator: page.getByLabel('Desde') },
      { nombre: 'Fecha Hasta', locator: page.getByLabel('Hasta') },
      { nombre: 'Ver cierres', locator: page.getByRole('link', { name: 'Ver cierres' }) },
      { nombre: 'Ir a inventario', locator: page.getByRole('link', { name: 'Ir a inventario' }) },
      { nombre: 'Ver alertas', locator: page.getByRole('link', { name: 'Ver alertas' }) },
    ]);

    // Cambio de filtro de área funciona
    await page.getByRole('radio', { name: 'Cantina' }).click();
    await expect(page.getByRole('radio', { name: 'Cantina' })).toHaveAttribute('aria-checked', 'true');

    await sinScrollHorizontal(page);
    expect(errores).toEqual([]);
  });

  test('error 500 muestra estado de error con Reintentar y sin ceros falsos', async ({ page }) => {
    let llamadas = 0;
    const errores = await simularApi(page, 'director', (ruta) => {
      if (ruta === 'cantina/auditoria/panel/') {
        llamadas += 1;
        return { __respuestaHttp: true, status: 500, body: { detail: 'Error interno en auditoría' } };
      }
      if (ruta === 'sedes/') return [];
      return undefined;
    });

    await page.goto('/auditoria-cantina/panel');

    const alerta = page.getByRole('alert').filter({ hasText: 'Reintentar' });
    await expect(alerta).toBeVisible();
    await expect(alerta).toContainText(/Error interno en auditoría|No se pudo cargar/i);

    // No deben renderizarse KPIs ni ceros falsos
    await expect(page.getByText('Ventas de hoy')).toHaveCount(0);
    await expect(page.getByText('Rendición de cuentas')).toHaveCount(0);
    await expect(page.getByText('Caja de hoy')).toHaveCount(0);

    const btnReintentar = alerta.getByRole('button', { name: 'Reintentar' });
    await verificarTouchTargets(page, [
      { nombre: 'Reintentar', locator: btnReintentar },
      { nombre: 'Actualizar', locator: page.getByRole('button', { name: 'Actualizar' }) },
    ]);

    const llamadasAntes = llamadas;
    await btnReintentar.click();
    await expect.poll(() => llamadas).toBeGreaterThan(llamadasAntes);

    await sinScrollHorizontal(page);
    expect(filtrarErrores500Esperados(errores)).toEqual([]);
  });
});
