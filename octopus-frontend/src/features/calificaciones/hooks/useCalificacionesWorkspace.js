import { useState, useEffect, useCallback, useRef } from 'react';
import { toast } from 'react-toastify';
import {
  getCalificaciones,
  guardarCalificaciones,
  getHistorialCalificaciones,
} from '../api/calificaciones.service';
import {
  adaptarFilasDesdeApi,
  construirCambiosParaGuardar,
  extraerMensajeErrorAxios,
} from '../utils/calificaciones.adapters';

/**
 * Hook compartido del workspace de calificaciones.
 * Usado tanto en el panel administrativo (/notas) como en el portal docente.
 */
export function useCalificacionesWorkspace({
  materiaId,
  lapsoId,
  origen = null,
  onDirtyChange = null,
}) {
  const [contexto, setContexto] = useState(null);
  const [filas, setFilas] = useState([]);
  const [filasOriginales, setFilasOriginales] = useState([]);
  const [loading, setLoading] = useState(Boolean(materiaId && lapsoId));
  const [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [errorCarga, setErrorCarga] = useState(null);
  const [conflicto, setConflicto] = useState(null); // { codigo, mensaje, version_actual, motor_actual }
  const [celdasConError, setCeldasConError] = useState(() => new Set());

  const [historial, setHistorial] = useState(null);
  const [loadingHistorial, setLoadingHistorial] = useState(false);

  const abortRef = useRef(null);
  const abortHistRef = useRef(null);

  useEffect(() => () => {
    abortRef.current?.abort();
    abortHistRef.current?.abort();
  }, []);

  useEffect(() => {
    onDirtyChange?.(dirty);
  }, [dirty, onDirtyChange]);

  const cargar = useCallback(async () => {
    abortRef.current?.abort();
    setConflicto(null);
    setCeldasConError(new Set());
    setErrorCarga(null);

    if (!materiaId || !lapsoId) {
      setContexto(null);
      setFilas([]);
      setFilasOriginales([]);
      setDirty(false);
      setLoading(false);
      return;
    }

    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setDirty(false);

    try {
      const res = await getCalificaciones(materiaId, lapsoId, controller.signal);
      if (controller.signal.aborted) return;
      const data = res.data;
      const motor = data.motor_activo;
      const adaptadas = adaptarFilasDesdeApi(data.alumnos || [], motor);
      setContexto(data.contexto || null);
      setFilas(adaptadas);
      setFilasOriginales(adaptadas);
    } catch (err) {
      if (err.code === 'ERR_CANCELED' || controller.signal.aborted) return;
      const msg = extraerMensajeErrorAxios(err, 'No se pudieron cargar las calificaciones.');
      setErrorCarga(msg);
      setContexto(null);
      setFilas([]);
      setFilasOriginales([]);
      toast.error(msg);
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, [materiaId, lapsoId]);

  useEffect(() => {
    queueMicrotask(cargar);
  }, [cargar]);

  const cargarHistorial = useCallback(async (alumnoId = null) => {
    if (!materiaId || !lapsoId) return null;
    abortHistRef.current?.abort();
    const controller = new AbortController();
    abortHistRef.current = controller;
    setLoadingHistorial(true);
    try {
      const res = await getHistorialCalificaciones(materiaId, lapsoId, alumnoId, controller.signal);
      if (controller.signal.aborted) return null;
      setHistorial(res.data);
      return res.data;
    } catch (err) {
      if (err.code === 'ERR_CANCELED' || controller.signal.aborted) return null;
      toast.error(extraerMensajeErrorAxios(err, 'No se pudo cargar el historial de calificaciones.'));
      return null;
    } finally {
      if (!controller.signal.aborted) setLoadingHistorial(false);
    }
  }, [materiaId, lapsoId]);

  // Edición en motor legacy (evaluacion_1..4 / observaciones)
  const editarCeldaLegacy = useCallback((alumnoId, campo, valor) => {
    if (campo !== 'observaciones' && valor !== '') {
      const num = parseFloat(valor);
      if (Number.isNaN(num) || num < 0 || num > 20) {
        toast.warning('La nota debe estar entre 0 y 20.');
        return;
      }
    }
    setDirty(true);
    setFilas((prev) => prev.map((f) => {
      if (f.alumno_id !== alumnoId) return f;
      return {
        ...f,
        [campo]: valor,
        estado: 'en_progreso',
        definitiva: null,
        definitiva_literal: null,
        definitiva_letra: null,
        aprobado: null,
        valor_provisional: null,
        valor_literal_provisional: null,
        pendiente_recalculo: true,
      };
    }));
  }, []);

  // Edición en motor por plan (item_id)
  const editarCeldaPlan = useCallback((alumnoId, itemId, valor) => {
    setDirty(true);
    const key = String(itemId);
    setFilas((prev) => prev.map((f) => {
      if (f.alumno_id !== alumnoId) return f;
      return {
        ...f,
        valores: { ...(f.valores || {}), [key]: valor },
        estado: 'en_progreso',
        definitiva: null,
        definitiva_literal: null,
        definitiva_letra: null,
        aprobado: null,
        valor_provisional: null,
        valor_literal_provisional: null,
        pendiente_recalculo: true,
      };
    }));
    setCeldasConError((prev) => {
      const errKey = `${alumnoId}-${itemId}`;
      if (!prev.has(errKey)) return prev;
      const next = new Set(prev);
      next.delete(errKey);
      return next;
    });
  }, []);

  const guardar = useCallback(async ({ motivoAsistencia = '' } = {}) => {
    if (!contexto || !materiaId || !lapsoId) return { ok: false };
    const motorActivo = contexto.motor_activo;
    const tipoEvaluacion = contexto.materia?.tipo_evaluacion || 'numerica';

    const cambios = construirCambiosParaGuardar({
      filas,
      filasOriginales,
      motorActivo,
      tipoEvaluacion,
    });

    if (motorActivo === 'plan' && cambios.length === 0) {
      toast.info('No hay cambios pendientes por guardar.');
      return { ok: true };
    }

    setSaving(true);
    setConflicto(null);
    setCeldasConError(new Set());

    try {
      const res = await guardarCalificaciones({
        materiaId,
        lapsoId,
        motorEsperado: motorActivo,
        versionEsperada: contexto.version,
        motivoAsistencia,
        origen: origen || contexto.origen_sugerido,
        cambios,
      });
      const data = res.data;
      const adaptadas = adaptarFilasDesdeApi(data.alumnos || [], data.motor_activo);
      setContexto(data.contexto || null);
      setFilas(adaptadas);
      setFilasOriginales(adaptadas);
      setDirty(false);
      toast.success('Calificaciones guardadas correctamente.');
      return { ok: true, data };
    } catch (err) {
      const status = err.response?.status;
      const respData = err.response?.data || {};
      if (status === 409 && ['VERSION_CONFLICT', 'MOTOR_CONFLICT'].includes(respData.codigo)) {
        const info = {
          codigo: respData.codigo,
          mensaje: respData.error || 'Las calificaciones cambiaron desde que se cargó la pantalla.',
          version_actual: respData.version_actual,
          motor_actual: respData.motor_actual,
        };
        setConflicto(info);
        toast.warning(info.mensaje);
        return { ok: false, conflicto: info };
      }

      if (Array.isArray(respData.errores) && respData.errores.length) {
        const nuevasErr = new Set();
        respData.errores.forEach((e) => {
          if (e.alumno_id && e.item_id) nuevasErr.add(`${e.alumno_id}-${e.item_id}`);
        });
        setCeldasConError(nuevasErr);
      }

      const msg = extraerMensajeErrorAxios(err, 'No se pudieron guardar las calificaciones.');
      toast.error(msg);
      return { ok: false, error: msg };
    } finally {
      setSaving(false);
    }
  }, [contexto, materiaId, lapsoId, filas, filasOriginales, origen]);

  const descartarCambios = useCallback(() => {
    setFilas(filasOriginales);
    setDirty(false);
    setConflicto(null);
    setCeldasConError(new Set());
  }, [filasOriginales]);

  const recargarTrasConflicto = useCallback(async () => {
    setConflicto(null);
    await cargar();
    toast.info('Contexto actualizado con la versión más reciente.');
  }, [cargar]);

  return {
    contexto,
    filas,
    loading,
    saving,
    dirty,
    errorCarga,
    conflicto,
    celdasConError,
    historial,
    loadingHistorial,
    recargar: cargar,
    cargarHistorial,
    editarCeldaLegacy,
    editarCeldaPlan,
    guardar,
    descartarCambios,
    recargarTrasConflicto,
    limpiarConflicto: () => setConflicto(null),
  };
}
