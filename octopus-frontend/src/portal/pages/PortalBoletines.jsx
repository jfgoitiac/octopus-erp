import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useOutletContext } from 'react-router-dom';
import { format, isValid, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';
import { toast } from 'react-toastify';
import {
  Award,
  CalendarDays,
  CheckCircle2,
  Download,
  FileText,
  Loader2,
  RefreshCw,
} from 'lucide-react';
import {
  getBoletinDetallePortal,
  getBoletinesPortal,
} from '../api/academico.service';
import { useAlumnoActivo } from '../context/AlumnoActivoContext';
import EstudianteSelector from '../components/EstudianteSelector';
import SkeletonCard from '../components/SkeletonCard';
import { generarLoteBoletinesPDF } from '../../utils/boletinPdf';

function formatearFechaPublicacion(valor) {
  if (!valor) return null;
  const parsed = typeof valor === 'string' ? parseISO(valor) : new Date(valor);
  const fecha = isValid(parsed) ? parsed : new Date(valor);
  if (!isValid(fecha)) return null;
  return format(fecha, "d 'de' MMMM 'de' yyyy", { locale: es });
}

function formatearPromedio(valor) {
  if (valor == null || valor === '') return null;
  const numero = Number(valor);
  if (!Number.isFinite(numero)) return String(valor);
  return numero.toFixed(2);
}

function derivarAlumnosDeBoletines(boletines = []) {
  const mapa = new Map();
  for (const b of boletines) {
    if (b?.alumno_id == null || mapa.has(String(b.alumno_id))) continue;
    const partes = String(b.alumno_nombre || 'Estudiante').trim().split(/\s+/);
    const nombre = partes[0] || 'Estudiante';
    const apellido = partes.slice(1).join(' ');
    mapa.set(String(b.alumno_id), {
      id: b.alumno_id,
      nombre,
      apellido,
      grado_seccion: b.grado_nombre || '',
    });
  }
  return Array.from(mapa.values());
}

const PortalBoletines = () => {
  const outletContext = useOutletContext() || {};
  const usaContextoLayout = typeof outletContext.recargarBoletinesPortal === 'function';

  const { alumnoActivo, setAlumnoActivo, sincronizarConLista } = useAlumnoActivo();

  const [localBoletines, setLocalBoletines] = useState([]);
  const [localLoading, setLocalLoading] = useState(!usaContextoLayout);
  const [localError, setLocalError] = useState(false);
  const [descargandoMapa, setDescargandoMapa] = useState({});
  const localAbortRef = useRef(null);

  const cargarLocal = useCallback((signal) => {
    let controller = null;
    if (!signal) {
      localAbortRef.current?.abort();
      controller = new AbortController();
      localAbortRef.current = controller;
    }
    const effectiveSignal = signal || controller.signal;
    setLocalLoading(true);
    return getBoletinesPortal(effectiveSignal)
      .then((res) => {
        if (effectiveSignal?.aborted) return null;
        const data = res.data ?? {};
        setLocalBoletines(Array.isArray(data.boletines) ? data.boletines : []);
        setLocalError(false);
        return data;
      })
      .catch((err) => {
        if (err.name === 'CanceledError' || err.code === 'ERR_CANCELED') return null;
        setLocalError(true);
        return null;
      })
      .finally(() => {
        if (!effectiveSignal?.aborted) setLocalLoading(false);
      });
  }, []);

  useEffect(() => {
    if (usaContextoLayout) return undefined;
    const controller = new AbortController();
    cargarLocal(controller.signal);
    return () => {
      controller.abort();
      localAbortRef.current?.abort();
    };
  }, [usaContextoLayout, cargarLocal]);

  const boletines = usaContextoLayout
    ? (outletContext.boletinesPortal || [])
    : localBoletines;
  const loadingBoletines = usaContextoLayout
    ? Boolean(outletContext.loadingBoletinesPortal)
    : localLoading;
  const errorBoletines = usaContextoLayout
    ? Boolean(outletContext.errorBoletinesPortal)
    : localError;
  const recargarBoletines = usaContextoLayout
    ? outletContext.recargarBoletinesPortal
    : cargarLocal;

  const loadingDashboard = Boolean(outletContext.loadingDashboard);

  const alumnos = useMemo(() => {
    const desdeDashboard = outletContext.dashboardData?.alumnos;
    if (Array.isArray(desdeDashboard) && desdeDashboard.length > 0) {
      return desdeDashboard;
    }
    return derivarAlumnosDeBoletines(boletines);
  }, [outletContext.dashboardData?.alumnos, boletines]);

  useEffect(() => {
    sincronizarConLista(alumnos);
  }, [alumnos, sincronizarConLista]);

  const boletinesFiltrados = useMemo(() => {
    if (!alumnoActivo?.id || alumnos.length <= 1) {
      if (alumnoActivo?.id && alumnos.length === 1) {
        return boletines.filter((b) => String(b.alumno_id) === String(alumnoActivo.id));
      }
      return boletines;
    }
    return boletines.filter((b) => String(b.alumno_id) === String(alumnoActivo.id));
  }, [boletines, alumnoActivo?.id, alumnos.length]);

  const handleDescargarPdf = async (boletin) => {
    const clave = `${boletin.version_id}-${boletin.alumno_id}`;
    if (descargandoMapa[clave]) return;

    setDescargandoMapa((prev) => ({ ...prev, [clave]: true }));
    try {
      const res = await getBoletinDetallePortal(boletin.version_id, boletin.alumno_id);
      if (!Array.isArray(res.data?.estudiantes) || res.data.estudiantes.length === 0) {
        toast.error('No se encontraron datos del boletín para generar el PDF.');
        return;
      }
      generarLoteBoletinesPDF(res.data, { descargar: true });
      toast.success('Boletín descargado en PDF.');
    } catch (err) {
      if (err?.response?.status === 404) {
        toast.error('Este boletín ya no está disponible para descarga.');
        recargarBoletines();
      } else {
        toast.error(
          err?.response?.data?.error || 'No se pudo descargar el boletín. Intenta nuevamente.'
        );
      }
    } finally {
      setDescargandoMapa((prev) => {
        const next = { ...prev };
        delete next[clave];
        return next;
      });
    }
  };

  const mostrarSkeleton = loadingBoletines && boletines.length === 0;

  return (
    <div className="space-y-4 sm:space-y-5">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <h1 className="flex items-center gap-2 text-lg sm:text-xl font-bold text-[var(--portal-ink)]">
            <FileText size={20} className="shrink-0" style={{ color: 'var(--portal-primary)' }} />
            <span>Boletines</span>
          </h1>
          <p className="mt-0.5 text-xs sm:text-sm text-[var(--portal-muted)]">
            Descarga los boletines oficiales publicados por lapso
          </p>
        </div>
      </div>

      {loadingDashboard && alumnos.length === 0 && mostrarSkeleton ? (
        <div className="flex gap-2" aria-hidden="true">
          <div className="portal-skeleton h-12 w-36 rounded-full animate-pulse" />
          <div className="portal-skeleton h-12 w-36 rounded-full animate-pulse" />
        </div>
      ) : (
        <EstudianteSelector
          alumnos={alumnos}
          alumnoActivo={alumnoActivo}
          onSelect={setAlumnoActivo}
        />
      )}

      {alumnoActivo && alumnos.length > 1 && (
        <p className="text-xs sm:text-sm text-[var(--portal-muted)]">
          Mostrando boletines de{' '}
          <span className="font-semibold text-[var(--portal-ink)]">
            {alumnoActivo.nombre} {alumnoActivo.apellido}
          </span>
          {alumnoActivo.grado_seccion ? ` · ${alumnoActivo.grado_seccion}` : ''}
        </p>
      )}

      {mostrarSkeleton ? (
        <div className="space-y-3 sm:space-y-4" data-testid="boletines-skeleton">
          <SkeletonCard lines={3} />
          <SkeletonCard lines={3} />
        </div>
      ) : errorBoletines && boletines.length === 0 ? (
        <section className="portal-card p-6 sm:p-8 text-center space-y-4">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--portal-canvas)] text-[var(--portal-muted)]">
            <FileText size={22} aria-hidden="true" />
          </div>
          <div className="space-y-1">
            <h2 className="text-sm sm:text-base font-semibold text-[var(--portal-ink)]">
              No pudimos cargar los boletines
            </h2>
            <p className="text-xs sm:text-sm text-[var(--portal-muted)]">
              Verifica tu conexión a internet e intenta nuevamente.
            </p>
          </div>
          <div className="flex justify-center">
            <button
              type="button"
              onClick={() => recargarBoletines()}
              className="inline-flex min-h-[44px] w-full sm:w-auto items-center justify-center gap-2 rounded-xl px-5 py-2.5 text-sm font-semibold text-white transition-opacity hover:opacity-95"
              style={{ background: 'var(--portal-primary)' }}
            >
              <RefreshCw size={16} aria-hidden="true" />
              <span>Reintentar</span>
            </button>
          </div>
        </section>
      ) : boletinesFiltrados.length === 0 ? (
        <section className="portal-card p-6 sm:p-8 text-center space-y-3">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--portal-canvas)] text-[var(--portal-muted)]">
            <FileText size={22} aria-hidden="true" />
          </div>
          <div className="space-y-1">
            <h2 className="text-sm sm:text-base font-semibold text-[var(--portal-ink)]">
              {alumnos.length > 1
                ? 'Sin boletines publicados para este estudiante'
                : 'Aún no hay boletines publicados'}
            </h2>
            <p className="text-xs sm:text-sm text-[var(--portal-muted)]">
              Cuando la dirección publique un boletín de lapso, aparecerá aquí listo para descargar en PDF.
            </p>
          </div>
        </section>
      ) : (
        <div className="space-y-3 sm:space-y-4">
          {boletinesFiltrados.map((boletin) => {
            const clave = `${boletin.version_id}-${boletin.alumno_id}`;
            const descargando = Boolean(descargandoMapa[clave]);
            const fechaPublicacion = formatearFechaPublicacion(boletin.publicada_en);
            const promedioTexto = formatearPromedio(boletin.promedio_estudiante);

            return (
              <article
                key={clave}
                className="portal-card p-4 sm:p-5 transition-colors"
              >
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between sm:gap-4">
                  <div className="min-w-0 space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className="inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold"
                        style={{
                          background: 'var(--green-light)',
                          color: 'var(--green)',
                        }}
                      >
                        <CheckCircle2 size={12} aria-hidden="true" />
                        Publicado
                      </span>
                      <span className="inline-flex items-center rounded-full bg-[var(--portal-canvas)] px-2.5 py-0.5 text-xs font-medium text-[var(--portal-muted)] border border-[var(--portal-line)]">
                        v{boletin.numero_version ?? 1}
                      </span>
                      {boletin.periodo_nombre && (
                        <span className="text-xs font-medium text-[var(--portal-muted)]">
                          {boletin.periodo_nombre}
                        </span>
                      )}
                    </div>

                    <div className="min-w-0">
                      <h2 className="text-base sm:text-lg font-bold text-[var(--portal-ink)] leading-snug break-words">
                        {boletin.lapso_nombre || `Lapso ${boletin.lapso_numero ?? ''}`.trim()}
                      </h2>
                      <p className="mt-0.5 text-xs sm:text-sm text-[var(--portal-muted)] break-words">
                        {[boletin.grado_nombre, boletin.alumno_nombre].filter(Boolean).join(' · ')}
                      </p>
                    </div>

                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs sm:text-sm text-[var(--portal-muted)]">
                      {fechaPublicacion && (
                        <span className="inline-flex items-center gap-1.5">
                          <CalendarDays size={14} className="shrink-0" aria-hidden="true" />
                          <span>Publicado el {fechaPublicacion}</span>
                        </span>
                      )}
                      {promedioTexto && (
                        <span className="inline-flex items-center gap-1.5 font-medium text-[var(--portal-ink)]">
                          <Award size={14} className="shrink-0" style={{ color: 'var(--portal-primary)' }} aria-hidden="true" />
                          <span>Promedio: {promedioTexto}</span>
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="shrink-0 pt-1 sm:pt-0">
                    <button
                      type="button"
                      disabled={descargando}
                      onClick={() => handleDescargarPdf(boletin)}
                      className="inline-flex min-h-[44px] w-full sm:w-auto items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold text-white transition-opacity hover:opacity-95 disabled:cursor-not-allowed disabled:opacity-60"
                      style={{ background: 'var(--portal-primary)' }}
                    >
                      {descargando ? (
                        <Loader2 size={16} className="shrink-0 animate-spin" aria-hidden="true" />
                      ) : (
                        <Download size={16} className="shrink-0" aria-hidden="true" />
                      )}
                      <span>{descargando ? 'Descargando...' : 'Descargar PDF'}</span>
                    </button>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default PortalBoletines;
