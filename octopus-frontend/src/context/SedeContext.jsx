import { createContext, useContext, useState, useEffect, useCallback } from 'react';
import apiClient from '../api/apiClient';
import { tokenStore } from '../api/tokenStore';
import { AuthContext } from './AuthContextValue';

// eslint-disable-next-line react-refresh/only-export-components
export const SedeContext = createContext(null);

export const SedeProvider = ({ children }) => {
  const auth = useContext(AuthContext);
  const isAuthenticated = Boolean(auth?.isAuthenticated);
  const authLoading = Boolean(auth?.loading);

  const [sedeActiva, setSedeActiva] = useState(null);
  const [sedes, setSedes] = useState([]);
  const [loadingSedes, setLoadingSedes] = useState(false);

  const aplicarListaSedes = useCallback((lista) => {
    setSedes(lista);
    const savedId = localStorage.getItem('sede_activa_id');
    const encontrada = savedId
      ? lista.find((s) => String(s.id) === String(savedId))
      : null;
    if (encontrada) {
      setSedeActiva(encontrada);
    } else if (lista.length === 1) {
      setSedeActiva(lista[0]);
    } else {
      setSedeActiva(null);
    }
  }, []);

  const cargarSedes = useCallback(async () => {
    if (!tokenStore.get()) return;
    setLoadingSedes(true);
    try {
      const res = await apiClient.get('multisede/sedes/');
      const lista = Array.isArray(res.data)
        ? res.data
        : (res.data?.results || []);
      aplicarListaSedes(lista);
    } catch {
      // 403/401 = usuario sin sedes multi, no es error crítico
      setSedes([]);
    } finally {
      setLoadingSedes(false);
    }
  }, [aplicarListaSedes]);

  useEffect(() => {
    if (authLoading) return;
    let cancelled = false;

    const syncSedes = async () => {
      if (!isAuthenticated || !tokenStore.get()) {
        if (!cancelled) {
          setSedes([]);
          setSedeActiva(null);
          setLoadingSedes(false);
        }
        return;
      }
      setLoadingSedes(true);
      try {
        const res = await apiClient.get('multisede/sedes/');
        if (cancelled) return;
        const lista = Array.isArray(res.data)
          ? res.data
          : (res.data?.results || []);
        aplicarListaSedes(lista);
      } catch {
        if (!cancelled) setSedes([]);
      } finally {
        if (!cancelled) setLoadingSedes(false);
      }
    };

    syncSedes();
    return () => { cancelled = true; };
  }, [authLoading, isAuthenticated, aplicarListaSedes]);

  const cambiarSede = useCallback((sede) => {
    setSedeActiva(sede);
    if (sede) localStorage.setItem('sede_activa_id', String(sede.id));
    else localStorage.removeItem('sede_activa_id');
  }, []);

  const limpiarSedes = useCallback(() => {
    setSedes([]);
    setSedeActiva(null);
    localStorage.removeItem('sede_activa_id');
  }, []);

  return (
    <SedeContext.Provider value={{
      sedeActiva, sedes, setSedes,
      cambiarSede, loadingSedes,
      cargarSedes, limpiarSedes,
    }}>
      {children}
    </SedeContext.Provider>
  );
};

// eslint-disable-next-line react-refresh/only-export-components
export const useSede = () => useContext(SedeContext);
