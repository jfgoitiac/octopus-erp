import { describe, expect, it } from 'vitest';
import {
  construirFilasBoletinMediaGeneral,
  construirNombreArchivoBoletin,
  construirTablaBoletin,
  generarLoteBoletinesPDF,
} from './boletinPdf';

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
