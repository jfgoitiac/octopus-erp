import { useState, useEffect, useCallback, useRef } from 'react';
import { toast } from 'react-toastify';
import { getLapsos, getNotasGrado } from '../api/academico.service';
import { extraerCalificaciones, normalizarCalificacion } from '../../utils/calificaciones';
import { extraerCalculadoEn } from './extraerCalculadoEn';

/**
 * Progreso de carga de notas por materia para el lapso activo.
 * No existe un endpoint de resumen: se arma consultando notas por materia
 * (una request por materia del docente, típicamente pocas) contra el lapso
 * marcado como activo (Lapso.activo en el backend).
 */
export function useDocenteProgresoNotas(materias) {
  const [progreso, setProgreso] = useState([]);
  const [lapsoActivo, setLapsoActivo] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [stale, setStale] = useState(false);
  const [calculadoEn, setCalculadoEn] = useState(null);
  const [recarga, setRecarga] = useState(0);

  const hasLoadedRef = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    (async () => {
      if (materias.length === 0) {
        await Promise.resolve();
        if (controller.signal.aborted) return;
        setProgreso([]);
        setError(null);
        setStale(false);
        setLoading(false);
        return;
      }

      try {
        const resLapsos = await getLapsos(null, controller.signal);
        if (controller.signal.aborted) return;
        const activo = (resLapsos.data || []).find(l => l.activo) || null;
        setLapsoActivo(activo);

        if (!activo) {
          setProgreso([]);
          setCalculadoEn(extraerCalculadoEn(resLapsos));
          setError(null);
          setStale(false);
          hasLoadedRef.current = true;
          return;
        }

        let ultimoCalculo = extraerCalculadoEn(resLapsos);
        const resultados = await Promise.all(
          materias.map(async (m) => {
            const res = await getNotasGrado(m.id, activo.id, controller.signal);
            const calc = extraerCalculadoEn(res);
            if (calc) ultimoCalculo = calc;
            const payload = res.data;
            const notas = extraerCalificaciones(payload).map(normalizarCalificacion);
            const progresoApi = payload?.progreso;
            const cargadas = progresoApi?.evaluados
              ?? notas.filter(n => ['completo', 'cerrado'].includes(n.estado)).length;
            const total = progresoApi?.esperados ?? notas.length;
            const porcentaje = progresoApi?.porcentaje ?? (total > 0 ? Math.round((cargadas / total) * 100) : 0);
            return { materiaId: m.id, nombre: m.nombre, cargadas, total, porcentaje };
          })
        );
        if (controller.signal.aborted) return;
        setProgreso(resultados);
        setCalculadoEn(ultimoCalculo);
        setError(null);
        setStale(false);
        hasLoadedRef.current = true;
      } catch (err) {
        if (err?.code === 'ERR_CANCELED' || err?.name === 'CanceledError' || controller.signal.aborted) return;
        const mensaje = 'No se pudo cargar el progreso de notas.';
        setError(mensaje);
        if (hasLoadedRef.current) {
          setStale(true);
        }
        toast.error(mensaje);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    })();
    return () => controller.abort();
  }, [materias, recarga]);

  const refetch = useCallback(() => {
    if (!hasLoadedRef.current) {
      setLoading(true);
      setError(null);
    }
    setRecarga((n) => n + 1);
  }, []);

  return { progreso, lapsoActivo, loading, error, stale, calculadoEn, refetch };
}
