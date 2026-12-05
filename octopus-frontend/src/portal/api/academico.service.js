import portalClient from './portalClient';

/**
 * Rendimiento académico (promedios por lapso/materia + asistencia) de un
 * hijo del representante autenticado. El backend valida que el alumno
 * pertenezca a ese representante (404 si no).
 */
export const getRendimientoAlumnoPortal = (alumnoId, signal) =>
  portalClient.get(`academico/rendimiento/alumno/${alumnoId}/`, signal ? { signal } : undefined);

// Planes publicados por los docentes para un hijo del representante. El
// backend valida siempre la relación representante–alumno.
export const getPlanesEvaluacionAlumnoPortal = (alumnoId, signal) =>
  portalClient.get(`academico/planes-evaluacion/alumno/${alumnoId}/`, signal ? { signal } : undefined);

/**
 * Lista las versiones vigentes de boletines publicados para los hijos del
 * representante autenticado.
 * Respuesta: { tiene_boletines: boolean, boletines: [...] }
 */
export const getBoletinesPortal = (signal) =>
  portalClient.get('academico/boletines/', signal ? { signal } : undefined);

/**
 * Snapshot publicado del boletín de un hijo para generar el PDF oficial A4.
 * Respuesta compatible con generarLoteBoletinesPDF(res.data, { descargar: true }).
 */
export const getBoletinDetallePortal = (versionId, alumnoId, signal) =>
  portalClient.get(`academico/boletines/${versionId}/alumno/${alumnoId}/`, signal ? { signal } : undefined);
