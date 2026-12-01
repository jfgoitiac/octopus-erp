import { test, expect } from '@playwright/test';
import { simularApi } from './ayudas';

test('F6 Continuidad offline-first: reload real offline (AUD-04), conflicto de versión con resolución explícita (AUD-05) y sync sin duplicados', async ({ page }) => {
  let apiCaida = false;
  let devolverConflictoUnaVez = true;
  let syncCalls = 0;
  const clavesRecibidas = new Set();

  const councilObj = {
    id: 70,
    sede: 9, // Sede != 0 y != 1 para verificar eliminación de fallback hardcodeado (AUD-05)
    grado_nombre: '1er Año A',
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

  await simularApi(page, 'coordinador', (ruta, req) => {
    if (ruta === 'secretaria/configuracion/') return { nombre_colegio: 'Colegio Demo', color_primario: '#0fa3b1' };
    if (apiCaida) return undefined; // Simulación de caída de API controlada más abajo
    if (ruta === 'academico/periodos-escolares/') return [{ id: 10, nombre: '2025-2026', sede: 9, estado: 'activo' }];
    if (ruta === 'academico/secciones/') return [{ id: 20, nombre: '1er Año A' }];
    if (ruta === 'academico/lapsos/') return [{ id: 30, nombre: '1er Lapso', periodo_escolar: '2025-2026' }];
    if (ruta === 'consejo-evaluacion/configuraciones/') return [{ id: 1, nombre: 'Política', version: 1, sede: 9 }];
    if (ruta === 'consejo-evaluacion/consejos/') return [councilObj];
    if (ruta === 'consejo-evaluacion/consejos/70/preparacion/') {
      return {
        listo_para_iniciar: true, puede_override: false, bloqueos: [],
        resumen: { total_estudiantes: 1, total_materias: 1, aprobados: 0, reprobados: 1, notas_faltantes: 0, materias_incompletas: 0, inconsistencias: 0 },
        materias_incompletas: [], estudiantes_preview: [],
      };
    }
    if (ruta === 'consejo-evaluacion/consejos/70/matriz/') {
      return {
        council: councilObj,
        materias: [{ id: 101, nombre: 'Castellano', codigo: 'CAS', tipo_evaluacion: 'numerica', docente_nombre: 'Prof. Vega', puede_editar: true }],
        estudiantes: [{
          id: 401, alumno_id: 1, alumno_nombre: 'Vega, Mateo', alumno_cedula: 'CE-F6',
          orden: 1, estado: 'en_discusion', promedio_original: '9.00', promedio_ajustado: '9.00',
          materias_reprobadas_original: 1, materias_reprobadas_ajustado: 1, asistencia_porcentaje: '96.00', version: devolverConflictoUnaVez ? 1 : 2,
          celdas: {
            '101': { snapshot_id: 21, materia_id: 101, nota_original: '9.00', nota_ajustada: '9.00', diferencia: '0.00', bloqueada_por_docente: false },
          },
        }],
        progreso: { total: 1, pendiente: 0, en_discusion: 1, pendiente_aprobacion: 0, revisado_sin_cambios: 0, revisado_con_ajustes: 0, revisados_total: 0, porcentaje_revisados: 0 },
      };
    }
    if (ruta === 'consejo-evaluacion/consejos/70/sync/' && req.method() === 'POST') {
      syncCalls += 1;
      const body = req.postDataJSON();
      return {
        council_id: 70,
        resultados: (body.operaciones || []).map((op) => {
          if (devolverConflictoUnaVez) {
            devolverConflictoUnaVez = false;
            return {
              idempotency_key: op.idempotency_key,
              estado: 'conflicto',
              codigo: 'VERSION_CONFLICT',
              detalle: 'El estudiante fue modificado por otro usuario.',
            };
          }
          const yaExiste = clavesRecibidas.has(op.idempotency_key);
          clavesRecibidas.add(op.idempotency_key);
          return {
            idempotency_key: op.idempotency_key,
            estado: yaExiste ? 'duplicado' : 'sincronizado',
            codigo: 'OK',
          };
        }),
      };
    }
    return undefined;
  });

  // Interceptor adicional para simular fallo real de red en API durante reload offline (AUD-04)
  await page.route('**/mock-api/api/consejo-evaluacion/**', (route) => {
    if (apiCaida) return route.abort('internetdisconnected');
    return route.fallback();
  });

  // 1. Cargar matriz online (guarda índice de consejos y snapshot en IndexedDB con sede=9)
  await page.goto('/consejo-evaluacion');
  await expect(page.getByTestId('matriz-consejo-container')).toBeVisible();

  // 2. Cortar API -> recargar la página REALMENTE (AUD-04) -> debe hidratar consejo y matriz desde IndexedDB
  apiCaida = true;
  await page.reload();
  await expect(page.getByTestId('matriz-consejo-container')).toBeVisible();
  await expect(page.getByTestId('banner-offline-outbox')).toContainText('Modo sin conexión');

  // 3. Proponer ajuste estando offline -> encola en outbox persistente
  await page.evaluate(() => window.dispatchEvent(new Event('offline')));
  await page.getByLabel('Nota ajustada de Vega, Mateo en Castellano').fill('10.00');
  await page.getByRole('button', { name: /Proponer ajustes \(1\)/i }).click();
  await page.getByLabel('Fundamento académico obligatorio').fill('Trabajo de recuperación entregado');
  await page.getByRole('button', { name: 'Confirmar propuesta' }).click();

  // 4. Recuperar red -> primer sync devuelve VERSION_CONFLICT -> UI muestra panel de resolución (AUD-05)
  apiCaida = false;
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await expect(page.getByTestId('panel-conflictos-offline')).toBeVisible();

  // 5. Resolver explícitamente con "Reintentar sobre versión actual" -> sincroniza limpio sin duplicados
  await page.getByRole('button', { name: 'Reintentar sobre versión actual' }).click();
  await expect(page.getByTestId('panel-conflictos-offline')).toBeHidden();
  await expect(page.getByTestId('banner-offline-outbox')).toBeHidden();
  expect(syncCalls).toBeGreaterThanOrEqual(2);
  expect(clavesRecibidas.size).toBe(1);
});
