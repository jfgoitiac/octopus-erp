import { normalizarCalificacion } from '../../../utils/calificaciones';

const CAMPOS_LEGACY = ['evaluacion_1', 'evaluacion_2', 'evaluacion_3', 'evaluacion_4'];

/**
 * Adapta las filas recibidas de GET /api/academico/calificaciones/ a un formato
 * uniforme de edición en cliente, sin calcular definitivas localmente.
 */
export function adaptarFilasDesdeApi(alumnos = [], motorActivo = 'legacy') {
  return alumnos.map((al) => {
    const canonico = normalizarCalificacion(al);
    if (motorActivo === 'plan') {
      return {
        ...canonico,
        alumno_id: al.alumno_id,
        alumno_nombre: al.alumno_nombre,
        valores: { ...(al.valores || {}) },
        observaciones: al.observaciones ?? '',
        pendiente_recalculo: false,
      };
    }

    return {
      ...canonico,
      id: al.id ?? null,
      alumno_id: al.alumno_id,
      alumno_nombre: al.alumno_nombre,
      evaluacion_1: al.evaluacion_1 ?? '',
      evaluacion_2: al.evaluacion_2 ?? '',
      evaluacion_3: al.evaluacion_3 ?? '',
      evaluacion_4: al.evaluacion_4 ?? '',
      observaciones: al.observaciones ?? '',
      pendiente_recalculo: false,
    };
  });
}

/**
 * Construye el arreglo `cambios` para POST /api/academico/calificaciones/
 * según el motor activo y el tipo de evaluación (numérica o literal).
 */
export function construirCambiosParaGuardar({
  filas = [],
  filasOriginales = [],
  motorActivo,
  tipoEvaluacion = 'numerica',
}) {
  if (motorActivo === 'legacy') {
    return filas.map((fila) => {
      const registro = {
        alumno_id: fila.alumno_id,
        observaciones: fila.observaciones ?? '',
      };
      CAMPOS_LEGACY.forEach((campo) => {
        const val = fila[campo];
        registro[campo] = val === '' || val === null || val === undefined ? null : val;
      });
      return registro;
    });
  }

  // Motor por plan: enviar todas las celdas con valor o que fueron borradas
  // respecto al estado original.
  const esLiteral = tipoEvaluacion === 'literal';
  const origPorAlumno = new Map(
    filasOriginales.map((al) => [al.alumno_id, al.valores || {}]),
  );

  const cambios = [];
  filas.forEach((fila) => {
    const valoresActuales = fila.valores || {};
    const valoresOrig = origPorAlumno.get(fila.alumno_id) || {};
    const itemIds = new Set([
      ...Object.keys(valoresActuales),
      ...Object.keys(valoresOrig),
    ]);

    itemIds.forEach((itemIdStr) => {
      const actual = valoresActuales[itemIdStr];
      const original = valoresOrig[itemIdStr];
      const estaVacio = actual === '' || actual === null || actual === undefined;
      const estabaVacio = original === '' || original === null || original === undefined;

      if (estaVacio && estabaVacio) return;

      if (estaVacio && !estabaVacio) {
        cambios.push({
          item_id: Number(itemIdStr),
          alumno_id: fila.alumno_id,
          eliminar: true,
        });
        return;
      }

      if (esLiteral) {
        cambios.push({
          item_id: Number(itemIdStr),
          alumno_id: fila.alumno_id,
          valor_letra: String(actual).toUpperCase(),
          valor_numerico: null,
        });
      } else {
        cambios.push({
          item_id: Number(itemIdStr),
          alumno_id: fila.alumno_id,
          valor_numerico: Number(actual),
          valor_letra: null,
        });
      }
    });
  });

  return cambios;
}

export function extraerMensajeErrorAxios(err, fallback = 'Ocurrió un error al procesar las calificaciones.') {
  const data = err?.response?.data;
  if (!data) {
    if (err?.code === 'ERR_NETWORK' || err?.code === 'ECONNABORTED' || err?.message === 'Network Error') {
      return 'No se pudo conectar con el servidor. Verifica tu conexión e intenta nuevamente.';
    }
    return err?.message || fallback;
  }
  if (typeof data.error === 'string') return data.error;
  if (Array.isArray(data.error) && data.error.length) return data.error.join(' ');
  if (typeof data.detail === 'string') return data.detail;
  if (Array.isArray(data.errores) && data.errores.length) {
    return data.errores[0]?.error || fallback;
  }
  return fallback;
}
