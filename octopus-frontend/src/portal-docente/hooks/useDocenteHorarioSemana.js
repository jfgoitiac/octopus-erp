import { useState, useEffect, useCallback, useRef } from 'react';
import { toast } from 'react-toastify';
import { getMiHorario } from '../api/academico.service';
import { extraerCalculadoEn } from './extraerCalculadoEn';

export function useDocenteHorarioSemana(limite = 5) {
  const [proximasClases, setProximasClases] = useState([]);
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
        const res = await getMiHorario(limite, controller.signal);
        if (controller.signal.aborted) return;
        setProximasClases(res.data || []);
        setCalculadoEn(extraerCalculadoEn(res));
        setError(null);
        setStale(false);
        hasLoadedRef.current = true;
      } catch (err) {
        if (err?.code === 'ERR_CANCELED' || err?.name === 'CanceledError' || controller.signal.aborted) return;
        const mensaje = 'No se pudo cargar tu horario.';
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
  }, [limite, recarga]);

  const refetch = useCallback(() => {
    if (!hasLoadedRef.current) {
      setLoading(true);
      setError(null);
    }
    setRecarga((n) => n + 1);
  }, []);

  return { proximasClases, loading, error, stale, calculadoEn, refetch };
}
