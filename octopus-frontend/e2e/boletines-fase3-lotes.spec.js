import { expect, test } from '@playwright/test';
import { alAlcance, simularApi, sinScrollHorizontal } from './ayudas';

const PERIODO = { id: 1, nombre: '2026-2027', estado: 'activo' };
const GRADOS = [{ id: 10, nombre: '3er Año A', codigo: '3A', activo: true }];
const LAPSOS = [{ id: 7, nombre: '1er Lapso', periodo_escolar: '2026-2027', periodo: 1, activo: false }];

test('Fase 3: creación de lote, exclusión con motivo, checklist, vista previa y PDF en los 4 viewports', async ({ page }) => {
  let estudiantesEstado = [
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
    {
      id: 2,
      alumno_id: 21,
      alumno_nombre: 'Camila León',
      cedula_escolar: '11231111333',
      cedula: 'V-31.222.333',
      incluido: true,
      motivo_exclusion: '',
      excluido_por_nombre: null,
      excluido_en: null,
    },
  ];

  const construirDetalle = () => {
    const incluidos = estudiantesEstado.filter((e) => e.incluido);
    const excluidos = estudiantesEstado.filter((e) => !e.incluido);
    const faltantes = incluidos.some((e) => e.alumno_id === 21)
      ? [{ alumno_id: 21, alumno_nombre: 'Camila León', materia_id: 41, materia_nombre: 'Matemática', estado_calificacion: 'sin_datos' }]
      : [];
    const listo = faltantes.length === 0 && incluidos.length > 0;
    return {
      id: 50,
      sede_id: 1,
      periodo_id: 1,
      periodo_nombre: '2026-2027',
      grado_id: 10,
      grado_nombre: '3er Año A',
      lapso_id: 7,
      lapso_nombre: '1er Lapso',
      nivel: 'media_general',
      estado: listo ? 'listo' : 'incompleto',
      version_actual: 0,
      total_estudiantes: estudiantesEstado.length,
      incluidos_count: incluidos.length,
      excluidos_count: excluidos.length,
      creado_por_nombre: 'Director Prueba',
      creado_en: '2026-12-04T21:00:00-04:00',
      actualizado_en: '2026-12-04T21:05:00-04:00',
      estudiantes: estudiantesEstado,
      checklist: {
        listo_para_boletin: listo,
        notas: {
          total_requeridas: incluidos.length * 2,
          completas: incluidos.length * 2 - faltantes.length - 1,
          con_excepcion_ne: 1,
          faltantes_count: faltantes.length,
          faltantes,
        },
        observaciones: {
          total_estudiantes: incluidos.length,
          listas: incluidos.length,
          en_borrador: 0,
          faltantes_count: 0,
          faltantes: [],
        },
        excepciones_activas_count: 1,
      },
    };
  };

  const construirDatosPdf = () => ({
    lote: {
      id: 50,
      estado: construirDetalle().estado,
      nivel: 'media_general',
      periodo_nombre: '2026-2027',
      grado_nombre: '3er Año A',
      lapso_id: 7,
      lapso_nombre: '1er Lapso',
      lapso_numero: 1,
      lapso_activo: false,
      version_actual: 0,
    },
    colegio: {
      nombre_colegio: 'U.E. Colegio Octopus',
      rif: 'J-12345678-9',
      direccion_colegio: 'Av. Principal, Caracas',
      telefono_colegio: '0212-5550000',
      color_primario: '#003366',
      logo_url: null,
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
    resumen_seccion: {
      total_incluidos: estudiantesEstado.filter((e) => e.incluido).length,
      promedio_seccion: '18.50',
    },
    checklist: construirDetalle().checklist,
    estudiantes: [
      {
        alumno_id: 20,
        nombre_completo: 'Mateo Silva',
        nombre: 'Mateo',
        apellido: 'Silva',
        cedula: 'V-31.111.222',
        cedula_escolar: '11231111222',
        grado_nombre: '3er Año A',
        promedio_estudiante: '18.50',
        posicion: 1,
        asistencia: { inasistencias: 1, retardos: 0, dias_presentes: 44, total_dias: 45 },
        observacion: 'Excelente rendimiento académico durante el lapso.',
        materias: [
          {
            materia_id: 41,
            codigo: 'MAT-3A',
            nombre: 'Matemática',
            tipo_evaluacion: 'numerica',
            cuenta_para_promedio: true,
            lapso_1: '19',
            lapso_2: '',
            lapso_3: '',
            definitiva: '19',
            es_no_evaluado: false,
          },
          {
            materia_id: 42,
            codigo: 'FIS-3A',
            nombre: 'Física',
            tipo_evaluacion: 'numerica',
            cuenta_para_promedio: true,
            lapso_1: 'N/E',
            lapso_2: '',
            lapso_3: '',
            definitiva: 'N/E',
            es_no_evaluado: true,
          },
          {
            materia_id: 43,
            codigo: 'ORI-3A',
            nombre: 'Orientación y Convivencia',
            tipo_evaluacion: 'literal',
            cuenta_para_promedio: false,
            lapso_1: 'A',
            lapso_2: '',
            lapso_3: '',
            definitiva: 'A',
            es_no_evaluado: false,
          },
        ],
      },
    ],
  });

  const errores = await simularApi(page, 'director', (ruta, req) => {
    if (ruta.startsWith('academico/periodos-escolares/')) return [PERIODO];
    if (ruta.startsWith('academico/secciones/')) return GRADOS;
    if (ruta.startsWith('academico/lapsos/')) return LAPSOS;

    if (ruta === 'academico/boletines/lotes/') {
      if (req.method() === 'POST') {
        return { __respuestaHttp: true, status: 201, body: construirDetalle() };
      }
      return { lotes: [] };
    }
    if (ruta === 'academico/boletines/lotes/50/') {
      return construirDetalle();
    }
    if (ruta === 'academico/boletines/lotes/50/estudiantes/') {
      const body = req.postDataJSON();
      const porId = new Map((body.cambios || []).map((c) => [c.alumno_id, c]));
      estudiantesEstado = estudiantesEstado.map((e) => {
        const cambio = porId.get(e.alumno_id);
        if (!cambio) return e;
        return {
          ...e,
          incluido: cambio.incluido,
          motivo_exclusion: cambio.incluido ? '' : cambio.motivo_exclusion,
          excluido_por_nombre: cambio.incluido ? null : 'Director Prueba',
          excluido_en: cambio.incluido ? null : '2026-12-04T21:10:00-04:00',
        };
      });
      return construirDetalle();
    }
    if (ruta === 'academico/boletines/lotes/50/datos-pdf/') {
      return construirDatosPdf();
    }
    return undefined;
  });

  // 1. Entrar desde /boletin -> Lotes Media General
  await page.goto('/boletin');
  await page.getByRole('link', { name: /Lotes Media General/i }).click();
  await expect(page).toHaveURL(/\/boletines\/lotes$/);
  await sinScrollHorizontal(page);

  // 2. Crear lote
  const btnCrear = page.getByRole('button', { name: /Crear o abrir lote/i });
  await btnCrear.scrollIntoViewIfNeeded();
  await alAlcance(page, btnCrear);
  await btnCrear.click();

  await expect(page.getByText('Mateo Silva')).toBeVisible();
  await expect(page.getByText('Camila León')).toBeVisible();
  await page.locator('.Toastify__toast').evaluateAll((els) => els.forEach((el) => el.click()));
  await expect(page.locator('.Toastify__toast')).toHaveCount(0);

  // 3. Buscar y excluir a Camila León con motivo obligatorio en Modal.jsx
  await page.getByPlaceholder(/Buscar por nombre o cédula/i).fill('Camila');
  await expect(page.getByText('Camila León')).toBeVisible();
  await page.getByRole('button', { name: /^Excluir$/i }).click();

  const dialog = page.getByRole('dialog');
  await expect(dialog.getByText(/no afecta su matrícula/i)).toBeVisible();
  await dialog.getByLabel(/Motivo de exclusión/i).fill('Traslado administrativo confirmado.');
  const btnConfirmarExc = dialog.getByRole('button', { name: /Confirmar exclusión/i });
  await alAlcance(page, btnConfirmarExc);
  await btnConfirmarExc.click();
  await expect(page.getByText('Traslado administrativo confirmado.')).toBeVisible();
  await page.locator('.Toastify__toast').evaluateAll((els) => els.forEach((el) => el.click()));
  await expect(page.locator('.Toastify__toast')).toHaveCount(0);

  // 4. Pestaña Validación / Checklist (ahora el lote está listo tras excluir a quien tenía faltante)
  await page.getByRole('tab', { name: /Validación \/ Checklist/i }).click();
  await expect(page.getByText(/Lote listo/i)).toBeVisible();
  await sinScrollHorizontal(page);

  // 5. Pestaña Vista previa y PDF
  await page.getByRole('tab', { name: /Vista previa y PDF/i }).click();
  await expect(page.getByText('18.50').first()).toBeVisible();
  await expect(page.getByText('1°')).toBeVisible();
  await expect(page.getByText('N/E').first()).toBeVisible();
  await expect(page.getByText('María Elena Pérez Gómez')).toBeVisible();
  await sinScrollHorizontal(page);

  const btnPdf = page.getByRole('button', { name: /Descargar PDF del lote/i });
  await btnPdf.scrollIntoViewIfNeeded();
  await alAlcance(page, btnPdf);

  expect(errores).toEqual([]);
});
