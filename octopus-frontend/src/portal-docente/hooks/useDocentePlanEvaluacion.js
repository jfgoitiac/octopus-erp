import { useState, useEffect, useCallback, useRef } from 'react';
import { toast } from 'react-toastify';
import {
  getPlanEvaluacion,
  guardarPlanEvaluacion,
  getNotasPlan,
  guardarNotasPlan,
} from '../api/planEvaluacion.service';

/**
 * Plan de Evaluación (bloques/ítems) + notas cargadas sobre ese plan, para
 * una materia + lapso puntual. Mismo patrón AbortController+loading+toast
 * que los demás hooks del portal docente (ver useDocenteMateriales.js).
 */
export function useDocentePlanEvaluacion(materiaId, lapsoId) {
  const [plan, setPlan] = useState(null);
  const [loadingPlan, setLoadingPlan] = useState(false);
  const [savingPlan, setSavingPlan] = useState(false);
  const [conflictoPlan, setConflictoPlan] = useState(null);
  const [conflictoVersion, setConflictoVersion] = useState(null);

  const [alumnos, setAlumnos] = useState([]);
  const [loadingNotas, setLoadingNotas] = useState(false);
  const [savingNotas, setSavingNotas] = useState(false);

  const abortPlanRef = useRef(null);
  const abortNotasRef = useRef(null);
  useEffect(() => () => {
    abortPlanRef.current?.abort();
    abortNotasRef.current?.abort();
  }, []);

  const fetchPlan = useCallback(async () => {
    abortPlanRef.current?.abort();
    abortNotasRef.current?.abort();
    setPlan(null);
    setAlumnos([]);
    setConflictoPlan(null);
    setConflictoVersion(null);
    if (!materiaId || !lapsoId) {
      setLoadingPlan(false);
      setLoadingNotas(false);
      return;
    }
    const controller = new AbortController();
    abortPlanRef.current = controller;

    setLoadingPlan(true);
    try {
      const res = await getPlanEvaluacion(materiaId, lapsoId, controller.signal);
      if (controller.signal.aborted) return;
      setPlan(res.data || null);
    } catch (err) {
      if (err.code === 'ERR_CANCELED' || controller.signal.aborted) return;
      if (err.response?.status === 404) {
        setPlan(null);
      } else {
        setPlan(null);
        toast.error('No se pudo cargar el plan de evaluación.');
      }
    } finally {
      if (!controller.signal.aborted) setLoadingPlan(false);
    }
  }, [materiaId, lapsoId]);

  useEffect(() => { queueMicrotask(fetchPlan); }, [fetchPlan]);

  const fetchNotas = useCallback(async () => {
    const planCorrespondeAlContexto = plan
      && String(plan.materia_id) === String(materiaId)
      && String(plan.lapso_id) === String(lapsoId);
    if (!materiaId || !lapsoId || !planCorrespondeAlContexto) { setAlumnos([]); return; }
    abortNotasRef.current?.abort();
    const controller = new AbortController();
    abortNotasRef.current = controller;

    setLoadingNotas(true);
    try {
      const res = await getNotasPlan(materiaId, lapsoId, controller.signal);
      if (controller.signal.aborted) return;
      setAlumnos(res.data?.alumnos || []);
    } catch (err) {
      if (err.code === 'ERR_CANCELED' || controller.signal.aborted) return;
      toast.error('No se pudieron cargar las notas del plan.');
    } finally {
      if (!controller.signal.aborted) setLoadingNotas(false);
    }
  }, [materiaId, lapsoId, plan]);

  useEffect(() => { queueMicrotask(fetchNotas); }, [fetchNotas]);

  const guardarPlan = useCallback(async (bloques) => {
    setSavingPlan(true);
    setConflictoPlan(null);
    setConflictoVersion(null);
    try {
      const res = await guardarPlanEvaluacion({
        id: plan?.id ?? null,
        materia_id: materiaId,
        lapso_id: lapsoId,
        bloques,
        expected_version: plan?.version,
      });
      setPlan(res.data);
      toast.success('Plan de evaluación guardado correctamente.');
      return { ok: true, impacto: null };
    } catch (err) {
      if (err.response?.status === 409 && ['PLAN_AFECTA_CALIFICACIONES', 'PLAN_ITEMS_CON_NOTAS'].includes(err.response?.data?.codigo)) {
        const impacto = err.response?.data?.impacto || {};
        setConflictoPlan(impacto);
        toast.warning(err.response?.data?.error || 'El cambio afectaría calificaciones existentes.');
        return { ok: false, impacto };
      }
      if (err.response?.status === 409 && err.response?.data?.codigo === 'PLAN_VERSION_CONFLICT') {
        const conflicto = {
          expected_version: err.response.data.expected_version,
          current_version: err.response.data.current_version,
        };
        setConflictoVersion(conflicto);
        toast.warning('Otra persona actualizó este plan. Recarga la versión más reciente antes de continuar.');
        return { ok: false, impacto: null, conflictoVersion: conflicto };
      }
      const data = err.response?.data;
      let msg = 'No se pudo guardar el plan de evaluación.';
      if (typeof data?.error === 'string' && data.error.trim()) {
        msg = data.error;
      } else if (Array.isArray(data?.error) && data.error.length) {
        msg = data.error.join(' · ');
      } else if (typeof data?.detail === 'string' && data.detail.trim()) {
        msg = data.detail;
      } else if (data && typeof data === 'object') {
        const plano = Object.values(data)
          .flat(3)
          .map((v) => (typeof v === 'string' ? v : (v && typeof v === 'object' ? Object.values(v).flat(2).join(' ') : '')))
          .filter(Boolean);
        if (plano.length) msg = plano[0];
      }
      toast.error(msg);
      return { ok: false, impacto: null };
    } finally {
      setSavingPlan(false);
    }
  }, [plan, materiaId, lapsoId]);

  // El backend siempre responde 200 con {guardadas, errores} — un fallo
  // parcial (ej. una celda con item_id inválido) NO llega como excepción acá,
  // así que hay que inspeccionar el body para dar feedback granular en vez
  // de un solo toast genérico de éxito/error para toda la grilla.
  const guardarNotas = useCallback(async (notas) => {
    setSavingNotas(true);
    try {
      const res = await guardarNotasPlan(materiaId, lapsoId, notas);
      const { guardadas = [], errores = [] } = res.data || {};

      if (errores.length === 0) {
        toast.success('Notas guardadas correctamente.');
      } else if (guardadas.length === 0) {
        toast.error(`No se pudo guardar ninguna nota (${errores.length} error${errores.length === 1 ? '' : 'es'}).`);
      } else {
        toast.warning(`${guardadas.length} nota${guardadas.length === 1 ? '' : 's'} guardada${guardadas.length === 1 ? '' : 's'}, ${errores.length} con error.`);
      }

      await fetchNotas();
      return { ok: errores.length === 0, guardadas, errores };
    } catch (err) {
      const msg = err.response?.data?.error || err.response?.data?.detail || 'No se pudieron guardar las notas.';
      toast.error(msg);
      return { ok: false, guardadas: [], errores: [] };
    } finally {
      setSavingNotas(false);
    }
  }, [materiaId, lapsoId, fetchNotas]);

  return {
    plan, loadingPlan, savingPlan, guardarPlan, refetchPlan: fetchPlan,
    conflictoPlan, limpiarConflictoPlan: () => setConflictoPlan(null),
    conflictoVersion, limpiarConflictoVersion: () => setConflictoVersion(null),
    alumnos, loadingNotas, savingNotas, guardarNotas, refetchNotas: fetchNotas,
  };
}
