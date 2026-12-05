import { expect, test } from '@playwright/test';
import { alAlcance, simularApi, sinScrollHorizontal } from './ayudas';

const PERIODO = { id: 1, nombre: '2026-2027', estado: 'activo' };
const GRADOS = [{ id: 10, nombre: '1er Año A', codigo: '1A', activo: true }];
const LAPSOS = [{ id: 7, nombre: '1er Lapso', periodo_escolar: '2026-2027', periodo: 1, activo: true }];
const DOCENTES = [
  { id: 3, user_id: 18, nombre_completo: 'Ana Ruiz', especialidad: 'Matemática', activo: true },
];

test('Fase 2: portal docente observaciones con borrador, conflicto 409 y marcar listo en los 4 viewports', async ({ page }) => {
  let observacionesEstado = [
    {
      id: 101,
      alumno_id: 1,
      alumno_nombre: 'Ana Álvarez',
      cedula_escolar: 'CE-1',
      texto: 'Buen inicio de lapso.',
      estado: 'borrador',
      version: 1,
      actualizado_por_nombre: 'Ana Ruiz',
      actualizado_en: '2026-12-04T20:00:00-04:00',
    },
    {
      id: null,
      alumno_id: 2,
      alumno_nombre: 'Bruno Bello',
      cedula_escolar: 'CE-2',
      texto: '',
      estado: 'borrador',
      version: 0,
      actualizado_por_nombre: null,
      actualizado_en: null,
    },
  ];
  let forzarConflictoUnaVez = true;

  const construirResumen = () => {
    const total = observacionesEstado.length;
    const listas = observacionesEstado.filter((o) => o.estado === 'listo' && o.texto.trim()).length;
    const conObs = observacionesEstado.filter((o) => o.texto.trim()).length;
    const borrador = observacionesEstado.filter((o) => o.texto.trim() && o.estado !== 'listo').length;
    return {
      total_estudiantes: total,
      con_observacion: conObs,
      en_borrador: borrador,
      listas,
      faltantes: total - listas,
      porcentaje_listo: Math.round((listas / total) * 100),
    };
  };

  const errores = await simularApi(page, 'docente', (ruta, req) => {
    if (ruta.startsWith('academico/boletines/mis-secciones-guia/')) {
      return {
        secciones: [
          {
            periodo_id: 1,
            periodo_nombre: '2026-2027',
            grado_id: 10,
            grado_nombre: '1er Año A',
            es_principal: true,
            lapsos: [{ id: 7, nombre: '1er Lapso', activo: true }],
          },
        ],
      };
    }

    if (ruta.startsWith('academico/boletines/observaciones/')) {
      if (req.method() === 'PUT') {
        const body = req.postDataJSON();
        if (forzarConflictoUnaVez) {
          forzarConflictoUnaVez = false;
          return {
            __respuestaHttp: true,
            status: 409,
            body: {
              error: 'Otro profesor guía modificó una observación.',
              codigo: 'VERSION_CONFLICT',
              conflictos: [
                {
                  alumno_id: 1,
                  alumno_nombre: 'Ana Álvarez',
                  version_enviada: 1,
                  version_actual: 2,
                  texto_actual: 'Texto guardado por Luis Soto.',
                  estado_actual: 'borrador',
                  actualizado_por_nombre: 'Luis Soto',
                  actualizado_en: '2026-12-04T20:10:00-04:00',
                },
              ],
            },
          };
        }

        const porAlumno = new Map((body.observaciones || []).map((o) => [o.alumno_id, o]));
        observacionesEstado = observacionesEstado.map((actual) => {
          const entrante = porAlumno.get(actual.alumno_id);
          if (!entrante) return actual;
          return {
            ...actual,
            id: actual.id || 100 + actual.alumno_id,
            texto: entrante.texto,
            estado: body.marcar_listo ? 'listo' : entrante.estado,
            version: Math.max(actual.version, entrante.version) + 1,
            actualizado_por_nombre: 'Ana Ruiz',
            actualizado_en: '2026-12-04T20:20:00-04:00',
          };
        });
      }

      return {
        periodo_id: 1,
        grado_id: 10,
        grado_nombre: '1er Año A',
        lapso_id: 7,
        lapso_nombre: '1er Lapso',
        puede_editar: true,
        resumen: construirResumen(),
        observaciones: observacionesEstado,
      };
    }

    return undefined;
  });

  await page.goto('/portal-docente/observaciones-boletin');
  await expect(page.getByText('Ana Álvarez')).toBeVisible();
  await expect(page.getByText('Bruno Bello')).toBeVisible();
  await sinScrollHorizontal(page);

  // Editar ambos estudiantes en la misma pantalla
  await page.getByLabel(/Ana Álvarez/i).fill('Excelente desempeño en el lapso.');
  await page.getByLabel(/Bruno Bello/i).fill('Participa activamente en clase.');

  // Primer guardado dispara conflicto 409
  const btnBorrador = page.getByRole('button', { name: 'Guardar borrador' });
  await btnBorrador.scrollIntoViewIfNeeded();
  await alAlcance(page, btnBorrador);
  await btnBorrador.click();

  await expect(page.getByText('Texto guardado por Luis Soto.')).toBeVisible();
  await sinScrollHorizontal(page);

  // Resolver conflicto manteniendo texto propio sobre nueva versión
  await page.getByRole('button', { name: /Mantener mi texto sobre la nueva versión/i }).click();
  // Limpiar toasts apilados antes de la siguiente acción en pantallas compactas
  await page.locator('.Toastify__toast').evaluateAll((els) => els.forEach((el) => el.click()));

  // Guardar borrador nuevamente (ahora 200)
  await btnBorrador.scrollIntoViewIfNeeded();
  await btnBorrador.click();
  const toastGuardado = page.getByText(/Borrador guardado correctamente/i);
  await expect(toastGuardado).toBeVisible();
  await page.locator('.Toastify__toast').evaluateAll((els) => els.forEach((el) => el.click()));
  await expect(page.locator('.Toastify__toast')).toHaveCount(0);

  // Marcar conjunto como listo (usa Modal.jsx)
  const btnListo = page.getByRole('button', { name: /Marcar conjunto como listo/i });
  await btnListo.scrollIntoViewIfNeeded();
  await alAlcance(page, btnListo);
  await btnListo.click();

  const btnConfirmar = page.getByRole('button', { name: /Confirmar y marcar listas/i });
  await alAlcance(page, btnConfirmar);
  await btnConfirmar.click();
  await expect(page.getByText(/Todas las observaciones fueron marcadas como listas/i)).toBeVisible();

  await sinScrollHorizontal(page);
  const erroresInesperados = errores.filter((e) => !e.includes('409 (Conflict)'));
  expect(erroresInesperados).toEqual([]);
});

test('Fase 2: administración autoriza y revoca excepción N/E desde checklist en los 4 viewports', async ({ page }) => {
  let excepcionesEstado = [];
  let faltantesNotas = [
    {
      alumno_id: 2,
      alumno_nombre: 'Bruno Bello',
      materia_id: 41,
      materia_nombre: 'Matemática',
      estado_calificacion: 'sin_datos',
    },
  ];

  const errores = await simularApi(page, 'coordinador', (ruta, req) => {
    if (ruta.startsWith('academico/periodos-escolares/')) return [PERIODO];
    if (ruta.startsWith('academico/secciones/')) return GRADOS;
    if (ruta.startsWith('academico/lapsos/')) return LAPSOS;
    if (ruta.startsWith('academico/docentes/')) return DOCENTES;
    if (ruta.startsWith('academico/boletines/configuracion/')) {
      return {
        id: 1,
        persistida: true,
        sede_id: 1,
        nivel: 'media_general',
        titulo_encabezado: 'BOLETÍN',
        subtitulo_encabezado: 'Media General',
        pie_pagina: '',
        firmante: { cargo: 'Director(a)', nombres: '', apellidos: '', cedula: '' },
        indicadores: { mostrar_inasistencias: true, mostrar_retardos: false, mostrar_observaciones: true, mostrar_posicion_seccion: true, mostrar_promedio_seccion: true },
        actualizado_en: '2026-12-04T20:00:00-04:00',
      };
    }
    if (ruta.startsWith('academico/boletines/orden-materias/')) {
      return {
        periodo_id: 1,
        grado_id: 10,
        grado_nombre: '1er Año A',
        materias: [
          { materia_id: 41, codigo: 'MAT-1A', nombre: 'Matemática', tipo_evaluacion: 'numerica', cuenta_para_promedio: true, orden: 1, visible: true, configurada: true },
        ],
      };
    }
    if (ruta.startsWith('academico/boletines/checklist/')) {
      return {
        periodo_id: 1,
        grado_id: 10,
        grado_nombre: '1er Año A',
        lapso_id: 7,
        lapso_nombre: '1er Lapso',
        listo_para_boletin: faltantesNotas.length === 0,
        notas: {
          total_requeridas: 2,
          completas: 1,
          con_excepcion_ne: excepcionesEstado.filter((e) => e.activa).length,
          faltantes_count: faltantesNotas.length,
          faltantes: faltantesNotas,
        },
        observaciones: {
          total_estudiantes: 2,
          listas: 2,
          en_borrador: 0,
          faltantes_count: 0,
          faltantes: [],
        },
        excepciones_activas_count: excepcionesEstado.filter((e) => e.activa).length,
      };
    }
    if (ruta.startsWith('academico/boletines/excepciones-ne/')) {
      if (req.method() === 'POST') {
        const body = req.postDataJSON();
        const nueva = {
          id: 55,
          alcance: body.alumno_id ? 'estudiante' : 'seccion',
          materia_id: body.materia_id,
          materia_nombre: 'Matemática',
          alumno_id: body.alumno_id,
          alumno_nombre: body.alumno_id ? 'Bruno Bello' : null,
          motivo: body.motivo,
          activa: true,
          autorizado_por_nombre: 'Coordinador Prueba',
          autorizado_en: '2026-12-04T20:30:00-04:00',
          revocado_por_nombre: null,
          revocado_en: null,
          motivo_revocacion: '',
        };
        excepcionesEstado = [nueva];
        faltantesNotas = [];
        return { __respuestaHttp: true, status: 201, body: nueva };
      }
      if (req.method() === 'DELETE') {
        excepcionesEstado = [];
        faltantesNotas = [
          {
            alumno_id: 2,
            alumno_nombre: 'Bruno Bello',
            materia_id: 41,
            materia_nombre: 'Matemática',
            estado_calificacion: 'sin_datos',
          },
        ];
        return { id: 55, activa: false };
      }
      return { periodo_id: 1, grado_id: 10, lapso_id: 7, excepciones: excepcionesEstado };
    }
    return undefined;
  });

  await page.goto('/boletines/configuracion');
  await page.getByRole('tab', { name: 'Excepciones N/E' }).click();
  await expect(page.getByText('Bruno Bello')).toBeVisible();
  await sinScrollHorizontal(page);

  // Abrir ModalExcepcionNE desde el faltante
  const btnAutorizar = page.getByRole('button', { name: /Autorizar N\/E/i }).first();
  await btnAutorizar.scrollIntoViewIfNeeded();
  await btnAutorizar.click();

  const dialogoNE = page.getByRole('dialog');
  await expect(dialogoNE.getByText(/no se convierte en cero/i)).toBeVisible();
  await dialogoNE.getByLabel(/Motivo de la autorización/i).fill('Reposo médico justificado por constancia.');
  const btnConfirmarNE = dialogoNE.getByRole('button', { name: 'Autorizar N/E' });
  await alAlcance(page, btnConfirmarNE);
  await btnConfirmarNE.click();

  const toastNE = page.getByText(/Excepción N\/E autorizada/i);
  await expect(toastNE).toBeVisible();
  await toastNE.click();
  await expect(page.getByText('Reposo médico justificado por constancia.')).toBeVisible();

  // Revocar excepción N/E
  const btnRevocar = page.getByRole('button', { name: /Revocar/i }).first();
  await btnRevocar.scrollIntoViewIfNeeded();
  await btnRevocar.click();
  const dialogoRevocar = page.getByRole('dialog');
  const btnConfirmarRevocar = dialogoRevocar.getByRole('button', { name: /Revocar excepción|Confirmar/i });
  await alAlcance(page, btnConfirmarRevocar);
  await btnConfirmarRevocar.click();
  await expect(page.getByText(/Excepción N\/E revocada/i)).toBeVisible();

  await sinScrollHorizontal(page);
  expect(errores).toEqual([]);
});
