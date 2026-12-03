import { useState, useEffect, useCallback, useMemo } from 'react';
import { toast } from 'react-toastify';
import { ArrowLeft, ChevronRight, MessageCircle, UserRound } from 'lucide-react';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import { getDashboard } from '../api/portal.service';
import { usePortalDocentesChat, usePortalMensajes } from '../hooks/usePortalMensajes';
import { useAlumnoActivo } from '../context/AlumnoActivoContext';
import EstudianteSelector from '../components/EstudianteSelector';
import SkeletonCard from '../components/SkeletonCard';
import ChatMensajes from '../../components/mensajes/ChatMensajes';

const formatFechaCorta = (fechaStr) => {
  try {
    return format(new Date(fechaStr), 'd MMM, HH:mm', { locale: es });
  } catch {
    return fechaStr;
  }
};

const inicialesDe = (nombre = '') => {
  const partes = nombre.trim().split(/\s+/).filter(Boolean);
  if (!partes.length) return '?';
  if (partes.length === 1) return partes[0].slice(0, 2).toUpperCase();
  return `${partes[0][0]}${partes[1][0]}`.toUpperCase();
};

const PortalMensajes = () => {
  const [alumnos, setAlumnos] = useState([]);
  const { alumnoActivo, setAlumnoActivo, sincronizarConLista } = useAlumnoActivo();
  const [loadingAlumnos, setLoadingAlumnos] = useState(true);
  const [docenteActivo, setDocenteActivo] = useState(null);

  const cargarAlumnos = useCallback(async (signal) => {
    setLoadingAlumnos(true);
    try {
      const res = await getDashboard(signal);
      const lista = res.data?.alumnos || [];
      setAlumnos(lista);
      sincronizarConLista(lista);
    } catch (err) {
      if (err.name === 'CanceledError' || err.code === 'ERR_CANCELED') return;
      toast.error('No se pudo cargar la información.');
    } finally {
      setLoadingAlumnos(false);
    }
  }, [sincronizarConLista]);

  useEffect(() => {
    const controller = new AbortController();
    cargarAlumnos(controller.signal);
    return () => controller.abort();
  }, [cargarAlumnos]);

  // Al cambiar de hijo, volvemos a la lista de profesores de ese hijo.
  const handleSelectAlumno = (alumno) => {
    setAlumnoActivo(alumno);
    setDocenteActivo(null);
  };

  const { docentes, loading: loadingDocentes, refetch: refetchDocentes } = usePortalDocentesChat(alumnoActivo?.id);
  const { mensajes, loading: loadingMensajes, enviando, enviar, marcarLeido } = usePortalMensajes(
    alumnoActivo?.id,
    docenteActivo?.docente_id,
  );

  useEffect(() => {
    const noLeidos = mensajes.filter((m) => !m.leido && !m.es_propio);
    if (!noLeidos.length) return;
    Promise.all(noLeidos.map((m) => marcarLeido(m.id))).then(() => {
      refetchDocentes();
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mensajes.length, alumnoActivo?.id, docenteActivo?.docente_id]);

  const handleEnviar = async (cuerpo) => {
    const ok = await enviar(cuerpo);
    if (ok) refetchDocentes();
    return ok;
  };

  const totalNoLeidos = useMemo(
    () => docentes.reduce((acc, d) => acc + (d.no_leidos || 0), 0),
    [docentes],
  );

  // Vista de conversación activa con un profesor puntual
  if (alumnoActivo && docenteActivo) {
    const subtituloMaterias = docenteActivo.materias?.length
      ? ` · ${docenteActivo.materias.join(', ')}`
      : '';
    return (
      <div className="space-y-3">
        <button
          type="button"
          onClick={() => setDocenteActivo(null)}
          className="flex items-center gap-1.5 text-sm text-[var(--ash)] hover:text-[var(--jet-mid)] transition-colors min-h-[44px]"
        >
          <ArrowLeft size={16} aria-hidden="true" /> Profesores de {alumnoActivo.nombre}
        </button>
        <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] overflow-hidden" style={{ height: '68dvh' }}>
          <ChatMensajes
            mensajes={mensajes}
            loading={loadingMensajes}
            enviando={enviando}
            onEnviar={handleEnviar}
            tituloConversacion={`${docenteActivo.nombre_completo}${subtituloMaterias}`}
            placeholder={`Escribe a ${docenteActivo.nombre_completo}...`}
          />
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-lg font-bold text-[var(--jet)] flex items-center gap-2">
          <MessageCircle size={20} className="text-[var(--portal-primary)]" aria-hidden="true" />
          Mensajes
          {totalNoLeidos > 0 && (
            <span className="text-[10px] font-bold bg-[var(--portal-primary)] text-white rounded-full px-1.5 py-0.5 min-w-5 text-center">
              {totalNoLeidos}
            </span>
          )}
        </h1>
        <p className="text-xs text-[var(--ash)] mt-0.5">
          Elige un profesor para iniciar o continuar una conversación
        </p>
      </div>

      {loadingAlumnos ? (
        <div className="h-10 w-28 bg-[var(--surface-sunken)] rounded-full animate-pulse" />
      ) : (
        <EstudianteSelector alumnos={alumnos} alumnoActivo={alumnoActivo} onSelect={handleSelectAlumno} />
      )}

      {!alumnoActivo ? (
        <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] p-8 text-center text-[var(--ash)]">
          <MessageCircle size={32} className="opacity-30 mx-auto mb-2" aria-hidden="true" />
          <p className="text-sm">No hay alumnos asociados a tu cuenta.</p>
        </div>
      ) : loadingDocentes ? (
        <div className="space-y-2.5">
          {[1, 2, 3].map((i) => <SkeletonCard key={i} lines={2} />)}
        </div>
      ) : docentes.length === 0 ? (
        <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] p-8 text-center text-[var(--ash)]">
          <UserRound size={32} className="opacity-30 mx-auto mb-2" aria-hidden="true" />
          <p className="text-sm font-medium text-[var(--jet-mid)]">
            No hay profesores asignados a la sección de {alumnoActivo.nombre} todavía.
          </p>
          <p className="text-xs mt-1">
            Cuando el colegio asigne docentes a su sección, podrás escribirles desde aquí.
          </p>
        </div>
      ) : (
        <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] overflow-hidden divide-y divide-[var(--border)]">
          {docentes.map((docente) => {
            const ultimo = docente.ultimo_mensaje;
            return (
              <button
                key={docente.docente_id}
                type="button"
                onClick={() => setDocenteActivo(docente)}
                className="w-full text-left px-4 py-3.5 hover:bg-[var(--surface-sunken)] transition-colors flex items-center gap-3 min-h-[68px]"
              >
                {docente.foto ? (
                  <img
                    src={docente.foto}
                    alt=""
                    className="w-10 h-10 rounded-full object-cover flex-shrink-0 border border-[var(--border)]"
                  />
                ) : (
                  <span
                    className="w-10 h-10 rounded-full bg-[var(--portal-tint)] text-[var(--portal-tint-ink)] text-xs font-bold flex items-center justify-center flex-shrink-0"
                    aria-hidden="true"
                  >
                    {inicialesDe(docente.nombre_completo)}
                  </span>
                )}

                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-sm font-semibold text-[var(--jet)] truncate">
                      {docente.nombre_completo}
                    </p>
                    {ultimo?.fecha && (
                      <span className="text-[11px] text-[var(--ash)] flex-shrink-0">
                        {formatFechaCorta(ultimo.fecha)}
                      </span>
                    )}
                  </div>
                  {docente.materias?.length > 0 && (
                    <p className="text-xs text-[var(--portal-tint-ink)] font-medium truncate">
                      {docente.materias.join(' · ')}
                    </p>
                  )}
                  <p className="text-xs text-[var(--ash)] truncate mt-0.5">
                    {ultimo
                      ? `${ultimo.es_propio ? 'Tú: ' : ''}${ultimo.cuerpo}`
                      : 'Toca para iniciar una conversación'}
                  </p>
                </div>

                <div className="flex items-center gap-2 flex-shrink-0">
                  {docente.no_leidos > 0 && (
                    <span className="text-[11px] font-bold bg-[var(--portal-primary)] text-white rounded-full px-2 py-0.5 min-w-5 text-center">
                      {docente.no_leidos}
                    </span>
                  )}
                  <ChevronRight size={16} className="text-[var(--ash)]" aria-hidden="true" />
                </div>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default PortalMensajes;
