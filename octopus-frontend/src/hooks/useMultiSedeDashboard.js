import { useState, useCallback, useEffect, useRef } from 'react';
import { toast } from 'react-toastify';
import { getDashboardConsolidado } from '../api/multisede.service';
import { useSede } from '../context/SedeContext';

export const useMultiSedeDashboard = () => {
  const { setSedes } = useSede();
  const [loading, setLoading]         = useState(true);
  const [refrescando, setRefrescando] = useState(false);
  const [error, setError]             = useState(false);
  const [stale, setStale]             = useState(false);
  const [data, setData]               = useState(null);
  const [recarga, setRecarga]         = useState(0);
  const hasDataRef                    = useRef(false);

  useEffect(() => {
    const ctrl = new AbortController();
    (async () => {
      try {
        const res = await getDashboardConsolidado(ctrl.signal);
        if (ctrl.signal.aborted) return;
        setData(res);
        setSedes(res?.sedes || []);
        setError(false);
        setStale(false);
        hasDataRef.current = true;
      } catch (err) {
        if (err?.name === 'CanceledError' || err?.code === 'ERR_CANCELED' || ctrl.signal.aborted) return;
        setError(true);
        if (hasDataRef.current) {
          setStale(true);
        }
        toast.error('Error al cargar el dashboard consolidado');
      } finally {
        if (!ctrl.signal.aborted) {
          setLoading(false);
          setRefrescando(false);
        }
      }
    })();
    return () => ctrl.abort();
  }, [setSedes, recarga]);

  const cargar = useCallback(() => {
    if (hasDataRef.current) {
      setRefrescando(true);
    } else {
      setLoading(true);
      setError(false);
    }
    setRecarga((n) => n + 1);
  }, []);

  return {
    loading,
    refrescando,
    error,
    stale,
    hasData: Boolean(data),
    cargar,
    totales:     data?.totales ?? null,
    sedes:       data?.sedes   ?? [],
    fechaCorte:  data?.fecha_corte ?? null,
    calculadoEn: data?.calculado_en ?? data?.meta?.calculado_en ?? null,
    meta:        data?.meta ?? null,
  };
};
