import { test, expect } from '@playwright/test';
import { simularApi, sinScrollHorizontal } from './ayudas';

test('F5 Colaboración en dos contextos: coordinador y docente, permisos negativos y aprobación coherente', async ({ browser }) => {
  // Estado compartido en memoria del mock backend entre ambos contextos independientes
  const estadoServidor = {
    propuestas: [],
    notaAjustadaMat: '9.00',
    diferenciaMat: '0.00',
    promedioAjustado: '9.00',
    versionEstudiante: 1,
    secuencia: 1,
  };

  const councilObj = {
    id: 60,
    sede: 1,
    grado_nombre: '5to Año B',
    lapso_nombre: '1er Lapso',
    estado: 'en_sesion',
    version: 2,
    configuracion_efectiva: {
      version: 1,
      escala_minima: '0.00',
      escala_maxima: '20.00',
      umbral_aprobatorio: '10.00',
      max_ajuste_por_materia: '2.00',
      semaforo_habilitado: true,
    },
    sesion_activa: { id: 1, numero: 1, estado: 'abierta', modo_proyeccion: false, version: 1 },
  };

  const construirHandler = (esDocente) => (ruta, req) => {
    if (ruta === 'academico/periodos-escolares/') return [{ id: 10, nombre: '2025-2026', sede: 1, estado: 'activo' }];
    if (ruta === 'academico/secciones/') return [{ id: 20, nombre: '5to Año B' }];
    if (ruta === 'academico/lapsos/') return [{ id: 30, nombre: '1er Lapso', periodo_escolar: '2025-2026' }];
    if (ruta === 'consejo-evaluacion/configuraciones/') return [{ id: 1, nombre: 'Política', version: 1, sede: 1 }];
    if (ruta === 'consejo-evaluacion/consejos/') return [councilObj];
    if (ruta === 'consejo-evaluacion/consejos/60/preparacion/') {
      return {
        listo_para_iniciar: true,
        puede_override: false,
        bloqueos: [],
        resumen: { total_estudiantes: 1, total_materias: 2, aprobados: 0, reprobados: 1, notas_faltantes: 0, materias_incompletas: 0, inconsistencias: 0 },
        materias_incompletas: [],
        estudiantes_preview: [],
      };
    }
    if (ruta === 'consejo-evaluacion/consejos/60/matriz/') {
      return {
        council: councilObj,
        materias: [
          { id: 101, nombre: 'Matemática', codigo: 'MAT', tipo_evaluacion: 'numerica', docente_nombre: 'Prof. Mat', puede_editar: true },
          // Física NO autorizada para el docente de Matemática
          { id: 102, nombre: 'Física', codigo: 'FIS', tipo_evaluacion: 'numerica', docente_nombre: 'Prof. Fis', puede_editar: !esDocente },
        ],
        estudiantes: [{
          id: 301,
          alumno_id: 1,
          alumno_nombre: 'Méndez, Lucas',
          alumno_cedula: 'CE-F5',
          orden: 1,
          estado: estadoServidor.propuestas.some((p) => p.estado === 'propuesta') ? 'pendiente_aprobacion' : 'en_discusion',
          promedio_original: '9.00',
          promedio_ajustado: estadoServidor.promedioAjustado,
          materias_reprobadas_original: 2,
          materias_reprobadas_ajustado: estadoServidor.notaAjustadaMat === '10.00' ? 1 : 2,
          asistencia_porcentaje: '95.00',
          version: estadoServidor.versionEstudiante,
          celdas: {
            '101': { snapshot_id: 11, materia_id: 101, nota_original: '9.00', nota_ajustada: estadoServidor.notaAjustadaMat, diferencia: estadoServidor.diferenciaMat, bloqueada_por_docente: false },
            '102': { snapshot_id: 12, materia_id: 102, nota_original: '9.00', nota_ajustada: '9.00', diferencia: '0.00', bloqueada_por_docente: false },
          },
        }],
        progreso: { total: 1, pendiente: 0, en_discusion: 1, pendiente_aprobacion: 0, revisado_sin_cambios: 0, revisado_con_ajustes: 0, revisados_total: 0, porcentaje_revisados: 0 },
      };
    }
    if (ruta === 'consejo-evaluacion/consejos/60/propuestas/' && req.method() === 'GET') {
      return estadoServidor.propuestas.filter((p) => p.estado === 'propuesta');
    }
    if (ruta === 'consejo-evaluacion/consejos/60/propuestas/' && req.method() === 'POST') {
      const body = req.postDataJSON();
      const nueva = {
        id: 901,
        materia_nombre: 'Matemática',
        nota_original: '9.00',
        nota_propuesta: String(body.nota_propuesta),
        diferencia: '+1.00',
        fundamento_academico: body.fundamento_academico,
        estado: 'propuesta',
        propuesto_por_nombre: 'Coordinador',
      };
      estadoServidor.propuestas.push(nueva);
      estadoServidor.versionEstudiante += 1;
      estadoServidor.secuencia += 1;
      return { proposal: nueva, student: { id: 301, estado: 'pendiente_aprobacion', version: estadoServidor.versionEstudiante } };
    }
    if (ruta === 'consejo-evaluacion/consejos/60/propuestas/901/decidir/' && req.method() === 'POST') {
      estadoServidor.propuestas[0].estado = 'aprobada';
      estadoServidor.notaAjustadaMat = '10.00';
      estadoServidor.diferenciaMat = '1.00';
      estadoServidor.promedioAjustado = '9.50';
      estadoServidor.versionEstudiante += 1;
      estadoServidor.secuencia += 1;
      return {
        proposal: estadoServidor.propuestas[0],
        approval: { id: 1, decision: 'aprobada' },
        adjustment: { id: 1, nota_ajustada: '10.00' },
        student: { id: 301, estado: 'revisado_con_ajustes', promedio_ajustado: '9.50', version: estadoServidor.versionEstudiante },
      };
    }
    if (ruta === 'consejo-evaluacion/consejos/60/eventos/') {
      return {
        council_id: 60,
        council_version: 2,
        ultima_secuencia: estadoServidor.secuencia,
        eventos: [{ id: estadoServidor.secuencia, secuencia: estadoServidor.secuencia, accion: 'sync' }],
      };
    }
    if (ruta === 'secretaria/configuracion/') return { nombre_colegio: 'Colegio Demo', color_primario: '#0fa3b1' };
    return undefined;
  };

  const ctxCoord = await browser.newContext();
  const ctxDocente = await browser.newContext();
  const pageCoord = await ctxCoord.newPage();
  const pageDocente = await ctxDocente.newPage();

  const errCoord = await simularApi(pageCoord, 'coordinador', construirHandler(false));
  const errDoc = await simularApi(pageDocente, 'docente', construirHandler(true));

  await pageCoord.goto('/consejo-evaluacion');
  await pageDocente.goto('/portal-docente/consejo-evaluacion');

  await expect(pageCoord.getByTestId('matriz-consejo-container')).toBeVisible();
  await expect(pageDocente.getByTestId('matriz-consejo-container')).toBeVisible();
  await sinScrollHorizontal(pageCoord);
  await sinScrollHorizontal(pageDocente);

  // Permiso negativo en vista docente: Física es solo lectura (sin input editable)
  await expect(pageDocente.getByLabel('Nota ajustada de Méndez, Lucas en Matemática')).toBeVisible();
  await expect(pageDocente.getByLabel('Nota ajustada de Méndez, Lucas en Física')).toHaveCount(0);

  // Coordinador propone ajuste de 9.00 -> 10.00 en Matemática con fundamento
  await pageCoord.getByLabel('Nota ajustada de Méndez, Lucas en Matemática').fill('10.00');
  await pageCoord.getByRole('button', { name: /Proponer ajustes \(1\)/i }).click();
  await pageCoord.getByLabel('Fundamento académico obligatorio').fill('Evidencia de recuperación oral');
  await pageCoord.getByRole('button', { name: 'Confirmar propuesta' }).click();
  await expect(pageCoord.getByTestId('panel-propuestas-pendientes')).toBeVisible();

  // Docente recarga/actualiza y aprueba la propuesta de su materia
  await pageDocente.getByRole('button', { name: /Actualizar/i }).click();
  await expect(pageDocente.getByTestId('panel-propuestas-pendientes')).toBeVisible();
  await pageDocente.getByRole('button', { name: 'Aprobar' }).click();

  // Ambos contextos reflejan la nota ajustada 10.00 y promedio 9.50
  await expect(pageDocente.getByLabel('Nota ajustada de Méndez, Lucas en Matemática')).toHaveValue('10.00');
  await pageCoord.getByRole('button', { name: /Actualizar/i }).click();
  await expect(pageCoord.getByLabel('Nota ajustada de Méndez, Lucas en Matemática')).toHaveValue('10.00');

  expect(errCoord).toEqual([]);
  expect(errDoc).toEqual([]);

  await ctxCoord.close();
  await ctxDocente.close();
});
