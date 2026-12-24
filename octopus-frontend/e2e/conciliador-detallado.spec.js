import { expect, test } from '@playwright/test';
import { alAlcance, sinScrollHorizontal, tokenDePrueba } from './ayudas';

const bancosMock = [
  {
    id: 1,
    nombre: 'Banesco',
    formato_estado_cuenta: 'generico',
    color: '#006a4e',
    activo_conciliador: true,
    config_estado_cuenta: {},
  },
];

const detalleMensualidad = {
  conceptos: [
    {
      tipo: 'mensualidad',
      etiqueta: 'Mensualidad',
      periodo: 'Octubre 2026',
      cuota: null,
      alumno: 'María Pérez',
      descripcion: 'Mensualidad · Octubre 2026',
      fuente: 'aplicacion_pago',
      monto_usd: '35.00',
      es_parcial: false,
    },
  ],
  concepto_resumen: 'Mensualidad · Octubre 2026',
  periodos: ['Octubre 2026'],
  periodo_resumen: 'Octubre 2026',
  periodo_no_identificado: false,
  estudiantes: ['María Pérez'],
  fuente_concepto: 'aplicacion_pago',
  confianza_concepto: 'alta',
  requiere_revision: false,
  advertencias: [],
  evidencias_concepto: ['Aplicación directa a Mensualidad Octubre 2026'],
};

const detalleRevision = {
  conceptos: [
    {
      tipo: 'mensualidad',
      etiqueta: 'Mensualidad',
      periodo: null,
      cuota: null,
      alumno: 'Carlos Gómez',
      descripcion: 'Mensualidad · período no identificado',
      fuente: 'pago_concepto',
      monto_usd: '30.00',
      es_parcial: false,
    },
  ],
  concepto_resumen: 'Mensualidad · período no identificado',
  periodos: [],
  periodo_resumen: null,
  periodo_no_identificado: true,
  estudiantes: ['Carlos Gómez'],
  fuente_concepto: 'pago_concepto',
  confianza_concepto: 'media',
  requiere_revision: true,
  advertencias: ['Mensualidad sin período enlazado; requiere revisión.'],
  evidencias_concepto: ['Concepto uniforme del pago sin deuda enlazada'],
};

const candidatoMock = {
  operacion_uuid: '11111111-1111-4111-8111-111111111111',
  comprobante_id: null,
  tipo: 'pago',
  referencia: '0000100001',
  fecha: '2026-10-05',
  monto_ves: '1500.00',
  representante_id: 10,
  representante: 'Ana Pérez',
  alumnos: ['María Pérez'],
  pagos_ids: [101],
  conciliado: false,
  lote_id: null,
  se_aprobara: false,
  detalle_concepto: detalleMensualidad,
  concepto_resumen: detalleMensualidad.concepto_resumen,
  periodos: detalleMensualidad.periodos,
  periodo_resumen: detalleMensualidad.periodo_resumen,
  periodo_no_identificado: false,
  confianza_concepto: 'alta',
  fuente_concepto: 'aplicacion_pago',
  requiere_revision: false,
  advertencias: [],
  evidencias_concepto: detalleMensualidad.evidencias_concepto,
};

const propuestasMock = {
  propuestas: [
    {
      id: 0,
      estado: 'exacta',
      estado_match: 'exacta',
      tipo: 'pago',
      operacion_uuid: '11111111-1111-4111-8111-111111111111',
      comprobante_id: null,
      representante: 'Ana Pérez',
      alumnos: ['María Pérez'],
      fecha: '2026-10-05',
      referencia_sistema: '0000100001',
      monto_sistema_ves: '1500.00',
      transaccion: { referencia: '0000100001', fecha: '2026-10-05', monto: '1500.00', orden_origen: 0 },
      candidatas: [],
      diferencia_ves: '0.00',
      grupo: null,
      confirmable: true,
      seleccionada_por_defecto: true,
      detalle_concepto: detalleMensualidad,
      concepto_resumen: detalleMensualidad.concepto_resumen,
      periodos: detalleMensualidad.periodos,
      periodo_resumen: detalleMensualidad.periodo_resumen,
      periodo_no_identificado: false,
      confianza_concepto: 'alta',
      fuente_concepto: 'aplicacion_pago',
      requiere_revision: false,
      advertencias: [],
      evidencias_concepto: detalleMensualidad.evidencias_concepto,
      evidencias_match: ['Coincidencia en últimos 6 dígitos de referencia', 'Diferencia 0.00 Bs. (exacta)', 'Tolerancia aplicada: 200.00 Bs.'],
    },
    {
      id: 1,
      estado: 'ambigua',
      estado_match: 'ambigua',
      tipo: 'pago',
      operacion_uuid: '22222222-2222-4222-8222-222222222222',
      comprobante_id: null,
      representante: 'Luis Gómez',
      alumnos: ['Carlos Gómez'],
      fecha: '2026-10-06',
      referencia_sistema: '0000200002',
      monto_sistema_ves: '1200.00',
      transaccion: null,
      candidatas: [
        { referencia: '0000200002', fecha: '2026-10-06', monto: '1200.00', orden_origen: 1 },
        { referencia: '9999200002', fecha: '2026-10-06', monto: '1250.00', orden_origen: 2 },
      ],
      diferencia_ves: null,
      grupo: null,
      confirmable: true,
      seleccionada_por_defecto: false,
      detalle_concepto: detalleRevision,
      concepto_resumen: detalleRevision.concepto_resumen,
      periodos: [],
      periodo_resumen: null,
      periodo_no_identificado: true,
      confianza_concepto: 'media',
      fuente_concepto: 'pago_concepto',
      requiere_revision: true,
      advertencias: detalleRevision.advertencias,
      evidencias_concepto: detalleRevision.evidencias_concepto,
      evidencias_match: ['Múltiples líneas bancarias coinciden en los últimos 6 dígitos'],
    },
  ],
  resumen: {
    total: 2,
    exactas: 1,
    dentro_tolerancia: 0,
    fuera_tolerancia: 0,
    ambiguas: 1,
    sin_banco: 0,
    requiere_caja: 0,
    pagos_conjuntos: 0,
    tolerancia_aplicada_ves: '200.00',
    digitos_comparados: 6,
    por_confianza: { alta: 1, media: 1, baja: 0 },
    periodos_no_identificados: 1,
    requieren_revision: 1,
  },
  sin_operacion: [
    {
      referencia: '0000999999',
      fecha: '2026-10-07',
      monto: '350.00',
      orden_origen: 3,
      estado_match: 'sin_operacion',
      evidencias_match: ['Sin operación coincidente en el sistema'],
    },
  ],
};

const CSV_ESTADO_CUENTA = [
  'Fecha,Referencia,Descripcion,Credito,Debito',
  '05/10/2026,0000100001,PAGO MENSUALIDAD OCTUBRE,1500.00,0.00',
  '06/10/2026,0000200002,TRANSFERENCIA VARIOS,1200.00,0.00',
  '06/10/2026,9999200002,TRANSFERENCIA DUPLICADA,1250.00,0.00',
  '07/10/2026,0000999999,DEPOSITO NO IDENTIFICADO,350.00,0.00',
].join('\n');

test.beforeEach(async ({ page }) => {
  await page.addInitScript(token => sessionStorage.setItem('octopus_access_token', token), tokenDePrueba('administrador'));
  await page.route('**/mock-api/api/**', async route => {
    const url = new URL(route.request().url());
    const ruta = url.pathname.replace(/^\/mock-api\/api\//, '');
    let body = {};
    let status = 200;

    if (ruta === 'cobranza/bancos/') body = bancosMock;
    else if (ruta === 'cobranza/conciliacion/lotes/abierto/') body = { lote: null };
    else if (ruta === 'secretaria/configuracion/') body = {
      nombre_colegio: 'U.E. Colegio Prueba',
      rif: 'J-12345678-9',
      tolerancia_conciliacion_ves: '200.00',
    };
    else if (ruta === 'cobranza/conciliacion/candidatos/') body = {
      resultados: [candidatoMock],
      movimientos_previos: [],
    };
    else if (ruta === 'cobranza/conciliacion/auto/propuestas/') body = propuestasMock;
    else if (ruta === 'cobranza/conciliacion/auto/confirmar/') body = {
      tolerancia_aplicada_ves: '200.00',
      conciliadas: [
        {
          indice: 0,
          conciliacion_id: 501,
          conciliacion: {
            id: 501,
            lote_id: 42,
            operacion_uuid: candidatoMock.operacion_uuid,
            banco: 'Banesco',
            banco_id: 1,
            referencia_banco: '0000100001',
            fecha_banco: '2026-10-05',
            monto_banco_ves: '1500.00',
            monto_sistema_ves: '1500.00',
            monto_operacion_ves: '1500.00',
            diferencia_ves: '0.00',
            tolerancia_aplicada_ves: '200.00',
            fuera_tolerancia: false,
            observacion: '',
            representante: 'Ana Pérez',
            alumnos: ['María Pérez'],
            referencia_sistema: '0000100001',
            fecha_sistema: '2026-10-05',
            detalle_concepto: detalleMensualidad,
            concepto_resumen: detalleMensualidad.concepto_resumen,
            periodo_resumen: detalleMensualidad.periodo_resumen,
            confianza_concepto: 'alta',
            requiere_revision: false,
            advertencias: [],
          },
        },
      ],
      errores: [],
      lote: { id: 42, total_operaciones: 1 },
    };
    else if (ruta === 'cobranza/conciliacion/conciliar/') {
      status = 201;
      body = {
        conciliacion: {
          id: 502,
          lote_id: 42,
          operacion_uuid: candidatoMock.operacion_uuid,
          banco: 'Banesco',
          banco_id: 1,
          referencia_banco: '0000100001',
          fecha_banco: '2026-10-05',
          monto_banco_ves: '1500.00',
          monto_sistema_ves: '1500.00',
          monto_operacion_ves: '1500.00',
          diferencia_ves: '0.00',
          tolerancia_aplicada_ves: '200.00',
          fuera_tolerancia: false,
          observacion: '',
          representante: 'Ana Pérez',
          alumnos: ['María Pérez'],
          referencia_sistema: '0000100001',
          fecha_sistema: '2026-10-05',
          detalle_concepto: detalleMensualidad,
          concepto_resumen: detalleMensualidad.concepto_resumen,
          periodo_resumen: detalleMensualidad.periodo_resumen,
          confianza_concepto: 'alta',
          requiere_revision: false,
          advertencias: [],
        },
        conciliaciones: [],
        movimiento: { id: 10 },
        lote: { id: 42, total_operaciones: 1 },
      };
    }

    return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
  });
});

test('conciliador detallado, modales y descarga en los 4 tamaños sin scroll horizontal', async ({ page }, testInfo) => {
  const errores = [];
  const captureDir = process.env.PW_CAPTURE_DIR || '';
  const capturar = async (nombre) => {
    if (captureDir) {
      await page.screenshot({ path: `${captureDir}/${nombre}-${testInfo.project.name}.png`, fullPage: false });
    }
  };
  page.on('pageerror', err => errores.push(err.message));
  page.on('console', msg => { if (msg.type() === 'error') errores.push(msg.text()); });

  await page.goto('/conciliador');
  await expect(page.getByRole('heading', { name: 'Conciliador Bancario' })).toBeVisible();
  await sinScrollHorizontal(page);

  // 1. Seleccionar banco y cargar CSV
  await page.getByRole('button', { name: 'Banesco' }).click();
  await page.locator('input[type="file"]').setInputFiles({
    name: 'estado_cuenta_banesco.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(CSV_ESTADO_CUENTA, 'utf-8'),
  });

  await expect(page.getByText('4 transacciones cargadas', { exact: true })).toBeVisible();
  const btnExcel = page.getByRole('button', { name: 'Exportar Excel' });
  await btnExcel.scrollIntoViewIfNeeded();
  await alAlcance(page, btnExcel);
  const btnTodos = page.getByRole('button', { name: 'Conciliar todos' });
  await btnTodos.scrollIntoViewIfNeeded();
  await alAlcance(page, btnTodos);
  await sinScrollHorizontal(page);

  // 2. Conciliar por referencia: muestra concepto detallado y evidencia
  await page.getByRole('button', { name: 'Conciliar referencia' }).click();
  await page.locator('#conciliar-ref').fill('100001');
  await page.getByRole('button', { name: 'Buscar', exact: true }).click();
  await expect(page.locator('text=Mensualidad · Octubre 2026 >> visible=true').first()).toBeVisible();
  await sinScrollHorizontal(page);
  await capturar('01-modal-referencia');
  await page.getByRole('button', { name: 'Cancelar' }).click();

  // 3. Conciliar todos: propuestas con concepto detallado, copy corregido y resultado persistente con descarga
  await page.getByRole('button', { name: 'Conciliar todos' }).click();
  await page.getByRole('button', { name: 'Buscar coincidencias' }).click();
  await expect(page.locator('text=Mensualidad · Octubre 2026 >> visible=true').first()).toBeVisible();
  await expect(page.locator('text=Mensualidad · período no identificado >> visible=true').first()).toBeVisible();
  await sinScrollHorizontal(page);
  await capturar('02-modal-conciliar-todos');

  const btnConciliarSel = page.getByRole('button', { name: /Conciliar seleccionadas/i });
  await alAlcance(page, btnConciliarSel);
  await btnConciliarSel.click();

  // Verificar copy corregido (no afirma que "aprueba pagos")
  await expect(page.getByText(/no aprueba comprobantes pendientes/i)).toBeVisible();
  await expect(page.getByText(/Esta acción aprueba pagos/i)).toHaveCount(0);

  await page.getByRole('button', { name: 'Sí, conciliar' }).click();

  // Panel persistente con botones destacados de descarga Excel y PDF
  await expect(page.getByRole('button', { name: /Descargar Excel/i }).first()).toBeVisible();
  await expect(page.getByRole('button', { name: /Descargar PDF/i }).first()).toBeVisible();
  await sinScrollHorizontal(page);
  await capturar('03-resultado-en-modal');

  // Cerrar modal y verificar que el panel persistente permanece visible en la página principal
  await page.getByRole('button', { name: 'Cerrar' }).last().click();
  const btnDescargarPersistente = page.getByRole('button', { name: /Descargar Excel \(Libro de Banco\)/i });
  await btnDescargarPersistente.scrollIntoViewIfNeeded();
  await expect(btnDescargarPersistente).toBeVisible();
  await alAlcance(page, btnDescargarPersistente);
  await sinScrollHorizontal(page);
  await capturar('04-panel-persistente');

  // Verificar descarga real de Excel y PDF en el navegador (sin mocks de xlsx/jsPDF)
  const [dlExcel] = await Promise.all([
    page.waitForEvent('download'),
    btnDescargarPersistente.click(),
  ]);
  expect(dlExcel.suggestedFilename()).toMatch(/^libro_banco_.*\.xlsx$/);

  const btnPdfPersistente = page.getByRole('button', { name: 'Descargar PDF' }).first();
  const [dlPdf] = await Promise.all([
    page.waitForEvent('download'),
    btnPdfPersistente.click(),
  ]);
  expect(dlPdf.suggestedFilename()).toMatch(/^libro_banco_.*\.pdf$/);
  if (captureDir && testInfo.project.name === 'laptop-1366x768') {
    await dlPdf.saveAs(`${captureDir}/muestra_libro_banco.pdf`);
    await dlExcel.saveAs(`${captureDir}/muestra_libro_banco.xlsx`);
  }

  expect(errores).toEqual([]);
});
