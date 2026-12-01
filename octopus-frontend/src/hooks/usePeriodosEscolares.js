import { useCallback, useEffect, useRef, useState } from 'react';
import { toast } from 'react-toastify';
import {
  activarPeriodoEscolar,
  cerrarPeriodoEscolar,
  createPeriodoEscolar,
  getPeriodosEscolares,
  getResumenCierrePeriodo,
  updatePeriodoEscolar,
} from '../api/academico.service';

const mensajeError = (error, fallback) =>
  error.response?.data?.error || error.response?.data?.detail || fallback;

export function usePeriodosEscolares(sedeId) {
  const [periodos, setPeriodos] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [saving, setSaving] = useState(false);
  const [changingId, setChangingId] = useState(null);
  const [resumenCierre, setResumenCierre] = useState(null);
  const abortRef = useRef(null);

  const cargar = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setLoadError(false);
    try {
      const { data } = await getPeriodosEscolares(sedeId ? { sede: sedeId } : {}, controller.signal);
      if (!controller.signal.aborted) setPeriodos(data?.results || data || []);
    } catch (error) {
      if (error.code !== 'ERR_CANCELED' && !controller.signal.aborted) {
        setLoadError(true);
        toast.error('No se pudieron cargar los períodos escolares.');
      }
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, [sedeId]);

  useEffect(() => {
    Promise.resolve().then(cargar);
    return () => abortRef.current?.abort();
  }, [cargar]);

  const guardar = useCallback(async (form, periodoId) => {
    setSaving(true);
    try {
      const payload = { ...form, sede: Number(form.sede || sedeId), estado: form.estado || 'planificado' };
      if (periodoId) await updatePeriodoEscolar(periodoId, payload);
      else await createPeriodoEscolar(payload);
      toast.success(periodoId ? 'Período actualizado.' : 'Período creado como planificado.');
      await cargar();
      return true;
    } catch (error) {
      toast.error(mensajeError(error, 'No se pudo guardar el período. Revisa las fechas y vuelve a intentar.'));
      return false;
    } finally {
      setSaving(false);
    }
  }, [cargar, sedeId]);

  const activar = useCallback(async (id) => {
    setChangingId(id);
    try {
      await activarPeriodoEscolar(id);
      toast.success('Período activado. Ya está disponible en los módulos académicos.');
      await cargar();
      return true;
    } catch (error) {
      toast.error(mensajeError(error, 'No se pudo activar el período.'));
      return false;
    } finally {
      setChangingId(null);
    }
  }, [cargar]);

  const prepararCierre = useCallback(async (id) => {
    setChangingId(id);
    try {
      const { data } = await getResumenCierrePeriodo(id);
      setResumenCierre(data);
      return data;
    } catch (error) {
      toast.error(mensajeError(error, 'No se pudo revisar el período.'));
      return null;
    } finally {
      setChangingId(null);
    }
  }, []);

  const cerrar = useCallback(async (id) => {
    setChangingId(id);
    try {
      await cerrarPeriodoEscolar(id);
      toast.success('Período cerrado. La información académica se conserva.');
      setResumenCierre(null);
      await cargar();
      return true;
    } catch (error) {
      toast.error(mensajeError(error, 'No se pudo cerrar el período.'));
      return false;
    } finally {
      setChangingId(null);
    }
  }, [cargar]);

  return {
    periodos, loading, loadError, saving, changingId, resumenCierre, setResumenCierre,
    guardar, activar, prepararCierre, cerrar, recargar: cargar,
  };
}
