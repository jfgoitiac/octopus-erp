import { useState, useCallback, useEffect, useMemo, useRef } from 'react';
import { toast } from 'react-toastify';
import { getDashboardStats } from '../api/dashboardService';
import { fmt } from '../utils/format';
import { esDatoDesactualizado, extraerMetaDashboard } from '../utils/dashboardMetrics';
import { useAutoRefresh } from './useAutoRefresh';

const DEFAULT_ERROR_MSG = 'No se pudo cargar el resumen. Verifica tu conexión.';

export function useDashboardStats() {
    const [stats, setStats] = useState(null);
    const [loading, setLoading] = useState(true);
    const [refreshing, setRefreshing] = useState(false);
    const [error, setError] = useState(null);
    const [refreshError, setRefreshError] = useState(null);
    const abortRef = useRef(null);
    const hasDataRef = useRef(false);

    useEffect(() => {
        const controller = new AbortController();
        abortRef.current = controller;

        let active = true;
        getDashboardStats(controller.signal)
            .then((data) => {
                if (!active || controller.signal.aborted) return;
                hasDataRef.current = true;
                setStats(data);
                setError(null);
                setRefreshError(null);
            })
            .catch((err) => {
                if (!active || err.name === 'CanceledError' || err.name === 'AbortError') return;
                setError(DEFAULT_ERROR_MSG);
                toast.error(DEFAULT_ERROR_MSG);
            })
            .finally(() => {
                if (!active || controller.signal.aborted) return;
                setLoading(false);
            });

        return () => {
            active = false;
            controller.abort();
        };
    }, []);

    // Cancel any inflight request before firing a new one
    const retry = useCallback(() => {
        abortRef.current?.abort();
        const controller = new AbortController();
        abortRef.current = controller;

        const tieneDatosPrevios = hasDataRef.current;
        if (tieneDatosPrevios) {
            setRefreshing(true);
        } else {
            setError(null);
            setLoading(true);
        }

        getDashboardStats(controller.signal)
            .then((data) => {
                if (controller.signal.aborted) return;
                hasDataRef.current = true;
                setStats(data);
                setError(null);
                setRefreshError(null);
            })
            .catch((err) => {
                if (err.name === 'CanceledError' || err.name === 'AbortError') return;
                if (hasDataRef.current) {
                    setRefreshError('No fue posible actualizar los datos. Se conservan las últimas cifras válidas.');
                } else {
                    setError(DEFAULT_ERROR_MSG);
                }
                toast.error(DEFAULT_ERROR_MSG);
            })
            .finally(() => {
                if (controller.signal.aborted) return;
                setLoading(false);
                setRefreshing(false);
            });
    }, []);

    // Derived data only recomputes when the API response changes,
    // keeping child component props referentially stable between renders.
    const derived = useMemo(() => {
        const meta = extraerMetaDashboard(stats);
        const calculadoEn = meta.calculadoEn;

        if (!stats) {
            return {
                raw: null,
                hasData: false,
                meta,
                calculadoEn,
                totalCobrables: null,
                totalBecados: null,
                tasaBcvFecha: null,
                financialData: [],
                genderData: [],
                totalGender: 0,
                kpi: null,
            };
        }

        const totalCobrables = stats.total_cobrables ?? ((stats.solventes ?? 0) + (stats.morosos ?? 0));
        const totalBecados = stats.total_becados ?? stats.becados ?? 0;
        const totalGender = (stats.masculino ?? 0) + (stats.femenino ?? 0);

        return {
            raw: stats,
            hasData: true,
            meta,
            calculadoEn,
            totalCobrables,
            totalBecados,
            tasaBcvFecha: stats.tasa_bcv_fecha ?? null,
            financialData: [
                { label: 'Solventes', value: stats.solventes ?? 0, color: '#16a34a' },
                { label: 'En mora',   value: stats.morosos   ?? 0, color: '#dc2626' },
                { label: 'Becados',   value: totalBecados,         color: '#7c3aed' },
            ],
            genderData: [
                { label: 'Masculino', value: stats.masculino ?? 0, color: '#2563eb' },
                { label: 'Femenino',  value: stats.femenino  ?? 0, color: '#db2777' },
            ],
            totalGender,
            kpi: {
                totalActivos:   fmt(stats.total_activos   ?? 0),
                totalCobrables: fmt(totalCobrables),
                totalBecados:   fmt(totalBecados),
                inactivos:      fmt(stats.inactivos       ?? 0),
                solventes:      fmt(stats.solventes       ?? 0),
                morosos:        fmt(stats.morosos         ?? 0),
                becados:        fmt(totalBecados),
                cobradoHoyUsd:  `$${fmt(stats.cobrado_hoy_usd   ?? 0, 2)}`,
                cobradoHoyVes:  `Bs. ${fmt(stats.cobrado_hoy_ves ?? 0, 0)}`,
                pagosHoyCount:  fmt(stats.pagos_hoy_count ?? 0),
                tasaBcv:        stats.tasa_bcv > 0 ? `Bs. ${fmt(stats.tasa_bcv, 2)}` : '—',
            },
        };
    }, [stats]);

    const stalePorAntiguedad = derived.hasData && esDatoDesactualizado(derived.calculadoEn);
    const stale = derived.hasData && (Boolean(refreshError) || stalePorAntiguedad);
    const staleMessage = refreshError
        || (stalePorAntiguedad ? 'Han pasado más de 15 minutos desde el último cálculo del servidor.' : null);

    useAutoRefresh(retry);

    return {
        ...derived,
        loading,
        refreshing,
        error,
        stale,
        staleMessage,
        retry,
    };
}
