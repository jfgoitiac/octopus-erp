import apiClient from './apiClient';

// ── Sedes ────────────────────────────────────────────────────────────────────
export const getSedes = () =>
  apiClient.get('multisede/sedes/').then(r => r.data);

export const createSede = (data) =>
  apiClient.post('multisede/sedes/', data).then(r => r.data);

export const updateSede = (id, data) =>
  apiClient.put(`multisede/sedes/${id}/`, data).then(r => r.data);

export const deleteSede = (id) =>
  apiClient.delete(`multisede/sedes/${id}/`).then(r => r.data);

// ── Usuarios por sede ────────────────────────────────────────────────────────
export const getUsuariosSede = (sedeId) =>
  apiClient.get(`multisede/sedes/${sedeId}/usuarios/`).then(r => r.data);

export const asignarUsuarioSede = (sedeId, data) =>
  apiClient.post(`multisede/sedes/${sedeId}/usuarios/`, data).then(r => r.data);

export const revocarUsuarioSede = (sedeId, userId) =>
  apiClient.delete(`multisede/sedes/${sedeId}/usuarios/${userId}/`).then(r => r.data);

// ── Dashboard ────────────────────────────────────────────────────────────────
const parseParamsAndSignal = (paramsOrSignal, maybeSignal) => {
  const isSignal =
    paramsOrSignal &&
    typeof paramsOrSignal === 'object' &&
    'aborted' in paramsOrSignal;
  const rawParams = !isSignal && paramsOrSignal ? paramsOrSignal : undefined;
  const signal = isSignal ? paramsOrSignal : maybeSignal;

  if (!rawParams) return { params: undefined, signal };
  const params = {};
  if (rawParams.mes != null) params.mes = rawParams.mes;
  if (rawParams.anio != null) params.anio = rawParams.anio;
  return { params: Object.keys(params).length ? params : undefined, signal };
};

export const getDashboardConsolidado = (paramsOrSignal, maybeSignal) => {
  const { params, signal } = parseParamsAndSignal(paramsOrSignal, maybeSignal);
  return apiClient.get('multisede/dashboard/', { params, signal }).then(r => r.data);
};

export const getDashboardSede = (sedeId, paramsOrSignal, maybeSignal) => {
  const { params, signal } = parseParamsAndSignal(paramsOrSignal, maybeSignal);
  return apiClient.get(`multisede/dashboard/${sedeId}/`, { params, signal }).then(r => r.data);
};

// ── Normalización de métricas por tamaño de sede ─────────────────────────────
export const calcularMetricasSede = (sede) => {
  const alumnos = Number(sede?.alumnos_activos ?? 0);
  const baseCobrable = Number(sede?.base_cobrable ?? alumnos);
  const morosos = Number(sede?.morosos ?? 0);
  const deudaTotal = Number(sede?.deuda_total_usd ?? 0);
  const pagosMes = Number(sede?.pagos_mes_actual ?? 0);
  const exigibleMes = Number(sede?.exigible_mes_usd ?? 0);

  const tasaMorosidad =
    sede?.tasa_morosidad_pct != null
      ? Number(sede.tasa_morosidad_pct)
      : baseCobrable > 0
        ? (morosos / baseCobrable) * 100
        : 0;

  const deudaPorAlumno =
    sede?.deuda_por_alumno_usd != null
      ? Number(sede.deuda_por_alumno_usd)
      : baseCobrable > 0
        ? deudaTotal / baseCobrable
        : 0;

  const recaudPorAlumno =
    sede?.recaudacion_por_alumno_usd != null
      ? Number(sede.recaudacion_por_alumno_usd)
      : baseCobrable > 0
        ? pagosMes / baseCobrable
        : 0;

  const cumplimiento =
    sede?.cumplimiento_mes_pct != null
      ? Number(sede.cumplimiento_mes_pct)
      : exigibleMes > 0
        ? (pagosMes / exigibleMes) * 100
        : null;

  return {
    alumnos,
    baseCobrable,
    morosos,
    deudaTotal,
    pagosMes,
    tasaMorosidad,
    deudaPorAlumno,
    recaudPorAlumno,
    cumplimiento,
    comprobantesPendientes: Number(sede?.comprobantes_pendientes ?? 0),
  };
};
