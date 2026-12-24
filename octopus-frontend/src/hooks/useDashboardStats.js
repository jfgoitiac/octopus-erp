import { useState, useCallback, useEffect, useMemo, useRef } from 'react';
import { toast } from 'react-toastify';
import axiosInstance from '../api/apiClient';
import { useSede } from '../context/SedeContext';
import { fmt } from '../utils/format';
import { useAutoRefresh } from './useAutoRefresh';

const toNumberOrNull = (val) => {
    if (val === null || val === undefined || val === '') return null;
    const n = Number(val);
    return Number.isFinite(n) ? n : null;
};

export function useDashboardStats() {
    const sedeCtx = useSede();
    const sedeActiva = sedeCtx?.sedeActiva ?? null;
    const sedeId = sedeActiva?.id ?? null;

    const [stats, setStats] = useState(null);
    const [loading, setLoading] = useState(true);
    const [refreshing, setRefreshing] = useState(false);
    const [error, setError] = useState(false);
    const [refreshError, setRefreshError] = useState(false);
    const [consultadoEn, setConsultadoEn] = useState(null);
    const [refreshTick, setRefreshTick] = useState(0);

    const hasDataRef = useRef(false);

    useEffect(() => {
        const controller = new AbortController();
        const run = async () => {
            try {
                const params = sedeId ? { sede: sedeId } : undefined;
                const response = await axiosInstance.get('cobranza/stats/', { params, signal: controller.signal });
                const data = response.data ?? {};
                hasDataRef.current = true;
                setStats(data);
                setConsultadoEn(new Date());
                setError(false);
                setRefreshError(false);
            } catch (err) {
                if (err?.name === 'CanceledError' || err?.name === 'AbortError' || err?.code === 'ERR_CANCELED') {
                    return;
                }
                if (!hasDataRef.current) {
                    setError(true);
                    toast.error('No se pudo cargar el resumen. Verifica tu conexión.');
                } else {
                    setRefreshError(true);
                }
            } finally {
                if (!controller.signal.aborted) {
                    setLoading(false);
                    setRefreshing(false);
                }
            }
        };
        void run();
        return () => controller.abort();
    }, [sedeId, refreshTick]);

    const retry = useCallback(() => {
        if (!hasDataRef.current) {
            setLoading(true);
            setError(false);
        } else {
            setRefreshing(true);
            setRefreshError(false);
        }
        setRefreshTick((t) => t + 1);
    }, []);

    const derived = useMemo(() => {
        const s = stats ?? {};
        const solventesNum = Number(s.solventes ?? 0);
        const morososNum = Number(s.morosos ?? 0);
        const becadosNum = Number(s.becados ?? 0);
        const inactivosNum = Number(s.inactivos ?? 0);
        const totalActivosNum = Number(s.total_activos ?? 0);

        const baseCobrableNum = toNumberOrNull(s.base_cobrable) ?? (solventesNum + morososNum);
        const porcentajeSolvenciaNum = toNumberOrNull(s.porcentaje_solvencia) ?? (
            baseCobrableNum > 0
                ? Number(((solventesNum / baseCobrableNum) * 100).toFixed(1))
                : 0
        );

        const pagosHoyCountNum = Number(s.pagos_hoy_count ?? 0);
        const cobradoHoyTotalUsdNum = toNumberOrNull(s.cobrado_hoy_total_usd) ?? Number(s.cobrado_hoy_usd ?? 0);
        const cobradoHoyVesNum = toNumberOrNull(s.cobrado_hoy_ves_puro) ?? Number(s.cobrado_hoy_ves ?? 0);
        const tasaBcvNum = Number(s.tasa_bcv ?? 0);

        const recaudacionMes = s.recaudacion_mes && typeof s.recaudacion_mes === 'object'
            ? {
                mes: s.recaudacion_mes.mes ?? null,
                anio: s.recaudacion_mes.anio ?? null,
                exigibleUsd: toNumberOrNull(s.recaudacion_mes.exigible_usd),
                cobradoDevengoUsd: toNumberOrNull(s.recaudacion_mes.cobrado_devengo_usd),
                cumplimientoPct: toNumberOrNull(s.recaudacion_mes.cumplimiento_pct),
                cajaUsd: toNumberOrNull(s.recaudacion_mes.caja_usd),
                cajaMesAnteriorUsd: toNumberOrNull(s.recaudacion_mes.caja_mes_anterior_usd),
                variacionCajaPct: toNumberOrNull(s.recaudacion_mes.variacion_caja_pct),
            }
            : null;

        const cartera = s.cartera && typeof s.cartera === 'object'
            ? {
                vencidaUsd: toNumberOrNull(s.cartera.vencida_usd),
                vencidaCuotas: toNumberOrNull(s.cartera.vencida_cuotas),
                vencidaAlumnos: toNumberOrNull(s.cartera.vencida_alumnos),
                porVencer30dUsd: toNumberOrNull(s.cartera.por_vencer_30d_usd),
                porVencer5dAlumnos: toNumberOrNull(s.cartera.por_vencer_5d_alumnos),
                porVencer5dUsd: toNumberOrNull(s.cartera.por_vencer_5d_usd),
                moraMayor30dUsd: toNumberOrNull(s.cartera.mora_mayor_30d_usd),
                moraMayor30dAlumnos: toNumberOrNull(s.cartera.mora_mayor_30d_alumnos),
            }
            : null;

        const pendientesOperativos = s.pendientes_operativos && typeof s.pendientes_operativos === 'object'
            ? {
                comprobantesPorRevisar: toNumberOrNull(s.pendientes_operativos.comprobantes_por_revisar),
                comprobantesMontoUsd: toNumberOrNull(s.pendientes_operativos.comprobantes_monto_usd),
                comprobantesMasAntiguoDias: toNumberOrNull(s.pendientes_operativos.comprobantes_mas_antiguo_dias),
                pagosEnRevision: toNumberOrNull(s.pendientes_operativos.pagos_en_revision),
            }
            : null;

        const topGradosMora = Array.isArray(s.top_grados_mora)
            ? s.top_grados_mora
            : null;

        return {
            raw: s,
            hasData: Boolean(stats),
            periodoEscolar: s.periodo_escolar ?? null,
            tasaBcvFecha: s.tasa_bcv_fecha ?? null,
            tasaBcvFuente: s.tasa_bcv_fuente ?? null,
            recaudacionMes,
            cartera,
            pendientesOperativos,
            topGradosMora,
            nums: {
                totalActivos: totalActivosNum,
                inactivos: inactivosNum,
                becados: becadosNum,
                solventes: solventesNum,
                morosos: morososNum,
                baseCobrable: baseCobrableNum,
                porcentajeSolvencia: porcentajeSolvenciaNum,
                pagosHoyCount: pagosHoyCountNum,
                cobradoHoyTotalUsd: cobradoHoyTotalUsdNum,
                cobradoHoyVes: cobradoHoyVesNum,
                tasaBcv: tasaBcvNum,
            },
            kpi: {
                totalActivos: fmt(totalActivosNum),
                inactivos: fmt(inactivosNum),
                solventes: fmt(solventesNum),
                morosos: fmt(morososNum),
                becados: fmt(becadosNum),
                baseCobrable: fmt(baseCobrableNum),
                porcentajeSolvencia: `${porcentajeSolvenciaNum.toFixed(1)}%`,
                cobradoHoyUsd: `$${fmt(cobradoHoyTotalUsdNum, 2)}`,
                cobradoHoyVes: `Bs. ${fmt(cobradoHoyVesNum, 2)}`,
                pagosHoyCount: fmt(pagosHoyCountNum),
                tasaBcv: tasaBcvNum > 0 ? `Bs. ${fmt(tasaBcvNum, 2)}` : '—',
            },
        };
    }, [stats]);

    useAutoRefresh(retry);

    return {
        ...derived,
        sedeActiva,
        loading,
        refreshing,
        error,
        refreshError,
        consultadoEn,
        retry,
    };
}
