import { createContext, useState, useEffect, useContext, useCallback } from 'react';
import axios from 'axios';
import { jwtDecode } from 'jwt-decode';
import portalClient, { DEBE_CAMBIAR_PASSWORD_KEY, EVENTO_DEBE_CAMBIAR_PASSWORD } from '../api/portalClient';
import { cancelarPushDelDispositivo } from '../hooks/useWebPush';

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000';
const AUTH_TIMEOUT_MS = 8000;

// Contraseña temporal pendiente de cambio. Mientras esté marcada, el backend
// (portal/authentication.py) responde 401 `debe_cambiar_password` a todo
// salvo cambiar-contrasena/, así que la UI no debe ofrecer nada que llame a
// la API (en particular, activar las notificaciones push). Se guarda en
// localStorage para que sobreviva a una recarga de la página. Las constantes
// viven en portalClient.js porque su interceptor también la marca.
const leerDebeCambiarPassword = () => {
  try {
    return localStorage.getItem(DEBE_CAMBIAR_PASSWORD_KEY) === '1';
  } catch {
    return false;
  }
};

const guardarDebeCambiarPassword = (valor) => {
  if (valor) localStorage.setItem(DEBE_CAMBIAR_PASSWORD_KEY, '1');
  else localStorage.removeItem(DEBE_CAMBIAR_PASSWORD_KEY);
};

export const PortalAuthContext = createContext(null);

export const PortalAuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [debeCambiarPassword, setDebeCambiarPassword] = useState(leerDebeCambiarPassword);
  const isAuthenticated = Boolean(user);

  // portalClient avisa con este evento si el backend responde 401
  // `debe_cambiar_password` (ej. la marca se perdió o el admin reseteó la
  // clave con la sesión abierta).
  useEffect(() => {
    const marcar = () => setDebeCambiarPassword(true);
    window.addEventListener(EVENTO_DEBE_CAMBIAR_PASSWORD, marcar);
    return () => window.removeEventListener(EVENTO_DEBE_CAMBIAR_PASSWORD, marcar);
  }, []);

  const marcarContrasenaCambiada = useCallback(() => {
    guardarDebeCambiarPassword(false);
    setDebeCambiarPassword(false);
  }, []);

  const extractUserData = (token) => {
    try {
      const decoded = jwtDecode(token);
      const isExpired = decoded.exp && decoded.exp * 1000 <= Date.now();
      if (isExpired) return null;

      return {
        representante_id: decoded.representante_id || null,
        nombre: decoded.nombre || 'Representante',
        apellido: decoded.apellido || '',
        cedula: decoded.cedula || '',
      };
    } catch {
      return null;
    }
  };

  // Al montar: intenta restaurar sesión.
  // Si el access token está vigente lo usa directamente.
  // Si está expirado (o no existe), intenta un silent refresh: el refresh
  // token ya no vive en localStorage, viaja solo en la cookie HttpOnly
  // `portal_refresh_token` que el navegador adjunta solo (withCredentials).
  useEffect(() => {
    const silentRefresh = async () => {
      const token = localStorage.getItem('portal_token');

      if (token) {
        const userData = extractUserData(token);
        if (userData) {
          setUser(userData);
          setLoading(false);
          return;
        }
      }

      // PortalAuthProvider envuelve toda la app (ver AppProviders.jsx), no
      // solo /portal — sin este filtro, cada carga del panel admin dispara
      // un refresh contra un endpoint del portal de representantes cuya
      // cookie httpOnly no existe ahí, generando un 401 inevitable en cada
      // ruta ajena al portal.
      if (!window.location.pathname.startsWith('/portal')) {
        setLoading(false);
        return;
      }

      try {
        const res = await axios.post(
          `${API_BASE}/api/portal/token/refresh/`,
          {},
          { withCredentials: true, timeout: AUTH_TIMEOUT_MS }
        );
        const newAccessToken = res.data.access;
        localStorage.setItem('portal_token', newAccessToken);
        const userData = extractUserData(newAccessToken);
        if (userData) setUser(userData);
      } catch {
        // Refresh expirado, inválido o cookie inexistente — fuerza re-login
        localStorage.removeItem('portal_token');
      }

      setLoading(false);
    };

    silentRefresh();
  }, []);

  /**
   * Login del representante.
   * @param {string} cedulaOEmail
   * @param {string} password
   */
  const login = async (cedulaOEmail, password) => {
    const res = await portalClient.post('token/', {
      cedula_o_email: cedulaOEmail,
      contrasena: password,
    });
    // El refresh token ya no viene en el body: el backend lo setea directo
    // en la cookie HttpOnly `portal_refresh_token` (ver portal/views.py).
    const { access, debe_cambiar_password } = res.data;
    localStorage.setItem('portal_token', access);
    const userData = extractUserData(access);
    if (!userData) throw new Error('Token inválido recibido del servidor');
    guardarDebeCambiarPassword(Boolean(debe_cambiar_password));
    setDebeCambiarPassword(Boolean(debe_cambiar_password));
    setUser(userData);
    return { debeCambiarPassword: Boolean(debe_cambiar_password) };
  };

  const logout = () => {
    // Best-effort: invalida (blacklist) el refresh y borra la cookie en el
    // backend. No se espera la respuesta para no bloquear el logout local
    // si la red falla — el estado del cliente se limpia de todas formas.
    portalClient.post('logout/').catch(() => {});
    // En un celular compartido, los avisos (montos, motivos de rechazo) de
    // esta cuenta no deben seguir llegando a quien entre después.
    cancelarPushDelDispositivo(localStorage.getItem('portal_token')).catch(() => {});
    localStorage.removeItem('portal_token');
    guardarDebeCambiarPassword(false);
    setDebeCambiarPassword(false);
    // Las versiones anteriores guardaban respuestas privadas del portal en
    // Cache Storage. Se eliminan al salir para evitar datos cruzados en
    // dispositivos compartidos; las versiones nuevas solo cachean recursos
    // públicos y estáticos.
    if ('caches' in window) {
      caches.delete('portal-api-cache').catch(() => {});
    }
    setUser(null);
  };

  return (
    <PortalAuthContext.Provider
      value={{ user, login, logout, loading, isAuthenticated, debeCambiarPassword, marcarContrasenaCambiada }}
    >
      {children}
    </PortalAuthContext.Provider>
  );
};

export const usePortalAuth = () => useContext(PortalAuthContext);
