import { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { getComprobantes } from '../api/portal.service';

/**
 * Comprobantes enviados desde el portal y su estado de revisión.
 *
 * `ultimoPorMensualidad` resuelve, para cada mensualidad, el comprobante más
 * reciente: con él el inicio marca "En revisión" (y no ofrece pagar de nuevo,
 * que el backend rechazaría con 409) o "Rechazado" con el motivo del revisor.
 * Un fallo de esta consulta no bloquea el inicio: se muestra sin estados.
 */
const COOLDOWN_MS = 15 * 1000;

export function useComprobantesPortal() {
  const [comprobantes, setComprobantes] = useState([]);
  const [loading, setLoading] = useState(true);
  const abortRef = useRef(null);
  const ultimaCargaRef = useRef(0);

  const cargar = useCallback(async ({ forzar = true } = {}) => {
    const ahora = Date.now();
    if (!forzar && ahora - ultimaCargaRef.current < COOLDOWN_MS) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const res = await getComprobantes(controller.signal);
      if (!controller.signal.aborted) {
        setComprobantes(res.data || []);
        ultimaCargaRef.current = Date.now();
      }
    } catch {
      // Fallo silencioso: el estado de los comprobantes es complementario.
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    cargar({ forzar: true });
    const alVolverVisible = () => {
      if (document.visibilityState === 'visible') cargar({ forzar: false });
    };
    const alReconectar = () => cargar({ forzar: false });
    const alRefrescarEvento = () => cargar({ forzar: true });
    const alMensajeSw = (event) => {
      if (event.data?.type === 'PORTAL_REFRESH_FINANZAS') cargar({ forzar: true });
    };
    document.addEventListener('visibilitychange', alVolverVisible);
    window.addEventListener('online', alReconectar);
    window.addEventListener('portal:refresh-finanzas', alRefrescarEvento);
    navigator.serviceWorker?.addEventListener?.('message', alMensajeSw);
    return () => {
      document.removeEventListener('visibilitychange', alVolverVisible);
      window.removeEventListener('online', alReconectar);
      window.removeEventListener('portal:refresh-finanzas', alRefrescarEvento);
      navigator.serviceWorker?.removeEventListener?.('message', alMensajeSw);
      abortRef.current?.abort();
    };
  }, [cargar]);

  const ultimoPorMensualidad = useMemo(() => {
    const mapa = {};
    // El backend ordena por fecha de subida descendente: el primero que
    // aparece para cada mensualidad es el más reciente.
    comprobantes.forEach((c) => {
      const ids = c.mensualidad_ids?.length ? c.mensualidad_ids : [c.mensualidad];
      ids.forEach((mensualidadId) => {
        if (!(mensualidadId in mapa)) mapa[mensualidadId] = c;
      });
    });
    return mapa;
  }, [comprobantes]);

  return { comprobantes, ultimoPorMensualidad, loading, recargar: cargar };
}
