import { useState, useEffect, useCallback, useRef } from 'react';
import { getRadarCierreLapso } from '../api/academico.service';
import { extraerCalculadoEn } from './extraerCalculadoEn';

// Sin toast de error a propósito: alimenta el bloque de pendientes y el cierre de lapso;
// expone `error`, `stale` y `refetch` para que el widget maneje su propio reintento.
export function useDocenteRadarCierreLapso(diasAnticipacion = 5) {
  const [radar, setRadar] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [stale, setStale] = useState(false);
  const [calculadoEn, setCalculadoEn] = useState(null);
  const [recarga, setRecarga] = useState(0);

  const hasLoadedRef = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    (async () => {
      try {
        const res = await getRadarCierreLapso(diasAnticipacion, controller.signal);
        if (controller.signal.aborted) return;
        setRadar(res.data || null);
        setCalculadoEn(extraerCalculadoEn(res));
        setError(null);
        setStale(false);
        hasLoadedRef.current = true;
      } catch (err) {
        if (err?.code === 'ERR_CANCELED' || err?.name === 'CanceledError' || controller.signal.aborted) return;
        setError('No se pudo cargar el radar de cierre de lapso.');
        if (hasLoadedRef.current) {
          setStale(true);
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    })();
    return () => controller.abort();
  }, [diasAnticipacion, recarga]);

  const refetch = useCallback(() => {
    if (!hasLoadedRef.current) {
      setLoading(true);
      setError(null);
    }
    setRecarga((n) => n + 1);
  }, []);

  return { radar, loading, error, stale, calculadoEn, refetch };
}
