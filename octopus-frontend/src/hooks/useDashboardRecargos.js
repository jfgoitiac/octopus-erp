import { useState, useCallback, useEffect, useRef } from 'react';
import { getDashboardRecargos } from '../api/dashboardService';
import { useAutoRefresh } from './useAutoRefresh';

/**
 * Métricas de cobro de recargos por pago tardío para el dashboard.
 * Si el colegio no tiene una regla activa de recargo, `activo` es `false`
 * y el bloque se oculta sin mostrar errores.
 */
export function useDashboardRecargos({ periodo = 'mes', enabled = true } = {}) {
    const [data, setData] = useState(null);
    const [loading, setLoading] = useState(Boolean(enabled));
    const [error, setError] = useState(false);
    const abortRef = useRef(null);

    const fetchRecargos = useCallback(async (signal) => {
        if (!enabled) {
            setLoading(false);
            return;
        }
        setLoading(true);
        setError(false);
        try {
            const res = await getDashboardRecargos({ periodo }, signal);
            setData(res ?? null);
        } catch (err) {
            if (err.name === 'CanceledError' || err.name === 'AbortError' || err.code === 'ERR_CANCELED') {
                return;
            }
            setError(true);
        } finally {
            setLoading(false);
        }
    }, [periodo, enabled]);

    useEffect(() => {
        const controller = new AbortController();
        abortRef.current = controller;
        fetchRecargos(controller.signal);
        return () => controller.abort();
    }, [fetchRecargos]);

    const retry = useCallback(() => {
        abortRef.current?.abort();
        const controller = new AbortController();
        abortRef.current = controller;
        fetchRecargos(controller.signal);
    }, [fetchRecargos]);

    useAutoRefresh(retry);

    return {
        activo: Boolean(data?.activo),
        periodo: data?.periodo ?? periodo,
        periodoEtiqueta: data?.periodo_etiqueta ?? '',
        regla: data?.regla ?? null,
        resumen: data?.resumen ?? null,
        loading,
        error,
        retry,
    };
}

export default useDashboardRecargos;
