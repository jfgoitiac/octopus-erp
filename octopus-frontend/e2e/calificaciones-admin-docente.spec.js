import { test, expect } from '@playwright/test';
import { simularApi, sinScrollHorizontal } from './ayudas';

const PERIODO = { id: 1, nombre: '2026-2027', activo: true, sede: 1 };
const SECCION = { id: 5, nombre: '3er año A', codigo: '3A', periodo: 1 };
const MATERIA = {
  id: 12,
  nombre: 'Matemática',
  grado_seccion: '3er año A',
  tipo_evaluacion: 'numerica',
  docente: { id: 8, nombre: 'Ana Pérez' },
  seccion: { id: 5, nombre: '3er año A' },
  sede_id: 1,
};
const LAPSO = {
  id: 4,
  nombre: '1er Lapso',
  periodo_escolar: '2026-2027',
  activo: true,
};
const ESTRUCTURA_PLAN = {
  tipo: 'plan',
  plan_id: 10,
  plan_version: 1,
  bloques: [
    {
      id: 1,
      nombre: 'Contenido',
      total_puntos: 20,
      modo: 'puntos',
      orden: 1,
      items: [
        { id: 101, nombre: 'Examen 1', valor_maximo: 10, orden: 1 },
        { id: 102, nombre: 'Examen 2', valor_maximo: 10, orden: 2 },
      ],
    },
  ],
};

function crearEstadoInicial() {
  return {
    version: 1,
    valores: { '101': '8.00', '102': '' },
    intervenciones: [],
  };
}

function respuestaCalificaciones(estado, { requiereMotivo, origen }) {
  const v1 = estado.valores['101'] ? Number(estado.valores['101']) : null;
  const v2 = estado.valores['102'] ? Number(estado.valores['102']) : null;
  const suma = (v1 || 0) + (v2 || 0);
  const evaluados = (v1 != null ? 1 : 0) + (v2 != null ? 1 : 0);
  const ultima = estado.intervenciones[0] || null;

  return {
    motor_activo: 'plan',
    version: estado.version,
    estructura: ESTRUCTURA_PLAN,
    ultima_intervencion: ultima,
    contexto: {
      materia: MATERIA,
      lapso: LAPSO,
      motor_activo: 'plan',
      puede_consultar: true,
      puede_editar: true,
      puede_editar_plan: !requiereMotivo,
      requiere_motivo_asistencia: requiereMotivo,
      origen_sugerido: origen,
      estructura: ESTRUCTURA_PLAN,
      version: estado.version,
      inconsistencias: [],
      ultima_intervencion: ultima,
    },
    alumnos: [
      {
        alumno_id: 30,
        alumno_nombre: 'Sofía Alumna',
        valores: { ...estado.valores },
        observaciones: '',
        resultado: {
          estado: evaluados === 2 ? 'completo' : evaluados === 1 ? 'en_progreso' : 'sin_datos',
          valor_provisional: evaluados > 0 ? suma.toFixed(2) : null,
          definitiva: null,
          aprobado: null,
          progreso: { evaluados, esperados: 2, porcentaje: evaluados * 50 },
        },
      },
    ],
  };
}

test('flujo cruzado docente -> secretaría con motivo -> docente ve cambio e historial', async ({ page, browser }, testInfo) => {
  const estado = crearEstadoInicial();

  // 1. Docente entra a su materia y guarda una nota sin modal de asistencia
  let errores = await simularApi(page, 'docente', (ruta, req) => {
    const metodo = req.method();
    if (ruta === 'academico/materias/12/') return MATERIA;
    if (ruta.startsWith('academico/lapsos')) return [LAPSO];
    if (ruta.startsWith('academico/docente/comparacion-materia')) return {};
    if (ruta.startsWith('academico/calificaciones/historial')) {
      return {
        materia_id: 12,
        lapso_id: 4,
        motor_activo: 'plan',
        intervenciones: estado.intervenciones,
        cambios: [],
      };
    }
    if (ruta.startsWith('academico/calificaciones/') && metodo === 'GET') {
      return respuestaCalificaciones(estado, { requiereMotivo: false, origen: 'portal_docente' });
    }
    if (ruta.startsWith('academico/calificaciones/') && metodo === 'POST') {
      const cuerpo = req.postDataJSON();
      (cuerpo?.cambios || []).forEach((c) => {
        estado.valores[String(c.item_id)] = Number(c.valor_numerico).toFixed(2);
      });
      estado.version += 1;
      estado.intervenciones.unshift({
        id: estado.intervenciones.length + 1,
        actor: { id: 8, nombre: 'Ana Pérez', rol: 'docente', rol_label: 'Docente' },
        docente_responsable: { id: 8, nombre: 'Ana Pérez', rol: 'docente', rol_label: 'Docente' },
        motor: 'plan',
        origen: 'portal_docente',
        motivo: '',
        cantidad_cambios: (cuerpo?.cambios || []).length,
        creado_en: '2026-12-08T10:00:00Z',
        es_asistencia: false,
        descripcion_asistencia: 'Cargado por Ana Pérez',
      });
      return respuestaCalificaciones(estado, { requiereMotivo: false, origen: 'portal_docente' });
    }
    return undefined;
  });

  await page.goto('/portal-docente/materias/12?tab=notas');
  await page.getByLabel(/Lapso/i).selectOption('4');
  const inputDocente = page.getByLabel('Examen 2 (Contenido) de Sofía Alumna');
  await expect(inputDocente).toBeVisible();
  await inputDocente.fill('7');
  await page.locator('button:visible', { hasText: /Guardar calificaciones/i }).first().click();
  await expect(page.getByText('15.00')).toBeVisible();
  expect(errores).toEqual([]);

  // 2. Secretaría inicia sesión en un contexto limpio, entra a /notas y corrige con motivo
  const contextSec = await browser.newContext({
    viewport: testInfo.project.use.viewport,
    baseURL: testInfo.project.use.baseURL,
  });
  const pageSec = await contextSec.newPage();
  try {
    errores = await simularApi(pageSec, 'secretaria', (ruta, req) => {
      const metodo = req.method();
      if (ruta.startsWith('academico/periodos-escolares')) return [PERIODO];
      if (ruta.startsWith('academico/secciones')) return [SECCION];
      if (ruta.startsWith('academico/materias')) return [MATERIA];
      if (ruta.startsWith('academico/lapsos')) return [LAPSO];
      if (ruta.startsWith('academico/calificaciones/historial')) {
        return {
          materia_id: 12,
          lapso_id: 4,
          motor_activo: 'plan',
          intervenciones: estado.intervenciones,
          cambios: [],
        };
      }
      if (ruta.startsWith('academico/calificaciones/') && metodo === 'GET') {
        return respuestaCalificaciones(estado, { requiereMotivo: true, origen: 'panel_administrativo' });
      }
      if (ruta.startsWith('academico/calificaciones/') && metodo === 'POST') {
        const cuerpo = req.postDataJSON();
        (cuerpo?.cambios || []).forEach((c) => {
          estado.valores[String(c.item_id)] = Number(c.valor_numerico).toFixed(2);
        });
        estado.version += 1;
        estado.intervenciones.unshift({
          id: estado.intervenciones.length + 1,
          actor: { id: 21, nombre: 'María Secretaria', rol: 'secretaria', rol_label: 'Secretaría' },
          docente_responsable: { id: 8, nombre: 'Ana Pérez', rol: 'docente', rol_label: 'Docente' },
          motor: 'plan',
          origen: 'panel_administrativo',
          motivo: cuerpo?.motivo_asistencia || '',
          cantidad_cambios: (cuerpo?.cambios || []).length,
          creado_en: '2026-12-08T11:00:00Z',
          es_asistencia: true,
          descripcion_asistencia: 'Cargado por Secretaría (María Secretaria) en apoyo a Ana Pérez',
        });
        return respuestaCalificaciones(estado, { requiereMotivo: true, origen: 'panel_administrativo' });
      }
      return undefined;
    });

    await pageSec.goto('/notas');
    const selects = pageSec.locator('select');
    await expect(selects.nth(1)).toBeVisible();
    await selects.nth(1).selectOption('5');
    await expect(selects.nth(2)).toBeEnabled();
    await selects.nth(2).selectOption('12');
    await selects.nth(3).selectOption('4');

    await expect(pageSec.getByText('Ana Pérez').first()).toBeVisible();
    const inputAdmin = pageSec.getByLabel('Examen 2 (Contenido) de Sofía Alumna');
    await expect(inputAdmin).toHaveValue('7.00');
    await inputAdmin.fill('9');
    await pageSec.locator('button:visible', { hasText: /Guardar calificaciones/i }).first().click();

    await expect(pageSec.getByText(/Motivo de asistencia administrativa/i)).toBeVisible();
    await pageSec.getByLabel(/Motivo del cambio/i).fill('Carga asistida solicitada por el docente');
    await pageSec.getByRole('button', { name: /Confirmar y guardar/i }).click();

    await expect(pageSec.getByText('17.00')).toBeVisible();
    await expect(pageSec.getByText(/Cargado por Secretaría \(María Secretaria\) en apoyo a Ana Pérez/i)).toBeVisible();
    await sinScrollHorizontal(pageSec);
    expect(errores).toEqual([]);
  } finally {
    await contextSec.close();
  }
});

test('workspace sin scroll horizontal en la resolución del proyecto', async ({ page }) => {
  const estado = crearEstadoInicial();
  const errores = await simularApi(page, 'docente', (ruta) => {
    if (ruta === 'academico/materias/12/') return MATERIA;
    if (ruta.startsWith('academico/lapsos')) return [LAPSO];
    if (ruta.startsWith('academico/docente/comparacion-materia')) return {};
    if (ruta.startsWith('academico/calificaciones/')) {
      return respuestaCalificaciones(estado, { requiereMotivo: false, origen: 'portal_docente' });
    }
    return undefined;
  });

  await page.goto('/portal-docente/materias/12?tab=notas');
  await page.getByLabel(/Lapso/i).selectOption('4');
  await expect(page.getByLabel('Examen 1 (Contenido) de Sofía Alumna')).toBeVisible();
  await sinScrollHorizontal(page);
  expect(errores).toEqual([]);
});
