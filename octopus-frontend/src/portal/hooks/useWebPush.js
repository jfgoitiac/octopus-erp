import { useCallback, useState } from 'react';
import { suscribirPush, desuscribirPush, getEstadoPush } from '../api/notificaciones.service';
import { useBranding } from '../../context/BrandingContext';
import { limpiarServiceWorkersEnDev } from '../../utils/devServiceWorker';

export const isPushSupported = () =>
  typeof window !== 'undefined' &&
  'serviceWorker' in navigator &&
  'PushManager' in window &&
  typeof Notification !== 'undefined';

export function urlBase64ToUint8Array(base64String) {
  const limpio = String(base64String || '').trim();
  const padding = '='.repeat((4 - (limpio.length % 4)) % 4);
  const base64 = (limpio + padding).replace(/-/g, '+').replace(/_/g, '/');
  const rawData = window.atob(base64);
  return Uint8Array.from([...rawData].map((c) => c.charCodeAt(0)));
}

// navigator.serviceWorker.ready nunca rechaza: si el registro falla (sw.js
// caído, origen no seguro) se queda pendiente para siempre y el botón quedaba
// en "Activando…" sin salida.
const SW_READY_TIMEOUT_MS = 15000;

// Registra el Service Worker generado por vite-plugin-pwa (registro manual,
// injectRegister: null en vite.config.js) y espera a que quede activo.
export async function ensureServiceWorkerReady() {
  if (!isPushSupported()) return null;
  if (await limpiarServiceWorkersEnDev()) return null;
  try {
    const { registerSW } = await import('virtual:pwa-register');
    registerSW({ immediate: true });
  } catch {
    // En dev sin devOptions.enabled no existe el módulo virtual — no hay
    // Service Worker que registrar hasta correr sobre un build de producción.
    const existente = await navigator.serviceWorker.getRegistration?.('/');
    if (!existente) return null;
  }
  let timer;
  try {
    return await Promise.race([
      navigator.serviceWorker.ready,
      new Promise((resolve) => { timer = setTimeout(() => resolve(null), SW_READY_TIMEOUT_MS); }),
    ]);
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Clave pública VAPID vigente. Se pide al endpoint autenticado del push
 * porque la de config-colegio/ (BrandingContext) pasa por el cache
 * StaleWhileRevalidate del Service Worker y puede venir vieja tras rotar el
 * par VAPID. Si esa petición falla se usa la de branding.
 */
export async function obtenerClaveVapid(claveBranding) {
  try {
    const { data } = await getEstadoPush();
    return data?.vapid_public_key || claveBranding || '';
  } catch (err) {
    // Un 401 de contraseña temporal no se tapa con la clave de branding:
    // la suscripción igual sería rechazada.
    if (err?.response?.data?.code === 'debe_cambiar_password') throw err;
    return claveBranding || '';
  }
}

const mismosBytes = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);

/**
 * Suscripción del navegador ligada a `clave`. Si ya hay una creada con OTRA
 * clave (se rotó el par VAPID), se reemplaza: reutilizarla dejaba una
 * suscripción "zombie" que el servicio push rechaza (401/403) en cada envío,
 * y llamar a subscribe() con otra clave sin darla de baja lanza
 * InvalidStateError.
 */
export async function obtenerSuscripcionNavegador(registration, clave) {
  const applicationServerKey = urlBase64ToUint8Array(clave);
  const actual = await registration.pushManager.getSubscription();
  if (actual) {
    const claveActual = actual.options?.applicationServerKey;
    if (!claveActual || mismosBytes(new Uint8Array(claveActual), applicationServerKey)) {
      return actual;
    }
    await actual.unsubscribe();
  }
  return registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey });
}

/** Mensaje entendible para el representante a partir del error real. */
export function mensajeErrorPush(err) {
  const datos = err?.response?.data;
  if (datos?.code === 'debe_cambiar_password') {
    return 'Primero cambia tu contraseña temporal; luego podrás activar las notificaciones.';
  }
  if (err?.response) {
    return datos?.error || datos?.detail || 'El servidor no pudo registrar las notificaciones. Intenta de nuevo.';
  }
  if (err?.request || err?.code === 'ECONNABORTED') {
    return 'No hay conexión con el servidor. Revisa tu internet e intenta de nuevo.';
  }
  if (err?.name === 'NotAllowedError') return 'Permiso de notificaciones denegado.';
  if (err?.name === 'AbortError' || err?.name === 'InvalidStateError') {
    return 'El navegador no pudo crear la suscripción push. Recarga la página e intenta de nuevo.';
  }
  return err?.message || 'No se pudieron activar las notificaciones.';
}

/**
 * Da de baja el push de ESTE navegador (backend + navegador). Best-effort:
 * aunque el backend falle, el navegador deja de recibir (y el próximo envío
 * al endpoint muerto lo marca inactivo).
 * @param {string} [token] - access token explícito (ver desuscribirPush)
 */
export async function cancelarPushDelDispositivo(token) {
  if (!isPushSupported()) return;
  const registration = await navigator.serviceWorker.getRegistration('/');
  const subscription = await registration?.pushManager.getSubscription();
  if (!subscription) return;
  await desuscribirPush(subscription.endpoint, token).catch(() => {});
  await subscription.unsubscribe();
}

/**
 * Suscripción/desuscripción a notificaciones Web Push del portal.
 * Fallback esperado: Safari < 16.4 (o cualquier navegador sin PushManager)
 * reporta `supported: false` — el llamador debe mostrar el aviso de que las
 * notificaciones seguirán llegando por email.
 */
export default function useWebPush() {
  const supported = isPushSupported();
  const [permission, setPermission] = useState(supported ? Notification.permission : 'unsupported');
  const [loading, setLoading] = useState(false);
  const { vapidPublicKey } = useBranding();

  const subscribe = useCallback(async (tipos) => {
    if (!supported) throw new Error('Este navegador no soporta notificaciones push.');
    setLoading(true);
    try {
      const permiso = await Notification.requestPermission();
      setPermission(permiso);
      if (permiso !== 'granted') {
        throw new Error('Permiso de notificaciones denegado.');
      }

      const registration = await ensureServiceWorkerReady();
      if (!registration) {
        throw new Error('No se pudo registrar el Service Worker.');
      }

      const clave = await obtenerClaveVapid(vapidPublicKey);
      if (!clave) {
        throw new Error('El servidor no tiene configurado Web Push.');
      }

      const subscription = await obtenerSuscripcionNavegador(registration, clave);
      await suscribirPush(subscription, tipos);
      return true;
    } catch (err) {
      throw new Error(mensajeErrorPush(err));
    } finally {
      setLoading(false);
    }
  }, [supported, vapidPublicKey]);

  const unsubscribe = useCallback(async () => {
    if (!supported) return;
    setLoading(true);
    try {
      await cancelarPushDelDispositivo();
    } finally {
      setLoading(false);
    }
  }, [supported]);

  return { supported, permission, loading, subscribe, unsubscribe };
}
