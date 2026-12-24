import { useState, useEffect, useCallback, useRef } from 'react';
import { toast } from 'react-toastify';
import { getIncidentes, createIncidente } from '../api/academico.service';
import { extraerCalculadoEn } from './extraerCalculadoEn';

export function useDocenteIncidentes(severidad) {
  const [incidentes, setIncidentes] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [stale, setStale] = useState(false);
  const [calculadoEn, setCalculadoEn] = useState(null);
  const [creando, setCreando] = useState(false);
  const [recarga, setRecarga] = useState(0);

  const hasLoadedRef = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    (async () => {
      try {
        const res = await getIncidentes(severidad ? { severidad } : null, controller.signal);
        if (controller.signal.aborted) return;
        setIncidentes(res.data || []);
        setCalculadoEn(extraerCalculadoEn(res));
        setError(null);
        setStale(false);
        hasLoadedRef.current = true;
      } catch (err) {
        if (err?.code === 'ERR_CANCELED' || err?.name === 'CanceledError' || controller.signal.aborted) return;
        const mensaje = 'No se pudieron cargar los incidentes.';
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
  }, [severidad, recarga]);

  const refetch = useCallback(() => {
    if (!hasLoadedRef.current) {
      setLoading(true);
      setError(null);
    }
    setRecarga((n) => n + 1);
  }, []);

  const registrarIncidente = useCallback(async (datos) => {
    setCreando(true);
    try {
      const res = await createIncidente(datos);
      setIncidentes(prev => [res.data, ...prev]);
      toast.success('Incidente registrado correctamente.');
      return true;
    } catch (err) {
      const msg = err.response?.data?.error
        || err.response?.data?.descripcion?.[0]
        || err.response?.data?.detail
        || 'No se pudo registrar el incidente.';
      toast.error(msg);
      return false;
    } finally {
      setCreando(false);
    }
  }, []);

  return { incidentes, loading, error, stale, calculadoEn, creando, registrarIncidente, refetch };
}
