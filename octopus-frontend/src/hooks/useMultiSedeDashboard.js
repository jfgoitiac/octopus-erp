import { useState, useCallback, useEffect, useRef } from 'react';
import { toast } from 'react-toastify';
import { getDashboardConsolidado } from '../api/multisede.service';
import { useSede } from '../context/SedeContext';

export const useMultiSedeDashboard = ({ mes, anio } = {}) => {
  const sedeCtx = useSede();
  const setSedes = sedeCtx?.setSedes;

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(false);
  const [data, setData] = useState(null);
  const [consultadoEn, setConsultadoEn] = useState(null);
  const ctrlRef = useRef(null);
  const hasLoadedRef = useRef(false);

  const cargar = useCallback(async ({ esRefresco = false } = {}) => {
    ctrlRef.current?.abort();
    const ctrl = new AbortController();
    ctrlRef.current = ctrl;

    if (esRefresco || hasLoadedRef.current) {
      setRefreshing(true);
    } else {
      setLoading(true);
    }
    setError(false);

    try {
      const params = {};
      if (mes != null) params.mes = mes;
      if (anio != null) params.anio = anio;
      const res = await getDashboardConsolidado(
        Object.keys(params).length ? params : undefined,
        ctrl.signal
      );
      setData(res);
      setConsultadoEn(new Date());
      hasLoadedRef.current = true;
      if (setSedes) setSedes(res?.sedes || []);
    } catch (err) {
      if (err?.name === 'CanceledError' || err?.code === 'ERR_CANCELED') return;
      setError(true);
      toast.error('Error al cargar el dashboard consolidado');
    } finally {
      if (!ctrl.signal.aborted) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [mes, anio, setSedes]);

  useEffect(() => {
    cargar({ esRefresco: hasLoadedRef.current });
    return () => ctrlRef.current?.abort();
  }, [cargar]);

  const refrescar = useCallback(() => cargar({ esRefresco: true }), [cargar]);

  return {
    loading,
    refreshing,
    error,
    consultadoEn,
    cargar: refrescar,
    mes: data?.mes ?? mes,
    anio: data?.anio ?? anio,
    totales: data?.totales ?? {},
    sedes: data?.sedes ?? [],
  };
};
