import { useState, useEffect, useCallback, useRef } from 'react';
import { toast } from 'react-toastify';
import {
  getDocentesAlumnoPortal,
  getMensajesPortal,
  enviarMensajePortal,
  marcarMensajeLeidoPortal,
} from '../api/comunicacion.service';

/**
 * Carga la lista de docentes disponibles (con sus materias, último mensaje
 * y contador de no leídos) para iniciar o continuar conversaciones sobre
 * un alumno específico.
 */
export function usePortalDocentesChat(alumnoId) {
  const [docentes, setDocentes] = useState([]);
  const [loading, setLoading] = useState(true);

  const abortRef = useRef(null);
  useEffect(() => () => abortRef.current?.abort(), []);

  const fetchDocentes = useCallback(async () => {
    if (!alumnoId) {
      setDocentes([]);
      setLoading(false);
      return;
    }
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    try {
      const res = await getDocentesAlumnoPortal(alumnoId, controller.signal);
      if (controller.signal.aborted) return;
      setDocentes(res.data || []);
    } catch (err) {
      if (err.name === 'CanceledError' || err.code === 'ERR_CANCELED') return;
      toast.error('No se pudieron cargar los profesores.');
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, [alumnoId]);

  useEffect(() => {
    fetchDocentes();
  }, [fetchDocentes]);

  return { docentes, loading, refetch: fetchDocentes };
}

/**
 * Hilo de mensajes entre el representante autenticado y un docente puntual
 * sobre un alumno. Si `docenteId` es null, no carga mensajes hasta elegir
 * un profesor.
 */
export function usePortalMensajes(alumnoId, docenteId = null) {
  const [mensajes, setMensajes] = useState([]);
  const [loading, setLoading] = useState(false);
  const [enviando, setEnviando] = useState(false);

  const abortRef = useRef(null);
  useEffect(() => () => abortRef.current?.abort(), []);

  const fetchMensajes = useCallback(async () => {
    if (!alumnoId || !docenteId) {
      setMensajes([]);
      setLoading(false);
      return;
    }
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    try {
      const res = await getMensajesPortal(alumnoId, docenteId, controller.signal);
      if (controller.signal.aborted) return;
      setMensajes(res.data || []);
    } catch (err) {
      if (err.name === 'CanceledError' || err.code === 'ERR_CANCELED') return;
      toast.error('No se pudieron cargar los mensajes.');
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, [alumnoId, docenteId]);

  useEffect(() => {
    fetchMensajes();
  }, [fetchMensajes]);

  const enviar = useCallback(async (cuerpo) => {
    if (!alumnoId || !docenteId) return false;
    setEnviando(true);
    try {
      const res = await enviarMensajePortal({
        alumno_id: alumnoId,
        docente_id: docenteId,
        cuerpo,
      });
      setMensajes((prev) => [...prev, res.data]);
      return true;
    } catch (err) {
      const msg = err.response?.data?.error || 'No se pudo enviar el mensaje.';
      toast.error(msg);
      return false;
    } finally {
      setEnviando(false);
    }
  }, [alumnoId, docenteId]);

  const marcarLeido = useCallback(async (id) => {
    try {
      await marcarMensajeLeidoPortal(id);
      setMensajes((prev) => prev.map((m) => (m.id === id ? { ...m, leido: true } : m)));
    } catch {
      // silencioso
    }
  }, []);

  return { mensajes, loading, enviando, enviar, marcarLeido, refetch: fetchMensajes };
}
