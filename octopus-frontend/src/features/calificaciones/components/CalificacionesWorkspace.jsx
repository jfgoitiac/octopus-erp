import { useState, useEffect, useCallback, useImperativeHandle, forwardRef } from 'react';
import { format, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';
import { toast } from 'react-toastify';
import {
  Save, Loader2, AlertTriangle, RefreshCw, History, RotateCcw, BookOpen,
} from 'lucide-react';
import { Modal } from '../../../components/ui/Modal';
import { ReconciliarFuenteCard } from '../../../components/notas/ReconciliarFuenteCard';
import {
  getFuenteCalificacion,
  reconciliarFuenteCalificacion,
} from '../../../api/academico.service';
import { useCalificacionesWorkspace } from '../hooks/useCalificacionesWorkspace';
import { ContextoCalificacion } from './ContextoCalificacion';
import { GrillaCalificacionesLegacy } from './GrillaCalificacionesLegacy';
import { GrillaCalificacionesPlan } from './GrillaCalificacionesPlan';
import { MotivoAsistenciaModal } from './MotivoAsistenciaModal';
import PlanEvaluacionPanel from '../../../portal-docente/components/planEvaluacion/PlanEvaluacionPanel';

function formatearFechaHist(iso) {
  if (!iso) return '';
  try {
    return format(parseISO(iso), "d MMM yyyy, h:mm a", { locale: es });
  } catch {
    return iso;
  }
}

const WorkspaceSkeleton = () => (
  <div className="space-y-4" aria-busy="true" aria-label="Cargando calificaciones">
    <div
      className="rounded-xl p-4 space-y-2.5 animate-pulse"
      style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
    >
      <div className="h-4 w-48 rounded" style={{ background: 'var(--border-md)' }} />
      <div className="h-3 w-72 rounded" style={{ background: 'var(--border)' }} />
    </div>
    <div
      className="rounded-xl p-4 space-y-3 animate-pulse"
      style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
    >
      {[...Array(6)].map((_, i) => (
        <div key={i} className="h-8 rounded-lg" style={{ background: 'var(--border)' }} />
      ))}
    </div>
  </div>
);

/**
 * Workspace canónico compartido de calificaciones.
 * Usado por /notas (panel administrativo) y /portal-docente/materias/:materiaId.
 */
export const CalificacionesWorkspace = forwardRef(function CalificacionesWorkspace(
  {
    materiaId,
    lapsoId,
    origen = null,
    mostrarBarraAcciones = true,
    onDirtyChange = null,
    onEstadoChange = null,
    onFuenteReconciliada = null,
  },
  ref,
) {
  const {
    contexto,
    filas,
    loading,
    saving,
    dirty,
    errorCarga,
    conflicto,
    celdasConError,
    historial,
    loadingHistorial,
    recargar,
    cargarHistorial,
    editarCeldaLegacy,
    editarCeldaPlan,
    guardar,
    descartarCambios,
    recargarTrasConflicto,
  } = useCalificacionesWorkspace({
    materiaId,
    lapsoId,
    origen,
    onDirtyChange,
  });

  const [modalMotivo, setModalMotivo] = useState(false);
  const [modalHistorial, setModalHistorial] = useState(false);
  const [fuenteResumen, setFuenteResumen] = useState(null);
  const [reconciliandoMotor, setReconciliandoMotor] = useState(null);

  const motorSinActivar = !loading && Boolean(contexto) && !contexto.motor_activo;

  useEffect(() => {
    if (!motorSinActivar || !materiaId || !lapsoId) return undefined;
    const controller = new AbortController();
    getFuenteCalificacion(materiaId, lapsoId, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) setFuenteResumen(res.data || null);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFuenteResumen(null);
      });
    return () => controller.abort();
  }, [motorSinActivar, materiaId, lapsoId]);

  const handleReconciliarInline = useCallback(async (item, motor) => {
    setReconciliandoMotor(motor);
    try {
      await reconciliarFuenteCalificacion(item.materia_id, item.lapso_id, motor);
      const etiqueta = motor === 'plan' ? 'Plan de Evaluación' : 'Notas Clásicas';
      toast.success(`Formato activado: ${etiqueta}.`);
      setFuenteResumen(null);
      onFuenteReconciliada?.(item.materia_id, item.lapso_id, motor);
      recargar();
    } catch (err) {
      const msg = err.response?.data?.error || 'No se pudo activar el formato de calificaciones.';
      toast.error(msg);
    } finally {
      setReconciliandoMotor(null);
    }
  }, [onFuenteReconciliada, recargar]);

  const puedeGuardar = Boolean(contexto?.puede_editar && dirty && !saving && filas.length > 0);

  const solicitarGuardar = useCallback(() => {
    if (!puedeGuardar) return;
    if (contexto?.requiere_motivo_asistencia) {
      setModalMotivo(true);
      return;
    }
    guardar();
  }, [puedeGuardar, contexto?.requiere_motivo_asistencia, guardar]);

  const confirmarGuardarConMotivo = async (motivo) => {
    const res = await guardar({ motivoAsistencia: motivo });
    if (res.ok || res.conflicto) {
      setModalMotivo(false);
    }
  };

  const abrirHistorial = () => {
    setModalHistorial(true);
    cargarHistorial();
  };

  useImperativeHandle(
    ref,
    () => ({
      solicitarGuardar,
      recargar,
      descartarCambios,
      dirty,
      saving,
      puedeGuardar,
      contexto,
    }),
    [solicitarGuardar, recargar, descartarCambios, dirty, saving, puedeGuardar, contexto],
  );

  useEffect(() => {
    onEstadoChange?.({ dirty, saving, puedeGuardar, contexto });
  }, [onEstadoChange, dirty, saving, puedeGuardar, contexto]);

  if (!materiaId || !lapsoId) {
    return (
      <div
        className="rounded-xl px-6 py-14 text-center"
        style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
      >
        <BookOpen size={36} className="mx-auto mb-3 opacity-35" style={{ color: 'var(--ash)' }} aria-hidden="true" />
        <p className="text-sm font-medium" style={{ color: 'var(--jet)' }}>
          Selecciona una materia y un lapso para gestionar las calificaciones
        </p>
      </div>
    );
  }

  if (loading && !contexto) {
    return <WorkspaceSkeleton />;
  }

  if (errorCarga && !contexto) {
    return (
      <div
        className="rounded-xl p-6 text-center space-y-3"
        style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
      >
        <AlertTriangle size={28} className="mx-auto" style={{ color: 'var(--red)' }} aria-hidden="true" />
        <p className="text-sm font-medium" style={{ color: 'var(--jet)' }}>{errorCarga}</p>
        <button
          type="button"
          onClick={recargar}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-medium text-white min-h-[44px]"
          style={{ background: 'var(--pb)' }}
        >
          <RefreshCw size={15} aria-hidden="true" />
          Reintentar
        </button>
      </div>
    );
  }

  const motorActivo = contexto?.motor_activo;
  const bloquesPlan = contexto?.estructura?.bloques || [];
  const tipoEvaluacion = contexto?.materia?.tipo_evaluacion || 'numerica';
  const tieneItemsPlan = bloquesPlan.some((b) => (b.items || []).length > 0);

  return (
    <div className="space-y-4">
      <ContextoCalificacion contexto={contexto} onVerHistorial={abrirHistorial} />

      {/* Alerta de conflicto 409 sin perder silenciosamente los cambios */}
      {conflicto && (
        <div
          role="alert"
          className="rounded-xl p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3"
          style={{
            background: 'rgba(217, 119, 6, 0.10)',
            border: '0.5px solid rgba(217, 119, 6, 0.35)',
          }}
        >
          <div className="flex items-start gap-2.5">
            <AlertTriangle size={18} className="mt-0.5 shrink-0" style={{ color: '#b45309' }} aria-hidden="true" />
            <div className="text-xs sm:text-sm" style={{ color: 'var(--jet)' }}>
              <p className="font-semibold">Se detectó un cambio concurrente</p>
              <p className="mt-0.5">{conflicto.mensaje}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={recargarTrasConflicto}
            className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-medium text-white min-h-[40px] shrink-0"
            style={{ background: '#b45309' }}
          >
            <RefreshCw size={14} aria-hidden="true" />
            Recargar contexto
          </button>
        </div>
      )}

      {/* Barra de acciones en escritorio */}
      {mostrarBarraAcciones && contexto?.puede_editar && (
        <div className="hidden sm:flex items-center justify-between gap-3">
          <div className="text-xs" style={{ color: 'var(--ash)' }}>
            {dirty ? (
              <span className="font-medium" style={{ color: '#b45309' }}>
                Tienes cambios sin guardar. La calificación definitiva se calcula al guardar.
              </span>
            ) : (
              <span>Todos los cambios están sincronizados.</span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {dirty && (
              <button
                type="button"
                onClick={descartarCambios}
                disabled={saving}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-medium min-h-[42px] transition-colors disabled:opacity-50"
                style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)' }}
              >
                <RotateCcw size={15} aria-hidden="true" />
                Descartar
              </button>
            )}
            <button
              type="button"
              onClick={solicitarGuardar}
              disabled={!puedeGuardar}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white min-h-[42px] transition-all disabled:opacity-50 outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={{ background: 'var(--pb)' }}
            >
              {saving ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <Save size={16} aria-hidden="true" />}
              {saving ? 'Guardando...' : 'Guardar calificaciones'}
            </button>
          </div>
        </div>
      )}

      {/* Renderizado exclusivo del motor activo */}
      {motorActivo === 'plan' && (
        !tieneItemsPlan && !loading && contexto?.puede_editar_plan ? (
          <PlanEvaluacionPanel
            key={`plan-inline-${materiaId}-${lapsoId}`}
            materiaId={materiaId}
            lapsoId={lapsoId}
            tipoEvaluacion={tipoEvaluacion}
            lapsoActivo={Boolean(contexto?.lapso?.activo)}
            fechaInicio={contexto?.lapso?.fecha_inicio}
            fechaFin={contexto?.lapso?.fecha_fin}
            onPlanGuardado={recargar}
          />
        ) : (
          <GrillaCalificacionesPlan
            bloques={bloquesPlan}
            filas={filas}
            tipoEvaluacion={tipoEvaluacion}
            loading={loading}
            puedeEditar={Boolean(contexto?.puede_editar)}
            lapsoActivo={Boolean(contexto?.lapso?.activo)}
            celdasConError={celdasConError}
            onChange={editarCeldaPlan}
          />
        )
      )}

      {motorActivo === 'legacy' && (
        <GrillaCalificacionesLegacy
          filas={filas}
          loading={loading}
          puedeEditar={Boolean(contexto?.puede_editar)}
          onChange={editarCeldaLegacy}
        />
      )}

      {!motorActivo && (
        fuenteResumen && String(fuenteResumen.materia_id) === String(materiaId) && String(fuenteResumen.lapso_id) === String(lapsoId) ? (
          <ReconciliarFuenteCard
            fuente={fuenteResumen}
            puedeReconciliar={Boolean(fuenteResumen.puede_reconciliar)}
            reconciliando={reconciliandoMotor}
            onReconciliar={handleReconciliarInline}
          />
        ) : (
          <div
            className="rounded-xl p-6 text-center space-y-2"
            style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
          >
            <AlertTriangle size={26} className="mx-auto" style={{ color: '#b45309' }} aria-hidden="true" />
            <p className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>
              Confirmar formato de calificaciones
            </p>
            <p className="text-xs max-w-md mx-auto" style={{ color: 'var(--ash)' }}>
              Esta materia tiene notas en el formato anterior y también un Plan de Evaluación para este lapso. Control de Estudios o Dirección debe confirmar cuál formato se usará para habilitar la carga.
            </p>
          </div>
        )
      )}

      {/* Barra inferior fija en móvil con safe-area */}
      {mostrarBarraAcciones && contexto?.puede_editar && filas.length > 0 && (
        <div
          className="sm:hidden fixed inset-x-0 bottom-0 z-30 px-4 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] flex items-center gap-2 shadow-lg"
          style={{ background: 'var(--porcelain)', borderTop: '0.5px solid var(--border-md)' }}
        >
          {dirty && (
            <button
              type="button"
              onClick={descartarCambios}
              disabled={saving}
              className="px-3.5 py-2.5 rounded-lg text-sm font-medium min-h-[44px] disabled:opacity-50"
              style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)' }}
            >
              Descartar
            </button>
          )}
          <button
            type="button"
            onClick={solicitarGuardar}
            disabled={!puedeGuardar}
            className="flex-1 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-sm font-medium text-white min-h-[44px] disabled:opacity-50"
            style={{ background: 'var(--pb)' }}
          >
            {saving ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <Save size={16} aria-hidden="true" />}
            {saving ? 'Guardando...' : 'Guardar calificaciones'}
          </button>
        </div>
      )}

      {/* Modal de motivo de asistencia (solo cuando actor administrativo != docente dueño) */}
      <MotivoAsistenciaModal
        abierto={modalMotivo}
        docenteNombre={contexto?.materia?.docente?.nombre}
        saving={saving}
        onConfirmar={confirmarGuardarConMotivo}
        onCerrar={() => setModalMotivo(false)}
      />

      {/* Modal de historial de intervenciones */}
      <Modal
        open={modalHistorial}
        onClose={() => setModalHistorial(false)}
        titulo={(
          <>
            <History size={18} aria-hidden="true" />
            Historial de calificaciones
          </>
        )}
        size="md"
        footer={(
          <button
            type="button"
            onClick={() => setModalHistorial(false)}
            className="px-4 py-2 rounded-lg text-sm font-medium min-h-[40px]"
            style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)' }}
          >
            Cerrar
          </button>
        )}
      >
        <p className="text-xs mb-3" style={{ color: 'var(--ash)' }}>
          {contexto?.materia?.nombre || ''} · {contexto?.lapso?.nombre || ''}
        </p>
        {loadingHistorial ? (
          <div className="space-y-2.5 animate-pulse">
            {[...Array(4)].map((_, idx) => (
              <div key={idx} className="h-14 rounded-lg" style={{ background: 'var(--border)' }} />
            ))}
          </div>
        ) : !historial?.intervenciones?.length ? (
          <p className="text-sm py-6 text-center" style={{ color: 'var(--ash)' }}>
            Aún no hay intervenciones registradas para esta materia y lapso.
          </p>
        ) : (
          <ul className="space-y-2.5 max-h-[60dvh] overflow-y-auto pr-1">
            {historial.intervenciones.map((interv) => (
              <li
                key={interv.id}
                className="rounded-lg p-3 text-xs space-y-1"
                style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold" style={{ color: 'var(--jet)' }}>
                    {interv.descripcion_asistencia}
                  </span>
                  <span style={{ color: 'var(--ash)' }}>{formatearFechaHist(interv.creado_en)}</span>
                </div>
                {interv.motivo && (
                  <p style={{ color: 'var(--jet)' }}>
                    Motivo: <span className="italic">“{interv.motivo}”</span>
                  </p>
                )}
                <p style={{ color: 'var(--ash)' }}>
                  Motor: {interv.motor === 'plan' ? 'Plan de evaluación' : 'Clásico'} · {interv.cantidad_cambios} registro{interv.cantidad_cambios === 1 ? '' : 's'}
                </p>
              </li>
            ))}
          </ul>
        )}
      </Modal>
    </div>
  );
});
