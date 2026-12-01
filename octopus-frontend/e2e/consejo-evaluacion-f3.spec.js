import { test, expect } from '@playwright/test';
import { simularApi, sinScrollHorizontal } from './ayudas';

const CONSEJO_MOCK = {
  id: 50,
  sede: 1,
  sede_nombre: 'Sede Norte',
  periodo: 10,
  periodo_nombre: '2025-2026',
  grado: 20,
  grado_nombre: '5to Año A',
  lapso: 30,
  lapso_nombre: '1er Lapso',
  estado: 'en_sesion',
  version: 3,
  configuracion_efectiva: {
    version: 1,
    escala_minima: '0.00',
    escala_maxima: '20.00',
    umbral_aprobatorio: '10.00',
    max_ajuste_por_materia: '2.00',
    semaforo_habilitado: true,
    semaforo_umbrales: { riesgo_max: '9.99', alerta_max: '13.99' },
  },
  sesion_activa: { id: 1, numero: 1, estado: 'abierta', modo_proyeccion: false, estudiante_activo: null, version: 1 },
};

const MATRIZ_MOCK = {
  council: CONSEJO_MOCK,
  materias: [
    { id: 101, nombre: 'Matemática', codigo: 'MAT-5A', tipo_evaluacion: 'numerica', docente_nombre: 'Prof. Díaz', puede_editar: true },
    { id: 102, nombre: 'Física', codigo: 'FIS-5A', tipo_evaluacion: 'numerica', docente_nombre: 'Prof. Lara', puede_editar: true },
  ],
  estudiantes: [
    {
      id: 201,
      alumno_id: 1,
      alumno_nombre: 'Alvarez, Carlos',
      alumno_cedula: 'CE-001',
      orden: 1,
      estado: 'en_discusion',
      promedio_original: '9.00',
      promedio_ajustado: '9.00',
      materias_reprobadas_original: 1,
      materias_reprobadas_ajustado: 1,
      asistencia_porcentaje: '92.00',
      observacion_consejo: '',
      version: 1,
      celdas: {
        '101': { snapshot_id: 1, materia_id: 101, nota_original: '8.50', nota_ajustada: '8.50', diferencia: '0.00', bloqueada_por_docente: false },
        '102': { snapshot_id: 2, materia_id: 102, nota_original: '9.50', nota_ajustada: '9.50', diferencia: '0.00', bloqueada_por_docente: false },
      },
    },
    {
      id: 202,
      alumno_id: 2,
      alumno_nombre: 'Pérez, Ana',
      alumno_cedula: 'CE-002',
      orden: 2,
      estado: 'pendiente',
      promedio_original: '16.00',
      promedio_ajustado: '16.00',
      materias_reprobadas_original: 0,
      materias_reprobadas_ajustado: 0,
      asistencia_porcentaje: '98.00',
      observacion_consejo: '',
      version: 1,
      celdas: {
        '101': { snapshot_id: 3, materia_id: 101, nota_original: '16.00', nota_ajustada: '16.00', diferencia: '0.00', bloqueada_por_docente: false },
        '102': { snapshot_id: 4, materia_id: 102, nota_original: '16.00', nota_ajustada: '16.00', diferencia: '0.00', bloqueada_por_docente: false },
      },
    },
  ],
  progreso: {
    total: 2,
    pendiente: 1,
    en_discusion: 1,
    pendiente_aprobacion: 0,
    revisado_sin_cambios: 0,
    revisado_con_ajustes: 0,
    revisados_total: 0,
    porcentaje_revisados: 0,
  },
};

const FICHA_MOCK = {
  council_student_id: 201,
  estado: 'en_discusion',
  version: 1,
  observacion_consejo: '',
  promedio_original: '9.00',
  promedio_ajustado: '9.00',
  asistencia_lapso_porcentaje: '92.00',
  materias_reprobadas: [{ materia_id: 101, materia_nombre: 'Matemática', nota_original: '8.50', nota_ajustada: '8.50' }],
  historial_academico: {
    por_lapso: [{ lapso_id: 30, lapso: '1er Lapso', promedio_general: 9.0, por_materia: [{}, {}] }],
  },
  propuestas: [],
};

test('F3 Matriz interactiva: teclado, edición/undo, filtros, semáforo, ficha, proyección y sin desborde horizontal', async ({ page }) => {
  const errores = await simularApi(page, 'coordinador', (ruta, req) => {
    if (ruta === 'academico/periodos-escolares/') return [{ id: 10, nombre: '2025-2026', sede: 1, estado: 'activo' }];
    if (ruta === 'academico/secciones/') return [{ id: 20, nombre: '5to Año A' }];
    if (ruta === 'academico/lapsos/') return [{ id: 30, nombre: '1er Lapso', periodo_escolar: '2025-2026' }];
    if (ruta === 'consejo-evaluacion/configuraciones/') return [{ id: 1, nombre: 'Política 2025-2026', version: 1, sede: 1 }];
    if (ruta === 'consejo-evaluacion/consejos/') return [CONSEJO_MOCK];
    if (ruta === 'consejo-evaluacion/consejos/50/preparacion/') {
      return {
        listo_para_iniciar: true,
        puede_override: false,
        bloqueos: [],
        resumen: { total_estudiantes: 2, total_materias: 2, aprobados: 1, reprobados: 1, notas_faltantes: 0, materias_incompletas: 0, inconsistencias: 0 },
        materias_incompletas: [],
        estudiantes_preview: [],
      };
    }
    if (ruta === 'consejo-evaluacion/consejos/50/matriz/') return MATRIZ_MOCK;
    if (ruta === 'consejo-evaluacion/consejos/50/estudiantes/201/ficha/') return FICHA_MOCK;
    if (ruta === 'consejo-evaluacion/consejos/50/sesion/' && req.method() === 'PATCH') {
      return { id: 1, numero: 1, estado: 'abierta', modo_proyeccion: true, version: 2 };
    }
    if (ruta === 'secretaria/configuracion/') return { nombre_colegio: 'Colegio Demo', color_primario: '#0fa3b1' };
    return undefined;
  });

  await page.goto('/consejo-evaluacion');
  await expect(page.getByTestId('matriz-consejo-container')).toBeVisible();
  await sinScrollHorizontal(page);

  // Navegación por teclado + edición rápida + deshacer
  const celdaMatCarlos = page.getByLabel('Nota ajustada de Alvarez, Carlos en Matemática');
  const celdaFisCarlos = page.getByLabel('Nota ajustada de Alvarez, Carlos en Física');
  const celdaMatAna = page.getByLabel('Nota ajustada de Pérez, Ana en Matemática');

  await celdaMatCarlos.focus();
  await page.keyboard.press('ArrowRight');
  await expect(celdaFisCarlos).toBeFocused();
  await page.keyboard.press('ArrowLeft');
  await expect(celdaMatCarlos).toBeFocused();
  await page.keyboard.press('ArrowDown');
  await expect(celdaMatAna).toBeFocused();

  await celdaMatCarlos.fill('10.00');
  await expect(page.getByTestId('estado-guardado-badge')).toContainText('Borrador local');
  await page.getByRole('button', { name: /Deshacer \(1\)/i }).click();
  await expect(celdaMatCarlos).toHaveValue('8.50');
  await expect(page.getByTestId('estado-guardado-badge')).toContainText('Sincronizado');

  // Semáforo on/off y filtro de búsqueda
  const btnSemaforo = page.getByRole('button', { name: /Semáforo:/i });
  await btnSemaforo.click();
  await expect(btnSemaforo).toContainText('Oculto');

  await page.getByLabel('Buscar estudiante').fill('Pérez');
  await expect(page.getByText('Pérez, Ana')).toBeVisible();
  await expect(page.getByText('Alvarez, Carlos')).toBeHidden();
  await page.getByLabel('Buscar estudiante').fill('');

  // Ficha académica lateral
  await page.getByLabel('Abrir ficha académica de Alvarez, Carlos').click();
  await expect(page.getByText('Ficha académica — Alvarez, Carlos')).toBeVisible();
  await expect(page.getByText('Comparación entre lapsos')).toBeVisible();
  await page.getByRole('button', { name: 'Cerrar ficha' }).click();

  // Modo proyección solo lectura
  await page.getByRole('button', { name: /Modo proyección/i }).click();
  await expect(page.getByRole('button', { name: /Salir de proyección/i })).toBeVisible();
  await expect(page.getByLabel('Buscar estudiante')).toBeHidden();
  await sinScrollHorizontal(page);

  expect(errores).toEqual([]);
});
