import { toast } from 'react-toastify';
import { limpiarServiceWorkersEnDev } from './utils/devServiceWorker';

// Registra el Service Worker al arrancar la app (antes solo se registraba al
// activar push en useWebPush.js, así que cualquier dispositivo que nunca
// activara notificaciones nunca detectaba una versión nueva del panel).
// registerSW() es idempotente: si useWebPush.js ya lo registró, reutiliza el
// mismo registration en vez de crear uno duplicado.
export async function iniciarActualizacionAutomatica() {
  if (!('serviceWorker' in navigator)) return;
  if (await limpiarServiceWorkersEnDev()) return;

  let registerSW;
  try {
    ({ registerSW } = await import('virtual:pwa-register'));
  } catch {
    // En dev sin devOptions.enabled no existe el módulo virtual.
    return;
  }

  registerSW({
    immediate: true,
    onRegisteredSW(swUrl, registration) {
      if (!registration) return;
      const buscarActualizacion = () => {
        registration.update().catch(() => {
          // Si no hay conexión, el siguiente intervalo volverá a intentar.
        });
      };
      buscarActualizacion();
      setInterval(buscarActualizacion, 5 * 60 * 1000);
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') buscarActualizacion();
      });
    },
    onNeedRefresh() {
      toast.info(
        'Hay una nueva versión. Al terminar tus operaciones, cierra todas las pestañas de Octopus y vuelve a abrirlo.',
        { toastId: 'octopus-version-disponible', autoClose: false, closeOnClick: false },
      );
    },
  });
}
