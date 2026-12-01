import apiClient from '../api/apiClient';

/**
 * Cliente API del Consejo de Evaluación Digital.
 * Sin datos ficticios ni reglas hardcodeadas: todo proviene de la API versionada.
 */
const BASE = 'consejo-evaluacion';

// Configuraciones versionadas (F1)
export const listarConfiguracionesConsejo = (params = {}) =>
  apiClient.get(`${BASE}/configuraciones/`, { params });

export const crearConfiguracionConsejo = (payload) =>
  apiClient.post(`${BASE}/configuraciones/`, payload);

export const actualizarConfiguracionConsejo = (id, payload) =>
  apiClient.patch(`${BASE}/configuraciones/${id}/`, payload);

// Consejos y ciclo de vida (F1–F2)
export const listarConsejos = (params = {}) =>
  apiClient.get(`${BASE}/consejos/`, { params });

export const obtenerConsejo = (id) =>
  apiClient.get(`${BASE}/consejos/${id}/`);

export const crearConsejo = (payload, idempotencyKey = null) =>
  apiClient.post(
    `${BASE}/consejos/`,
    payload,
    idempotencyKey ? { headers: { 'Idempotency-Key': idempotencyKey } } : undefined,
  );

export const obtenerPreparacionConsejo = (id) =>
  apiClient.get(`${BASE}/consejos/${id}/preparacion/`);

export const prepararConsejo = (id, payload) =>
  apiClient.post(`${BASE}/consejos/${id}/preparar/`, payload);

export const actualizarParticipanteConsejo = (id, payload) =>
  apiClient.post(`${BASE}/consejos/${id}/participantes/`, payload);

export const iniciarSesionConsejo = (id, expectedVersion) =>
  apiClient.post(`${BASE}/consejos/${id}/iniciar/`, { expected_version: expectedVersion });

export const suspenderSesionConsejo = (id, expectedVersion) =>
  apiClient.post(`${BASE}/consejos/${id}/suspender/`, { expected_version: expectedVersion });

export const reanudarSesionConsejo = (id, expectedVersion) =>
  apiClient.post(`${BASE}/consejos/${id}/reanudar/`, { expected_version: expectedVersion });

// Matriz, ficha académica y control de sesión (F3)
export const obtenerMatrizConsejo = (id) =>
  apiClient.get(`${BASE}/consejos/${id}/matriz/`);

export const actualizarEstudianteConsejo = (councilId, studentId, payload) =>
  apiClient.patch(`${BASE}/consejos/${councilId}/estudiantes/${studentId}/`, payload);

export const obtenerFichaEstudianteConsejo = (councilId, studentId) =>
  apiClient.get(`${BASE}/consejos/${councilId}/estudiantes/${studentId}/ficha/`);

export const actualizarControlSesionConsejo = (councilId, payload) =>
  apiClient.patch(`${BASE}/consejos/${councilId}/sesion/`, payload);

// Motor determinista de sugerencias y simulación (F4)
export const simularAjustesEstudiante = (councilId, studentId, promedioObjetivo) =>
  apiClient.post(`${BASE}/consejos/${councilId}/estudiantes/${studentId}/simular/`, {
    promedio_objetivo: promedioObjetivo,
  });

// Colaboración, propuestas, aprobaciones y eventos delta (F5)
export const listarPropuestasConsejo = (councilId, params = {}) =>
  apiClient.get(`${BASE}/consejos/${councilId}/propuestas/`, { params });

export const crearPropuestaAjuste = (councilId, payload, idempotencyKey = null) =>
  apiClient.post(
    `${BASE}/consejos/${councilId}/propuestas/`,
    payload,
    idempotencyKey ? { headers: { 'Idempotency-Key': idempotencyKey } } : undefined,
  );

export const decidirPropuestaAjuste = (councilId, proposalId, payload) =>
  apiClient.post(`${BASE}/consejos/${councilId}/propuestas/${proposalId}/decidir/`, payload);

export const bloquearSnapshotMateria = (councilId, snapshotId, payload) =>
  apiClient.post(`${BASE}/consejos/${councilId}/snapshots/${snapshotId}/bloqueo/`, payload);

export const obtenerEventosConsejo = (councilId, desdeSecuencia = 0) =>
  apiClient.get(`${BASE}/consejos/${councilId}/eventos/`, {
    params: { desde_secuencia: desdeSecuencia },
  });

// Sincronización batch offline-first (F6)
export const sincronizarOutboxConsejo = (councilId, operaciones) =>
  apiClient.post(`${BASE}/consejos/${councilId}/sync/`, { operaciones });

// Cierre atómico, reapertura, actas PDF y boletines (F7)
export const previsualizarCierreConsejo = (councilId) =>
  apiClient.get(`${BASE}/consejos/${councilId}/previsualizar-cierre/`);

export const cerrarConsejo = (councilId, expectedVersion, idempotencyKey = null) =>
  apiClient.post(
    `${BASE}/consejos/${councilId}/cerrar/`,
    { expected_version: expectedVersion },
    idempotencyKey ? { headers: { 'Idempotency-Key': idempotencyKey } } : undefined,
  );

export const reabrirConsejo = (councilId, motivo, expectedVersion) =>
  apiClient.post(`${BASE}/consejos/${councilId}/reabrir/`, { motivo, expected_version: expectedVersion });

export const generarActaConsejo = (councilId, forzar = false) =>
  apiClient.post(`${BASE}/consejos/${councilId}/acta/`, { forzar });

export const descargarActaPdfConsejo = (councilId) =>
  apiClient.get(`${BASE}/consejos/${councilId}/acta/`, {
    params: { formato: 'pdf' },
    responseType: 'blob',
  });

export const obtenerBoletinesConsejo = (councilId) =>
  apiClient.get(`${BASE}/consejos/${councilId}/boletines/`);
