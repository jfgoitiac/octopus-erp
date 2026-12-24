import { useState, useContext, useMemo, useEffect, useCallback, useRef } from 'react';
import { toast } from 'react-toastify';
import { GraduationCap, Plus, Pencil, AlertTriangle } from 'lucide-react';
import { AuthContext } from '../context/AuthContext';
import { ROLE_GROUPS } from '../constants/roles';
import {
  getMaterias,
  getMisMaterias,
  getFuentesCalificacionPendientes,
  reconciliarFuenteCalificacion,
  reconciliarTodasFuentesCalificacion,
} from '../api/academico.service';
import GradoSelect from '../components/GradoSelect';
import { useLapsos } from '../hooks/useLapsos';
import { ModalLapso } from '../components/notas/ModalLapso';
import { ReconciliarFuenteCard } from '../components/notas/ReconciliarFuenteCard';
import { Modal } from '../components/ui/Modal';
import { PageHeader } from '../components/ui/PageHeader';
import { Card } from '../components/ui/Card';
import { PeriodoEscolarSelect } from '../components/academico/PeriodoEscolarSelect';
import { useContextoAcademico } from '../hooks/useContextoAcademico';
import { CalificacionesWorkspace } from '../features/calificaciones/components/CalificacionesWorkspace';

const INPUT_STYLE = {
  border: '0.5px solid var(--border-md)',
  background: '#fff',
  color: 'var(--jet)',
  fontSize: '16px',
};

const Notas = () => {
  const { user } = useContext(AuthContext);
  const rol = (user?.rol || '').toLowerCase().trim();
  const puedeGestionarLapsos = useMemo(() => ROLE_GROUPS.LAPSOS_GESTION.includes(rol), [rol]);
  const puedeReconciliarFuentes = useMemo(() => ROLE_GROUPS.ACADEMICO_GESTION.includes(rol), [rol]);
  const esDocente = useMemo(() => user?.rol === 'docente', [user?.rol]);
  const contexto = useContextoAcademico();
  const workspaceRef = useRef(null);

  const [grado, setGrado] = useState('');
  const [materias, setMaterias] = useState([]);
  const [materiaId, setMateriaId] = useState('');
  const [lapsoId, setLapsoId] = useState('');
  const [loadingCombos, setLoadingCombos] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [pendingFiltro, setPendingFiltro] = useState(null);

  useEffect(() => {
    queueMicrotask(() => {
      setGrado('');
      setMaterias([]);
      setMateriaId('');
      setLapsoId('');
      setDirty(false);
    });
  }, [contexto.periodoId, contexto.sedeId]);

  useEffect(() => {
    if (!esDocente) return undefined;
    let cancelado = false;
    queueMicrotask(() => {
      if (!cancelado) setLoadingCombos(true);
    });
    getMisMaterias()
      .then((res) => { if (!cancelado) setMaterias(res.data || []); })
      .catch(() => { if (!cancelado) toast.error('No se pudieron cargar tus materias.'); })
      .finally(() => { if (!cancelado) setLoadingCombos(false); });
    return () => { cancelado = true; };
  }, [esDocente]);

  useEffect(() => {
    if (esDocente) return undefined;
    let cancelado = false;
    if (!grado) {
      queueMicrotask(() => {
        if (!cancelado) {
          setMaterias([]);
          setMateriaId('');
        }
      });
      return () => { cancelado = true; };
    }
    queueMicrotask(() => {
      if (!cancelado) setLoadingCombos(true);
    });
    getMaterias({
      seccion_id: grado,
      ...(contexto.periodoId ? { periodo_id: contexto.periodoId } : {}),
      ...(contexto.sedeId ? { sede: contexto.sedeId } : {}),
    })
      .then((res) => {
        if (!cancelado) {
          setMaterias(res.data || []);
          setMateriaId('');
        }
      })
      .catch(() => { if (!cancelado) toast.error('No se pudieron cargar las materias.'); })
      .finally(() => { if (!cancelado) setLoadingCombos(false); });
    return () => { cancelado = true; };
  }, [grado, esDocente, contexto.periodoId, contexto.sedeId]);

  const cambiarGrado = useCallback((nuevoGrado) => {
    if (dirty) {
      setPendingFiltro({ tipo: 'grado', valor: nuevoGrado });
      return;
    }
    setGrado(nuevoGrado);
  }, [dirty]);

  const cambiarMateria = useCallback((nuevoId) => {
    if (dirty) {
      setPendingFiltro({ tipo: 'materia', valor: nuevoId });
      return;
    }
    setMateriaId(nuevoId);
  }, [dirty]);

  const cambiarLapso = useCallback((nuevoId) => {
    if (dirty) {
      setPendingFiltro({ tipo: 'lapso', valor: nuevoId });
      return;
    }
    setLapsoId(nuevoId);
  }, [dirty]);

  const confirmarDescartarCambios = useCallback(() => {
    if (!pendingFiltro) return;
    setDirty(false);
    if (pendingFiltro.tipo === 'grado') setGrado(pendingFiltro.valor);
    else if (pendingFiltro.tipo === 'materia') setMateriaId(pendingFiltro.valor);
    else if (pendingFiltro.tipo === 'lapso') setLapsoId(pendingFiltro.valor);
    setPendingFiltro(null);
  }, [pendingFiltro]);

  const cancelarDescartarCambios = useCallback(() => {
    setPendingFiltro(null);
  }, []);

  const resetLapso = useCallback(() => {
    setLapsoId('');
    setDirty(false);
  }, []);

  const [pendientesFuente, setPendientesFuente] = useState([]);
  const [modalPendientes, setModalPendientes] = useState(false);
  const [reconciliandoKey, setReconciliandoKey] = useState(null);
  const [activandoTodos, setActivandoTodos] = useState(false);

  const cargarPendientesFuente = useCallback((signal) => {
    if (!puedeReconciliarFuentes) return;
    getFuentesCalificacionPendientes(lapsoId || undefined, signal)
      .then(res => {
        if (signal?.aborted) return;
        setPendientesFuente(res.data?.pendientes || []);
      })
      .catch(() => {});
  }, [puedeReconciliarFuentes, lapsoId]);

  useEffect(() => {
    const controller = new AbortController();
    cargarPendientesFuente(controller.signal);
    return () => controller.abort();
  }, [cargarPendientesFuente]);

  const marcarPendienteResuelto = useCallback((mId, lId) => {
    setPendientesFuente(prev =>
      prev.filter(p => !(String(p.materia_id) === String(mId) && String(p.lapso_id) === String(lId))),
    );
  }, []);

  const handleActivarPlanParaTodas = useCallback(async () => {
    setActivandoTodos(true);
    try {
      const res = await reconciliarTodasFuentesCalificacion('plan', lapsoId || undefined);
      const { activadas = 0, pendientes: restantes = [], con_ajustes: conAjustes = [] } = res.data || {};
      setPendientesFuente(restantes);
      if (activadas > 0) {
        toast.success(`Plan de Evaluación activado en ${activadas} materia(s).`);
        workspaceRef.current?.recargar?.();
      } else {
        toast.info('No hubo materias nuevas que activar con Plan de Evaluación.');
      }
      if (conAjustes.length > 0) {
        toast.warning(`Activadas con ajuste de puntaje pendiente: ${conAjustes.slice(0, 3).join(', ')}${conAjustes.length > 3 ? '...' : ''}`);
      }
      if (restantes.length === 0) {
        setModalPendientes(false);
      }
    } catch (err) {
      const msg = err.response?.data?.error || 'No se pudo activar el Plan de Evaluación en lote.';
      toast.error(msg);
    } finally {
      setActivandoTodos(false);
    }
  }, [lapsoId]);

  const handleReconciliarFuente = useCallback(async (item, motor) => {
    const key = `${item.materia_id}-${item.lapso_id}-${motor}`;
    setReconciliandoKey(key);
    try {
      await reconciliarFuenteCalificacion(item.materia_id, item.lapso_id, motor);
      const etiqueta = motor === 'plan' ? 'Plan de Evaluación' : 'Notas Clásicas';
      toast.success(`Formato activado: ${etiqueta} para ${item.materia_nombre}.`);
      marcarPendienteResuelto(item.materia_id, item.lapso_id);
      if (String(item.materia_id) === String(materiaId) && String(item.lapso_id) === String(lapsoId)) {
        workspaceRef.current?.recargar?.();
      }
    } catch (err) {
      const msg = err.response?.data?.error || 'No se pudo activar el formato de calificaciones.';
      toast.error(msg);
    } finally {
      setReconciliandoKey(null);
    }
  }, [materiaId, lapsoId, marcarPendienteResuelto]);

  const {
    lapsos, modalLapso,
    lapsoEditando, formLapso, setFormLapso,
    guardandoLapso, cerrandoLapso,
    reabriendoLapso,
    confirmCerrar, setConfirmCerrar,
    checklistCierre, loadingChecklist, impactoCierre,
    abrirModalCrear, abrirModalEditar, cerrarModal,
    guardarLapso, cargarChecklistCierre, cerrarLapso, reabrirLapso,
  } = useLapsos({ periodoId: contexto.periodoId, sedeId: contexto.sedeId });

  const lapsoSeleccionado = useMemo(
    () => lapsos.find((l) => String(l.id) === String(lapsoId)),
    [lapsos, lapsoId],
  );

  const handleCerrarLapso = async (opciones) => {
    const cerrado = await cerrarLapso(lapsoId, opciones);
    if (cerrado) resetLapso();
  };

  const handleReabrirLapso = async (motivo) => {
    const reabierto = await reabrirLapso(lapsoId, motivo);
    if (reabierto) resetLapso();
  };

  return (
    <div className="animate-fadeIn pb-24 sm:pb-0">
      <PageHeader
        titulo="Registro de Notas"
        descripcion="Consulta y asiste las calificaciones de cada materia bajo su motor canónico activo"
      />

      {/* Banner de fuentes pendientes de confirmar (solo gestión académica) */}
      {puedeReconciliarFuentes && pendientesFuente.length > 0 && (
        <div
          className="mb-5 rounded-xl px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
          style={{ background: '#fef3c7', border: '1px solid #f59e0b55' }}
        >
          <div className="flex items-start gap-2.5 text-sm" style={{ color: '#92400e' }}>
            <AlertTriangle size={17} className="flex-shrink-0 mt-0.5" />
            <span>
              <strong>{pendientesFuente.length}</strong>{' '}
              {pendientesFuente.length === 1
                ? 'materia necesita confirmar si usará Plan de Evaluación o Notas Clásicas.'
                : 'materias necesitan confirmar si usarán Plan de Evaluación o Notas Clásicas.'}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2 flex-shrink-0">
            <button
              type="button"
              onClick={handleActivarPlanParaTodas}
              disabled={activandoTodos}
              className="px-3.5 py-2 rounded-lg text-xs font-semibold text-white transition-colors disabled:opacity-50"
              style={{ background: 'var(--pb)' }}
            >
              {activandoTodos ? 'Activando...' : `Activar Plan de Evaluación en todas (${pendientesFuente.length})`}
            </button>
            <button
              type="button"
              onClick={() => setModalPendientes(true)}
              className="px-3.5 py-2 rounded-lg text-xs font-semibold transition-colors"
              style={{ background: '#fff', color: '#92400e', border: '0.5px solid #d97706' }}
            >
              Revisar una por una
            </button>
          </div>
        </div>
      )}

      {/* Filtros administrativos */}
      <div className={`grid grid-cols-1 ${esDocente ? 'md:grid-cols-3' : 'md:grid-cols-2 lg:grid-cols-4'} gap-4 mb-6`}>
        <PeriodoEscolarSelect
          id="notas-periodo"
          periodos={contexto.periodos}
          value={contexto.periodoId}
          onChange={contexto.setPeriodoId}
          loading={contexto.loadingPeriodos}
          disabled={dirty}
        />

        {!esDocente && (
          <div>
            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>
              Grado / Año
            </label>
            <GradoSelect
              value={grado}
              onChange={(e) => cambiarGrado(e.target.value)}
              normalizado
              filtros={contexto.filtrosGrado}
              className="w-full px-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={INPUT_STYLE}
              incluirVacio
            />
          </div>
        )}

        <div>
          <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>
            Materia
          </label>
          <select
            className="w-full px-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40 disabled:opacity-50 disabled:cursor-not-allowed"
            style={INPUT_STYLE}
            value={materiaId}
            onChange={(e) => cambiarMateria(e.target.value)}
            disabled={(!esDocente && !grado) || loadingCombos}
          >
            <option value="">{loadingCombos ? 'Cargando...' : 'Seleccionar materia...'}</option>
            {materias.map((m) => (
              <option key={m.id} value={m.id}>
                {esDocente ? `${m.nombre} — ${m.grado_seccion}` : m.nombre}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>
            Lapso
          </label>
          <div className="flex gap-2 items-center">
            <select
              className="flex-1 px-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={INPUT_STYLE}
              value={lapsoId}
              onChange={(e) => cambiarLapso(e.target.value)}
            >
              <option value="">Seleccionar lapso...</option>
              {lapsos.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.nombre} — {l.periodo_detalle?.nombre || l.periodo_escolar}{!l.activo ? ' (cerrado)' : ''}
                </option>
              ))}
            </select>

            {puedeGestionarLapsos && (
              <button
                type="button"
                onClick={abrirModalCrear}
                title="Crear nuevo lapso"
                aria-label="Crear nuevo lapso"
                className="flex-shrink-0 flex items-center justify-center w-9 h-9 rounded-lg text-white outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40 transition-colors hover:bg-[var(--pb-mid)]"
                style={{ background: 'var(--pb)' }}
              >
                <Plus size={16} />
              </button>
            )}

            {puedeGestionarLapsos && lapsoId && (
              <button
                type="button"
                onClick={() => abrirModalEditar(lapsoId)}
                title="Editar lapso seleccionado"
                aria-label="Editar lapso seleccionado"
                className="flex-shrink-0 flex items-center justify-center w-9 h-9 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40 transition-colors hover:bg-[var(--ash-light)]"
                style={{ border: '0.5px solid var(--border-md)', color: 'var(--ash)', background: '#fff' }}
              >
                <Pencil size={15} />
              </button>
            )}
          </div>

          {lapsoSeleccionado && !lapsoSeleccionado.activo && (
            <p className="text-[11px] mt-1 flex items-center gap-1" style={{ color: 'var(--red)' }}>
              <AlertTriangle size={11} /> Este lapso está cerrado — las notas son de solo lectura
            </p>
          )}
        </div>
      </div>

      {/* Workspace canónico compartido */}
      {!materiaId || !lapsoId ? (
        <Card>
          <div className="py-16 text-center" style={{ color: 'var(--ash)' }}>
            <GraduationCap size={40} className="mx-auto mb-3 opacity-30" />
            <p className="text-sm">Selecciona grado, materia y lapso para gestionar las calificaciones.</p>
          </div>
        </Card>
      ) : (
        <CalificacionesWorkspace
          ref={workspaceRef}
          materiaId={materiaId}
          lapsoId={lapsoId}
          origen="panel_administrativo"
          onDirtyChange={setDirty}
          onFuenteReconciliada={(mId, lId) => marcarPendienteResuelto(mId, lId)}
        />
      )}

      {/* Modal listado de fuentes pendientes */}
      {modalPendientes && (
        <Modal
          open
          onClose={() => setModalPendientes(false)}
          titulo={(
            <>
              <AlertTriangle size={18} style={{ color: '#b45309' }} />
              Confirmar formato de calificaciones
            </>
          )}
          size="lg"
        >
          {pendientesFuente.length === 0 ? (
            <p className="text-sm py-4 text-center" style={{ color: 'var(--ash)' }}>
              No quedan materias pendientes por confirmar.
            </p>
          ) : (
            <div className="space-y-4">
              <div
                className="rounded-xl p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
              >
                <p className="text-xs" style={{ color: 'var(--ash)' }}>
                  ¿Todas estas materias usan <strong>Plan de Evaluación</strong>? Actívalas todas de una vez (las notas clásicas quedan como respaldo).
                </p>
                <button
                  type="button"
                  onClick={handleActivarPlanParaTodas}
                  disabled={activandoTodos}
                  className="flex-shrink-0 px-4 py-2 rounded-lg text-xs font-semibold text-white transition-colors disabled:opacity-50"
                  style={{ background: 'var(--pb)' }}
                >
                  {activandoTodos ? 'Activando...' : `Activar Plan en todas (${pendientesFuente.length})`}
                </button>
              </div>
              {pendientesFuente.map(item => {
                const prefijo = `${item.materia_id}-${item.lapso_id}-`;
                return (
                  <ReconciliarFuenteCard
                    key={`${item.materia_id}-${item.lapso_id}`}
                    fuente={item}
                    puedeReconciliar={puedeReconciliarFuentes}
                    mostrarTituloMateria
                    reconciliando={reconciliandoKey?.startsWith(prefijo) ? reconciliandoKey.split('-').pop() : null}
                    onReconciliar={handleReconciliarFuente}
                  />
                );
              })}
            </div>
          )}
        </Modal>
      )}

      {/* Modal crear / editar lapso */}
      {modalLapso && (
        <ModalLapso
          lapsoEditando={lapsoEditando}
          formLapso={formLapso}
          setFormLapso={setFormLapso}
          guardando={guardandoLapso}
          cerrando={cerrandoLapso}
          reabriendo={reabriendoLapso}
          confirmCerrar={confirmCerrar}
          checklist={checklistCierre}
          loadingChecklist={loadingChecklist}
          impactoCierre={impactoCierre}
          periodos={contexto.periodos}
          onConfirmCerrar={() => cargarChecklistCierre(lapsoEditando?.id)}
          onCancelCerrar={() => setConfirmCerrar(false)}
          onGuardar={guardarLapso}
          onCerrarLapso={handleCerrarLapso}
          onReabrirLapso={handleReabrirLapso}
          onClose={cerrarModal}
        />
      )}

      {/* Modal confirmación al cambiar de filtro con notas sin guardar */}
      {pendingFiltro && (
        <Modal
          open
          onClose={cancelarDescartarCambios}
          titulo={(
            <>
              <AlertTriangle size={18} style={{ color: '#b45309' }} />
              Cambios sin guardar
            </>
          )}
          footer={(
            <>
              <button
                type="button"
                onClick={cancelarDescartarCambios}
                className="w-full sm:w-auto px-4 rounded-xl py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40 transition-colors hover:bg-[var(--ash-light)]"
                style={{ border: '0.5px solid var(--border-md)', color: 'var(--ash)' }}
              >
                Seguir editando
              </button>
              <button
                type="button"
                onClick={confirmarDescartarCambios}
                className="w-full sm:w-auto px-4 text-white rounded-xl py-2 text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-[var(--red)]/40 transition-colors hover:brightness-90"
                style={{ background: 'var(--red)' }}
              >
                Descartar cambios y continuar
              </button>
            </>
          )}
          size="sm"
        >
          <p className="text-sm" style={{ color: 'var(--ash)' }}>
            Tienes notas sin guardar. Si continúas, se perderán los cambios realizados en esta materia/lapso.
          </p>
        </Modal>
      )}
    </div>
  );
};

export default Notas;
