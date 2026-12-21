import { expect, test } from '@playwright/test';
import { simularApi, sinScrollHorizontal } from './ayudas';

const NOMBRE_LARGO = 'Alejandra de los Ángeles Rodríguez Montenegro';
const REPRESENTANTE_LARGO = 'Maximiliano de la Santísima Trinidad Rodríguez Montenegro';
const CALCULADO_RECIENTE = () => new Date().toISOString();

const esMovilOTablet = (page) => (page.viewportSize()?.width ?? 1366) <= 1024;

/** Verifica que los botones visibles sean clicables y cumplan touch target >= 44px en móvil/tablet. */
async function verificarBotonesTouchTarget(page, locators) {
  const validarTouch = esMovilOTablet(page);
  for (const { nombre, locator } of locators) {
    await expect(locator, `Botón "${nombre}" debe ser visible`).toBeVisible();
    const box = await locator.boundingBox();
    expect(box, `Botón "${nombre}" debe tener caja de renderizado`).not.toBeNull();
    expect(box.width, `Botón "${nombre}" debe tener ancho > 0`).toBeGreaterThan(0);
    expect(box.height, `Botón "${nombre}" debe tener alto > 0`).toBeGreaterThan(0);
    if (validarTouch) {
      expect(
        box.height,
        `Botón "${nombre}" debe cumplir touch target >= 44px en móvil/tablet (actual: ${Math.round(box.height)}px)`,
      ).toBeGreaterThanOrEqual(44);
    }
  }
}

/** Filtra errores de consola esperados cuando un test provoca intencionalmente HTTP 500. */
const filtrarErrores500Esperados = (errores) =>
  errores.filter((e) => !/status of 500|Request failed with status code 500/i.test(e));

/* ═══════════════════════════════════════════════════════════════════════════
 * 1. DASHBOARD ADMINISTRATIVO (/dashboard)
 * ═══════════════════════════════════════════════════════════════════════════ */

const mockDashboardAuxiliares = (ruta) => {
  if (ruta === 'sedes/') return [];
  if (ruta === 'inscripciones/stats/' || ruta.startsWith('academico/inscripciones')) {
    return {
      periodo_escolar: '2026-2027',
      total_inscritos: 412,
      nuevo_ingreso: 85,
      regulares: 327,
      sin_documentos: 12,
      mes_actual: { total: 18, variacion_pct: 5.2, tendencia: 'up' },
      por_grado: [
        { grado_seccion: '1er Año A', inscritos: 32, capacidad: 35, ocupacion_pct: 91.4 },
      ],
    };
  }
  if (ruta === 'cobranza/solvencia-mensual/') {
    return {
      periodo_escolar: '2026-2027',
      meses: [{ mes: 10, anio: 2026, etiqueta: 'Octubre 2026', solventes: 310, total_alumnos: 400, porcentaje: 77.5 }],
      por_grado: [
        {
          grado_seccion: '1er Año A',
          meses: [{ mes: 10, anio: 2026, solventes: 28, total_alumnos: 32, porcentaje: 87.5 }],
        },
      ],
    };
  }
  if (ruta === 'cobranza/dashboard/recargos/') {
    return { regla_activa: null };
  }
  if (ruta === 'cobranza/dashboard/morosidad/') {
    return {
      serie: [
        { etiqueta: '01 Oct', indice_morosidad_pct: 18.5, en_mora: 74, total: 400, al_dia: 326 },
        { etiqueta: '07 Oct', indice_morosidad_pct: 16.0, en_mora: 64, total: 400, al_dia: 336 },
      ],
      resumen: { actual_pct: 16.0, variacion_pp: -2.5, tendencia: 'down', promedio_pct: 17.2 },
    };
  }
  return undefined;
};

test.describe('Dashboard administrativo (/dashboard)', () => {
  test('datos normales con montos largos y calculado_en visible', async ({ page }) => {
    const errores = await simularApi(page, 'director', (ruta) => {
      if (ruta === 'cobranza/stats/') {
        return {
          total_activos: 420,
          total_cobrables: 400,
          total_becados: 20,
          becados: 20,
          inactivos: 15,
          solventes: 336,
          morosos: 64,
          masculino: 205,
          femenino: 215,
          cobrado_hoy_usd: 125430.5,
          cobrado_hoy_ves: 6271525,
          pagos_hoy_count: 148,
          tasa_bcv: 50.25,
          tasa_bcv_fecha: '2026-10-07',
          calculado_en: CALCULADO_RECIENTE(),
          meta: {
            sede_nombre: 'Sede Principal Caracas',
            periodo_etiqueta: '2026-2027',
            universo: 'Alumnos activos de matrícula regular',
            fuentes: ['Cobranza', 'Registro académico'],
            calidad: { estado: 'ok', advertencias: [] },
          },
        };
      }
      return mockDashboardAuxiliares(ruta);
    });

    await page.goto('/dashboard');

    await expect(page.getByRole('main').getByRole('heading', { name: 'Panel de control' })).toBeVisible();
    await expect(page.getByLabel('Metadatos del panel')).toContainText('Calculado:');
    await expect(page.getByText('$125.430,50')).toBeVisible();
    await expect(page.getByText(/revisar 64 cuentas en mora/i)).toBeVisible();

    await verificarBotonesTouchTarget(page, [
      { nombre: 'Exportar', locator: page.getByRole('button', { name: 'Exportar' }) },
      { nombre: 'Actualizar', locator: page.getByRole('button', { name: 'Actualizar' }) },
      { nombre: 'Filtrar mora', locator: page.getByRole('button', { name: 'Filtrar mora' }) },
      { nombre: 'Profundizar (Lectura asistida)', locator: page.getByRole('button', { name: 'Profundizar' }).first() },
      { nombre: 'Confirmar observación', locator: page.getByRole('button', { name: 'Confirmar observación' }) },
      { nombre: 'Reportar para revisión', locator: page.getByRole('button', { name: 'Reportar para revisión' }) },
    ]);

    await sinScrollHorizontal(page);
    expect(errores).toEqual([]);
  });

  test('error 500 muestra estado de error con Reintentar y sin ceros falsos', async ({ page }) => {
    const errores = await simularApi(page, 'director', (ruta) => {
      if (ruta === 'cobranza/stats/') {
        return { __respuestaHttp: true, status: 500, body: { detail: 'Error interno del servidor' } };
      }
      return mockDashboardAuxiliares(ruta);
    });

    await page.goto('/dashboard');

    await expect(page.getByText('No se pudieron cargar los datos del panel')).toBeVisible();
    await expect(page.getByText(/No se muestran cifras en cero/i)).toBeVisible();
    await expect(page.getByText('Total USD cobrado')).toHaveCount(0);
    await expect(page.getByText('Alumnos activos')).toHaveCount(0);

    await verificarBotonesTouchTarget(page, [
      { nombre: 'Reintentar', locator: page.getByRole('button', { name: 'Reintentar' }) },
      { nombre: 'Solicitar revisión humana', locator: page.getByRole('button', { name: 'Solicitar revisión humana' }) },
    ]);

    await sinScrollHorizontal(page);
    expect(filtrarErrores500Esperados(errores)).toEqual([]);
  });

  test('ceros reales (0 pagos / 0 morosos) se distinguen del estado de error', async ({ page }) => {
    const errores = await simularApi(page, 'director', (ruta) => {
      if (ruta === 'cobranza/stats/') {
        return {
          total_activos: 120,
          total_cobrables: 120,
          total_becados: 0,
          becados: 0,
          inactivos: 0,
          solventes: 120,
          morosos: 0,
          masculino: 60,
          femenino: 60,
          cobrado_hoy_usd: 0,
          cobrado_hoy_ves: 0,
          pagos_hoy_count: 0,
          tasa_bcv: 50.0,
          tasa_bcv_fecha: '2026-10-07',
          calculado_en: CALCULADO_RECIENTE(),
          meta: {
            sede_nombre: 'Sede Principal',
            periodo_etiqueta: '2026-2027',
            fuentes: ['Cobranza'],
            calidad: { estado: 'ok', advertencias: [] },
          },
        };
      }
      return mockDashboardAuxiliares(ruta);
    });

    await page.goto('/dashboard');

    await expect(page.getByRole('main').getByRole('heading', { name: 'Panel de control' })).toBeVisible();
    await expect(page.getByText('No se pudieron cargar los datos del panel')).toHaveCount(0);
    await expect(page.getByText(/no muestran cuentas en mora para priorizar hoy/i)).toBeVisible();
    await expect(page.getByText(/Aún no hay pagos registrados hoy/i)).toBeVisible();
    await expect(page.getByText('$0,00').first()).toBeVisible();

    await sinScrollHorizontal(page);
    expect(errores).toEqual([]);
  });
});

/* ═══════════════════════════════════════════════════════════════════════════
 * 2. DASHBOARD DE COBRANZA (/cobranza/dashboard)
 * ═══════════════════════════════════════════════════════════════════════════ */

test.describe('Dashboard de Cobranza (/cobranza/dashboard)', () => {
  test('datos normales, búsqueda accesible con nombres/montos largos y TablaScroll contenida', async ({ page }) => {
    const errores = await simularApi(page, 'director', (ruta) => {
      if (ruta === 'cobranza/stats/') {
        return {
          solventes: 340,
          morosos: 60,
          total_cobrables: 400,
          total_becados: 20,
          total_activos: 420,
          tasa_bcv: 50.25,
          tasa_bcv_fecha: '2026-10-07',
          calculado_en: CALCULADO_RECIENTE(),
          meta: {
            sede: 'Sede Principal Caracas',
            periodo: '2026-2027',
            universo: 'Alumnos cobrables activos',
          },
        };
      }
      if (ruta === 'cobranza/buscar/V12345678/') {
        return {
          monto_total_deuda: 125430.5,
          alumnos: [
            {
              id: 101,
              nombre_completo: NOMBRE_LARGO,
              grado: '5to Año Sección A — Mención Ciencias Exactas',
              estatus: 'moroso',
              mensualidades_pendientes: [
                { id: 1, mes: 'Septiembre', anio: 2026, monto_usd: 62715.25 },
                { id: 2, mes: 'Octubre', anio: 2026, monto_usd: 62715.25 },
              ],
            },
          ],
        };
      }
      return undefined;
    });

    await page.goto('/cobranza/dashboard');

    await expect(page.getByRole('heading', { name: 'Octopus Finance' })).toBeVisible();
    await expect(page.getByText(/Actualizado:/)).toBeVisible();
    await expect(page.getByText('50,25 VES')).toBeVisible();

    // Label accesible del formulario de búsqueda + botón Buscar
    const inputCedula = page.getByLabel('Buscar por cédula del representante o alumno');
    await expect(inputCedula).toBeVisible();
    await inputCedula.fill('V12345678');

    const btnBuscar = page.getByRole('button', { name: 'Buscar' });
    await verificarBotonesTouchTarget(page, [
      { nombre: 'Actualizar', locator: page.getByRole('button', { name: 'Actualizar' }) },
      { nombre: 'Buscar', locator: btnBuscar },
      { nombre: 'Corte de Caja Diaria', locator: page.getByRole('button', { name: 'Corte de Caja Diaria' }) },
      { nombre: 'Consultar Auditoría', locator: page.getByRole('button', { name: 'Consultar Auditoría' }) },
      { nombre: 'Conciliador Bancario', locator: page.getByRole('button', { name: 'Conciliador Bancario' }) },
    ]);

    await btnBuscar.click();

    await expect(page.getByText(NOMBRE_LARGO)).toBeVisible();
    await expect(page.getByText('$125430.50')).toBeVisible();
    await expect(page.getByText('$62715.25').first()).toBeVisible();

    // Verificar TablaScroll contiene la tabla sin desbordar el <body>
    const tabla = page.locator('table').first();
    await expect(tabla).toBeVisible();
    const contenedorOverflow = await tabla.evaluate((el) => {
      const parent = el.parentElement;
      return parent ? window.getComputedStyle(parent).overflowX : '';
    });
    expect(['auto', 'scroll']).toContain(contenedorOverflow);

    await verificarBotonesTouchTarget(page, [
      { nombre: 'Registrar Pago', locator: page.getByRole('button', { name: 'Registrar Pago' }) },
    ]);

    await sinScrollHorizontal(page);
    expect(errores).toEqual([]);
  });

  test('error 500 en stats muestra alerta con Reintentar y sin ceros falsos', async ({ page }) => {
    const errores = await simularApi(page, 'cobranza', (ruta) => {
      if (ruta === 'cobranza/stats/') {
        return { __respuestaHttp: true, status: 500, body: { detail: 'Servicio de cobranza no disponible' } };
      }
      return undefined;
    });

    await page.goto('/cobranza/dashboard');

    await expect(page.getByRole('main').getByRole('alert')).toContainText('No se pudieron cargar las métricas de cobranza');
    await expect(page.getByText('Total cobrable')).toHaveCount(0);
    await expect(page.getByText('Solventes')).toHaveCount(0);

    await verificarBotonesTouchTarget(page, [
      { nombre: 'Reintentar', locator: page.getByRole('button', { name: 'Reintentar' }) },
    ]);

    await sinScrollHorizontal(page);
    expect(filtrarErrores500Esperados(errores)).toEqual([]);
  });

  test('ceros reales (0 cobrables / 0 morosos) se distinguen del estado de error', async ({ page }) => {
    const errores = await simularApi(page, 'cobranza', (ruta) => {
      if (ruta === 'cobranza/stats/') {
        return {
          solventes: 0,
          morosos: 0,
          total_cobrables: 0,
          total_becados: 5,
          total_activos: 5,
          tasa_bcv: 50.0,
          tasa_bcv_fecha: '2026-10-07',
          calculado_en: CALCULADO_RECIENTE(),
          meta: { sede: 'Sede Norte', periodo: '2026-2027' },
        };
      }
      return undefined;
    });

    await page.goto('/cobranza/dashboard');

    await expect(page.getByRole('status')).toContainText('No hay alumnos cobrables registrados en este universo.');
    await expect(page.getByText('No se pudieron cargar las métricas de cobranza')).toHaveCount(0);
    await expect(page.getByText('Sin cobrables').first()).toBeVisible();

    await sinScrollHorizontal(page);
    expect(errores).toEqual([]);
  });
});

/* ═══════════════════════════════════════════════════════════════════════════
 * 3. DASHBOARD DE COBRANZA INTELIGENTE (/cobranza/inteligente)
 * ═══════════════════════════════════════════════════════════════════════════ */

const LINEAS_OCTUBRE = {
  concepto_nombre: 'Mensualidad',
  periodico: true,
  nivel: 'alumno',
  lineas: [
    { mes: 9, anio: 2026, etiqueta: 'Septiembre 2026', pagados: 90, parciales: 5, pendientes: 5, monto_cobrado_usd: 9500, monto_pendiente_usd: 500 },
    { mes: 10, anio: 2026, etiqueta: 'Octubre 2026', pagados: 80, parciales: 10, pendientes: 10, monto_cobrado_usd: 85000, monto_pendiente_usd: 40430.5 },
  ],
  totales: { pagados: 170, parciales: 15, pendientes: 15 },
};

const DASHBOARD_INTELIGENTE_NORMAL = () => ({
  calculado_en: CALCULADO_RECIENTE(),
  meta: {
    sede: 'Sede Principal Caracas',
    periodo: 'Octubre 2026',
    universo: 'Alumnos cobrables',
    calidad: 'completa',
  },
  motor: { activo: true, ultima_ejecucion: CALCULADO_RECIENTE() },
  envios_7_dias: { enviado: 120, simulado: 15, pendiente: 8, fallido: 1 },
  efectividad: {
    base_meses: 3,
    denominador_disponible: true,
    denominadores_disponibles: { vencimiento: true, mora_15: true },
    cobrado_al_vencimiento_pct: 78,
    facturado_elegible_vencimiento_usd: 125430.5,
    mora_15_pct: 12,
  },
  comparacion_linea_base: { delta_cobrado_al_vencimiento_pp: 6, delta_mora_15_pp: -4 },
  recuperado: { casos_totales: 24, casos_atribuidos: 19, atribuido_usd: 125430.5, total_recuperado_usd: 150000 },
  bandeja: { casos_abiertos: 14, casos_mas_de_15_dias: 3 },
  pagos_por_conciliar: 4,
  ventana_preventiva_dias: 30,
  distribucion_por_etapa: {
    preventiva: { casos: 12, saldo_usd: 2400 },
    vencida: { casos: 6, saldo_usd: 3200 },
    seguimiento: { casos: 4, saldo_usd: 4100 },
    prioritaria: { casos: 2, saldo_usd: 5500 },
    critica: { casos: 1, saldo_usd: 125430.5 },
    pausada: { casos: 0, saldo_usd: 0 },
  },
  cartera_mes: { denominador_disponible: true },
});

test.describe('Dashboard de Cobranza Inteligente (/cobranza/inteligente)', () => {
  test('datos normales con nombres/montos largos, calculado_en y TablaScroll contenida', async ({ page }) => {
    const errores = await simularApi(page, 'director', (ruta) => {
      if (ruta === 'sedes/') return [];
      if (ruta === 'cobranza/inteligente/dashboard/') return DASHBOARD_INTELIGENTE_NORMAL();
      if (ruta === 'cobranza/estado-por-concepto/resumen/') return LINEAS_OCTUBRE;
      if (ruta === 'cobranza/estado-por-concepto/') {
        return {
          count: 1,
          resumen: {
            total_filas: 100,
            pagados: 80,
            parciales: 10,
            pendientes: 10,
            monto_cobrado_usd: 85000,
            monto_pendiente_usd: 40430.5,
          },
          results: [
            {
              alumno_id: 501,
              nombre: NOMBRE_LARGO,
              cedula_escolar: 'V-30999888',
              grado_seccion: '5to Año A',
              representante: { id: 9, nombre: REPRESENTANTE_LARGO, cedula: 'V-12345678', telefono: '0412-5550199' },
              monto_usd: 125430.5,
              saldo_usd: 125430.5,
              estado: 'pendiente',
              vencida: true,
              dias_atraso: 22,
              fecha_pago: null,
            },
          ],
        };
      }
      if (ruta === 'cobranza/inteligente/bandeja/') {
        return {
          count: 1,
          results: [
            {
              representante: { id: 9, nombre: REPRESENTANTE_LARGO, cedula: 'V-12345678', telefono: '0412-5550199' },
              puntaje: 92,
              razones: [{ texto: 'Saldo vencido superior a 15 días', puntos: 60 }],
              saldo_total_usd: '125430.50',
              dias_mora_max: 22,
              ciclos: [{ id: 1 }],
              estados: ['critica'],
              gestion_humana: false,
              responsable: null,
              accion_sugerida: { codigo: 'registrar_accion', texto: 'Registrar acción' },
            },
          ],
        };
      }
      if (ruta === 'cobranza/inteligente/mensualidades-por-monto/') {
        return {
          grupos: [{ monto_usd: 125430.5, estudiantes: 1, total_facturado_usd: 125430.5 }],
        };
      }
      return undefined;
    });

    await page.goto('/cobranza/inteligente');

    await expect(page.getByRole('heading', { name: 'Cobranza', exact: true })).toBeVisible();
    await expect(page.getByText(/Actualizado:/)).toBeVisible();
    await expect(page.getByText('$125.430,50').filter({ visible: true }).first()).toBeVisible();
    await expect(page.getByText(NOMBRE_LARGO).filter({ visible: true }).first()).toBeVisible();
    await expect(page.getByText(REPRESENTANTE_LARGO).filter({ visible: true }).first()).toBeVisible();

    // Labels accesibles de filtros y selector de mes
    await expect(page.getByLabel('Mes')).toBeVisible();
    await expect(page.getByLabel('Buscar estudiante o representante')).toBeVisible();
    await expect(page.getByLabel('Filtrar por estado de pago')).toBeVisible();

    await verificarBotonesTouchTarget(page, [
      { nombre: 'Actualizar', locator: page.getByRole('button', { name: 'Actualizar' }) },
      { nombre: 'Bandeja de gestión', locator: page.getByRole('button', { name: 'Bandeja de gestión' }) },
      { nombre: 'Registrar pago', locator: page.getByRole('button', { name: 'Registrar pago' }) },
      { nombre: 'Exportar', locator: page.getByRole('button', { name: 'Exportar' }) },
    ]);

    await sinScrollHorizontal(page);
    expect(errores).toEqual([]);
  });

  test('error 500 en endpoints muestra alertas con Reintentar y sin ceros falsos', async ({ page }) => {
    const errores = await simularApi(page, 'director', (ruta) => {
      if (ruta === 'sedes/') return [];
      if (ruta === 'cobranza/inteligente/dashboard/') {
        return { __respuestaHttp: true, status: 500, body: { detail: 'Falla en motor inteligente' } };
      }
      if (ruta === 'cobranza/estado-por-concepto/resumen/') {
        return { __respuestaHttp: true, status: 500, body: { detail: 'Error consultando mensualidades' } };
      }
      if (ruta === 'cobranza/inteligente/bandeja/') {
        return { __respuestaHttp: true, status: 500, body: { detail: 'Error en bandeja' } };
      }
      return undefined;
    });

    await page.goto('/cobranza/inteligente');

    await expect(page.getByText('No se pudo cargar el resumen de mensualidades')).toBeVisible();
    await expect(page.getByText('No se pudieron cargar los resultados de gestión inteligente')).toBeVisible();
    await expect(page.getByText('Total por cobrar')).toHaveCount(0);
    await expect(page.getByText('Cobrado al vencimiento')).toHaveCount(0);

    const botonesReintentar = page.getByRole('button', { name: 'Reintentar' });
    expect(await botonesReintentar.count()).toBeGreaterThanOrEqual(2);
    await verificarBotonesTouchTarget(page, [
      { nombre: 'Reintentar (resumen)', locator: botonesReintentar.first() },
      { nombre: 'Reintentar (gestión inteligente)', locator: botonesReintentar.last() },
    ]);

    await sinScrollHorizontal(page);
    expect(filtrarErrores500Esperados(errores)).toEqual([]);
  });

  test('ceros reales (0 pagos / 0 morosos / sin base) se distinguen del estado de error', async ({ page }) => {
    const errores = await simularApi(page, 'director', (ruta) => {
      if (ruta === 'sedes/') return [];
      if (ruta === 'cobranza/inteligente/dashboard/') {
        return {
          ...DASHBOARD_INTELIGENTE_NORMAL(),
          envios_7_dias: { enviado: 0, simulado: 0, pendiente: 0, fallido: 0 },
          efectividad: {
            base_meses: 3,
            denominador_disponible: false,
            denominadores_disponibles: { vencimiento: false, mora_15: false },
            cobrado_al_vencimiento_pct: null,
            mora_15_pct: null,
          },
          comparacion_linea_base: null,
          recuperado: { casos_totales: 0, casos_atribuidos: 0, atribuido_usd: 0, total_recuperado_usd: 0 },
          bandeja: { casos_abiertos: 0, casos_mas_de_15_dias: 0 },
          pagos_por_conciliar: 0,
          distribucion_por_etapa: {
            preventiva: { casos: 0, saldo_usd: 0 },
            vencida: { casos: 0, saldo_usd: 0 },
            seguimiento: { casos: 0, saldo_usd: 0 },
            prioritaria: { casos: 0, saldo_usd: 0 },
            critica: { casos: 0, saldo_usd: 0 },
            pausada: { casos: 0, saldo_usd: 0 },
          },
          cartera_mes: { denominador_disponible: false },
        };
      }
      if (ruta === 'cobranza/estado-por-concepto/resumen/') {
        return {
          concepto_nombre: 'Mensualidad',
          periodico: true,
          nivel: 'alumno',
          lineas: [
            { mes: 10, anio: 2026, etiqueta: 'Octubre 2026', pagados: 0, parciales: 0, pendientes: 0, monto_cobrado_usd: 0, monto_pendiente_usd: 0 },
          ],
          totales: { pagados: 0, parciales: 0, pendientes: 0 },
        };
      }
      if (ruta === 'cobranza/estado-por-concepto/') {
        return {
          count: 0,
          resumen: {
            total_filas: 0,
            pagados: 0,
            parciales: 0,
            pendientes: 0,
            monto_cobrado_usd: 0,
            monto_pendiente_usd: 0,
          },
          results: [],
        };
      }
      if (ruta === 'cobranza/inteligente/bandeja/') {
        return { count: 0, results: [] };
      }
      if (ruta === 'cobranza/inteligente/mensualidades-por-monto/') {
        return { grupos: [] };
      }
      return undefined;
    });

    await page.goto('/cobranza/inteligente');

    await expect(page.getByText('No se pudo cargar el resumen de mensualidades')).toHaveCount(0);
    await expect(page.getByText('No se pudieron cargar los resultados de gestión inteligente')).toHaveCount(0);
    await expect(page.getByText('Sin estudiantes cobrables en este mes')).toBeVisible();
    await expect(page.getByText('Nada requiere atención hoy.')).toBeVisible();
    await expect(page.getByText('Sin base suficiente').first()).toBeVisible();

    await sinScrollHorizontal(page);
    expect(errores).toEqual([]);
  });
});
