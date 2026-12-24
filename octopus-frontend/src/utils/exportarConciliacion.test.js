import { describe, it, expect, vi, beforeEach } from 'vitest';
import * as XLSX from 'xlsx';

const { mockSave, mockText, mockAutoTable, MockJsPDF } = vi.hoisted(() => {
  const mockSave = vi.fn();
  const mockText = vi.fn();
  const mockAutoTable = vi.fn((doc, opts) => {
    doc.lastAutoTable = { finalY: 95 };
    if (opts?.didDrawPage) opts.didDrawPage();
  });

  class MockJsPDF {
    constructor(options) {
      this.options = options;
      this.internal = {
        pageSize: {
          getWidth: () => 297,
          getHeight: () => 210,
        },
      };
      this.lastAutoTable = { finalY: 60 };
    }
    addImage = vi.fn();
    setFont = vi.fn();
    setFontSize = vi.fn();
    setDrawColor = vi.fn();
    text = mockText;
    line = vi.fn();
    addPage = vi.fn();
    getNumberOfPages = vi.fn(() => 1);
    save = mockSave;
  }

  return { mockSave, mockText, mockAutoTable, MockJsPDF };
});

vi.mock('jspdf', () => ({ default: MockJsPDF }));
vi.mock('jspdf-autotable', () => ({ default: mockAutoTable }));

import {
  COLUMNAS_LIBRO_BANCO,
  sanitizarCeldaTexto,
  aMayusculasSegura,
  nombreArchivoLibroBanco,
  construirFilasLibroBanco,
  construirWorkbookConciliacion,
  exportarConciliacionPDF,
} from './exportarConciliacion';

describe('exportarConciliacion', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('1. conserva el orden original exacto del estado de cuenta aunque fechas o estados estén desordenados (incluyendo pagos conjuntos)', () => {
    const transactions = [
      { _ordenOrigen: 2, fecha: '05/03/2026', referencia: 'ref-B003', monto: 500 },
      { _ordenOrigen: 0, fecha: '15/03/2026', referencia: 'ref-A001', monto: 2000 },
      { _ordenOrigen: 1, fecha: '01/03/2026', referencia: 'ref-C002', monto: 750.5 },
    ];

    const propuestas = [
      // Pago conjunto asociado a la transacción _ordenOrigen: 0 (ref-A001)
      {
        id: 'p1',
        estado: 'exacta',
        operacion_uuid: 'uuid-Op-1',
        representante: 'María Pérez',
        estudiantes: ['Ana Pérez'],
        concepto_resumen: 'Mensualidad',
        periodos: ['Marzo 2026'],
        referencia_sistema: 'sys-001',
        fecha: '2026-03-15',
        monto_sistema_ves: 1200,
        diferencia_ves: 0,
        confianza_concepto: 'alta',
        grupo: { clave: 'grp-1', operaciones: 2, monto_sistema_ves: 2000 },
        transaccion: { fecha: '15/03/2026', referencia: 'ref-A001', monto: 2000 },
      },
      {
        id: 'p2',
        estado: 'exacta',
        operacion_uuid: 'uuid-Op-2',
        representante: 'María Pérez',
        estudiantes: ['Luis Pérez'],
        concepto_resumen: 'Mensualidad',
        periodos: ['Marzo 2026'],
        referencia_sistema: 'sys-002',
        fecha: '2026-03-15',
        monto_sistema_ves: 800,
        diferencia_ves: 0,
        confianza_concepto: 'alta',
        grupo: { clave: 'grp-1', operaciones: 2, monto_sistema_ves: 2000 },
        transaccion: { fecha: '15/03/2026', referencia: 'ref-A001', monto: 2000 },
      },
      // Match para _ordenOrigen: 2 (ref-B003)
      {
        id: 'p3',
        estado: 'dentro_tolerancia',
        operacion_uuid: 'uuid-Op-3',
        representante: 'Carlos Gómez',
        estudiantes: ['Sofía Gómez'],
        concepto_resumen: 'Seguro escolar',
        periodos: ['2025-2026'],
        referencia_sistema: 'sys-003',
        fecha: '2026-03-05',
        monto_sistema_ves: 495,
        diferencia_ves: 5,
        confianza_concepto: 'media',
        transaccion: { fecha: '05/03/2026', referencia: 'ref-B003', monto: 500 },
      },
    ];

    const filas = construirFilasLibroBanco({
      transactions,
      propuestas,
      bancoNombre: 'Banesco',
      tolerancia: 200,
      digitos: 6,
    });

    // Orden esperado exacto por _ordenOrigen: 0 (p1, p2), 1 (sin_operacion), 2 (p3)
    expect(filas.map((f) => f.referenciaBancaria)).toEqual([
      'ref-A001',
      'ref-A001',
      'ref-C002',
      'ref-B003',
    ]);
    expect(filas.map((f) => f.operacionUuid)).toEqual([
      'uuid-Op-1',
      'uuid-Op-2',
      '',
      'uuid-Op-3',
    ]);
    expect(filas[2].estado).toBe('SIN OPERACIÓN EN SISTEMA');
  });

  it('2. incluye TODAS las filas: matches, sin operación, sin banco, ambiguas y requiere caja', () => {
    const transactions = [
      { fecha: '10/03/2026', referencia: 'REF-01', monto: 1000 },
      { fecha: '11/03/2026', referencia: 'REF-02', monto: 1100 },
      { fecha: '12/03/2026', referencia: 'REF-03', monto: 1500 },
      { fecha: '13/03/2026', referencia: 'REF-04', monto: 900 },
      { fecha: '14/03/2026', referencia: 'REF-05', monto: 400 }, // sin operación en sistema
    ];

    const propuestas = [
      {
        id: '1',
        estado: 'exacta',
        operacion_uuid: 'u-1',
        representante: 'Rep 1',
        monto_sistema_ves: 1000,
        transaccion: transactions[0],
      },
      {
        id: '2',
        estado: 'dentro_tolerancia',
        operacion_uuid: 'u-2',
        representante: 'Rep 2',
        monto_sistema_ves: 1080,
        transaccion: transactions[1],
      },
      {
        id: '3',
        estado: 'fuera_tolerancia',
        operacion_uuid: 'u-3',
        representante: 'Rep 3',
        monto_sistema_ves: 1000,
        transaccion: transactions[2],
      },
      {
        id: '4',
        estado: 'requiere_caja',
        operacion_uuid: 'u-4',
        representante: 'Rep 4',
        monto_sistema_ves: 900,
        transaccion: transactions[3],
      },
      {
        id: '5',
        estado: 'ambigua',
        operacion_uuid: 'u-5',
        representante: 'Rep 5',
        monto_sistema_ves: 600,
        candidatas: [],
      },
      {
        id: '6',
        estado: 'sin_banco',
        operacion_uuid: 'u-6',
        representante: 'Rep 6',
        monto_sistema_ves: 700,
      },
    ];

    const filas = construirFilasLibroBanco({ transactions, propuestas, bancoNombre: 'Mercantil' });

    expect(filas).toHaveLength(7);
    expect(filas.map((f) => f.estado)).toEqual([
      'EXACTA',
      'DENTRO DE TOLERANCIA',
      'FUERA DE TOLERANCIA',
      'PENDIENTE DE PROCESAR EN CAJA',
      'SIN OPERACIÓN EN SISTEMA',
      'AMBIGUA / REVISIÓN REQUERIDA',
      'SIN COINCIDENCIA BANCARIA',
    ]);
  });

  it('3. permite exportar antes de conciliar (solo transacciones cargadas) con estado SIN CONCILIAR en orden original', () => {
    const transactions = [
      { fecha: '20/03/2026', referencia: 'TX-99', monto: 320.5, descripcion: 'pago movil recibido' },
      { fecha: '18/03/2026', referencia: 'TX-12', monto: 850, descripcion: 'transferencia recibida' },
    ];

    const filas = construirFilasLibroBanco({ transactions, bancoNombre: 'Banco de Venezuela' });

    expect(filas).toHaveLength(2);
    expect(filas[0].referenciaBancaria).toBe('TX-99');
    expect(filas[1].referenciaBancaria).toBe('TX-12');
    expect(filas[0].estado).toBe('SIN CONCILIAR');
    expect(filas[1].estado).toBe('SIN CONCILIAR');
    expect(filas[0].montoBanco).toBe(320.5);
    expect(filas[0].montoOperacion).toBe('');
    expect(filas[0].diferencia).toBe('');
    expect(filas[0].observacion).toBe('PAGO MOVIL RECIBIDO');
  });

  it('4. registra explícitamente tolerancia y dígitos en Resumen y en las filas de Movimientos', () => {
    const { workbook, filas, resumen } = construirWorkbookConciliacion({
      institucion: { nombre: 'U.E. Colegio San José', rif: 'J-12345678-9' },
      bancoNombre: 'Banesco',
      desde: '2026-03-01',
      hasta: '2026-03-31',
      tolerancia: 200,
      digitos: 6,
      transactions: [{ fecha: '10/03/2026', referencia: 'ABC-123456', monto: 1000 }],
      propuestas: [
        {
          id: 'p1',
          estado: 'exacta',
          operacion_uuid: 'uuid-1',
          representante: 'Pedro León',
          monto_sistema_ves: 1000,
          evidencias_match: ['Referencia coincide en últimos 6 dígitos'],
          transaccion: { fecha: '10/03/2026', referencia: 'ABC-123456', monto: 1000 },
        },
      ],
    });

    expect(resumen.tolerancia).toBe(200);
    expect(resumen.digitos).toBe(6);
    expect(filas[0].evidenciasMatch).toContain('TOLERANCIA: 200.00 BS.');
    expect(filas[0].evidenciasMatch).toContain('DÍGITOS: 6');

    const movAoa = XLSX.utils.sheet_to_json(workbook.Sheets.Movimientos, { header: 1 });
    const resAoa = XLSX.utils.sheet_to_json(workbook.Sheets.Resumen, { header: 1 });

    expect(movAoa[4]).toEqual(['TOLERANCIA APLICADA (BS.)', 200, 'DÍGITOS COMPARADOS', 6]);
    const filaTolResumen = resAoa.find((r) => r[0] === 'TOLERANCIA APLICADA (BS.)');
    const filaDigResumen = resAoa.find((r) => r[0] === 'DÍGITOS COMPARADOS');
    expect(filaTolResumen[1]).toBe(200);
    expect(filaDigResumen[1]).toBe(6);
  });

  it('5. convierte texto operativo a MAYÚSCULAS preservando referencias, UUID, lote, fechas y números', () => {
    expect(aMayusculasSegura('José Núñez · marzo')).toBe('JOSÉ NÚÑEZ · MARZO');

    const { workbook, filas } = construirWorkbookConciliacion({
      institucion: { nombre: 'Colegio Los Próceres' },
      bancoNombre: 'Banco Provincial',
      lote: 'Lote-2026-AbC',
      tolerancia: 150,
      digitos: 5,
      transactions: [{ fecha: '08/03/2026', referencia: 'RefMix-0098aB', monto: 1450.75 }],
      propuestas: [
        {
          id: 'p1',
          estado: 'conciliada',
          operacion_uuid: '550e8400-e29b-41d4-a716-4466554400Ab',
          representante: 'José María Núñez',
          estudiantes: [{ nombre_completo: 'Lucía Núñez' }, { nombre_completo: 'Mateo Núñez' }],
          detalle_concepto: {
            conceptos: [{ concepto: 'Mensualidad primaria', periodo: 'Marzo 2026' }],
            periodos: ['Marzo 2026'],
            confianza: 'alta',
          },
          referencia_sistema: 'SysRef-98aB',
          fecha: '2026-03-08',
          monto_sistema_ves: 1450.75,
          diferencia_ves: 0,
          observacion: 'Pago verificado en taquilla',
          transaccion: { fecha: '08/03/2026', referencia: 'RefMix-0098aB', monto: 1450.75 },
        },
      ],
    });

    const fila = filas[0];
    // Textos en MAYÚSCULAS
    expect(fila.banco).toBe('BANCO PROVINCIAL');
    expect(fila.pagador).toBe('JOSÉ MARÍA NÚÑEZ');
    expect(fila.estudiantes).toBe('LUCÍA NÚÑEZ, MATEO NÚÑEZ');
    expect(fila.conceptoDetallado).toBe('MENSUALIDAD PRIMARIA (MARZO 2026)');
    expect(fila.periodo).toBe('MARZO 2026');
    expect(fila.estado).toBe('CONCILIADA');
    expect(fila.confianzaConcepto).toBe('ALTA');
    expect(fila.observacion).toContain('PAGO VERIFICADO EN TAQUILLA');

    // Excepciones técnicas preservadas exactamente
    expect(fila.referenciaBancaria).toBe('RefMix-0098aB');
    expect(fila.referenciaSistema).toBe('SysRef-98aB');
    expect(fila.operacionUuid).toBe('550e8400-e29b-41d4-a716-4466554400Ab');
    expect(fila.lote).toBe('Lote-2026-AbC');
    expect(fila.fechaBanco).toBe('08/03/2026');
    expect(fila.fechaSistema).toBe('2026-03-08');

    // Encabezados de 18 columnas exactas en la fila 7 (índice 6)
    const movAoa = XLSX.utils.sheet_to_json(workbook.Sheets.Movimientos, { header: 1 });
    expect(movAoa[6]).toEqual(COLUMNAS_LIBRO_BANCO);
    expect(movAoa[6]).toHaveLength(18);
  });

  it('6. guarda montos como Number reales con formato #,##0.00 y no duplica totalBancario en pagos conjuntos', () => {
    const txConjunta = { fecha: '12/03/2026', referencia: 'CONJ-001', monto: 3000 };
    const txIndividual = { fecha: '13/03/2026', referencia: 'IND-002', monto: 1000 };

    const { workbook, resumen } = construirWorkbookConciliacion({
      bancoNombre: 'Banesco',
      transactions: [txConjunta, txIndividual],
      propuestas: [
        {
          id: 'c1',
          estado: 'exacta',
          operacion_uuid: 'u-c1',
          representante: 'Familia Rojas',
          monto_sistema_ves: 1800,
          diferencia_ves: 0,
          grupo: { clave: 'g1', operaciones: 2, monto_sistema_ves: 3000 },
          transaccion: txConjunta,
        },
        {
          id: 'c2',
          estado: 'exacta',
          operacion_uuid: 'u-c2',
          representante: 'Familia Rojas',
          monto_sistema_ves: 1200,
          diferencia_ves: 0,
          grupo: { clave: 'g1', operaciones: 2, monto_sistema_ves: 3000 },
          transaccion: txConjunta,
        },
        {
          id: 'i1',
          estado: 'dentro_tolerancia',
          operacion_uuid: 'u-i1',
          representante: 'Elena Díaz',
          monto_sistema_ves: 950,
          diferencia_ves: 50,
          transaccion: txIndividual,
        },
      ],
    });

    // Total bancario = 3000 (una sola vez!) + 1000 = 4000 (NO 7000)
    expect(resumen.totales.totalBancario).toBe(4000);
    // Total sistema = 1800 + 1200 + 950 = 3950
    expect(resumen.totales.totalSistema).toBe(3950);
    expect(resumen.totales.diferenciaTotal).toBe(50);

    // Verificar celdas numéricas reales en hoja Movimientos (fila índice 7 -> J8, K8, L8)
    const hoja = workbook.Sheets.Movimientos;
    const celdaBanco = hoja[XLSX.utils.encode_cell({ r: 7, c: 9 })];
    const celdaSistema = hoja[XLSX.utils.encode_cell({ r: 7, c: 10 })];
    const celdaDif = hoja[XLSX.utils.encode_cell({ r: 7, c: 11 })];

    expect(typeof celdaBanco.v).toBe('number');
    expect(celdaBanco.v).toBe(3000);
    expect(celdaBanco.z).toBe('#,##0.00');

    expect(typeof celdaSistema.v).toBe('number');
    expect(celdaSistema.v).toBe(1800);
    expect(celdaSistema.z).toBe('#,##0.00');

    expect(typeof celdaDif.v).toBe('number');
    expect(celdaDif.v).toBe(0);
    expect(celdaDif.z).toBe('#,##0.00');
  });

  it('7. genera nombre de archivo seguro sanitizando tildes, espacios y caracteres especiales', () => {
    const nombre = nombreArchivoLibroBanco({
      colegio: 'U.E. Colegio Niño Jesús / Sede #1*',
      banco: 'Banco Nacional de Crédito (BNC)',
      desde: '2026-03-01',
      hasta: '2026-03-31',
      fechaGeneracion: new Date(2026, 2, 31, 14, 5, 9),
      extension: 'xlsx',
    });

    expect(nombre).toBe(
      'libro_banco_u_e_colegio_nino_jesus_sede_1_banco_nacional_de_credito_bnc_2026_03_01_2026_03_31_20260331_140509.xlsx'
    );
    expect(nombre).not.toMatch(/[<>:"/\\|?*\sÁÉÍÓÚÑáéíóúñ]/);
  });

  it('8. protege contra inyección de fórmulas en celdas de texto sin alterar números', () => {
    expect(sanitizarCeldaTexto('=SUM(A1:A10)')).toBe("'=SUM(A1:A10)");
    expect(sanitizarCeldaTexto('+cmd|\' /C calc\'!A0')).toBe("'+cmd|' /C calc'!A0");
    expect(sanitizarCeldaTexto('-1+1')).toBe("'-1+1");
    expect(sanitizarCeldaTexto('@IMPORT("evil")')).toBe("'@IMPORT(\"evil\")");
    expect(sanitizarCeldaTexto('\t=1+1')).toBe("'\t=1+1");
    expect(sanitizarCeldaTexto('\r+2')).toBe("'\r+2");
    expect(sanitizarCeldaTexto('   =HYPERLINK("x")')).toBe("'   =HYPERLINK(\"x\")");
    expect(sanitizarCeldaTexto('TEXTO NORMAL')).toBe('TEXTO NORMAL');

    const { workbook } = construirWorkbookConciliacion({
      bancoNombre: 'Banesco',
      transactions: [{ fecha: '10/03/2026', referencia: '=REF01', monto: 500 }],
      propuestas: [
        {
          id: 'p1',
          estado: 'exacta',
          operacion_uuid: 'uuid-sec',
          representante: '=SUM(A1)',
          observacion: '+cmd|calc',
          monto_sistema_ves: 500,
          diferencia_ves: -10,
          transaccion: { fecha: '10/03/2026', referencia: '=REF01', monto: 500 },
        },
      ],
    });

    const hoja = workbook.Sheets.Movimientos;
    // Referencia bancaria (col 2), Pagador (col 3), Observación (col 15) sanitizados con '
    expect(hoja[XLSX.utils.encode_cell({ r: 7, c: 2 })].v).toBe("'=REF01");
    expect(hoja[XLSX.utils.encode_cell({ r: 7, c: 3 })].v).toBe("'=SUM(A1)");
    expect(hoja[XLSX.utils.encode_cell({ r: 7, c: 15 })].v).toBe("'+CMD|CALC");
    // Diferencia negativa (col 11) sigue siendo Number real, NO string con comilla
    expect(hoja[XLSX.utils.encode_cell({ r: 7, c: 11 })].v).toBe(-10);
    expect(typeof hoja[XLSX.utils.encode_cell({ r: 7, c: 11 })].v).toBe('number');
  });

  it('9. genera el PDF complementario sin errores con membrete, tolerancia, tabla en orden original y totales', () => {
    const res = exportarConciliacionPDF({
      institucion: {
        nombre: 'Colegio Santa Rosa',
        rif: 'J-99999999-0',
        telefono: '0212-5550000',
      },
      bancoNombre: 'Mercantil',
      desde: '2026-03-01',
      hasta: '2026-03-15',
      fechaGeneracion: new Date(2026, 2, 15, 9, 30, 0),
      tolerancia: 200,
      digitos: 6,
      transactions: [
        { fecha: '14/03/2026', referencia: 'ref-Pdf-2', monto: 1200 },
        { fecha: '02/03/2026', referencia: 'ref-Pdf-1', monto: 800 },
      ],
      propuestas: [
        {
          id: 'p1',
          estado: 'exacta',
          operacion_uuid: 'u-pdf-1',
          representante: 'Ana Torres',
          estudiantes: ['Diego Torres'],
          concepto_resumen: 'Mensualidad',
          periodos: ['Marzo 2026'],
          monto_sistema_ves: 1200,
          confianza_concepto: 'alta',
          transaccion: { fecha: '14/03/2026', referencia: 'ref-Pdf-2', monto: 1200 },
        },
      ],
    });

    expect(res.nombreArchivo).toBe(
      'libro_banco_colegio_santa_rosa_mercantil_2026_03_01_2026_03_15_20260315_093000.pdf'
    );
    expect(mockAutoTable).toHaveBeenCalledTimes(1);
    const [, opcionesTabla] = mockAutoTable.mock.calls[0];
    expect(opcionesTabla.head[0]).toEqual([
      'FECHA BANCO',
      'REF. BANCO',
      'PAGADOR',
      'ESTUDIANTE(S)',
      'CONCEPTO DETALLADO',
      'PERÍODO',
      'MONTO BANCO',
      'MONTO SIST.',
      'DIF.',
      'ESTADO',
      'CONFIANZA',
    ]);
    // Orden original preservado (ref-Pdf-2 primero, ref-Pdf-1 segundo)
    expect(opcionesTabla.body[0][1]).toBe('ref-Pdf-2');
    expect(opcionesTabla.body[0][2]).toBe('ANA TORRES');
    expect(opcionesTabla.body[1][1]).toBe('ref-Pdf-1');
    expect(opcionesTabla.body[1][9]).toBe('SIN OPERACIÓN EN SISTEMA');

    // Membrete, tolerancia y totales renderizados en el PDF
    const textosLlamados = mockText.mock.calls.map((c) => String(c[0]));
    expect(textosLlamados.some((t) => t.includes('COLEGIO SANTA ROSA'))).toBe(true);
    expect(textosLlamados.some((t) => t.includes('TOLERANCIA APLICADA (BS.)'))).toBe(true);
    expect(textosLlamados.some((t) => t.includes('DÍGITOS COMPARADOS: 6'))).toBe(true);
    expect(textosLlamados.some((t) => t.includes('TOTAL BANCARIO BS.'))).toBe(true);
    expect(mockSave).toHaveBeenCalledWith(res.nombreArchivo);
  });
});
