import { useState, useCallback, useEffect, useRef } from 'react';
import { getDashboardMorosidad } from '../api/dashboardService';
import { useAutoRefresh } from './useAutoRefresh';

/**
 * Serie temporal e índice de morosidad para el dashboard.
 * Soporta granularidad 'mes' | 'semana' | 'dia' y rangos configurables.
 */
export function useDashboardMorosidad({
    granularidad = 'mes',
    dias = 30,
    semanas = 12,
    mes = null,
    anio = null,
    enabled = true,
} = {}) {
    const [data, setData] = useState(null);
    const [loading, setLoading] = useState(Boolean(enabled));
    const [error, setError] = useState(false);
    const abortRef = useRef(null);

    const fetchMorosidad = useCallback(async (signal) => {
        if (!enabled) {
            setLoading(false);
            return;
        }
        setLoading(true);
        setError(false);
        try {
            const params = { granularidad };
            if (granularidad === 'dia') {
                if (mes && anio) {
                    params.mes = mes;
                    params.anio = anio;
                } else {
                    params.dias = dias;
                }
            } else if (granularidad === 'semana') {
                params.semanas = semanas;
            }
            const res = await getDashboardMorosidad(params, signal);
            setData(res ?? null);
        } catch (err) {
            if (err.name === 'CanceledError' || err.name === 'AbortError' || err.code === 'ERR_CANCELED') {
                return;
            }
            setError(true);
        } finally {
            setLoading(false);
        }
    }, [granularidad, dias, semanas, mes, anio, enabled]);

    useEffect(() => {
        const controller = new AbortController();
        abortRef.current = controller;
        fetchMorosidad(controller.signal);
        return () => controller.abort();
    }, [fetchMorosidad]);

    const retry = useCallback(() => {
        abortRef.current?.abort();
        const controller = new AbortController();
        abortRef.current = controller;
        fetchMorosidad(controller.signal);
    }, [fetchMorosidad]);

    useAutoRefresh(retry);

    return {
        data,
        serie: data?.serie ?? [],
        indiceActualPct: data?.indice_actual_pct ?? 0,
        variacionPp: data?.variacion_pp ?? null,
        enMoraActual: data?.en_mora_actual ?? 0,
        totalActual: data?.total_actual ?? 0,
        montoVencidoActualUsd: data?.monto_vencido_actual_usd ?? 0,
        periodoEscolar: data?.periodo_escolar ?? null,
        loading,
        error,
        retry,
    };
}

export default useDashboardMorosidad;
