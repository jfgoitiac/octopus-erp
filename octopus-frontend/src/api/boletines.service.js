import apiClient from './apiClient';

const conQuery = (ruta, filtros = {}) => {
  const params = new URLSearchParams();
  Object.entries(filtros || {}).forEach(([clave, valor]) => {
    if (valor !== undefined && valor !== null && valor !== '') {
      params.set(clave, valor);
    }
  });
  const query = params.toString();
  return `${ruta}${query ? `?${query}` : ''}`;
};

export const getConfiguracionBoletin = ({ sede, nivel = 'media_general' } = {}, signal) =>
  apiClient.get(
    conQuery('academico/boletines/configuracion/', { sede, nivel }),
    signal ? { signal } : undefined,
  );

export const updateConfiguracionBoletin = (payload) =>
  apiClient.patch('academico/boletines/configuracion/', payload);

export const getOrdenMateriasBoletin = ({ periodo_id, grado_id } = {}, signal) =>
  apiClient.get(
    conQuery('academico/boletines/orden-materias/', { periodo_id, grado_id }),
    signal ? { signal } : undefined,
  );

export const saveOrdenMateriasBoletin = (payload) =>
  apiClient.put('academico/boletines/orden-materias/', payload);

export const getProfesoresGuiaBoletin = ({ periodo_id, grado_id } = {}, signal) =>
  apiClient.get(
    conQuery('academico/boletines/profesores-guia/', { periodo_id, grado_id }),
    signal ? { signal } : undefined,
  );

export const saveProfesoresGuiaBoletin = (payload) =>
  apiClient.put('academico/boletines/profesores-guia/', payload);

// Fase 2 — Observaciones docentes, Excepciones N/E y Checklist
export const getMisSeccionesGuia = (signal) =>
  apiClient.get(
    'academico/boletines/mis-secciones-guia/',
    signal ? { signal } : undefined,
  );

export const getObservacionesBoletin = ({ periodo_id, grado_id, lapso_id } = {}, signal) =>
  apiClient.get(
    conQuery('academico/boletines/observaciones/', { periodo_id, grado_id, lapso_id }),
    signal ? { signal } : undefined,
  );

export const saveObservacionesBoletin = (payload) =>
  apiClient.put('academico/boletines/observaciones/', payload);

export const getExcepcionesNE = (
  { periodo_id, grado_id, lapso_id, solo_activas } = {},
  signal,
) =>
  apiClient.get(
    conQuery('academico/boletines/excepciones-ne/', {
      periodo_id,
      grado_id,
      lapso_id,
      solo_activas,
    }),
    signal ? { signal } : undefined,
  );

export const createExcepcionNE = (payload) =>
  apiClient.post('academico/boletines/excepciones-ne/', payload);

export const revokeExcepcionNE = (id, motivo = '') =>
  apiClient.delete(`academico/boletines/excepciones-ne/${id}/`, {
    data: { motivo },
  });

export const getChecklistBoletin = ({ periodo_id, grado_id, lapso_id } = {}, signal) =>
  apiClient.get(
    conQuery('academico/boletines/checklist/', { periodo_id, grado_id, lapso_id }),
    signal ? { signal } : undefined,
  );

// Fase 3 — Lotes de boletines, exclusión de estudiantes y datos PDF
export const getLotesBoletin = (
  { periodo_id, lapso_id, grado_id, estado } = {},
  signal,
) =>
  apiClient.get(
    conQuery('academico/boletines/lotes/', {
      periodo_id,
      lapso_id,
      grado_id,
      estado,
    }),
    signal ? { signal } : undefined,
  );

export const createLoteBoletin = ({
  periodo_id,
  grado_id,
  lapso_id,
  nivel = 'media_general',
}) =>
  apiClient.post('academico/boletines/lotes/', {
    periodo_id,
    grado_id,
    lapso_id,
    nivel,
  });

export const getLoteBoletinDetalle = (loteId, signal) =>
  apiClient.get(
    `academico/boletines/lotes/${loteId}/`,
    signal ? { signal } : undefined,
  );

export const updateLoteBoletinEstudiantes = (loteId, cambios) =>
  apiClient.patch(`academico/boletines/lotes/${loteId}/estudiantes/`, {
    cambios,
  });

export const getLoteBoletinDatosPdf = (loteId, opcionesOSignal, maybeSignal) => {
  const esSignal =
    opcionesOSignal &&
    ((typeof AbortSignal !== 'undefined' && opcionesOSignal instanceof AbortSignal) ||
      typeof opcionesOSignal.aborted === 'boolean');
  const opciones = esSignal ? {} : opcionesOSignal || {};
  const signal = esSignal ? opcionesOSignal : maybeSignal;
  return apiClient.get(
    conQuery(`academico/boletines/lotes/${loteId}/datos-pdf/`, {
      version: opciones.version,
    }),
    signal ? { signal } : undefined,
  );
};

// Fase 4 — Ciclo de vida editorial (exclusivo Director), historial de versiones y auditoría
export const aprobarLoteBoletin = (loteId) =>
  apiClient.post(`academico/boletines/lotes/${loteId}/aprobar/`);

export const publicarLoteBoletin = (loteId) =>
  apiClient.post(`academico/boletines/lotes/${loteId}/publicar/`);

export const reabrirLoteBoletin = (loteId, motivo) =>
  apiClient.post(`academico/boletines/lotes/${loteId}/reabrir/`, { motivo });

export const getVersionesLoteBoletin = (loteId, signal) =>
  apiClient.get(
    `academico/boletines/lotes/${loteId}/versiones/`,
    signal ? { signal } : undefined,
  );

export const registrarDescargaInternaLote = (loteId, payload = {}) =>
  apiClient.post(`academico/boletines/lotes/${loteId}/registrar-descarga/`, payload);
