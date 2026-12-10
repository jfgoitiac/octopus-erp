import { describe, expect, it, vi } from 'vitest';
import jsPDF from 'jspdf';
import {
  construirDatosFirmaDirector,
  construirFilasBoletinMediaGeneral,
  construirNombreArchivoBoletin,
  construirTablaBoletin,
  generarBoletinPDF,
  generarLoteBoletinesPDF,
} from './boletinPdf';
import { normalizarInstitucionDocumento } from './institucionDocumento';

describe('construirTablaBoletin', () => {
  it('omite Eval 1–4 cuando todas las materias usan el plan de evaluación', () => {
    const tabla = construirTablaBoletin([{
      materia_nombre: 'Ciencias',
      resultado: {
        fuente: 'plan', modalidad: 'numerica', estado: 'en_progreso',
        progreso: { evaluados: 2, esperados: 4, porcentaje: 50 },
        valor_provisional: '12.00',
      },
    }]);

    expect(tabla.head).toEqual(['Materia', 'Progreso', 'Resultado', 'Estado']);
    expect(tabla.body[0]).toEqual(['Ciencias', '2/4 (50%)', '12.00 (provisional)', 'Pendiente']);
  });

  it('conserva Eval 1–4 para boletines legacy', () => {
    const tabla = construirTablaBoletin([{
      materia_nombre: 'Matemáticas', evaluacion_1: '15.00',
      resultado: { fuente: 'legacy', estado: 'cerrado', definitiva: '15.00', aprobado: true },
    }]);

    expect(tabla.head).toEqual([
      'Materia', 'Eval 1', 'Eval 2', 'Eval 3', 'Eval 4', 'Resultado', 'Estado',
    ]);
    expect(tabla.body[0]).toEqual([
      'Matemáticas', '15.00', '—', '—', '—', '15.00', 'Aprobado',
    ]);
  });
});

describe('construirFilasBoletinMediaGeneral', () => {
  it('deja lapsos futuros vacíos, muestra N/E sin ceros y preserva notas literales', () => {
    const lapsos = [
      { numero: 1, id: 101, nombre: '1er Lapso', futuro: false },
      { numero: 2, id: 102, nombre: '2do Lapso', futuro: true },
      { numero: 3, id: 103, nombre: '3er Lapso', futuro: true },
    ];
    const materias = [
      {
        materia_id: 1,
        nombre: 'Matemática',
        tipo_evaluacion: 'numerica',
        lapso_1: '17',
        lapso_2: null,
        lapso_3: null,
        definitiva: '17',
        es_no_evaluado: false,
      },
      {
        materia_id: 2,
        nombre: 'Física',
        tipo_evaluacion: 'numerica',
        lapso_1: 'N/E',
        lapso_2: null,
        lapso_3: null,
        definitiva: 'N/E',
        es_no_evaluado: true,
      },
      {
        materia_id: 3,
        nombre: 'Orientación y Convivencia',
        tipo_evaluacion: 'literal',
        lapso_1: 'A',
        lapso_2: null,
        lapso_3: null,
        definitiva: 'A',
        es_no_evaluado: false,
      },
    ];

    const tabla = construirFilasBoletinMediaGeneral(materias, lapsos);
    expect(tabla.head).toEqual([
      'Área de Formación / Materia',
      '1er Lapso',
      '2do Lapso',
      '3er Lapso',
      'Def.',
    ]);
    expect(tabla.body).toEqual([
      ['Matemática', '17', '', '', '17'],
      ['Física', 'N/E', '', '', 'N/E'],
      ['Orientación y Convivencia', 'A', '', '', 'A'],
    ]);
  });
});

const crearDatosLote = (cantidadMaterias, cantidadEstudiantes, observacion = '') => {
  const materias = Array.from({ length: cantidadMaterias }, (_, idx) => ({
    materia_id: idx + 1,
    codigo: `MAT-${idx + 1}`,
    nombre: idx === 1 ? 'Física' : idx === 2 ? 'Orientación y Convivencia' : `Área de Formación ${idx + 1}`,
    tipo_evaluacion: idx === 2 ? 'literal' : 'numerica',
    cuenta_para_promedio: idx !== 2,
    lapso_1: idx === 1 ? 'N/E' : idx === 2 ? 'A' : String(14 + (idx % 6)),
    lapso_2: null,
    lapso_3: null,
    definitiva: idx === 1 ? 'N/E' : idx === 2 ? 'A' : String(14 + (idx % 6)),
    es_no_evaluado: idx === 1,
  }));

  const estudiantes = Array.from({ length: cantidadEstudiantes }, (_, idx) => ({
    alumno_id: idx + 10,
    nombre_completo: `Estudiante Prueba ${idx + 1}`,
    cedula: `V-30.000.00${idx + 1}`,
    cedula_escolar: `1123000000${idx + 1}`,
    grado_nombre: '3er Año A',
    promedio_estudiante: 16.75 - idx * 0.5,
    posicion: idx + 1,
    asistencia: { inasistencias: idx, retardos: 1, dias_presentes: 45, total_dias: 46 },
    observacion: observacion || 'Excelente desempeño y participación en clase durante todo el lapso.',
    materias,
  }));

  return {
    lote: {
      id: 1,
      periodo_nombre: '2026-2027',
      grado_nombre: '3er Año A',
      lapso_nombre: '1er Lapso',
    },
    colegio: {
      nombre_colegio: 'U.E. Colegio Octopus',
      rif: 'J-12345678-9',
      direccion_colegio: 'Av. Principal, Caracas',
    },
    configuracion: {
      titulo_encabezado: 'BOLETÍN INFORMATIVO DE RENDIMIENTO ACADÉMICO',
      subtitulo_encabezado: 'Educación Media General',
      pie_pagina: 'Documento oficial sin enmendaduras.',
      firmante: {
        cargo: 'Director(a)',
        nombres: 'María Elena',
        apellidos: 'Pérez Gómez',
        cedula: 'V-12.345.678',
      },
      indicadores: {
        mostrar_inasistencias: true,
        mostrar_retardos: true,
        mostrar_observaciones: true,
        mostrar_posicion_seccion: true,
        mostrar_promedio_seccion: true,
      },
    },
    lapsos: [
      { numero: 1, id: 101, nombre: '1er Lapso', futuro: false },
      { numero: 2, id: 102, nombre: '2do Lapso', futuro: true },
      { numero: 3, id: 103, nombre: '3er Lapso', futuro: true },
    ],
    resumen_seccion: {
      total_incluidos: cantidadEstudiantes,
      promedio_seccion: 16.25,
    },
    estudiantes,
  };
};

describe('generarLoteBoletinesPDF', () => {
  it('genera 1 página A4 vertical por estudiante en lote pequeño (4 materias, 2 estudiantes)', () => {
    const doc = generarLoteBoletinesPDF(crearDatosLote(4, 2), { descargar: false });
    expect(doc.getNumberOfPages()).toBe(2);
    expect(Math.round(doc.internal.pageSize.getWidth())).toBe(210);
    expect(Math.round(doc.internal.pageSize.getHeight())).toBe(297);
  });

  it('genera 1 página A4 vertical por estudiante en lote típico (10 materias, 3 estudiantes)', () => {
    const doc = generarLoteBoletinesPDF(crearDatosLote(10, 3), { descargar: false });
    expect(doc.getNumberOfPages()).toBe(3);
    expect(Math.round(doc.internal.pageSize.getWidth())).toBe(210);
    expect(Math.round(doc.internal.pageSize.getHeight())).toBe(297);
  });

  it('genera 1 página A4 vertical por estudiante en lote grande (16 materias, 2 estudiantes) incluso con observación extensa', () => {
    const observacionLarga = 'Observación detallada del rendimiento académico y conducta del estudiante. '.repeat(25);
    const doc = generarLoteBoletinesPDF(crearDatosLote(16, 2, observacionLarga), { descargar: false });
    expect(doc.getNumberOfPages()).toBe(2);
    expect(Math.round(doc.internal.pageSize.getWidth())).toBe(210);
    expect(Math.round(doc.internal.pageSize.getHeight())).toBe(297);
  });

  it('mantiene 1 sola página A4 con 20 materias, 5 indicadores activos, título de 150 chars y pie largo, usando nombre singular para 1 estudiante', () => {
    const datos = crearDatosLote(20, 1);
    datos.estudiantes[0].nombre_completo = 'Valentina Alejandra Rodríguez-Castellanos de la Santísima Trinidad';
    datos.configuracion.titulo_encabezado =
      'BOLETÍN INFORMATIVO OFICIAL DE RENDIMIENTO ACADÉMICO Y EVALUACIÓN CONTINUA PARA ESTUDIANTES DE EDUCACIÓN MEDIA GENERAL DEL PLANTEL EDUCATIVO OCTOPUS';
    datos.configuracion.subtitulo_encabezado = '';
    datos.configuracion.pie_pagina =
      'Este documento oficial certifica las calificaciones parciales y definitivas registradas en el sistema académico institucional sin enmendaduras ni tachaduras válidas.';
    datos.configuracion.indicadores = {
      mostrar_inasistencias: true,
      mostrar_retardos: true,
      mostrar_observaciones: true,
      mostrar_posicion_seccion: true,
      mostrar_promedio_seccion: true,
    };

    const doc = generarLoteBoletinesPDF(datos, { descargar: false });
    expect(doc.getNumberOfPages()).toBe(1);
    expect(Math.round(doc.internal.pageSize.getWidth())).toBe(210);
    expect(Math.round(doc.internal.pageSize.getHeight())).toBe(297);
    expect(construirNombreArchivoBoletin(datos)).toBe(
      'boletin_valentina_alejandra_rodríguez-castellanos_de_la_santísima_trinidad_1er_lapso.pdf',
    );
    expect(construirNombreArchivoBoletin(crearDatosLote(10, 3))).toBe(
      'boletines_3er_año_a_1er_lapso.pdf',
    );
  });
});

// PNG válido de 1x1 píxel (base64 real para pruebas sin mockear jsPDF)
const PNG_VALIDO_1X1 =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';

const crearBoletinIndividual = (cantidadMaterias = 4, colegio = null) => ({
  alumno: {
    id: 1,
    nombre: 'Luis',
    apellido: 'Ramírez',
    cedula_escolar: '1123456789',
    grado_seccion: '2do Año B',
  },
  lapso: {
    id: 1,
    nombre: '1er Lapso',
    periodo_escolar: '2026-2027',
    activo: false,
  },
  materias: Array.from({ length: cantidadMaterias }, (_, idx) => ({
    materia_id: idx + 1,
    materia_nombre: `Materia Académica ${idx + 1}`,
    resultado: {
      fuente: 'plan',
      modalidad: 'numerica',
      estado: 'cerrado',
      definitiva: String(14 + (idx % 6)),
      aprobado: true,
      progreso: { evaluados: 4, esperados: 4, porcentaje: 100 },
    },
  })),
  promedio_general: '16.50',
  asistencia: {
    dias_presentes: 44,
    total_dias: 46,
    ausencias: 2,
  },
  colegio: colegio ?? {
    nombre_colegio: 'U.E. Colegio Prueba',
    rif: 'J-12345678-9',
    direccion: 'Av. Principal #10',
    direccion_colegio: 'Av. Principal #10',
    telefono: '0212-5550001',
    correo: 'contacto@prueba.edu.ve',
    municipio: 'Chacao',
    estado: 'Miranda',
  },
});

describe('normalizarInstitucionDocumento', () => {
  it('normaliza direccion y direccion_colegio sin duplicar municipio/estado', () => {
    const inst = normalizarInstitucionDocumento(
      {
        nombre: 'Colegio Norte',
        direccion: 'Av. Sucre 10, Chacao, Miranda',
        municipioEstado: 'Chacao, Miranda',
      },
      {},
    );
    expect(inst.direccion).toBe('Av. Sucre 10, Chacao, Miranda');

    const desdeBoletin = normalizarInstitucionDocumento(
      {},
      {
        nombre_colegio: 'Colegio Sur',
        direccion: 'Calle 4',
        municipio: 'Baruta',
        estado: 'Miranda',
      },
    );
    expect(desdeBoletin.nombre).toBe('Colegio Sur');
    expect(desdeBoletin.direccion).toBe('Calle 4, Baruta, Miranda');
  });

  it('usa valores neutros y nunca identidad hardcodeada cuando falta configuración', () => {
    const inst = normalizarInstitucionDocumento({}, {});
    expect(inst.nombre).toBe('Institución Educativa');
    expect(inst.rif).toBe('');
    expect(inst.direccion).toBe('');
    expect(inst.telefono).toBe('');
    expect(inst.correo).toBe('');
    expect(inst.logoColegio).toBeNull();
    expect(inst.encabezadoPersonalizado).toBeNull();
    expect(inst.piePaginaPersonalizado).toBeNull();
  });
});

describe('generarBoletinPDF — encabezados y pies institucionales', () => {
  it('inserta encabezado y pie personalizados conservando relación de aspecto', () => {
    const addImageSpy = vi.spyOn(jsPDF.API, 'addImage');
    const getPropsSpy = vi.spyOn(jsPDF.API, 'getImageProperties').mockReturnValue({
      width: 2200,
      height: 410,
      fileType: 'PNG',
    });

    try {
      const doc = generarBoletinPDF(
        crearBoletinIndividual(5),
        {
          nombre: 'U.E. Colegio Banner',
          rif: 'J-20000001-1',
          direccion: 'Av. Central 100',
          encabezadoPersonalizado: PNG_VALIDO_1X1,
          piePaginaPersonalizado: PNG_VALIDO_1X1,
        },
        { descargar: false },
      );

      expect(doc.getNumberOfPages()).toBe(1);
      // Debe haberse insertado banner + pie
      expect(addImageSpy).toHaveBeenCalledTimes(2);
      const [, , , , bannerW, bannerH] = addImageSpy.mock.calls[0];
      const ratioEsperado = 2200 / 410;
      expect(bannerW / bannerH).toBeCloseTo(ratioEsperado, 2);
    } finally {
      addImageSpy.mockRestore();
      getPropsSpy.mockRestore();
    }
  });

  it('renderiza encabezado estructurado con logo y datos institucionales cuando no hay banner', () => {
    const addImageSpy = vi.spyOn(jsPDF.API, 'addImage');
    try {
      const doc = generarBoletinPDF(
        crearBoletinIndividual(4),
        {
          nombre: 'U.E. Colegio Con Logo',
          rif: 'J-30000002-2',
          direccion: 'Calle Bolívar 5',
          telefono: '0212-5559999',
          correo: 'info@conlogo.edu.ve',
          logoColegio: PNG_VALIDO_1X1,
          encabezadoPersonalizado: null,
          piePaginaPersonalizado: null,
        },
        { descargar: false },
      );

      expect(doc.getNumberOfPages()).toBe(1);
      expect(addImageSpy).toHaveBeenCalledTimes(1);
    } finally {
      addImageSpy.mockRestore();
    }
  });

  it('funciona sin encabezado ni logo usando valores neutros', () => {
    const addImageSpy = vi.spyOn(jsPDF.API, 'addImage');
    try {
      const doc = generarBoletinPDF(
        crearBoletinIndividual(3, {}),
        {},
        { descargar: false },
      );

      expect(doc.getNumberOfPages()).toBe(1);
      expect(addImageSpy).not.toHaveBeenCalled();
    } finally {
      addImageSpy.mockRestore();
    }
  });

  it('cae al encabezado y pie estructurados si la imagen personalizada es inválida', () => {
    const doc = generarBoletinPDF(
      crearBoletinIndividual(4),
      {
        nombre: 'U.E. Colegio Fallback',
        rif: 'J-40000003-3',
        direccion: 'Av. Este 99',
        encabezadoPersonalizado: 'data:image/png;base64,INVALIDO_NO_ES_PNG_REAL_1234567890',
        piePaginaPersonalizado: 'data:image/png;base64,INVALIDO_PIE_NO_ES_PNG_1234567890',
      },
      { descargar: false },
    );

    expect(doc.getNumberOfPages()).toBe(1);
  });

  it('mantiene compatibilidad defensiva si se llama sin el segundo argumento institucion', () => {
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    const originalCreateObjectURL = URL.createObjectURL;
    const originalRevokeObjectURL = URL.revokeObjectURL;
    URL.createObjectURL = vi.fn(() => 'blob:mock-boletin');
    URL.revokeObjectURL = vi.fn();
    try {
      const doc = generarBoletinPDF(crearBoletinIndividual(4));
      expect(doc.getNumberOfPages()).toBe(1);
    } finally {
      clickSpy.mockRestore();
      URL.createObjectURL = originalCreateObjectURL;
      URL.revokeObjectURL = originalRevokeObjectURL;
    }
  });

  it('genera documento multipágina repitiendo encabezado y pie sin superposición', () => {
    const addImageSpy = vi.spyOn(jsPDF.API, 'addImage');
    const getPropsSpy = vi.spyOn(jsPDF.API, 'getImageProperties').mockReturnValue({
      width: 2200,
      height: 360,
      fileType: 'PNG',
    });

    try {
      const doc = generarBoletinPDF(
        crearBoletinIndividual(40),
        {
          nombre: 'U.E. Colegio Multipágina',
          rif: 'J-50000004-4',
          direccion: 'Av. Universidad 500',
          encabezadoPersonalizado: PNG_VALIDO_1X1,
          piePaginaPersonalizado: PNG_VALIDO_1X1,
        },
        { descargar: false },
      );

      const totalPages = doc.getNumberOfPages();
      expect(totalPages).toBeGreaterThanOrEqual(2);
      // En cada página debe haberse dibujado encabezado + pie (2 imágenes por página)
      expect(addImageSpy).toHaveBeenCalledTimes(totalPages * 2);
    } finally {
      addImageSpy.mockRestore();
      getPropsSpy.mockRestore();
    }
  });
});

describe('generarLoteBoletinesPDF — footer personalizado y etiqueta Observaciones', () => {
  it('separa firmas del pie personalizado sin solapamiento y titula solo OBSERVACIONES', () => {
    const addImageSpy = vi.spyOn(jsPDF.API, 'addImage');
    const getPropsSpy = vi.spyOn(jsPDF.API, 'getImageProperties').mockImplementation((uri) => {
      if (uri === PNG_VALIDO_1X1) {
        return { width: 2200, height: 220, fileType: 'PNG' };
      }
      return { width: 2200, height: 410, fileType: 'PNG' };
    });

    try {
      const doc = generarLoteBoletinesPDF(
        {
          lote: { grado_nombre: '1er Año', periodo_nombre: '2026-2027', lapso_nombre: '1er Lapso' },
          colegio: { nombre: 'U.E. Colegio Ejemplo', rif: 'J-12345678-9' },
          configuracion: {
            titulo_encabezado: 'BOLETÍN INFORMATIVO DE RENDIMIENTO ACADÉMICO',
            subtitulo_encabezado: 'Educación Media General',
            firmante: { nombres: 'María', apellidos: 'Pérez', cargo: 'Director(a)', cedula: 'V-12.345.678' },
            indicadores: { mostrar_observaciones: true },
          },
          lapsos: [{ numero: 1, futuro: false }, { numero: 2, futuro: true }, { numero: 3, futuro: true }],
          resumen_seccion: { promedio_seccion: 16.42 },
          estudiantes: [
            {
              nombre_completo: 'Aldama Blanco, María Gabriela',
              cedula: '37778867',
              promedio_estudiante: 17.88,
              posicion: 2,
              asistencia: { inasistencias: 1 },
              observacion: 'Excelente rendimiento académico.',
              materias: [{ nombre: 'Castellano', lapso_1: '18', definitiva: '18' }],
            },
          ],
        },
        {
          descargar: false,
          institucion: {
            nombre: 'U.E. Colegio Ejemplo',
            encabezadoPersonalizado: PNG_VALIDO_1X1,
            piePaginaPersonalizado: PNG_VALIDO_1X1,
          },
        },
      );

      expect(doc.getNumberOfPages()).toBe(1);
      expect(addImageSpy).toHaveBeenCalledTimes(2);

      const pageStream = (doc.internal.pages[1] || []).join('\n');
      expect(pageStream).toContain('(OBSERVACIONES) Tj');
      expect(pageStream).not.toMatch(/PROFESOR GU/i);
      expect(pageStream).not.toMatch(/Octopus ERP/i);
      expect(pageStream).toContain('(37.778.867) Tj');

      // El pie personalizado (15mm alto -> pieTopY = 274.5mm) debe quedar claramente por debajo del bloque de firmas
      const pieCall = addImageSpy.mock.calls[1];
      const pieTopY = pieCall[3];
      const pieHeight = pieCall[5];
      expect(pieHeight).toBeCloseTo(15, 1);
      expect(pieTopY).toBeGreaterThanOrEqual(274);
    } finally {
      addImageSpy.mockRestore();
      getPropsSpy.mockRestore();
    }
  });

  it('muestra únicamente la firma del director centrada y omite la firma del representante', () => {
    const textSpy = vi.spyOn(jsPDF.API, 'text');
    const lineSpy = vi.spyOn(jsPDF.API, 'line');
    try {
      const doc = generarLoteBoletinesPDF(crearDatosLote(6, 1), { descargar: false });
      const pageW = doc.internal.pageSize.getWidth();
      const pageH = doc.internal.pageSize.getHeight();
      const expectedMid = pageW / 2;

      const textos = textSpy.mock.calls.map(([texto]) => String(texto));
      expect(textos.some((t) => /firma del representante/i.test(t))).toBe(false);

      const llamadaNombre = textSpy.mock.calls.find(([texto]) => String(texto) === 'María Elena Pérez Gómez');
      expect(llamadaNombre).toBeDefined();
      expect(llamadaNombre[1]).toBeCloseTo(expectedMid, 2);
      expect(llamadaNombre[3]).toEqual({ align: 'center' });

      const llamadaDetalle = textSpy.mock.calls.find(
        ([texto]) => String(texto) === 'Director(a) · C.I.: V-12.345.678',
      );
      expect(llamadaDetalle).toBeDefined();
      expect(llamadaDetalle[1]).toBeCloseTo(expectedMid, 2);
      expect(llamadaDetalle[3]).toEqual({ align: 'center' });

      const expectedSigY = Math.min(pageH - 25, pageH - 11 - 14.8);
      const lineasFirma = lineSpy.mock.calls.filter(
        ([, y1, , y2]) => Math.abs(y1 - expectedSigY) < 0.01 && Math.abs(y2 - expectedSigY) < 0.01,
      );
      expect(lineasFirma).toHaveLength(1);
      const [x1, , x2] = lineasFirma[0];
      expect((x1 + x2) / 2).toBeCloseTo(expectedMid, 2);
    } finally {
      textSpy.mockRestore();
      lineSpy.mockRestore();
    }
  });
});

describe('construirDatosFirmaDirector', () => {
  it('combina nombre completo, cargo y cédula formateada con puntos', () => {
    expect(
      construirDatosFirmaDirector({
        nombres: '  Nelly M. ',
        apellidos: ' Revilla A. ',
        cargo: ' Directora ',
        cedula: 'V-7572937',
      }),
    ).toEqual({
      lineaPrincipal: 'Nelly M. Revilla A.',
      lineaSecundaria: 'Directora · C.I.: V-7.572.937',
    });
  });

  it('usa respaldos seguros cuando faltan datos del firmante', () => {
    expect(construirDatosFirmaDirector({ cargo: '   ' })).toEqual({
      lineaPrincipal: 'Director(a)',
      lineaSecundaria: 'Firma y Sello del Plantel',
    });
  });
});
