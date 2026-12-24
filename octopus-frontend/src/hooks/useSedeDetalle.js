import { useState, useCallback, useEffect, useRef } from 'react';
import { toast } from 'react-toastify';
import { getDashboardSede } from '../api/multisede.service';

export const useSedeDetalle = (sedeId, { mes, anio } = {}) => {
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(false);
  const [data, setData] = useState(null);
  const [consultadoEn, setConsultadoEn] = useState(null);
  const ctrlRef = useRef(null);
  const hasLoadedRef = useRef(false);

  const cargar = useCallback(async ({ esRefresco = false } = {}) => {
    if (!sedeId) {
      toast.error('Sede no identificada');
      setLoading(false);
      return;
    }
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
      const res = await getDashboardSede(
        sedeId,
        Object.keys(params).length ? params : undefined,
        ctrl.signal
      );
      setData(res);
      setConsultadoEn(new Date());
      hasLoadedRef.current = true;
    } catch (err) {
      if (err?.name === 'CanceledError' || err?.code === 'ERR_CANCELED') return;
      setError(true);
      toast.error('Error al cargar los detalles de la sede');
    } finally {
      if (!ctrl.signal.aborted) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [sedeId, mes, anio]);

  useEffect(() => {
    let cancelado = false;
    hasLoadedRef.current = false;
    Promise.resolve().then(() => {
      if (!cancelado) cargar({ esRefresco: false });
    });
    return () => {
      cancelado = true;
      ctrlRef.current?.abort();
    };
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
    sede: data?.sede ?? {},
    metricas: data?.metricas ?? {},
    ultimosPagos: data?.ultimos_pagos ?? [],
    alumnosPorGrado: data?.alumnos_por_grado ?? [],
    morosos: data?.morosos_detalle ?? [],
  };
};
