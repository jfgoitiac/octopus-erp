import { useState, useEffect } from 'react';
import { jwtDecode } from 'jwt-decode';
import axios from 'axios';
import axiosInstance from '../api/apiClient';
import { tokenStore } from '../api/tokenStore';
import { AuthContext } from './AuthContextValue';
import { purgarDatosAsistenciaLocal } from '../portal-docente/utils/asistenciaLocal';
import {
    contarPendientesOfflineUsuario,
    purgarDatosUsuarioOffline,
} from '../utils/consejoOfflineStore';
export { AuthContext } from './AuthContextValue';

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000';
const AUTH_TIMEOUT_MS = 8000;
let bootstrapRefreshPromise = null;

const refreshAccessToken = () => {
    if (!bootstrapRefreshPromise) {
        bootstrapRefreshPromise = axios.post(
            `${API_BASE}/api/token/refresh/`,
            {},
            { withCredentials: true, timeout: AUTH_TIMEOUT_MS }
        ).finally(() => {
            bootstrapRefreshPromise = null;
        });
    }
    return bootstrapRefreshPromise;
};

const extractUserData = (token) => {
    try {
        // NOTA: jwtDecode solo decodifica — la verificacion de firma ocurre en el backend.
        // Esta funcion es solo para extraer datos de UI del access token valido.
        const decoded = jwtDecode(token);
        const isExpired = decoded.exp && decoded.exp * 1000 <= Date.now();
        if (isExpired) return null;
        return {
            username: decoded.username || 'Usuario',
            rol: decoded.rol || 'cajero',
            nombre: decoded.nombre || decoded.username || 'Usuario',
        };
    } catch {
        return null;
    }
};

export const AuthProvider = ({ children }) => {
    const [user, setUser]       = useState(null);
    const [loading, setLoading] = useState(true);
    const isAuthenticated = Boolean(user);

    // Al montar: intenta restaurar sesion via refresh token en cookie HttpOnly.
    // Si la cookie es valida, el backend devuelve un nuevo access token.
    useEffect(() => {
        const silentRefresh = async () => {
            try {
                // Una recarga dentro de la misma pestaña puede continuar aun si
                // la conexión está caída. Solo recurrimos a la cookie cuando el
                // access token falta o ya expiró.
                const cachedToken = tokenStore.get();
                const cachedUser = cachedToken ? extractUserData(cachedToken) : null;
                if (cachedUser) {
                    setUser(cachedUser);
                    return;
                }
                tokenStore.clear();

                // React StrictMode monta dos veces en desarrollo. Compartir la
                // promesa evita rotar/invalidar la misma cookie simultáneamente.
                const res = await refreshAccessToken();
                const token = res.data.access;
                tokenStore.set(token);
                const userData = extractUserData(token);
                if (userData) setUser(userData);
            } catch {
                // Cookie invalida o expirada — el usuario debera iniciar sesion
            } finally {
                setLoading(false);
            }
        };
        silentRefresh();
    }, []);

    useEffect(() => {
        const limpiarDatosAcademicos = () => {
            purgarDatosAsistenciaLocal();
            purgarDatosUsuarioOffline();
        };
        window.addEventListener('octopus:session-cleared', limpiarDatosAcademicos);
        return () => window.removeEventListener('octopus:session-cleared', limpiarDatosAcademicos);
    }, []);

    const login = async (username, password) => {
        const res = await axiosInstance.post('token/', { username, password });
        // El refresh token llega como cookie HttpOnly — el backend ya la establecio.
        // Aqui solo manejamos el access token (memoria unicamente).
        const token = res.data.access;
        tokenStore.set(token);
        const userData = extractUserData(token);
        if (!userData) throw new Error('Token invalido recibido del servidor');
        setUser(userData);
        return userData;
    };

    const logout = async () => {
        // SIGN-04: advertir antes de purgar si existen operaciones offline pendientes en outbox
        const pendientes = await contarPendientesOfflineUsuario(user?.username);
        if (pendientes > 0 && typeof window !== 'undefined' && typeof window.confirm === 'function') {
            const confirmar = window.confirm(
                `Tienes ${pendientes} operación(es) del Consejo de Evaluación pendientes de sincronizar en este dispositivo. `
                + 'Si cierras sesión ahora se eliminarán permanentemente. ¿Deseas cerrar sesión de todos modos?',
            );
            if (!confirmar) return false;
        }
        try {
            // El backend invalida el refresh token y elimina su cookie HttpOnly.
            // Esta llamada debe ocurrir antes de limpiar el access token local,
            // porque el endpoint de logout también exige autenticación.
            await axiosInstance.post('token/logout/');
        } catch {
            // Aunque la API no responda, el dispositivo debe quedar sin acceso
            // local. El usuario podrá volver a autenticarse explícitamente.
        } finally {
            purgarDatosAsistenciaLocal();
            await purgarDatosUsuarioOffline(user?.username);
            tokenStore.clear();
            setUser(null);
        }
        return true;
    };

    return (
        <AuthContext.Provider value={{ user, login, logout, loading, isAuthenticated }}>
            {children}
        </AuthContext.Provider>
    );
};
