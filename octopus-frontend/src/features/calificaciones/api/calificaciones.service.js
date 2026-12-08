import apiClient from '../../../api/apiClient';

/**
 * Servicio canónico de calificaciones (neutral al portal).
 * Consume /api/academico/calificaciones/* para lectura, escritura y trazabilidad.
 */

export const getContextoCalificaciones = (materiaId, lapsoId, signal) =>
  apiClient.get(
    `academico/calificaciones/contexto/?materia_id=${materiaId}&lapso_id=${lapsoId}`,
    signal ? { signal } : undefined,
  );

export const getCalificaciones = (materiaId, lapsoId, signal) =>
  apiClient.get(
    `academico/calificaciones/?materia_id=${materiaId}&lapso_id=${lapsoId}`,
    signal ? { signal } : undefined,
  );

export const guardarCalificaciones = ({
  materiaId,
  lapsoId,
  motorEsperado,
  versionEsperada,
  motivoAsistencia = '',
  origen,
  cambios,
}) =>
  apiClient.post('academico/calificaciones/', {
    materia_id: Number(materiaId),
    lapso_id: Number(lapsoId),
    motor_esperado: motorEsperado,
    version_esperada: versionEsperada,
    motivo_asistencia: motivoAsistencia,
    ...(origen ? { origen } : {}),
    cambios,
  });

export const getHistorialCalificaciones = (materiaId, lapsoId, alumnoId = null, signal) => {
  const params = new URLSearchParams({
    materia_id: String(materiaId),
    lapso_id: String(lapsoId),
  });
  if (alumnoId != null && alumnoId !== '') {
    params.set('alumno_id', String(alumnoId));
  }
  return apiClient.get(
    `academico/calificaciones/historial/?${params.toString()}`,
    signal ? { signal } : undefined,
  );
};
