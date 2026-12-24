import { useState, useCallback, useEffect, useRef } from 'react';
import apiClient from '../api/apiClient';
import { useSede } from '../context/SedeContext';

const esCancelado = (err) =>
  err?.name === 'CanceledError' || err?.code === 'ERR_CANCELED';

const esCiApagada = (err) =>
  err?.response?.status === 409 || err?.response?.data?.apagada === true;

const buildParams = (sedeId, extra = {}) => {
  const params = { ...extra };
  if (sedeId) params.sede = sedeId;
  return Object.keys(params).length > 0 ? params : undefined;
};

export function useCobranzaDashboard({ sedeIdOverride = null } = {}) {
  const sedeCtx = useSede();
  const sedeActiva = sedeCtx?.sedeActiva ?? null;
  const sedeId = sedeIdOverride ?? sedeActiva?.id ?? null;

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [consultadoEn, setConsultadoEn] = useState(null);

  const [stats, setStats] = useState(null);
  const [errorStats, setErrorStats] = useState(false);

  const [aging, setAging] = useState(null);
  const [loadingAging, setLoadingAging] = useState(true);
  const [errorAging, setErrorAging] = useState(false);

  const [tendencia, setTendencia] = useState(null);
  const [errorTendencia, setErrorTendencia] = useState(false);

  const [ciActiva, setCiActiva] = useState(false);
  const [ciDashboard, setCiDashboard] = useState(null);
  const [bandeja, setBandeja] = useState([]);
  const [morososFallback, setMorososFallback] = useState([]);
  const [loadingCola, setLoadingCola] = useState(true);
  const [errorCola, setErrorCola] = useState(false);

  // Buscador rápido
  const [busquedaLoading, setBusquedaLoading] = useState(false);
  const [busquedaError, setBusquedaError] = useState(false);
  const [busquedaResultado, setBusquedaResultado] = useState(null);
  const [busquedaRealizada, setBusquedaRealizada] = useState(false);
  const [ultimaConsulta, setUltimaConsulta] = useState('');

  const ctrlRef = useRef(null);
  const searchCtrlRef = useRef(null);
  const hasLoadedRef = useRef(false);

  const cargarAging = useCallback(async (signal) => {
    setLoadingAging(true);
    setErrorAging(false);
    try {
      const res = await apiClient.get('cobranza/dashboard/aging/', {
        params: buildParams(sedeId),
        signal,
      });
      setAging(res.data ?? null);
    } catch (err) {
      if (esCancelado(err)) return;
      setErrorAging(true);
    } finally {
      setLoadingAging(false);
    }
  }, [sedeId]);

  const cargarCola = useCallback(async (signal) => {
    setLoadingCola(true);
    setErrorCola(false);

    const paramsSede = buildParams(sedeId);

    const [ciDashRes, ciBandejaRes] = await Promise.allSettled([
      apiClient.get('cobranza/inteligente/dashboard/', { params: paramsSede, signal }),
      apiClient.get('cobranza/inteligente/bandeja/', { params: paramsSede, signal }),
    ]);

    if (
      (ciDashRes.status === 'rejected' && esCancelado(ciDashRes.reason)) ||
      (ciBandejaRes.status === 'rejected' && esCancelado(ciBandejaRes.reason))
    ) {
      return;
    }

    const apagada =
      (ciDashRes.status === 'rejected' && esCiApagada(ciDashRes.reason)) ||
      (ciBandejaRes.status === 'rejected' && esCiApagada(ciBandejaRes.reason));

    if (!apagada && (ciBandejaRes.status === 'fulfilled' || ciDashRes.status === 'fulfilled')) {
      setCiActiva(true);
      if (ciDashRes.status === 'fulfilled') {
        setCiDashboard(ciDashRes.value?.data ?? null);
      } else {
        setCiDashboard(null);
      }
      if (ciBandejaRes.status === 'fulfilled') {
        const raw = ciBandejaRes.value?.data;
        const items = Array.isArray(raw) ? raw : (raw?.results ?? []);
        setBandeja(items.slice(0, 8));
      } else {
        setBandeja([]);
        setErrorCola(true);
      }
      setMorososFallback([]);
      setLoadingCola(false);
      return;
    }

    // Fallback a /api/cobranza/morosos/ cuando CI está apagada (409) o no disponible
    setCiActiva(false);
    setCiDashboard(null);
    setBandeja([]);
    try {
      const res = await apiClient.get('cobranza/morosos/', {
        params: buildParams(sedeId, { page: 1, page_size: 8, orden: '-dias_atraso' }),
        signal,
      });
      const raw = res.data;
      const items = Array.isArray(raw) ? raw : (raw?.results ?? []);
      setMorososFallback(items.slice(0, 8));
    } catch (err) {
      if (esCancelado(err)) return;
      setErrorCola(true);
    } finally {
      setLoadingCola(false);
    }
  }, [sedeId]);

  const cargarTodo = useCallback(async ({ esRefresco = false } = {}) => {
    ctrlRef.current?.abort();
    const ctrl = new AbortController();
    ctrlRef.current = ctrl;

    if (esRefresco || hasLoadedRef.current) {
      setRefreshing(true);
    } else {
      setLoading(true);
    }

    setErrorStats(false);
    setErrorTendencia(false);

    const paramsSede = buildParams(sedeId);

    const [statsRes, tendRes] = await Promise.allSettled([
      apiClient.get('cobranza/stats/', { params: paramsSede, signal: ctrl.signal }),
      apiClient.get('cobranza/dashboard/tendencia-recaudacion/', {
        params: buildParams(sedeId, { meses: 6 }),
        signal: ctrl.signal,
      }),
      cargarAging(ctrl.signal),
      cargarCola(ctrl.signal),
    ]);

    if (ctrl.signal.aborted) return;

    if (statsRes.status === 'fulfilled') {
      setStats(statsRes.value?.data ?? null);
    } else if (!esCancelado(statsRes.reason)) {
      setErrorStats(true);
    }

    if (tendRes.status === 'fulfilled') {
      setTendencia(tendRes.value?.data ?? null);
    } else if (!esCancelado(tendRes.reason)) {
      setErrorTendencia(true);
    }

    hasLoadedRef.current = true;
    setConsultadoEn(new Date());
    setLoading(false);
    setRefreshing(false);
  }, [sedeId, cargarAging, cargarCola]);

  useEffect(() => {
    let cancelado = false;
    hasLoadedRef.current = false;
    Promise.resolve().then(() => {
      if (!cancelado) cargarTodo({ esRefresco: false });
    });
    return () => {
      cancelado = true;
      ctrlRef.current?.abort();
      searchCtrlRef.current?.abort();
    };
  }, [cargarTodo]);

  const recargar = useCallback(() => {
    cargarTodo({ esRefresco: true });
  }, [cargarTodo]);

  const recargarAging = useCallback(() => {
    const ctrl = new AbortController();
    cargarAging(ctrl.signal);
  }, [cargarAging]);

  const recargarCola = useCallback(() => {
    const ctrl = new AbortController();
    cargarCola(ctrl.signal);
  }, [cargarCola]);

  const buscar = useCallback(async (query) => {
    const limpio = String(query ?? '').trim();
    if (!limpio) {
      setBusquedaResultado(null);
      setBusquedaRealizada(false);
      setBusquedaError(false);
      setUltimaConsulta('');
      return;
    }

    searchCtrlRef.current?.abort();
    const ctrl = new AbortController();
    searchCtrlRef.current = ctrl;

    setBusquedaLoading(true);
    setBusquedaError(false);
    setUltimaConsulta(limpio);

    try {
      const res = await apiClient.get(`cobranza/buscar/${encodeURIComponent(limpio)}/`, {
        signal: ctrl.signal,
      });
      setBusquedaResultado(res.data ?? null);
      setBusquedaRealizada(true);
    } catch (err) {
      if (esCancelado(err)) return;
      if (err?.response?.status === 404) {
        setBusquedaResultado({ alumnos: [], monto_total_deuda: 0 });
        setBusquedaRealizada(true);
      } else {
        setBusquedaResultado(null);
        setBusquedaRealizada(true);
        setBusquedaError(true);
      }
    } finally {
      if (!ctrl.signal.aborted) {
        setBusquedaLoading(false);
      }
    }
  }, []);

  const limpiarBusqueda = useCallback(() => {
    searchCtrlRef.current?.abort();
    setBusquedaLoading(false);
    setBusquedaError(false);
    setBusquedaResultado(null);
    setBusquedaRealizada(false);
    setUltimaConsulta('');
  }, []);

  return {
    sedeActiva,
    sedeId,
    loading,
    refreshing,
    consultadoEn,
    stats,
    errorStats,
    aging,
    loadingAging,
    errorAging,
    tendencia,
    errorTendencia,
    ciActiva,
    ciDashboard,
    bandeja,
    morososFallback,
    loadingCola,
    errorCola,
    recargar,
    recargarAging,
    recargarCola,
    busqueda: {
      loading: busquedaLoading,
      error: busquedaError,
      resultado: busquedaResultado,
      realizada: busquedaRealizada,
      ultimaConsulta,
      buscar,
      limpiar: limpiarBusqueda,
    },
  };
}

export default useCobranzaDashboard;
