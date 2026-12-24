import { useState, useEffect, useCallback } from 'react';
import { toast } from 'react-toastify';
import { useSede } from '../context/SedeContext';

export const mensajeErrorInteligente = (err) =>
    err?.response?.data?.detail || 'No se pudo completar la acción. Intenta de nuevo.';

export const INTERVALO_REFRESCO_MS = 60_000;

/**
 * Carga datos de Cobranza Inteligente para la sede activa.
 * `apagada` = el backend respondió 409 (módulo apagado en esa sede).
 *
 * Se mantiene al día solo: vuelve a pedir los datos al regresar a la pestaña y
 * cada minuto mientras esté visible. Si una recarga falla teniendo datos
 * válidos previos, conserva los datos visibles, marca `stale = true` y notifica
 * con toast; `loading` solo es true al cargar por primera vez o cambiar de sede.
 */
export function useCargaInteligente(cargador) {
    const { sedeActiva } = useSede();
    const sedeId = sedeActiva?.id ?? null;
    const [estado, setEstado] = useState({
        sedeId: undefined,
        data: null,
        apagada: false,
        error: null,
        stale: false,
        version: -1,
    });
    const [version, setVersion] = useState(0);

    useEffect(() => {
        const controller = new AbortController();
        cargador(sedeId, controller.signal)
            .then(res => setEstado({
                sedeId,
                data: res.data,
                apagada: false,
                error: null,
                stale: false,
                version,
            }))
            .catch(err => {
                if (err?.code === 'ERR_CANCELED' || err?.name === 'CanceledError') return;
                const apagada = err?.response?.status === 409;
                if (apagada) {
                    setEstado({
                        sedeId,
                        data: null,
                        apagada: true,
                        error: null,
                        stale: false,
                        version,
                    });
                    return;
                }
                const msg = mensajeErrorInteligente(err);
                setEstado(prev => {
                    const tieneDatosPrevios = prev.sedeId === sedeId && prev.data !== null;
                    if (tieneDatosPrevios) {
                        return {
                            ...prev,
                            error: msg,
                            stale: true,
                            version,
                        };
                    }
                    return {
                        sedeId,
                        data: null,
                        apagada: false,
                        error: msg,
                        stale: false,
                        version,
                    };
                });
                toast.error(msg);
            });
        return () => controller.abort();
    }, [cargador, sedeId, version]);

    const recargar = useCallback(() => setVersion(v => v + 1), []);

    useEffect(() => {
        const refrescar = () => {
            if (document.visibilityState === 'visible') recargar();
        };
        const timer = setInterval(refrescar, INTERVALO_REFRESCO_MS);
        document.addEventListener('visibilitychange', refrescar);
        return () => {
            clearInterval(timer);
            document.removeEventListener('visibilitychange', refrescar);
        };
    }, [recargar]);

    const loading = estado.sedeId !== sedeId;
    const refreshing = !loading && estado.version !== version;
    return {
        data: loading ? null : estado.data,
        apagada: !loading && estado.apagada,
        error: loading ? null : estado.error,
        stale: !loading && estado.stale,
        loading,
        refreshing,
        recargar,
        sedeId,
    };
}
