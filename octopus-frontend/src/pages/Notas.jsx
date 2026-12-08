import { useContext, useEffect, useMemo, useState, useCallback } from 'react';
import { GraduationCap, Save, Plus, Pencil, Loader2, AlertTriangle } from 'lucide-react';
import { toast } from 'react-toastify';
import { AuthContext } from '../context/AuthContext';
import { ROLE_GROUPS } from '../constants/roles';
import GradoSelect from '../components/GradoSelect';
import { useNotas } from '../hooks/useNotas';
import { useLapsos } from '../hooks/useLapsos';
import { TablaNotas } from '../components/notas/TablaNotas';
import { ModalLapso } from '../components/notas/ModalLapso';
import { ReconciliarFuenteCard } from '../components/notas/ReconciliarFuenteCard';
import {
  getFuenteCalificacion,
  getFuentesCalificacionPendientes,
  reconciliarFuenteCalificacion,
} from '../api/academico.service';
import { Modal } from '../components/ui/Modal';
import { PageHeader } from '../components/ui/PageHeader';
import { Card } from '../components/ui/Card';
import { PeriodoEscolarSelect } from '../components/academico/PeriodoEscolarSelect';
import { useContextoAcademico } from '../hooks/useContextoAcademico';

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
  const puedeRegistrarNotas = useMemo(() => ROLE_GROUPS.ACADEMICO_REGISTRO.includes(rol), [rol]);
  const puedeReconciliarFuentes = useMemo(() => ROLE_GROUPS.ACADEMICO_GESTION.includes(rol), [rol]);
  const esDocente = useMemo(() => user?.rol === 'docente', [user?.rol]);
  const contexto = useContextoAcademico();

  const {
    grado, materias, materiaId, lapsoId, notas,
    loading, loadingCombos, saving, dirty, pendingFiltro,
    cambiarGrado, cambiarMateria, cambiarLapso, resetLapso,
    handleNotaChange, guardar, recargar,
    confirmarDescartarCambios, cancelarDescartarCambios,
  } = useNotas(esDocente, { periodoId: contexto.periodoId, sedeId: contexto.sedeId });

  const [fuenteActual, setFuenteActual] = useState(null);
  const [pendientesFuente, setPendientesFuente] = useState([]);
  const [modalPendientes, setModalPendientes] = useState(false);
  const [reconciliandoKey, setReconciliandoKey] = useState(null);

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

  useEffect(() => {
    if (!materiaId || !lapsoId) return undefined;
    const controller = new AbortController();
    getFuenteCalificacion(materiaId, lapsoId, controller.signal)
      .then(res => {
        if (controller.signal.aborted) return;
        setFuenteActual(res.data || null);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFuenteActual(null);
      });
    return () => controller.abort();
  }, [materiaId, lapsoId]);

  const fuenteSeleccionada = useMemo(() => {
    if (!materiaId || !lapsoId || !fuenteActual) return null;
    if (String(fuenteActual.materia_id) !== String(materiaId) || String(fuenteActual.lapso_id) !== String(lapsoId)) {
      return null;
    }
    return fuenteActual;
  }, [materiaId, lapsoId, fuenteActual]);

  const handleReconciliarFuente = useCallback(async (item, motor) => {
    const key = `${item.materia_id}-${item.lapso_id}-${motor}`;
    setReconciliandoKey(key);
    try {
      const res = await reconciliarFuenteCalificacion(item.materia_id, item.lapso_id, motor);
      const etiqueta = motor === 'plan' ? 'Plan de Evaluación' : 'Notas Clásicas';
      toast.success(`Formato activado: ${etiqueta} para ${item.materia_nombre}.`);
      if (String(item.materia_id) === String(materiaId) && String(item.lapso_id) === String(lapsoId)) {
        setFuenteActual(res.data);
        recargar();
      }
      setPendientesFuente(prev =>
        prev.filter(p => !(p.materia_id === item.materia_id && p.lapso_id === item.lapso_id)),
      );
    } catch (err) {
      const msg = err.response?.data?.error || 'No se pudo activar el formato de calificaciones.';
      toast.error(msg);
    } finally {
      setReconciliandoKey(null);
    }
  }, [materiaId, lapsoId, recargar]);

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
    () => lapsos.find(l => String(l.id) === String(lapsoId)),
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
        descripcion="Ingresa y actualiza las calificaciones por materia y lapso"
        acciones={(
          <button
            onClick={guardar}
            disabled={saving || !dirty || !notas.length}
            className="hidden sm:flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white transition-all disabled:opacity-50 min-h-[44px] outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
            style={{ background: 'var(--pb)' }}
          >
            {saving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
            {saving ? 'Guardando...' : 'Guardar notas'}
          </button>
        )}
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
          <button
            type="button"
            onClick={() => setModalPendientes(true)}
            className="flex-shrink-0 px-3.5 py-2 rounded-lg text-xs font-semibold text-white transition-colors"
            style={{ background: '#b45309' }}
          >
            Revisar y activar
          </button>
        </div>
      )}

      {/* Filtros */}
      <div className={`grid grid-cols-1 ${esDocente ? 'md:grid-cols-3' : 'md:grid-cols-2 lg:grid-cols-4'} gap-4 mb-6`}>

        <PeriodoEscolarSelect
          id="notas-periodo"
          periodos={contexto.periodos}
          value={contexto.periodoId}
          onChange={contexto.setPeriodoId}
          loading={contexto.loadingPeriodos}
          disabled={dirty}
        />

        {/* Grado — solo secretaria/director; el docente ve directo sus propias materias */}
        {!esDocente && (
          <div>
            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>
              Grado / Año
            </label>
            <GradoSelect
              value={grado}
              onChange={e => cambiarGrado(e.target.value)}
              normalizado
              filtros={contexto.filtrosGrado}
              className="w-full px-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={INPUT_STYLE}
              incluirVacio
            />
          </div>
        )}

        {/* Materia */}
        <div>
          <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>
            Materia
          </label>
          <select
            className="w-full px-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40 disabled:opacity-50 disabled:cursor-not-allowed"
            style={INPUT_STYLE}
            value={materiaId}
            onChange={e => cambiarMateria(e.target.value)}
            disabled={(!esDocente && !grado) || loadingCombos}
          >
            <option value="">{loadingCombos ? 'Cargando...' : 'Seleccionar materia...'}</option>
            {materias.map(m => (
              <option key={m.id} value={m.id}>{esDocente ? `${m.nombre} — ${m.grado_seccion}` : m.nombre}</option>
            ))}
          </select>
        </div>

        {/* Lapso + botones de gestión */}
        <div>
          <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>
            Lapso
          </label>
          <div className="flex gap-2 items-center">
            <select
              className="flex-1 px-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={INPUT_STYLE}
              value={lapsoId}
              onChange={e => cambiarLapso(e.target.value)}
            >
              <option value="">Seleccionar lapso...</option>
              {lapsos.map(l => (
                <option key={l.id} value={l.id}>
                  {l.nombre} — {l.periodo_detalle?.nombre || l.periodo_escolar}{!l.activo ? ' (cerrado)' : ''}
                </option>
              ))}
            </select>

            {puedeGestionarLapsos && (
              <button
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

      {/* Tabla o estado vacío */}
      {(!materiaId || !lapsoId) ? (
        <Card>
          <div className="py-16 text-center" style={{ color: 'var(--ash)' }}>
            <GraduationCap size={40} className="mx-auto mb-3 opacity-30" />
            <p className="text-sm">Selecciona grado, materia y lapso para ver las notas.</p>
          </div>
        </Card>
      ) : fuenteSeleccionada?.requiere_reconciliacion ? (
        <ReconciliarFuenteCard
          fuente={fuenteSeleccionada}
          puedeReconciliar={puedeReconciliarFuentes}
          reconciliando={
            reconciliandoKey?.startsWith(`${fuenteSeleccionada.materia_id}-${fuenteSeleccionada.lapso_id}-`)
              ? reconciliandoKey.split('-').pop()
              : null
          }
          onReconciliar={handleReconciliarFuente}
        />
      ) : (
        <TablaNotas
          notas={notas}
          loading={loading}
          lapsoActivo={puedeRegistrarNotas && (!lapsoSeleccionado || lapsoSeleccionado.activo)}
          onNotaChange={handleNotaChange}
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
                onClick={cancelarDescartarCambios}
                className="w-full sm:w-auto px-4 rounded-xl py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40 transition-colors hover:bg-[var(--ash-light)]"
                style={{ border: '0.5px solid var(--border-md)', color: 'var(--ash)' }}
              >
                Seguir editando
              </button>
              <button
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

      {/* Botón guardar sticky — solo mobile, visible cuando hay cambios */}
      {puedeRegistrarNotas && dirty && notas.length > 0 && (
        <div
          className="fixed bottom-0 left-0 right-0 p-4 sm:hidden z-40"
          style={{ background: 'var(--porcelain)', borderTop: '1px solid var(--border-md)' }}
        >
          <button
            onClick={guardar}
            disabled={saving}
            className="w-full flex items-center justify-center gap-2 py-3 rounded-xl text-sm font-medium text-white disabled:opacity-50 outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
            style={{ background: 'var(--pb)' }}
          >
            {saving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
            {saving ? 'Guardando...' : 'Guardar notas'}
          </button>
        </div>
      )}
    </div>
  );
};

export default Notas;
