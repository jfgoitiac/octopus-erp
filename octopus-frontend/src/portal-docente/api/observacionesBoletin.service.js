import apiClient from '../../api/apiClient';

const base = 'academico/docente/boletines/observaciones/';

export const getObservacionesBoletin = (gradoSeccion, lapsoId, signal) =>
  apiClient.get(base, { params: { grado_seccion: gradoSeccion, lapso_id: lapsoId }, signal });

export const guardarObservacionesBoletin = (gradoSeccion, lapsoId, observaciones) =>
  apiClient.put(base, { grado_seccion: gradoSeccion, lapso_id: lapsoId, observaciones });

export const marcarObservacionesListas = (gradoSeccion, lapsoId) =>
  apiClient.post(`${base}marcar-listas/`, { grado_seccion: gradoSeccion, lapso_id: lapsoId });
