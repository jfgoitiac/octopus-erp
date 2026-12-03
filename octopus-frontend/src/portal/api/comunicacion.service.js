import portalClient from './portalClient';

/**
 * Lista las circulares visibles para el representante autenticado, con su
 * propio estado de lectura (leido, fecha_lectura) anotado por el backend.
 */
export const getCirculares = (signal) =>
  portalClient.get('comunicacion/circulares/', signal ? { signal } : undefined);

/**
 * Marca una circular como leída por el representante autenticado.
 * @param {number|string} circularId
 */
export const confirmarLectura = (circularId) =>
  portalClient.post(`comunicacion/circulares/${circularId}/confirmar/`);

// Mensajes directos — portal representante
export const getDocentesAlumnoPortal = (alumnoId, signal) =>
  portalClient.get(`comunicacion/docentes/?alumno_id=${alumnoId}`, signal ? { signal } : undefined);

export const getMensajesPortal = (alumnoId, docenteId = null, signal = null) => {
  // Retrocompatibilidad: si el 2do argumento es un AbortSignal
  let resolvedDocenteId = docenteId;
  let resolvedSignal = signal;
  if (docenteId && typeof docenteId === 'object' && 'aborted' in docenteId) {
    resolvedSignal = docenteId;
    resolvedDocenteId = null;
  }
  const params = new URLSearchParams();
  if (alumnoId) params.set('alumno_id', alumnoId);
  if (resolvedDocenteId) params.set('docente_id', resolvedDocenteId);
  const qs = params.toString();
  const url = qs ? `comunicacion/mensajes/?${qs}` : 'comunicacion/mensajes/';
  return portalClient.get(url, resolvedSignal ? { signal: resolvedSignal } : undefined);
};

export const enviarMensajePortal = (data) => {
  const formData = new FormData();
  formData.append('alumno_id', data.alumno_id);
  if (data.docente_id != null) formData.append('docente_id', data.docente_id);
  formData.append('cuerpo', data.cuerpo);
  if (data.adjunto) formData.append('adjunto', data.adjunto);
  return portalClient.post('comunicacion/mensajes/', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
};

export const marcarMensajeLeidoPortal = (id) =>
  portalClient.patch(`comunicacion/mensajes/${id}/leer/`);
