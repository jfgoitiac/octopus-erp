import { useState, useEffect, useCallback, useRef, forwardRef } from 'react';
import { useParams, useNavigate, useSearchParams } from 'react-router-dom';
import { toast } from 'react-toastify';
import { addDays, format, isSameDay, startOfDay } from 'date-fns';
import { es } from 'date-fns/locale';
import DatePicker from 'react-datepicker';
import 'react-datepicker/dist/react-datepicker.css';
import { datepickerPopperContainer } from '../../utils/datepickerPortal';
import { ArrowLeft, BookOpen, Calendar, FileText, Save, Loader2, Plus, AlertTriangle, Users, ClipboardList, TrendingUp, TrendingDown, CloudOff, RefreshCw, CalendarDays, ChevronDown, ChevronLeft, ChevronRight } from 'lucide-react';

import { getMateria, getLapsos, getNotasGrado, saveNotas } from '../api/academico.service';
import { useDocenteMateriales } from '../hooks/useDocenteMateriales';
import { useDocenteComparacionMateria } from '../hooks/useDocenteComparacionMateria';
import { useAsistenciaClase } from '../hooks/useAsistenciaClase';
import { useBorradorAsistencia } from '../hooks/useBorradorAsistencia';
import { enviarPendientes, usePendienteEnvio } from '../utils/colaAsistencia';
import { extraerCalificaciones, normalizarCalificacion } from '../../utils/calificaciones';
import { TablaNotas } from '../../components/notas/TablaNotas';
import FilaAlumno from '../../components/asistencia/FilaAlumno';
import SkeletonFila from '../../components/asistencia/SkeletonFila';
import PaseListaTarjetas from '../../components/asistencia/PaseListaTarjetas';
import AvisoBorrador from '../../components/asistencia/AvisoBorrador';
import SelectorVistaAsistencia from '../../components/asistencia/SelectorVistaAsistencia';
import ResumenGrado from '../../components/asistencia/ResumenGrado';
import { useVistaAsistencia, VISTA } from '../../components/asistencia/useVistaAsistencia';
import { Modal } from '../../components/ui/Modal';
import TarjetaMaterial from '../../components/materiales/TarjetaMaterial';
import ModalNuevoMaterial from '../../components/materiales/ModalNuevoMaterial';
import SkeletonCard from '../../portal/components/SkeletonCard';
import PlanEvaluacionPanel from '../components/planEvaluacion/PlanEvaluacionPanel';

const TABS = [
  { id: 'notas', label: 'Notas', icon: BookOpen },
  { id: 'asistencia', label: 'Asistencia', icon: Calendar },
  { id: 'plan-evaluacion', label: 'Plan de Evaluación', icon: ClipboardList },
  { id: 'material', label: 'Material', icon: FileText },
];

const TAB_IDS = TABS.map(t => t.id);

// Fecha del pase como botón compacto ("mié 7 oct ▾") para que entre en la
// misma fila que Tarjetas|Lista en 360px. react-datepicker inyecta value/onClick.
const BotonFecha = forwardRef(function BotonFecha({ value, onClick }, ref) {
  return (
    <button
      ref={ref}
      id="docente-fecha-asistencia"
      type="button"
      onClick={onClick}
      aria-label={`Fecha del pase: ${value}`}
      className="flex min-h-[44px] items-center gap-1.5 rounded-xl border border-[var(--border)] bg-white px-3 text-sm font-medium text-[var(--jet)] transition-colors hover:border-[var(--border-md)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--docente-primary)]/30"
    >
      <CalendarDays size={15} className="hidden text-[var(--ash)] sm:block" aria-hidden="true" />
      <span className="whitespace-nowrap">{value}</span>
      <ChevronDown size={15} className="text-[var(--ash)]" aria-hidden="true" />
    </button>
  );
});

const DocenteMateriaDetalle = () => {
  const { materiaId } = useParams();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  // Deep-links: si vienen `tab`/`lapso` en la URL, se usan como valor inicial
  // (no se resincronizan luego para no interferir con la navegación normal).
  const tabInicial = searchParams.get('tab');
  const lapsoInicial = searchParams.get('lapso');

  const [tab, setTab] = useState(TAB_IDS.includes(tabInicial) ? tabInicial : 'notas');
  const [materia, setMateria] = useState(null);
  const [loadingMateria, setLoadingMateria] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    setLoadingMateria(true);
    getMateria(materiaId, controller.signal)
      .then(res => {
        if (controller.signal.aborted) return;
        setMateria(res.data);
      })
      .catch(err => {
        if (err.code === 'ERR_CANCELED' || controller.signal.aborted) return;
        toast.error('No se pudo cargar la materia.');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingMateria(false);
      });
    return () => controller.abort();
  }, [materiaId]);

  // ── Tab Notas ──────────────────────────────────────────────────────────
  const [lapsos, setLapsos] = useState([]);
  const [lapsoId, setLapsoId] = useState(lapsoInicial || '');
  const [notas, setNotas] = useState([]);
  const [loadingNotas, setLoadingNotas] = useState(false);
  const [savingNotas, setSavingNotas] = useState(false);
  const [dirtyNotas, setDirtyNotas] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    getLapsos(undefined, controller.signal)
      .then(res => {
        if (controller.signal.aborted) return;
        setLapsos(res.data || []);
      })
      .catch(err => {
        if (err.code === 'ERR_CANCELED' || controller.signal.aborted) return;
        toast.error('No se pudieron cargar los lapsos.');
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!lapsoId) { setNotas([]); return; }
    const controller = new AbortController();
    setLoadingNotas(true);
    setDirtyNotas(false);
    getNotasGrado(materiaId, lapsoId, controller.signal)
      .then(res => {
        if (controller.signal.aborted) return;
        setNotas(extraerCalificaciones(res.data).map(normalizarCalificacion));
      })
      .catch(err => {
        if (err.code === 'ERR_CANCELED' || controller.signal.aborted) return;
        toast.error('No se pudieron cargar las notas.');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingNotas(false);
      });
    return () => controller.abort();
  }, [materiaId, lapsoId]);

  const lapsoSeleccionado = lapsos.find(l => String(l.id) === String(lapsoId));
  const { comparacion } = useDocenteComparacionMateria(materiaId, lapsoId);

  const handleNotaChange = useCallback((alumnoId, campo, valor) => {
    const num = parseFloat(valor);
    if (valor !== '' && (isNaN(num) || num < 0 || num > 20)) {
      toast.warning('La nota debe estar entre 0 y 20.');
      return;
    }
    setDirtyNotas(true);
    setNotas(prev => prev.map(n => {
      if (n.alumno_id !== alumnoId) return n;
      const updated = {
        ...n,
        [campo]: valor,
        estado: 'en_progreso',
        definitiva: null,
        definitiva_literal: null,
        definitiva_letra: null,
        aprobado: null,
        valor_provisional: null,
        valor_literal_provisional: null,
        pendiente_recalculo: true,
      };
      return updated;
    }));
  }, []);

  const handleGuardarNotas = async () => {
    setSavingNotas(true);
    try {
      await saveNotas(materiaId, lapsoId, notas);
      const actualizadas = await getNotasGrado(materiaId, lapsoId);
      setNotas(extraerCalificaciones(actualizadas.data).map(normalizarCalificacion));
      toast.success('Notas guardadas correctamente.');
      setDirtyNotas(false);
      return true;
    } catch (err) {
      const msg = err.response?.data?.error || err.response?.data?.detail || 'Error al guardar notas.';
      toast.error(msg);
      return false;
    } finally {
      setSavingNotas(false);
    }
  };

  // ── Tab Asistencia ────────────────────────────────────────────────────
  const [fechaAsistencia, setFechaAsistencia] = useState(new Date());
  const hoyAsistencia = startOfDay(new Date());
  const {
    registros,
    loadingAsistencia,
    savingAsistencia,
    dirtyAsistencia,
    marcar,
    actualizarObservacion,
    restaurarRegistro,
    aplicarCambios,
    guardarAsistencia: guardarEnServidor,
    conteos,
    sinMarcar,
  } = useAsistenciaClase(materia ? {
    grado_seccion: materia.grado_seccion,
    seccion_id: materia.grado_id || materia.seccion_id,
    periodo_id: materia.periodo_id,
    sede: materia.sede,
  } : null, fechaAsistencia, tab === 'asistencia');

  const claveAsistencia = materia
    ? [materia.sede, materia.periodo_id, materia.grado_id || materia.seccion_id]
      .filter(valor => valor !== undefined && valor !== null && valor !== '')
      .join(':') || materia.grado_seccion
    : '';

  const borrador = useBorradorAsistencia({
    gradoSeccion: claveAsistencia,
    fecha: fechaAsistencia,
    registros,
    dirty: dirtyAsistencia,
    loading: loadingAsistencia || loadingMateria,
    onAplicar: aplicarCambios,
  });

  const pendienteEnvio = usePendienteEnvio(claveAsistencia, format(fechaAsistencia, 'yyyy-MM-dd'));

  // Guardar = enviar al servidor y, si salió bien, borrar el borrador local.
  // Si quedó en cola por falta de conexión, el borrador se conserva.
  const guardarAsistencia = async () => {
    const resultado = await guardarEnServidor();
    if (resultado === true) borrador.limpiar();
    return resultado;
  };

  const [vistaAsistencia, cambiarVistaAsistencia] = useVistaAsistencia('docente_asistencia_vista', { conResumen: true });
  const barraAsistenciaRef = useRef(null);

  // Protección de cambios sin guardar: salir, cambiar de pestaña, lapso, fecha
  // o navegar desde el layout queda en espera hasta que el docente decide en el modal.
  const [accionPendiente, setAccionPendiente] = useState(null);
  const hayCambiosAsistencia = tab === 'asistencia' && dirtyAsistencia;
  const hayCambiosNotas = tab === 'notas' && dirtyNotas;
  const hayCambiosSinGuardar = hayCambiosAsistencia || hayCambiosNotas;
  const confirmarSiHayCambios = (accion) => {
    if (hayCambiosSinGuardar) setAccionPendiente(() => accion);
    else accion();
  };

  const cambiarFechaAsistencia = (dias) => {
    confirmarSiHayCambios(() => setFechaAsistencia(fechaActual => {
      const siguiente = addDays(fechaActual, dias);
      return startOfDay(siguiente) > hoyAsistencia ? fechaActual : siguiente;
    }));
  };
  const cerrarConfirmacion = useCallback(() => setAccionPendiente(null), []);
  const descartarYContinuar = () => {
    const accion = accionPendiente;
    setAccionPendiente(null);
    if (hayCambiosAsistencia) borrador.limpiar();
    if (hayCambiosNotas) setDirtyNotas(false);
    accion?.();
  };
  const guardarYContinuar = async () => {
    const accion = accionPendiente;
    const guardado = hayCambiosNotas ? await handleGuardarNotas() : await guardarAsistencia();
    if (guardado) {
      setAccionPendiente(null);
      accion?.();
    }
  };

  useEffect(() => {
    if (!hayCambiosSinGuardar) return undefined;
    const handleBeforeUnload = (e) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', handleBeforeUnload);
    return () => window.removeEventListener('beforeunload', handleBeforeUnload);
  }, [hayCambiosSinGuardar]);

  useEffect(() => {
    const interceptarNavegacionLayout = (event) => {
      if (!hayCambiosSinGuardar) return;
      event.preventDefault();
      const destino = event.detail;
      setAccionPendiente(() => () => {
        if (destino?.type === 'back') navigate(-1);
        else if (destino?.to) navigate(destino.to);
        else if (typeof destino?.onConfirm === 'function') destino.onConfirm();
      });
    };
    window.addEventListener('octopus:docente-navigate', interceptarNavegacionLayout);
    return () => window.removeEventListener('octopus:docente-navigate', interceptarNavegacionLayout);
  }, [hayCambiosSinGuardar, navigate]);

  // ── Tab Material ──────────────────────────────────────────────────────
  const { materiales, loading: loadingMateriales, publicarMaterial, eliminarMaterial } = useDocenteMateriales(materiaId);
  const [modalMaterial, setModalMaterial] = useState(false);

  return (
    <div className="space-y-4 pb-20">
      <button
        onClick={() => confirmarSiHayCambios(() => navigate('/portal-docente/materias'))}
        className="flex items-center gap-1.5 text-sm text-[var(--ash)] min-h-[44px]"
      >
        <ArrowLeft size={16} /> Mis Materias
      </button>

      <div>
        {loadingMateria ? (
          <SkeletonCard lines={1} />
        ) : (
          <>
            <h1 className="text-lg font-bold text-[var(--jet)]">{materia?.nombre}</h1>
            <p className="text-xs text-[var(--ash)] mt-0.5">{materia?.grado_seccion}</p>
          </>
        )}
      </div>

      {/* Tabs */}
      <div className="flex gap-1 border-b border-[var(--border)] overflow-x-auto">
        {TABS.map(t => {
          const Icon = t.icon;
          const activo = tab === t.id;
          return (
            <button
              key={t.id}
              onClick={() => { if (!activo) confirmarSiHayCambios(() => setTab(t.id)); }}
              className={`flex items-center gap-1.5 px-3 py-2.5 text-sm font-medium min-h-[44px] whitespace-nowrap border-b-2 -mb-px transition-colors ${
                activo ? 'text-[var(--docente-primary)] border-[var(--docente-primary)]' : 'text-[var(--ash)] border-transparent'
              }`}
            >
              <Icon size={15} /> {t.label}
            </button>
          );
        })}
      </div>

      {tab === 'notas' && (
        <div className="space-y-4">
          <div>
            <label htmlFor="docente-lapso" className="block text-xs font-medium text-[var(--ash)] mb-1.5">Lapso</label>
            <select
              id="docente-lapso"
              className="w-full border border-[var(--border)] rounded-xl px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-[var(--docente-primary)]/30"
              value={lapsoId}
              onChange={e => confirmarSiHayCambios(() => setLapsoId(e.target.value))}
            >
              <option value="">Seleccionar lapso...</option>
              {lapsos.map(l => (
                <option key={l.id} value={l.id}>
                  {l.nombre} — {l.periodo_escolar}{!l.activo ? ' (cerrado)' : ''}
                </option>
              ))}
            </select>
            {lapsoSeleccionado && !lapsoSeleccionado.activo && (
              <p className="text-[11px] mt-1.5 flex items-center gap-1 text-[var(--red)]">
                <AlertTriangle size={11} /> Este lapso está cerrado — las notas son de solo lectura
              </p>
            )}
          </div>

          {lapsoId && comparacion && comparacion.otras_secciones_count > 0 && (
            <p className="text-xs text-[var(--ash)] flex items-center gap-1.5">
              {comparacion.porcentaje_propio >= comparacion.porcentaje_otras_secciones
                ? <TrendingUp size={13} className="text-[var(--green)] flex-shrink-0" />
                : <TrendingDown size={13} className="text-[var(--yellow)] flex-shrink-0" />}
              Tu sección aprueba {comparacion.porcentaje_propio}%, el promedio de otras secciones de {comparacion.materia_nombre} es {comparacion.porcentaje_otras_secciones}%
            </p>
          )}

          {!lapsoId ? (
            <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] p-10 text-center text-[var(--ash)]">
              <BookOpen size={32} className="mx-auto mb-3 opacity-30" />
              <p className="text-sm">Selecciona un lapso para ver las notas.</p>
            </div>
          ) : (
            <>
              <TablaNotas
                notas={notas}
                loading={loadingNotas}
                lapsoActivo={!lapsoSeleccionado || lapsoSeleccionado.activo}
                onNotaChange={handleNotaChange}
              />
              <button
                onClick={handleGuardarNotas}
                disabled={savingNotas || !dirtyNotas || !notas.length}
                className="w-full flex items-center justify-center gap-2 bg-[var(--docente-primary)] text-white font-medium py-3 rounded-xl text-sm hover:bg-[var(--docente-primary-dark)] transition-colors disabled:opacity-50 min-h-[44px]"
              >
                {savingNotas ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
                {savingNotas ? 'Guardando...' : 'Guardar notas'}
              </button>
            </>
          )}
        </div>
      )}

      {tab === 'asistencia' && (
        <div className="space-y-4">
          {/* Una sola fila también en 360px (como el boceto aprobado): son dos
              controles cortos. flex-wrap evita scroll horizontal si no cupieran. */}
          <div
            ref={barraAsistenciaRef}
            className={`flex scroll-mt-16 flex-wrap items-center justify-between gap-2 ${vistaAsistencia === VISTA.TARJETAS ? 'mx-auto w-full max-w-md' : ''}`}
          >
            <SelectorVistaAsistencia vista={vistaAsistencia} onCambiar={cambiarVistaAsistencia} conResumen />

            <div className="flex min-w-0 items-center gap-1" aria-label="Navegación por fecha de asistencia">
              <button
                type="button"
                onClick={() => cambiarFechaAsistencia(-1)}
                aria-label="Editar asistencia del día anterior"
                title="Día anterior"
                className="flex size-11 shrink-0 items-center justify-center rounded-xl border border-[var(--border)] bg-white text-[var(--jet)] transition-colors hover:border-[var(--border-md)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--docente-primary)]/30"
              >
                <ChevronLeft size={17} aria-hidden="true" />
              </button>

              <DatePicker
                selected={fechaAsistencia}
                onChange={(fecha) => { if (fecha) confirmarSiHayCambios(() => setFechaAsistencia(fecha)); }}
                locale={es}
                dateFormat="EEE d MMM"
                maxDate={new Date()}
                wrapperClassName="!w-auto min-w-0 shrink"
                popperPlacement="bottom-end"
                popperContainer={datepickerPopperContainer}
                customInput={<BotonFecha />}
              />

              <button
                type="button"
                onClick={() => cambiarFechaAsistencia(1)}
                disabled={isSameDay(fechaAsistencia, hoyAsistencia)}
                aria-label="Editar asistencia del día siguiente"
                title="Día siguiente"
                className="flex size-11 shrink-0 items-center justify-center rounded-xl border border-[var(--border)] bg-white text-[var(--jet)] transition-colors hover:enabled:border-[var(--border-md)] disabled:cursor-not-allowed disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--docente-primary)]/30"
              >
                <ChevronRight size={17} aria-hidden="true" />
              </button>
            </div>
          </div>

          {pendienteEnvio && (
            <div role="status" className="flex flex-col gap-2 rounded-2xl p-3 sm:flex-row sm:items-center sm:gap-3 sm:p-4" style={{ background: '#fef3c7' }}>
              <p className="flex items-start gap-2 text-sm" style={{ color: '#854d0e' }}>
                <CloudOff size={17} className="mt-0.5 shrink-0" aria-hidden="true" />
                <span><strong className="font-semibold">Pendiente de envío.</strong> Se mandará sola cuando vuelva la conexión.</span>
              </p>
              <button
                type="button"
                onClick={enviarPendientes}
                className="flex min-h-[44px] items-center justify-center gap-1.5 rounded-xl bg-white px-4 text-sm font-semibold transition-transform active:scale-[0.97] sm:ml-auto"
                style={{ color: '#854d0e' }}
              >
                <RefreshCw size={15} aria-hidden="true" /> Reintentar ahora
              </button>
            </div>
          )}

          {borrador.pendiente && !pendienteEnvio && (
            <AvisoBorrador
              borrador={borrador.pendiente}
              onRecuperar={borrador.recuperar}
              onDescartar={borrador.descartar}
            />
          )}

          {vistaAsistencia === VISTA.TARJETAS ? (
            <PaseListaTarjetas
              key={`${materia?.grado_seccion}-${format(fechaAsistencia, 'yyyy-MM-dd')}`}
              registros={registros}
              loading={loadingAsistencia || loadingMateria}
              titulo={materia?.nombre}
              subtitulo={materia?.grado_seccion}
              fecha={fechaAsistencia}
              dirty={dirtyAsistencia}
              saving={savingAsistencia}
              onMarcar={marcar}
              onObservacion={actualizarObservacion}
              onRestaurar={restaurarRegistro}
              onGuardar={guardarAsistencia}
              anclaScrollRef={barraAsistenciaRef}
            />
          ) : vistaAsistencia === VISTA.RESUMEN ? (
            loadingAsistencia || loadingMateria ? (
              <div className="space-y-2">{[...Array(4)].map((_, i) => <SkeletonFila key={i} />)}</div>
            ) : registros.length === 0 ? (
              <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] p-10 text-center text-[var(--ash)]">
                <p className="text-sm">No hay alumnos registrados en esta sección.</p>
              </div>
            ) : (
              <ResumenGrado grado={materia?.grado_seccion} fecha={fechaAsistencia} registros={registros} dirty={dirtyAsistencia} />
            )
          ) : (
            <>
            {!loadingAsistencia && registros.length > 0 && (
              <div className="grid grid-cols-3 gap-2">
                {[
                  { key: 'presentes', label: 'Presentes', color: 'text-[var(--green)]', bg: 'bg-[var(--green-light)]' },
                  { key: 'ausentes', label: 'Ausentes', color: 'text-[var(--red)]', bg: 'bg-[var(--red-light)]' },
                  { key: 'justificados', label: 'Justif.', color: 'text-[var(--yellow)]', bg: 'bg-[var(--yellow-light)]' },
                ].map(({ key, label, color, bg }) => (
                  <div key={key} className={`flex items-center gap-2 p-2.5 rounded-xl ${bg}`}>
                    <Users size={15} className={color} />
                    <div>
                      <p className={`text-sm font-bold leading-none ${color}`}>{conteos[key]}</p>
                      <p className={`text-xs ${color}`}>{label}</p>
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div className="space-y-2">
              {loadingAsistencia ? (
                [...Array(5)].map((_, i) => <SkeletonFila key={i} />)
              ) : registros.length === 0 ? (
                <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] p-10 text-center text-[var(--ash)]">
                  <p className="text-sm">No hay alumnos registrados en esta sección.</p>
                </div>
              ) : (
                registros.map((r, i) => (
                  <FilaAlumno
                    key={`${r.alumno_id}-${i}`}
                    registro={r}
                    onMarcar={marcar}
                    onObservacion={actualizarObservacion}
                  />
                ))
              )}
            </div>

            {dirtyAsistencia && registros.length > 0 && (
              <div className="space-y-2">
                {sinMarcar > 0 && (
                  <p className="text-xs text-center text-[var(--ash)]">
                    Falta{sinMarcar === 1 ? '' : 'n'} {sinMarcar} alumno{sinMarcar === 1 ? '' : 's'} por marcar para poder guardar.
                  </p>
                )}
                <button
                  onClick={guardarAsistencia}
                  disabled={savingAsistencia || sinMarcar > 0}
                  className="w-full flex items-center justify-center gap-2 bg-[var(--docente-primary)] text-white font-medium py-3 rounded-xl text-sm hover:bg-[var(--docente-primary-dark)] transition-colors disabled:opacity-50 min-h-[44px]"
                >
                  {savingAsistencia ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
                  {savingAsistencia ? 'Guardando...' : 'Guardar asistencia'}
                </button>
              </div>
            )}
            </>
          )}
        </div>
      )}

      {tab === 'plan-evaluacion' && (
        <div className="space-y-4">
          <div>
            <label htmlFor="docente-lapso-plan" className="block text-xs font-medium text-[var(--ash)] mb-1.5">Lapso</label>
            <select
              id="docente-lapso-plan"
              className="w-full border border-[var(--border)] rounded-xl px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-[var(--docente-primary)]/30"
              value={lapsoId}
              onChange={e => confirmarSiHayCambios(() => setLapsoId(e.target.value))}
            >
              <option value="">Seleccionar lapso...</option>
              {lapsos.map(l => (
                <option key={l.id} value={l.id}>
                  {l.nombre} — {l.periodo_escolar}{!l.activo ? ' (cerrado)' : ''}
                </option>
              ))}
            </select>
            {lapsoSeleccionado && !lapsoSeleccionado.activo && (
              <p className="text-[11px] mt-1.5 flex items-center gap-1 text-[var(--red)]">
                <AlertTriangle size={11} /> Este lapso está cerrado — el plan y las notas son de solo lectura
              </p>
            )}
          </div>

          {!lapsoId ? (
            <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] p-10 text-center text-[var(--ash)]">
              <ClipboardList size={32} className="mx-auto mb-3 opacity-30" />
              <p className="text-sm">Selecciona un lapso para ver el plan de evaluación.</p>
            </div>
          ) : (
            <PlanEvaluacionPanel
              materiaId={materiaId}
              lapsoId={lapsoId}
              tipoEvaluacion={materia?.tipo_evaluacion || 'numerica'}
              lapsoActivo={!lapsoSeleccionado || lapsoSeleccionado.activo}
              fechaInicio={lapsoSeleccionado?.fecha_inicio}
              fechaFin={lapsoSeleccionado?.fecha_fin}
            />
          )}
        </div>
      )}

      {tab === 'material' && (
        <div className="space-y-3">
          <button
            onClick={() => setModalMaterial(true)}
            className="w-full flex items-center justify-center gap-2 bg-[var(--docente-primary)] text-white font-medium py-2.5 rounded-xl text-sm min-h-[44px]"
          >
            <Plus size={16} /> Agregar Material
          </button>

          {loadingMateriales ? (
            <div className="space-y-3">
              {[...Array(3)].map((_, i) => <SkeletonCard key={i} lines={1} />)}
            </div>
          ) : materiales.length === 0 ? (
            <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] p-10 text-center text-[var(--ash)]">
              <FileText size={32} className="mx-auto mb-3 opacity-30" />
              <p className="text-sm">Todavía no hay material publicado.</p>
            </div>
          ) : (
            <div className="space-y-3">
              {materiales.map(m => (
                <TarjetaMaterial key={m.id} material={m} onEliminar={eliminarMaterial} puedeEliminar />
              ))}
            </div>
          )}
        </div>
      )}

      <Modal
        open={accionPendiente !== null}
        onClose={cerrarConfirmacion}
        size="sm"
        titulo={<><AlertTriangle size={18} aria-hidden="true" /> Cambios sin guardar</>}
        footer={
          <>
            <button
              type="button"
              onClick={cerrarConfirmacion}
              className="w-full sm:w-auto min-h-[44px] px-4 rounded-xl text-sm font-medium text-[var(--jet-mid)] hover:bg-[var(--ash-light)] transition-colors"
            >
              Seguir editando
            </button>
            <button
              type="button"
              onClick={descartarYContinuar}
              className="w-full sm:w-auto min-h-[44px] px-4 rounded-xl text-sm font-medium transition-colors hover:bg-[var(--red-light)]"
              style={{ color: 'var(--red)', boxShadow: 'inset 0 0 0 1px var(--red-light)' }}
            >
              Descartar cambios
            </button>
            <button
              type="button"
              onClick={guardarYContinuar}
              disabled={savingAsistencia || savingNotas || (hayCambiosAsistencia && sinMarcar > 0)}
              className="w-full sm:w-auto min-h-[44px] px-4 rounded-xl text-sm font-semibold text-white flex items-center justify-center gap-2 bg-[var(--docente-primary)] hover:bg-[var(--docente-primary-dark)] transition-colors disabled:opacity-50"
            >
              {savingAsistencia || savingNotas ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
              {savingAsistencia || savingNotas ? 'Guardando...' : 'Guardar y continuar'}
            </button>
          </>
        }
      >
        <p className="text-sm" style={{ color: 'var(--jet)' }}>
          {hayCambiosNotas
            ? 'Hay notas modificadas que todavía no se guardaron. Si continúas sin guardar, esos cambios se pierden.'
            : 'Hay asistencia marcada que todavía no se guardó. Si continúas sin guardar, esos cambios se pierden.'}
        </p>
        {hayCambiosAsistencia && sinMarcar > 0 && (
          <p className="mt-2 text-xs" style={{ color: 'var(--jet-mid)' }}>
            Para guardar, primero marca a {sinMarcar === 1 ? 'el alumno que falta' : `los ${sinMarcar} alumnos que faltan`}.
          </p>
        )}
      </Modal>

      {modalMaterial && (
        <ModalNuevoMaterial onClose={() => setModalMaterial(false)} onSubmit={publicarMaterial} />
      )}
    </div>
  );
};

export default DocenteMateriaDetalle;
