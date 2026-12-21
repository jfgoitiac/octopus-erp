import { useState, useEffect, useCallback, useRef } from 'react';
import { toast } from 'react-toastify';
import { getMisMaterias } from '../api/academico.service';
import { extraerCalculadoEn } from './extraerCalculadoEn';

export function useDocenteMisMaterias() {
  const [materias, setMaterias] = useState([]);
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
        const res = await getMisMaterias(controller.signal);
        if (controller.signal.aborted) return;
        setMaterias(res.data || []);
        setCalculadoEn(extraerCalculadoEn(res));
        setError(null);
        setStale(false);
        hasLoadedRef.current = true;
      } catch (err) {
        if (err?.code === 'ERR_CANCELED' || err?.name === 'CanceledError' || controller.signal.aborted) return;
        const mensaje = 'No se pudieron cargar tus materias.';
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
  }, [recarga]);

  const refetch = useCallback(() => {
    if (!hasLoadedRef.current) {
      setLoading(true);
      setError(null);
    }
    setRecarga((n) => n + 1);
  }, []);

  return { materias, loading, error, stale, calculadoEn, refetch };
}
