import { useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  CheckCircle2,
  CloudOff,
  Eye,
  Edit3,
  Filter,
  Lock,
  Monitor,
  RefreshCw,
  RotateCcw,
  Search,
  Send,
  UserCheck,
  X,
} from 'lucide-react';
import { toast } from 'react-toastify';
import { AuthContext } from '../../context/AuthContext';
import { Card } from '../ui/Card';
import { Modal } from '../ui/Modal';
import FichaEstudianteDrawer from './FichaEstudianteDrawer';
import {
  actualizarControlSesionConsejo,
  actualizarEstudianteConsejo,
  crearPropuestaAjuste,
  decidirPropuestaAjuste,
  listarPropuestasConsejo,
  obtenerEventosConsejo,
  obtenerMatrizConsejo,
  sincronizarOutboxConsejo,
} from '../../services/consejoEvaluacionService';
import {
  actualizarEstadoOutbox,
  eliminarOperacionOutbox,
  encolarOperacionOffline,
  guardarSnapshotLocal,
  leerSnapshotLocal,
  listarOutbox,
} from '../../utils/consejoOfflineStore';

const ESTADOS_ESTUDIANTE = [
  { value: 'pendiente', label: 'Pendiente' },
  { value: 'en_discusion', label: 'En discusión' },
  { value: 'pendiente_aprobacion', label: 'Pend. aprobación' },
  { value: 'revisado_sin_cambios', label: 'Revisado sin cambios' },
  { value: 'revisado_con_ajustes', label: 'Revisado con ajustes' },
];

function obtenerNivelSemaforo(notaStr, cfg) {
  if (notaStr == null || notaStr === '') return null;
  const val = Number(notaStr);
  if (Number.isNaN(val)) return null;
  const umbral = Number(cfg?.umbral_aprobatorio ?? 10);
  const riesgoMax = Number(cfg?.semaforo_umbrales?.riesgo_max ?? umbral - 0.01);
  const alertaMax = Number(cfg?.semaforo_umbrales?.alerta_max ?? umbral + 3.99);
  if (val <= riesgoMax || val < umbral) {
    return { etiqueta: 'Riesgo', bg: 'var(--red-light)', fg: 'var(--red)' };
  }
  if (val <= alertaMax) {
    return { etiqueta: 'Alerta', bg: 'var(--yellow-light)', fg: 'var(--amber-ink)' };
  }
  return { etiqueta: 'Aprob.', bg: 'var(--green-light)', fg: 'var(--green)' };
}

export default function MatrizConsejo({
  councilId,
  esGestor = true,
  refreshKey = 0,
  onHabilitarAjustes = null,
  habilitandoAjustes = false,
}) {
  const auth = useContext(AuthContext);
  const user = auth?.user;
  const userScopeId = user?.username || user?.id || 'anon';
  const [matriz, setMatriz] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Estado offline-first (F6)
  const [enLinea, setEnLinea] = useState(typeof navigator !== 'undefined' ? navigator.onLine : true);
  const [usandoCopiaLocal, setUsandoCopiaLocal] = useState(false);
  const [outboxItems, setOutboxItems] = useState([]);
  const [sincronizandoOutbox, setSincronizandoOutbox] = useState(false);

  // Controles de búsqueda, filtros y visualización
  const [busqueda, setBusqueda] = useState('');
  const [filtroEstado, setFiltroEstado] = useState('todos');
  const [soloReprobados, setSoloReprobados] = useState(false);
  const [semaforoActivo, setSemaforoActivo] = useState(true);
  const [modoProyeccion, setModoProyeccion] = useState(false);
  const [vistaPorMateria, setVistaPorMateria] = useState(true);
  const [materiaActivaId, setMateriaActivaId] = useState('');
  const [ajusteEditando, setAjusteEditando] = useState(null);
  const [formAjuste, setFormAjuste] = useState({ acumulada: '', ajuste: '0', observacion: '' });
  const [guardandoAjuste, setGuardandoAjuste] = useState(false);

  // Borradores rápidos locales + pila de deshacer (Undo)
  const [borradores, setBorradores] = useState({}); // key: `${studentId}:${materiaId}` -> valor string
  const [undoStack, setUndoStack] = useState([]);
  const [estadoGuardado, setEstadoGuardado] = useState('sincronizado'); // sincronizado | borrador | guardando | error

  // Ficha lateral
  const [estudianteFicha, setEstudianteFicha] = useState(null);

  // Colaboración F5: propuestas pendientes, modal de envío con fundamento y secuencia delta
  const [propuestasPendientes, setPropuestasPendientes] = useState([]);
  const [modalPropuesta, setModalPropuesta] = useState(false);
  const [fundamentoPropuesta, setFundamentoPropuesta] = useState('');
  const [enviandoPropuesta, setEnviandoPropuesta] = useState(false);
  const ultimaSecuenciaRef = useRef(0);

  const cellRefs = useRef({});

  const refrescarOutbox = useCallback(async () => {
    if (!councilId) return [];
    const items = await listarOutbox({ userId: userScopeId, councilId });
    setOutboxItems(items);
    return items;
  }, [councilId, userScopeId]);

  const cargarMatriz = useCallback(async () => {
    if (!councilId) return;
    setLoading(true);
    setError('');
    try {
      const [{ data }, resProps] = await Promise.all([
        obtenerMatrizConsejo(councilId),
        listarPropuestasConsejo(councilId, { estado: 'propuesta' }).catch(() => ({ data: [] })),
      ]);
      setMatriz(data);
      setUsandoCopiaLocal(false);
      setPropuestasPendientes(Array.isArray(resProps.data) ? resProps.data : []);
      const sedeIdVal = data?.council?.sede ?? '';
      await guardarSnapshotLocal({ userId: userScopeId, sedeId: sedeIdVal, councilId, matriz: data });
      await refrescarOutbox();
      const cfg = data?.council?.configuracion_efectiva;
      if (cfg && typeof cfg.semaforo_habilitado === 'boolean') {
        setSemaforoActivo(cfg.semaforo_habilitado);
      }
      if (data?.council?.sesion_activa) {
        setModoProyeccion(Boolean(data.council.sesion_activa.modo_proyeccion));
      }
    } catch (err) {
      // AUD-05: buscar por (userId, councilId) sin fallbacks hardcodeados de sede ('0'/'1')
      const copia = await leerSnapshotLocal({ userId: userScopeId, councilId });
      if (copia?.matriz) {
        setMatriz(copia.matriz);
        setUsandoCopiaLocal(true);
        setEstadoGuardado('borrador');
        await refrescarOutbox();
      } else {
        const msg = err?.response?.data?.error || 'No se pudo cargar la matriz del consejo.';
        setError(msg);
        toast.error(msg);
      }
    } finally {
      setLoading(false);
    }
  }, [councilId, userScopeId, refrescarOutbox]);

  const handleSincronizarOutbox = useCallback(async () => {
    if (!councilId || sincronizandoOutbox) return;
    const pendientes = await listarOutbox({ userId: userScopeId, councilId });
    const porEnviar = pendientes.filter((i) => i.estado === 'pendiente' || i.estado === 'error');
    if (!porEnviar.length) return;

    setSincronizandoOutbox(true);
    try {
      const { data } = await sincronizarOutboxConsejo(
        councilId,
        porEnviar.map((i) => ({
          idempotency_key: i.idempotency_key,
          tipo: i.tipo,
          base_version: i.base_version,
          payload: i.payload,
        })),
      );
      let conflictos = 0;
      for (const res of data?.resultados || []) {
        if (res.estado === 'sincronizado' || res.estado === 'duplicado') {
          await eliminarOperacionOutbox(res.idempotency_key);
        } else if (res.estado === 'conflicto') {
          conflictos += 1;
          await actualizarEstadoOutbox(res.idempotency_key, { estado: 'conflicto', detalle: res.detalle || 'Conflicto de versión' });
        } else {
          await actualizarEstadoOutbox(res.idempotency_key, { estado: 'error', detalle: res.detalle || 'Error al sincronizar' });
        }
      }
      await refrescarOutbox();
      if (conflictos > 0) {
        toast.warning(`Se detectaron ${conflictos} conflictos al sincronizar. Resuelve los cambios pendientes.`);
      } else {
        toast.success('Operaciones offline sincronizadas con el servidor.');
      }
      await cargarMatriz();
    } catch {
      toast.error('No se pudo conectar para sincronizar la cola offline.');
    } finally {
      setSincronizandoOutbox(false);
    }
  }, [councilId, sincronizandoOutbox, userScopeId, refrescarOutbox, cargarMatriz]);

  // AUD-05: acciones explícitas de resolución de conflictos offline
  const handleDescartarConflicto = async (idempotencyKey) => {
    await eliminarOperacionOutbox(idempotencyKey);
    await refrescarOutbox();
    toast.info('Cambio local descartado.');
  };

  const handleReintentarSobreVersionActual = async (item) => {
    const estActual = (matriz?.estudiantes || []).find((e) =>
      Object.values(e.celdas || {}).some((c) => c.snapshot_id === item.payload?.snapshot_id)
      || e.id === item.payload?.student_id
    );
    const nuevaVersion = estActual?.version ?? null;
    await actualizarEstadoOutbox(item.idempotency_key, {
      estado: 'pendiente',
      detalle: '',
      baseVersion: nuevaVersion,
    });
    await refrescarOutbox();
    await handleSincronizarOutbox();
  };

  // Detección online/offline + advertencia antes de salir con cambios pendientes en outbox
  useEffect(() => {
    const onOnline = () => {
      setEnLinea(true);
      handleSincronizarOutbox();
    };
    const onOffline = () => setEnLinea(false);
    const onBeforeUnload = (e) => {
      if (outboxItems.length > 0) {
        e.preventDefault();
        e.returnValue = '';
      }
    };
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
      window.removeEventListener('beforeunload', onBeforeUnload);
    };
  }, [handleSincronizarOutbox, outboxItems.length]);

  useEffect(() => {
    let cancelado = false;
    (async () => {
      if (!cancelado) await cargarMatriz();
    })();
    return () => {
      cancelado = true;
    };
  }, [cargarMatriz, refreshKey]);

  // Sincronización incremental por secuencia (ADR-007: delta sync sin sobrescritura silenciosa)
  useEffect(() => {
    if (!councilId) return undefined;
    const interval = setInterval(async () => {
      if (typeof navigator !== 'undefined' && navigator.onLine === false) return;
      try {
        const { data } = await obtenerEventosConsejo(councilId, ultimaSecuenciaRef.current);
        if (data?.ultima_secuencia > ultimaSecuenciaRef.current) {
          const prevSeq = ultimaSecuenciaRef.current;
          ultimaSecuenciaRef.current = data.ultima_secuencia;
          if (prevSeq > 0 && Array.isArray(data.eventos) && data.eventos.length > 0) {
            cargarMatriz();
          }
        }
      } catch {
        // Silencioso en polling: el estado offline/error se gestiona en acciones explícitas
      }
    }, 5000);
    return () => clearInterval(interval);
  }, [councilId, cargarMatriz]);

  const handleEnviarBorradoresComoPropuestas = async (e) => {
    e.preventDefault();
    const entradas = Object.entries(borradores);
    if (!entradas.length) return;
    // SIGN-03: nunca inventar sede por defecto ('1'); rechazar si la sede no está disponible
    const sedeIdVal = matriz?.council?.sede;
    if (sedeIdVal === undefined || sedeIdVal === null || sedeIdVal === '') {
      toast.error('No se pudo determinar la sede del consejo. Recarga la matriz antes de guardar.');
      return;
    }
    setEnviandoPropuesta(true);
    setEstadoGuardado('guardando');

    // Si no hay conexión, encolar en IndexedDB (outbox persistente) sin declarar guardado central
    if (!enLinea || (typeof navigator !== 'undefined' && navigator.onLine === false)) {
      for (const [key, valor] of entradas) {
        const [estIdStr, matIdStr] = key.split(':');
        const est = (matriz?.estudiantes || []).find((x) => String(x.id) === estIdStr);
        const celda = est?.celdas?.[matIdStr];
        if (!est || !celda) continue;
        await encolarOperacionOffline({
          userId: userScopeId,
          sedeId: sedeIdVal,
          councilId,
          tipo: 'propuesta',
          baseVersion: est.version,
          payload: {
            snapshot_id: celda.snapshot_id,
            nota_propuesta: valor,
            fundamento_academico: fundamentoPropuesta,
          },
        });
      }
      await refrescarOutbox();
      setBorradores({});
      setUndoStack([]);
      setFundamentoPropuesta('');
      setModalPropuesta(false);
      setEnviandoPropuesta(false);
      setEstadoGuardado('borrador');
      toast.warning('Guardado solo en este dispositivo (pendiente de sincronización al recuperar conexión).');
      return;
    }

    let errores = 0;
    for (const [key, valor] of entradas) {
      const [estIdStr, matIdStr] = key.split(':');
      const est = (matriz?.estudiantes || []).find((x) => String(x.id) === estIdStr);
      const celda = est?.celdas?.[matIdStr];
      if (!est || !celda) continue;
      try {
        await crearPropuestaAjuste(councilId, {
          snapshot_id: celda.snapshot_id,
          nota_propuesta: valor,
          fundamento_academico: fundamentoPropuesta,
          expected_version: est.version,
        });
      } catch (err) {
        if (!err?.response) {
          // Caída de red durante guardado -> encolar en outbox persistente
          await encolarOperacionOffline({
            userId: userScopeId,
            sedeId: sedeIdVal,
            councilId,
            tipo: 'propuesta',
            baseVersion: est.version,
            payload: {
              snapshot_id: celda.snapshot_id,
              nota_propuesta: valor,
              fundamento_academico: fundamentoPropuesta,
            },
          });
          await refrescarOutbox();
        } else {
          errores += 1;
          toast.error(err?.response?.data?.error || 'Conflicto o error al proponer ajuste.');
        }
      }
    }
    setEnviandoPropuesta(false);
    if (errores === 0) {
      setBorradores({});
      setUndoStack([]);
      setFundamentoPropuesta('');
      setModalPropuesta(false);
      setEstadoGuardado('sincronizado');
      toast.success('Propuestas enviadas para aprobación.');
      cargarMatriz();
    } else {
      setEstadoGuardado('error');
    }
  };

  const handleDecidirPropuesta = async (proposalId, decision) => {
    try {
      await decidirPropuestaAjuste(councilId, proposalId, { decision });
      toast.success(decision === 'aprobada' ? 'Propuesta aprobada.' : 'Propuesta rechazada.');
      cargarMatriz();
    } catch (err) {
      toast.error(err?.response?.data?.error || 'No se pudo procesar la decisión.');
    }
  };

  const estudiantesFiltrados = useMemo(() => {
    if (!matriz?.estudiantes) return [];
    const q = busqueda.trim().toLowerCase();
    return matriz.estudiantes.filter((est) => {
      if (q) {
        const matchNombre = est.alumno_nombre.toLowerCase().includes(q);
        const matchCedula = (est.alumno_cedula || '').toLowerCase().includes(q);
        if (!matchNombre && !matchCedula) return false;
      }
      if (filtroEstado !== 'todos' && est.estado !== filtroEstado) return false;
      if (soloReprobados && est.materias_reprobadas_ajustado <= 0) return false;
      return true;
    });
  }, [matriz, busqueda, filtroEstado, soloReprobados]);

  const cfg = matriz?.council?.configuracion_efectiva || {};
  const materias = matriz?.materias || [];
  const materiaActiva = materias.find((materia) => String(materia.id) === String(materiaActivaId)) || materias[0];

  useEffect(() => {
    if (materias.length && !materias.some((materia) => String(materia.id) === String(materiaActivaId))) {
      setMateriaActivaId(String(materias[0].id));
    }
  }, [materias, materiaActivaId]);

  const redondearNota = (valor) => {
    if (valor === null || valor === undefined || valor === '') return null;
    const numero = Number(valor);
    return Number.isFinite(numero) ? Math.floor(numero + 0.5) : null;
  };

  const abrirAjuste = (estudiante, materia) => {
    const celda = estudiante.celdas?.[String(materia.id)];
    if (!celda || celda.nota_original == null) {
      toast.info('Este estudiante todavía no tiene una nota acumulada calculable.');
      return;
    }
    const acumulada = redondearNota(celda.nota_ajustada ?? celda.nota_original);
    setAjusteEditando({ estudiante, materia, celda });
    setFormAjuste({ acumulada: String(acumulada), ajuste: '0', observacion: '' });
  };

  const guardarAjusteIndividual = async (event) => {
    event.preventDefault();
    if (!ajusteEditando) return;
    const acumulada = Number(formAjuste.acumulada);
    const ajuste = Number(formAjuste.ajuste);
    const definitiva = acumulada + ajuste;
    const escalaMin = Number(cfg.escala_minima ?? 0);
    const escalaMax = Number(cfg.escala_maxima ?? 20);
    if (!Number.isInteger(acumulada) || !Number.isInteger(ajuste)) {
      toast.error('La nota acumulada y el ajuste deben ser números enteros.');
      return;
    }
    if (definitiva < escalaMin || definitiva > escalaMax) {
      toast.error(`La definitiva debe estar entre ${escalaMin} y ${escalaMax}.`);
      return;
    }
    if (!formAjuste.observacion.trim()) {
      toast.error('La observación o justificación es obligatoria.');
      return;
    }
    setGuardandoAjuste(true);
    try {
      await crearPropuestaAjuste(councilId, {
        snapshot_id: ajusteEditando.celda.snapshot_id,
        nota_propuesta: definitiva,
        fundamento_academico: formAjuste.observacion.trim(),
        expected_version: ajusteEditando.estudiante.version,
      });
      toast.success('Ajuste enviado para aprobación.');
      setAjusteEditando(null);
      await cargarMatriz();
    } catch (err) {
      toast.error(err?.response?.data?.error || 'No se pudo guardar el ajuste.');
    } finally {
      setGuardandoAjuste(false);
    }
  };

  const handleEditarBorrador = (studentId, materiaId, valor) => {
    const key = `${studentId}:${materiaId}`;
    setUndoStack((prev) => [...prev.slice(-29), { key, valorAnterior: borradores[key] }]);
    setBorradores((prev) => ({ ...prev, [key]: valor }));
    setEstadoGuardado('borrador');
  };

  const handleDeshacer = () => {
    if (!undoStack.length) return;
    const ultimo = undoStack[undoStack.length - 1];
    setUndoStack((prev) => prev.slice(0, -1));
    setBorradores((prev) => {
      const next = { ...prev };
      if (ultimo.valorAnterior === undefined) {
        delete next[ultimo.key];
      } else {
        next[ultimo.key] = ultimo.valorAnterior;
      }
      if (Object.keys(next).length === 0) {
        setEstadoGuardado('sincronizado');
      }
      return next;
    });
  };

  const handleCambiarEstadoEstudiante = async (est, nuevoEstado) => {
    if (!esGestor || modoProyeccion) return;
    setEstadoGuardado('guardando');
    try {
      const { data } = await actualizarEstudianteConsejo(councilId, est.id, {
        estado: nuevoEstado,
        expected_version: est.version,
      });
      setMatriz((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          estudiantes: prev.estudiantes.map((e) =>
            e.id === est.id ? { ...e, estado: data.estado, version: data.version } : e
          ),
        };
      });
      setEstadoGuardado('sincronizado');
    } catch (err) {
      setEstadoGuardado('error');
      toast.error(err?.response?.data?.error || 'No se pudo actualizar el estado del estudiante.');
    }
  };

  const handleToggleProyeccion = async () => {
    if (!esGestor) return;
    const next = !modoProyeccion;
    setModoProyeccion(next);
    try {
      await actualizarControlSesionConsejo(councilId, { modo_proyeccion: next });
      toast.info(next ? 'Modo proyección activado (solo lectura).' : 'Modo proyección desactivado.');
    } catch (err) {
      setModoProyeccion(!next);
      toast.error(err?.response?.data?.error || 'No se pudo cambiar el modo proyección.');
    }
  };

  const handleCellKeyDown = (e, rowIdx, colIdx) => {
    const move = (r, c) => {
      const ref = cellRefs.current[`${r}:${c}`];
      if (ref) {
        e.preventDefault();
        ref.focus();
        if (typeof ref.select === 'function') ref.select();
      }
    };
    if (e.key === 'ArrowDown' || e.key === 'Enter') move(rowIdx + 1, colIdx);
    else if (e.key === 'ArrowUp') move(rowIdx - 1, colIdx);
    else if (e.key === 'ArrowRight') move(rowIdx, colIdx + 1);
    else if (e.key === 'ArrowLeft') move(rowIdx, colIdx - 1);
    else if (e.key === 'Escape') e.currentTarget.blur();
  };

  if (loading) {
    return (
      <Card>
        <div className="space-y-3 py-6">
          <div className="h-6 w-48 rounded animate-pulse" style={{ background: 'var(--border)' }} />
          <div className="h-48 w-full rounded animate-pulse" style={{ background: 'var(--border)' }} />
        </div>
      </Card>
    );
  }

  if (error) {
    return (
      <div role="alert" className="p-4 rounded-xl text-sm" style={{ background: 'var(--red-light)', color: 'var(--red)' }}>
        {error}
      </div>
    );
  }

  if (!matriz) return null;

  return (
    <div className="space-y-4 min-w-0 max-w-full" data-testid="matriz-consejo-container">
      {/* Banner explícito de estado offline / outbox pendiente (F6) */}
      {(!enLinea || usandoCopiaLocal || outboxItems.length > 0) && (
        <div
          role="status"
          data-testid="banner-offline-outbox"
          className="rounded-xl p-3.5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 text-xs sm:text-sm"
          style={{
            background: outboxItems.some((i) => i.estado === 'conflicto') ? 'var(--red-light)' : 'var(--yellow-light)',
            color: outboxItems.some((i) => i.estado === 'conflicto') ? 'var(--red)' : 'var(--amber-ink)',
            border: '0.5px solid var(--border-md)',
          }}
        >
          <div className="flex items-center gap-2">
            <CloudOff size={16} className="shrink-0" />
            <span>
              {!enLinea || usandoCopiaLocal
                ? 'Modo sin conexión — copia local en este dispositivo. Los cambios NO están guardados en el servidor central.'
                : `Cola local pendiente: ${outboxItems.length} operación(es) por sincronizar.`}
            </span>
          </div>
          {enLinea && outboxItems.some((i) => i.estado === 'pendiente' || i.estado === 'error') && (
            <button
              type="button"
              onClick={handleSincronizarOutbox}
              disabled={sincronizandoOutbox}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white min-h-[36px]"
              style={{ background: 'var(--pb)' }}
            >
              <RefreshCw size={13} className={sincronizandoOutbox ? 'animate-spin' : ''} />
              Sincronizar ahora ({outboxItems.filter((i) => i.estado !== 'conflicto').length})
            </button>
          )}
        </div>
      )}

      {/* Panel explícito de resolución de conflictos offline (AUD-05) */}
      {outboxItems.some((i) => i.estado === 'conflicto') && (
        <Card>
          <div className="space-y-2.5" data-testid="panel-conflictos-offline">
            <h3 className="text-sm font-semibold" style={{ color: 'var(--red)' }}>
              Conflictos de sincronización pendientes ({outboxItems.filter((i) => i.estado === 'conflicto').length})
            </h3>
            {outboxItems
              .filter((i) => i.estado === 'conflicto')
              .map((item) => (
                <div
                  key={item.idempotency_key}
                  className="p-3 rounded-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 text-xs"
                  style={{ background: 'var(--red-light)', border: '0.5px solid var(--border-md)' }}
                >
                  <div>
                    <p className="font-semibold" style={{ color: 'var(--red)' }}>
                      {item.detalle || 'Conflicto de versión con el servidor'}
                    </p>
                    <p style={{ color: 'var(--jet-mid)' }}>
                      Valor local propuesto: {item.payload?.nota_propuesta ?? item.payload?.estado ?? '—'}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => handleReintentarSobreVersionActual(item)}
                      className="px-3 py-1.5 rounded-lg text-xs font-medium text-white min-h-[36px]"
                      style={{ background: 'var(--pb)' }}
                    >
                      Reintentar sobre versión actual
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDescartarConflicto(item.idempotency_key)}
                      className="px-3 py-1.5 rounded-lg text-xs font-medium bg-white min-h-[36px]"
                      style={{ border: '0.5px solid var(--border-md)', color: 'var(--red)' }}
                    >
                      Descartar cambio local
                    </button>
                  </div>
                </div>
              ))}
          </div>
        </Card>
      )}

      {/* Barra de herramientas responsive */}
      <Card>
        <div className="flex flex-col gap-3">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setVistaPorMateria((valor) => !valor)}
                className="px-3 py-2 rounded-lg text-xs font-medium min-h-[40px] bg-white"
                style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
              >
                {vistaPorMateria ? 'Ver matriz general' : 'Ver tablas por materia'}
              </button>
              <span className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>
                Matriz de Calificaciones
              </span>
              <span
                className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium"
                style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)' }}
                data-testid="progreso-consejo-badge"
              >
                <UserCheck size={13} />
                {matriz.progreso.revisados_total}/{matriz.progreso.total} revisados ({matriz.progreso.porcentaje_revisados}%)
              </span>
              <span
                className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium"
                style={{
                  background: estadoGuardado === 'borrador' ? 'var(--yellow-light)' : estadoGuardado === 'error' ? 'var(--red-light)' : 'var(--green-light)',
                  color: estadoGuardado === 'borrador' ? 'var(--amber-ink)' : estadoGuardado === 'error' ? 'var(--red)' : 'var(--green)',
                }}
                data-testid="estado-guardado-badge"
              >
                <CheckCircle2 size={13} />
                {estadoGuardado === 'borrador'
                  ? 'Borrador local'
                  : estadoGuardado === 'guardando'
                    ? 'Guardando...'
                    : estadoGuardado === 'error'
                      ? 'Error al guardar'
                      : 'Sincronizado'}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setSemaforoActivo((v) => !v)}
                aria-pressed={semaforoActivo}
                className="px-3 py-2 rounded-lg text-xs font-medium min-h-[40px] bg-white"
                style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
              >
                Semáforo: {semaforoActivo ? 'Activo' : 'Oculto'}
              </button>

              {!modoProyeccion && (
                <>
                  <button
                    type="button"
                    onClick={handleDeshacer}
                    disabled={!undoStack.length}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium min-h-[40px] bg-white disabled:opacity-40"
                    style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
                  >
                    <RotateCcw size={14} />
                    Deshacer ({undoStack.length})
                  </button>
                  {Object.keys(borradores).length > 0 && (
                    <button
                      type="button"
                      onClick={() => setModalPropuesta(true)}
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium text-white min-h-[40px]"
                      style={{ background: 'var(--pb)' }}
                    >
                      <Send size={14} />
                      Proponer ajustes ({Object.keys(borradores).length})
                    </button>
                  )}
                </>
              )}

              {esGestor && (
                <button
                  type="button"
                  onClick={handleToggleProyeccion}
                  aria-pressed={modoProyeccion}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium min-h-[40px]"
                  style={{
                    background: modoProyeccion ? 'var(--jet)' : '#fff',
                    color: modoProyeccion ? '#fff' : 'var(--jet)',
                    border: '0.5px solid var(--border-md)',
                  }}
                >
                  <Monitor size={14} />
                  {modoProyeccion ? 'Salir de proyección' : 'Modo proyección'}
                </button>
              )}
            </div>
          </div>

          {/* Buscador y filtros */}
          {!modoProyeccion && (
            <div className="flex flex-col sm:flex-row sm:items-center gap-2 sm:gap-3">
              <div className="relative flex-1">
                <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2" style={{ color: 'var(--ash)' }} />
                <input
                  type="search"
                  aria-label="Buscar estudiante"
                  placeholder="Buscar por nombre o cédula..."
                  value={busqueda}
                  onChange={(e) => setBusqueda(e.target.value)}
                  className="w-full pl-9 pr-3 py-2 rounded-lg text-sm bg-white outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40 min-h-[42px]"
                  style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
                />
              </div>

              <div className="flex flex-col sm:flex-row gap-2">
                <select
                  aria-label="Filtrar por estado"
                  value={filtroEstado}
                  onChange={(e) => setFiltroEstado(e.target.value)}
                  className="px-3 py-2 rounded-lg text-sm bg-white outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40 min-h-[42px]"
                  style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
                >
                  <option value="todos">Todos los estados</option>
                  {ESTADOS_ESTUDIANTE.map((op) => (
                    <option key={op.value} value={op.value}>{op.label}</option>
                  ))}
                </select>

                <button
                  type="button"
                  onClick={() => setSoloReprobados((v) => !v)}
                  aria-pressed={soloReprobados}
                  className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium min-h-[42px]"
                  style={{
                    background: soloReprobados ? 'var(--red-light)' : '#fff',
                    color: soloReprobados ? 'var(--red)' : 'var(--jet)',
                    border: '0.5px solid var(--border-md)',
                  }}
                >
                  <Filter size={14} />
                  Solo reprobados
                </button>
              </div>
            </div>
          )}
        </div>
      </Card>

      {vistaPorMateria && materiaActiva && (
        <Card>
          <div className="space-y-4">
            {(matriz.es_preview || matriz?.council?.estado === 'preparado') && (
              <div className="flex flex-col gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900 sm:flex-row sm:items-center sm:justify-between">
                <span>
                  {matriz.es_preview
                    ? 'Vista previa administrativa. Habilita el consejo para ajustar las notas ya cargadas; las notas faltantes se muestran como “—”.'
                    : 'Consejo preparado. Inicia la sesión para habilitar los botones de ajuste.'}
                </span>
                {esGestor && onHabilitarAjustes && (
                  <button
                    type="button"
                    disabled={habilitandoAjustes}
                    onClick={onHabilitarAjustes}
                    className="inline-flex min-h-[40px] shrink-0 items-center justify-center rounded-lg px-4 py-2 text-xs font-semibold text-white disabled:opacity-50"
                    style={{ background: 'var(--pb)' }}
                  >
                    {habilitandoAjustes ? 'Habilitando...' : 'Habilitar ajustes ahora'}
                  </button>
                )}
              </div>
            )}
            {!matriz.es_preview && matriz?.council?.notas_faltantes_override && (
              <div
                role="status"
                data-testid="banner-notas-parciales"
                className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900"
              >
                <p className="font-medium">
                  Consejo preparado con notas parciales (excepción auditada). Solo las notas cargadas admiten ajustes; las faltantes se muestran como “—”.
                </p>
                {matriz.council.justificacion_override && (
                  <p className="mt-1 text-xs opacity-90">
                    Justificación registrada: {matriz.council.justificacion_override}
                  </p>
                )}
              </div>
            )}
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between sm:gap-3">
              <div>
                <h3 className="text-base font-semibold" style={{ color: 'var(--jet)' }}>Calificaciones por materia</h3>
                <p className="text-xs" style={{ color: 'var(--ash)' }}>La acumulada se redondea a entero antes de cualquier ajuste.</p>
              </div>
              <select
                aria-label="Seleccionar materia"
                value={String(materiaActiva.id)}
                onChange={(event) => setMateriaActivaId(event.target.value)}
                className="w-full rounded-lg bg-white px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40 sm:w-auto sm:min-w-[240px]"
                style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
              >
                {materias.map((materia) => <option key={materia.id} value={materia.id}>{materia.nombre}</option>)}
              </select>
            </div>

            <div className="hidden overflow-x-auto md:block">
              <table className="w-full min-w-[720px] border-collapse text-sm">
                <thead><tr style={{ borderBottom: '0.5px solid var(--border-md)', color: 'var(--ash)' }}><th className="p-3 text-left">Nombre y apellido</th><th className="p-3 text-center">Nota acumulada</th><th className="p-3 text-center">Ajuste</th><th className="p-3 text-center">Definitiva</th><th className="p-3 text-right">Acción</th></tr></thead>
                <tbody>
                  {estudiantesFiltrados.map((estudiante) => {
                    const celda = estudiante.celdas?.[String(materiaActiva.id)];
                    const acumulada = redondearNota(celda?.nota_original);
                    const definitiva = redondearNota(celda?.nota_ajustada);
                    const ajuste = acumulada == null || definitiva == null ? null : definitiva - acumulada;
                    return <tr key={estudiante.id} style={{ borderBottom: '0.5px solid var(--border)' }}><td className="p-3 font-medium">{estudiante.alumno_nombre}</td><td className="p-3 text-center tabular-nums">{acumulada ?? '—'}</td><td className="p-3 text-center tabular-nums">{ajuste == null ? '—' : `${ajuste > 0 ? '+' : ''}${ajuste}`}</td><td className="p-3 text-center font-semibold tabular-nums">{definitiva ?? '—'}</td><td className="p-3 text-right"><button type="button" disabled={!celda || celda.nota_original == null || modoProyeccion || !materiaActiva.puede_editar || matriz?.council?.estado !== 'en_sesion'} title={celda?.nota_original == null ? 'La nota acumulada aún no está cargada' : matriz?.council?.estado !== 'en_sesion' ? 'Haz clic en «Habilitar ajustes ahora» para iniciar la sesión' : 'Ajustar calificación'} onClick={() => abrirAjuste(estudiante, materiaActiva)} className="inline-flex min-h-[44px] items-center gap-1 rounded-lg border px-3 font-medium disabled:cursor-not-allowed disabled:opacity-40" style={{ borderColor: 'var(--pb)', color: 'var(--pb)' }}><Edit3 size={15} />Ajustar</button></td></tr>;
                  })}
                </tbody>
              </table>
            </div>

            <div className="space-y-3 md:hidden">
              {estudiantesFiltrados.map((estudiante) => {
                const celda = estudiante.celdas?.[String(materiaActiva.id)];
                const acumulada = redondearNota(celda?.nota_original);
                const definitiva = redondearNota(celda?.nota_ajustada);
                const ajuste = acumulada == null || definitiva == null ? null : definitiva - acumulada;
                return <article key={estudiante.id} className="rounded-xl border border-slate-200 p-3"><h4 className="font-semibold">{estudiante.alumno_nombre}</h4><dl className="mt-3 grid grid-cols-3 gap-2 text-center"><div><dt className="text-xs text-slate-500">Acumulada</dt><dd className="text-lg font-semibold">{acumulada ?? '—'}</dd></div><div><dt className="text-xs text-slate-500">Ajuste</dt><dd className="text-lg font-semibold">{ajuste == null ? '—' : `${ajuste > 0 ? '+' : ''}${ajuste}`}</dd></div><div><dt className="text-xs text-slate-500">Definitiva</dt><dd className="text-lg font-bold">{definitiva ?? '—'}</dd></div></dl><button type="button" disabled={!celda || celda.nota_original == null || modoProyeccion || !materiaActiva.puede_editar || matriz?.council?.estado !== 'en_sesion'} title={celda?.nota_original == null ? 'La nota acumulada aún no está cargada' : matriz?.council?.estado !== 'en_sesion' ? 'Haz clic en «Habilitar ajustes ahora» para iniciar la sesión' : 'Ajustar calificación'} onClick={() => abrirAjuste(estudiante, materiaActiva)} className="mt-3 min-h-[44px] w-full rounded-lg px-4 font-medium text-white disabled:cursor-not-allowed disabled:opacity-40" style={{ background: 'var(--pb)' }}>Ajustar calificación</button></article>;
              })}
            </div>
          </div>
        </Card>
      )}

      {/* Tabla de matriz con encabezados y primera columna fijos; scroll contenido */}
      {!vistaPorMateria && (
      <div
        className="relative w-full overflow-auto rounded-xl bg-white max-h-[65dvh]"
        style={{ border: '0.5px solid var(--border-md)', contain: 'layout' }}
        data-testid="matriz-scroll-region"
      >
        <table className={`w-full border-collapse text-left ${modoProyeccion ? 'text-base' : 'text-xs sm:text-sm'}`}>
          <thead className="sticky top-0 z-20" style={{ background: 'var(--porcelain)' }}>
            <tr style={{ borderBottom: '0.5px solid var(--border-md)' }}>
              <th
                rowSpan={2}
                className="sticky left-0 z-30 px-3 py-2.5 font-semibold min-w-[180px] sm:min-w-[220px]"
                style={{ background: 'var(--porcelain)', borderRight: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
              >
                Estudiante
              </th>
              {materias.map((m) => (
                <th
                  key={m.id}
                  colSpan={3}
                  className="px-2 py-2 text-center font-semibold min-w-[170px]"
                  style={{ borderRight: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
                >
                  <div className="truncate">{m.nombre}</div>
                  <div className="text-[10px] font-normal truncate" style={{ color: 'var(--ash)' }}>
                    {m.docente_nombre || 'Sin docente'}
                  </div>
                </th>
              ))}
              <th rowSpan={2} className="px-2.5 py-2 text-right font-semibold whitespace-nowrap" style={{ color: 'var(--jet)' }}>
                Prom. Orig
              </th>
              <th rowSpan={2} className="px-2.5 py-2 text-right font-semibold whitespace-nowrap" style={{ color: 'var(--jet)' }}>
                Prom. Ajust
              </th>
              <th rowSpan={2} className="px-2.5 py-2 font-semibold min-w-[155px]" style={{ color: 'var(--jet)' }}>
                Estado
              </th>
              {!modoProyeccion && (
                <th rowSpan={2} className="px-2.5 py-2 text-center font-semibold" style={{ color: 'var(--jet)' }}>
                  Ficha
                </th>
              )}
            </tr>
            <tr style={{ borderBottom: '1px solid var(--border-md)', color: 'var(--ash)' }}>
              {materias.map((m) => (
                <th
                  key={`${m.id}-sub`}
                  colSpan={3}
                  className="p-0"
                  style={{ borderRight: '0.5px solid var(--border-md)' }}
                >
                  <div className="grid grid-cols-3 text-[11px] font-medium text-center py-1">
                    <span>Orig</span>
                    <span>Ajust</span>
                    <span>Dif</span>
                  </div>
                </th>
              ))}
            </tr>
          </thead>

          <tbody>
            {estudiantesFiltrados.length === 0 ? (
              <tr>
                <td colSpan={materias.length * 3 + 5} className="py-10 text-center text-sm" style={{ color: 'var(--ash)' }}>
                  No hay estudiantes que coincidan con los filtros actuales.
                </td>
              </tr>
            ) : (
              estudiantesFiltrados.map((est, rowIdx) => (
                <tr
                  key={est.id}
                  className="hover:bg-slate-50/70"
                  style={{ borderBottom: '0.5px solid var(--border)' }}
                >
                  <td
                    className="sticky left-0 z-10 px-3 py-2 font-medium bg-white"
                    style={{ borderRight: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
                  >
                    <div className="truncate max-w-[180px] sm:max-w-[210px]">{est.alumno_nombre}</div>
                    <div className="text-[11px] tabular-nums" style={{ color: 'var(--ash)' }}>
                      {est.alumno_cedula || 'Sin cédula'}
                    </div>
                  </td>

                  {materias.map((m, colIdx) => {
                    const celda = est.celdas?.[String(m.id)];
                    const draftKey = `${est.id}:${m.id}`;
                    const valorAjustado =
                      borradores[draftKey] !== undefined ? borradores[draftKey] : (celda?.nota_ajustada ?? '');
                    const diffNum =
                      celda?.nota_original != null && valorAjustado !== '' && !Number.isNaN(Number(valorAjustado))
                        ? (Number(valorAjustado) - Number(celda.nota_original)).toFixed(2)
                        : '0.00';
                    const sem = semaforoActivo ? obtenerNivelSemaforo(valorAjustado || celda?.nota_original, cfg) : null;
                    const sinNotaOriginal = celda?.nota_original == null;
                    const consejoEnSesion = matriz?.council?.estado === 'en_sesion';
                    const bloqueada =
                      Boolean(celda?.bloqueada_por_docente)
                      || !m.puede_editar
                      || modoProyeccion
                      || sinNotaOriginal
                      || !consejoEnSesion;

                    return (
                      <td
                        key={`${est.id}-${m.id}`}
                        colSpan={3}
                        className="p-1"
                        style={{
                          borderRight: '0.5px solid var(--border)',
                          background: sem ? sem.bg : undefined,
                        }}
                      >
                        <div className="grid grid-cols-3 items-center gap-1 text-center tabular-nums">
                          <span style={{ color: 'var(--jet-mid)' }}>{celda?.nota_original ?? '—'}</span>
                          <div className="flex items-center justify-center gap-0.5">
                            {bloqueada ? (
                              <span
                                className="inline-flex items-center gap-0.5 font-semibold"
                                style={{ color: sinNotaOriginal ? 'var(--ash)' : (sem ? sem.fg : 'var(--jet)') }}
                                title={sinNotaOriginal ? 'Sin calificación original cargada; no admite ajuste' : undefined}
                              >
                                {celda?.bloqueada_por_docente && <Lock size={11} aria-label="Materia bloqueada" />}
                                {sinNotaOriginal ? '—' : (valorAjustado || '—')}
                              </span>
                            ) : (
                              <input
                                ref={(el) => {
                                  cellRefs.current[`${rowIdx}:${colIdx}`] = el;
                                }}
                                type="number"
                                step="0.5"
                                min={cfg.escala_minima}
                                max={cfg.escala_maxima}
                                aria-label={`Nota ajustada de ${est.alumno_nombre} en ${m.nombre}`}
                                value={valorAjustado}
                                onChange={(e) => handleEditarBorrador(est.id, m.id, e.target.value)}
                                onKeyDown={(e) => handleCellKeyDown(e, rowIdx, colIdx)}
                                className="w-14 px-1.5 py-1 text-center rounded bg-white text-xs font-semibold outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]"
                                style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
                              />
                            )}
                          </div>
                          <span
                            className="text-[11px] font-medium"
                            style={{
                              color: Number(diffNum) > 0 ? 'var(--green)' : Number(diffNum) < 0 ? 'var(--red)' : 'var(--ash)',
                            }}
                          >
                            {Number(diffNum) > 0 ? `+${diffNum}` : diffNum}
                            {sem && <span className="sr-only"> ({sem.etiqueta})</span>}
                          </span>
                        </div>
                      </td>
                    );
                  })}

                  <td className="px-2.5 py-2 text-right tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                    {est.promedio_original ?? '—'}
                  </td>
                  <td className="px-2.5 py-2 text-right tabular-nums font-semibold" style={{ color: 'var(--jet)' }}>
                    {est.promedio_ajustado ?? '—'}
                  </td>
                  <td className="px-2.5 py-2">
                    {modoProyeccion || !esGestor ? (
                      <span className="text-xs font-medium" style={{ color: 'var(--jet)' }}>
                        {ESTADOS_ESTUDIANTE.find((op) => op.value === est.estado)?.label || est.estado}
                      </span>
                    ) : (
                      <select
                        aria-label={`Estado de revisión de ${est.alumno_nombre}`}
                        value={est.estado}
                        onChange={(e) => handleCambiarEstadoEstudiante(est, e.target.value)}
                        className="w-full px-2 py-1.5 rounded-lg text-xs bg-white outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
                        style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
                      >
                        {ESTADOS_ESTUDIANTE.map((op) => (
                          <option key={op.value} value={op.value}>{op.label}</option>
                        ))}
                      </select>
                    )}
                  </td>
                  {!modoProyeccion && (
                    <td className="px-2.5 py-2 text-center">
                      <button
                        type="button"
                        onClick={() => setEstudianteFicha(est)}
                        aria-label={`Abrir ficha académica de ${est.alumno_nombre}`}
                        className="inline-flex items-center justify-center p-2 rounded-lg min-w-[36px] min-h-[36px] hover:bg-slate-100 focus-visible:ring-2 focus-visible:ring-[var(--pb)]"
                        style={{ color: 'var(--pb-mid)' }}
                      >
                        <Eye size={16} />
                      </button>
                    </td>
                  )}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      )}

      {/* Panel de propuestas pendientes de aprobación (F5) */}
      {!modoProyeccion && propuestasPendientes.length > 0 && (
        <Card>
          <div className="space-y-2.5" data-testid="panel-propuestas-pendientes">
            <h3 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>
              Propuestas pendientes de aprobación ({propuestasPendientes.length})
            </h3>
            <div className="space-y-2">
              {propuestasPendientes.map((p) => (
                <div
                  key={p.id}
                  className="p-3 rounded-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 text-xs"
                  style={{ background: 'var(--bg)', border: '0.5px solid var(--border-md)' }}
                >
                  <div>
                    <span className="font-semibold" style={{ color: 'var(--jet)' }}>{p.materia_nombre}</span>:{' '}
                    <span className="tabular-nums font-medium">{p.nota_original} → {p.nota_propuesta} ({p.diferencia})</span>
                    {p.fundamento_academico && (
                      <p className="mt-0.5" style={{ color: 'var(--jet-mid)' }}>{p.fundamento_academico}</p>
                    )}
                    <p className="mt-0.5" style={{ color: 'var(--ash)' }}>Propuesto por {p.propuesto_por_nombre}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleDecidirPropuesta(p.id, 'aprobada')}
                      className="inline-flex items-center gap-1 px-3 py-2 rounded-lg text-xs font-medium text-white min-h-[38px]"
                      style={{ background: 'var(--green)' }}
                    >
                      <Check size={14} /> Aprobar
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDecidirPropuesta(p.id, 'rechazada')}
                      className="inline-flex items-center gap-1 px-3 py-2 rounded-lg text-xs font-medium text-white min-h-[38px]"
                      style={{ background: 'var(--red)' }}
                    >
                      <X size={14} /> Rechazar
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </Card>
      )}

      <FichaEstudianteDrawer
        open={Boolean(estudianteFicha)}
        onClose={() => setEstudianteFicha(null)}
        councilId={councilId}
        estudiante={estudianteFicha}
      />

      <Modal
        open={Boolean(ajusteEditando)}
        onClose={() => !guardandoAjuste && setAjusteEditando(null)}
        titulo={ajusteEditando ? `Ajustar ${ajusteEditando.materia.nombre}` : 'Ajustar calificación'}
        size="md"
        footer={(
          <div className="flex w-full flex-col gap-2 sm:flex-row sm:justify-end">
            <button type="button" onClick={() => setAjusteEditando(null)} disabled={guardandoAjuste} className="min-h-[44px] w-full rounded-lg border border-slate-300 px-4 text-sm font-medium sm:w-auto">Cancelar</button>
            <button type="submit" form="form-ajuste-individual" disabled={guardandoAjuste || !formAjuste.observacion.trim()} className="min-h-[44px] w-full rounded-lg px-4 text-sm font-medium text-white disabled:opacity-50 sm:w-auto" style={{ background: 'var(--pb)' }}>{guardandoAjuste ? 'Guardando...' : 'Enviar para aprobación'}</button>
          </div>
        )}
      >
        {ajusteEditando && (
          <form id="form-ajuste-individual" onSubmit={guardarAjusteIndividual} className="space-y-4">
            <div><p className="font-semibold" style={{ color: 'var(--jet)' }}>{ajusteEditando.estudiante.alumno_nombre}</p><p className="text-xs" style={{ color: 'var(--ash)' }}>Nota original: {ajusteEditando.celda.nota_original} · redondeada: {redondearNota(ajusteEditando.celda.nota_original)}</p></div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <label className="text-sm font-medium">Nota acumulada<input type="number" step="1" min={cfg.escala_minima ?? 0} max={cfg.escala_maxima ?? 20} value={formAjuste.acumulada} onChange={(event) => setFormAjuste((actual) => ({ ...actual, acumulada: event.target.value }))} className="mt-1 min-h-[44px] w-full rounded-lg border border-slate-300 px-3" required /></label>
              <label className="text-sm font-medium">Ajuste<input type="number" step="1" value={formAjuste.ajuste} onChange={(event) => setFormAjuste((actual) => ({ ...actual, ajuste: event.target.value }))} className="mt-1 min-h-[44px] w-full rounded-lg border border-slate-300 px-3" required /></label>
            </div>
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3"><div className="flex items-center justify-between"><span className="text-sm text-emerald-800">Definitiva calculada</span><strong className="text-2xl tabular-nums text-emerald-900">{Number(formAjuste.acumulada || 0) + Number(formAjuste.ajuste || 0)}</strong></div><p className="mt-1 text-xs text-emerald-700">Nota acumulada + ajuste. Este resultado no se edita directamente.</p></div>
            <label className="block text-sm font-medium">Observación o justificación <span className="text-red-600">*</span><textarea rows={4} value={formAjuste.observacion} onChange={(event) => setFormAjuste((actual) => ({ ...actual, observacion: event.target.value }))} className="mt-1 w-full rounded-lg border border-slate-300 p-3" placeholder="Explica el motivo académico del cambio..." required /></label>
          </form>
        )}
      </Modal>

      <Modal
        open={modalPropuesta}
        onClose={() => setModalPropuesta(false)}
        titulo="Enviar propuestas de ajuste"
        size="md"
        footer={(
          <div className="flex flex-col sm:flex-row justify-end gap-2 w-full">
            <button
              type="button"
              onClick={() => setModalPropuesta(false)}
              className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium min-h-[44px]"
              style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
            >
              Cancelar
            </button>
            <button
              type="submit"
              form="form-enviar-propuesta"
              disabled={enviandoPropuesta || !fundamentoPropuesta.trim()}
              className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium text-white min-h-[44px] disabled:opacity-50"
              style={{ background: 'var(--pb)' }}
            >
              {enviandoPropuesta ? 'Enviando...' : 'Confirmar propuesta'}
            </button>
          </div>
        )}
      >
        <form id="form-enviar-propuesta" onSubmit={handleEnviarBorradoresComoPropuestas} className="space-y-3">
          <p className="text-sm" style={{ color: 'var(--jet-mid)' }}>
            Los borradores locales se enviarán como propuestas auditables. Las notas originales no se modificarán hasta su aprobación y cierre oficial.
          </p>
          <label htmlFor="fundamento-academico" className="block text-xs font-medium" style={{ color: 'var(--jet)' }}>
            Fundamento académico obligatorio
          </label>
          <textarea
            id="fundamento-academico"
            rows={3}
            value={fundamentoPropuesta}
            onChange={(e) => setFundamentoPropuesta(e.target.value)}
            className="w-full p-3 rounded-lg text-sm bg-white outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
            style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
            placeholder="Describe el criterio pedagógico y respaldo académico del ajuste..."
            required
          />
        </form>
      </Modal>
    </div>
  );
}
