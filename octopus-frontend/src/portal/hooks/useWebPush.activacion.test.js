import { describe, it, expect, vi, beforeEach } from 'vitest';
import {
  mensajeErrorPush,
  obtenerClaveVapid,
  obtenerSuscripcionNavegador,
  urlBase64ToUint8Array,
} from './useWebPush';

const m = vi.hoisted(() => ({ estado: vi.fn() }));

vi.mock('../api/notificaciones.service', () => ({
  suscribirPush: vi.fn(),
  desuscribirPush: vi.fn(),
  getEstadoPush: (...a) => m.estado(...a),
}));
vi.mock('../../context/BrandingContext', () => ({ useBranding: () => ({}) }));

// Claves P-256 sin comprimir (65 bytes) de prueba, en base64 url-safe.
const CLAVE_A = `B${'A'.repeat(86)}`;
const CLAVE_B = `B${'Q'.repeat(86)}`;

const errorAxios = (status, data) => Object.assign(new Error(`Request failed with status code ${status}`), {
  response: { status, data },
});

describe('mensajeErrorPush', () => {
  it('explica que falta cambiar la contraseña temporal en vez de "status code 401"', () => {
    const msg = mensajeErrorPush(errorAxios(401, { code: 'debe_cambiar_password', detail: 'x' }));
    expect(msg).toMatch(/contraseña temporal/);
  });

  it('usa el mensaje del backend', () => {
    expect(mensajeErrorPush(errorAxios(400, { error: 'Suscripción inválida' }))).toBe('Suscripción inválida');
  });

  it('sin respuesta del servidor habla de conexión', () => {
    expect(mensajeErrorPush(Object.assign(new Error('Network Error'), { request: {} }))).toMatch(/conexión/);
  });

  it('conserva los mensajes propios del hook', () => {
    expect(mensajeErrorPush(new Error('Permiso de notificaciones denegado.'))).toBe('Permiso de notificaciones denegado.');
  });
});

describe('obtenerClaveVapid', () => {
  beforeEach(() => m.estado.mockReset());

  it('prefiere la clave vigente del endpoint autenticado sobre la de branding (cacheada)', async () => {
    m.estado.mockResolvedValue({ data: { vapid_public_key: 'nueva' } });
    expect(await obtenerClaveVapid('vieja')).toBe('nueva');
  });

  it('si el endpoint falla por red usa la de branding', async () => {
    m.estado.mockImplementationOnce(() => Promise.reject(new Error('red')));
    expect(await obtenerClaveVapid('branding')).toBe('branding');
  });

  it('no oculta el bloqueo por contraseña temporal', async () => {
    m.estado.mockImplementationOnce(() => Promise.reject(errorAxios(401, { code: 'debe_cambiar_password' })));
    await expect(obtenerClaveVapid('branding')).rejects.toBeTruthy();
  });
});

describe('obtenerSuscripcionNavegador', () => {
  const registro = (actual) => ({
    pushManager: {
      getSubscription: vi.fn().mockResolvedValue(actual),
      subscribe: vi.fn().mockResolvedValue({ endpoint: 'nuevo' }),
    },
  });

  it('reutiliza la suscripción creada con la misma clave', async () => {
    const actual = { options: { applicationServerKey: urlBase64ToUint8Array(CLAVE_A).buffer }, unsubscribe: vi.fn() };
    const reg = registro(actual);
    expect(await obtenerSuscripcionNavegador(reg, CLAVE_A)).toBe(actual);
    expect(reg.pushManager.subscribe).not.toHaveBeenCalled();
  });

  it('reemplaza la suscripción "zombie" creada con una clave VAPID anterior', async () => {
    const actual = { options: { applicationServerKey: urlBase64ToUint8Array(CLAVE_B).buffer }, unsubscribe: vi.fn() };
    const reg = registro(actual);
    expect(await obtenerSuscripcionNavegador(reg, CLAVE_A)).toEqual({ endpoint: 'nuevo' });
    expect(actual.unsubscribe).toHaveBeenCalled();
    expect(reg.pushManager.subscribe).toHaveBeenCalledWith(expect.objectContaining({ userVisibleOnly: true }));
  });

  it('sin suscripción previa crea una', async () => {
    const reg = registro(null);
    expect(await obtenerSuscripcionNavegador(reg, CLAVE_A)).toEqual({ endpoint: 'nuevo' });
  });
});
