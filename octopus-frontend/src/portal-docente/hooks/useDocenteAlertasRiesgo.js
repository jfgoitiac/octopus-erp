import { useState, useEffect, useCallback, useRef } from 'react';
import { getAlertasRiesgo } from '../api/academico.service';
import { extraerCalculadoEn } from './extraerCalculadoEn';

// Sin toast de error a propósito: alimenta el bloque de pendientes del dashboard;
// expone `error`, `stale` y `refetch` para que el widget maneje su propio reintento.
export function useDocenteAlertasRiesgo() {
  const [alertasRiesgo, setAlertasRiesgo] = useState([]);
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
        const res = await getAlertasRiesgo(controller.signal);
        if (controller.signal.aborted) return;
        setAlertasRiesgo(res.data || []);
        setCalculadoEn(extraerCalculadoEn(res));
        setError(null);
        setStale(false);
        hasLoadedRef.current = true;
      } catch (err) {
        if (err?.code === 'ERR_CANCELED' || err?.name === 'CanceledError' || controller.signal.aborted) return;
        setError('No se pudieron cargar las alertas de riesgo.');
        if (hasLoadedRef.current) {
          setStale(true);
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    })();
    return () => controller.abort();
  }, [recarga]);

  const refetch = useCallback(() => {
    if (!hasLoadedRef.current) {
      setLoading(true);
      setError(null);
    }
    setRecarga((n) => n + 1);
  }, []);

  return { alertasRiesgo, loading, error, stale, calculadoEn, refetch };
}
