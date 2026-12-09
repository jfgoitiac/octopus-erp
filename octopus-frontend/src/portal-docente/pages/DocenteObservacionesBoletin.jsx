import { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import {
  AlertTriangle,
  CheckCircle2,
  FileText,
  Loader2,
  RefreshCw,
  Save,
  ShieldCheck,
} from 'lucide-react';
import { toast } from 'react-toastify';
import { PageHeader } from '../../components/ui/PageHeader';
import { Card } from '../../components/ui/Card';
import { Modal } from '../../components/ui/Modal';
import {
  getMisSeccionesGuia,
  getObservacionesBoletin,
  saveObservacionesBoletin,
} from '../../api/boletines.service';
import { INPUT_STYLE } from '../../constants/styles';

const claveSeccion = (sec) => `${sec.periodo_id}:${sec.grado_id}`;

const formatearFechaHora = (valor) => {
  if (!valor) return '';
  try {
    const fecha = new Date(valor);
    if (Number.isNaN(fecha.getTime())) return '';
    return format(fecha, "d 'de' MMM yyyy, h:mm a", { locale: es });
  } catch {
    return '';
  }
};

const extraerMensajeError = (error, fallback) => {
  const data = error?.response?.data;
  if (!data) return fallback;
  if (typeof data.error === 'string' && data.error.trim()) return data.error;
  if (typeof data.detail === 'string' && data.detail.trim()) return data.detail;
  return fallback;
};

function SkeletonObservaciones() {
  return (
    <div className="space-y-4 animate-pulse" aria-busy="true" aria-label="Cargando observaciones del boletín">
      <Card>
        <div className="h-4 w-48 rounded mb-3" style={{ background: 'var(--border-md)' }} />
        <div className="h-3 w-full rounded-full mb-4" style={{ background: 'var(--border)' }} />
        <div className="grid grid-cols-2 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="h-16 rounded-xl" style={{ background: 'var(--border)' }} />
          ))}
        </div>
      </Card>
      {[0, 1, 2].map((i) => (
        <Card key={i}>
          <div className="h-5 w-52 rounded mb-2" style={{ background: 'var(--border-md)' }} />
          <div className="h-24 w-full rounded-lg" style={{ background: 'var(--border)' }} />
        </Card>
      ))}
    </div>
  );
}

const normalizarFila = (item, { guardadoReciente = false } = {}) => ({
  id: item.id ?? null,
  alumno_id: item.alumno_id,
  alumno_nombre: item.alumno_nombre || `Estudiante #${item.alumno_id}`,
  cedula_escolar: item.cedula_escolar || '',
  texto: item.texto ?? '',
  textoServidor: item.texto ?? '',
  estadoServidor: item.estado || null,
  version: Number(item.version ?? 0),
  actualizado_por_nombre: item.actualizado_por_nombre || '',
  actualizado_en: item.actualizado_en || null,
  guardadoReciente,
  conflicto: null,
});

const obtenerEstadoFila = (fila) => {
  if (fila.conflicto) {
    return {
      tipo: 'conflicto',
      label: 'Conflicto',
      className: 'bg-red-50 text-red-700 border border-red-200',
    };
  }
  const modificado = fila.texto !== fila.textoServidor;
  if (!modificado && fila.estadoServidor === 'listo' && fila.texto.trim()) {
    return {
      tipo: 'listo',
      label: 'Listo',
      className: 'bg-emerald-50 text-emerald-700 border border-emerald-200',
    };
  }
  if (!modificado && fila.guardadoReciente) {
    return {
      tipo: 'guardado',
      label: 'Guardado',
      className: 'bg-sky-50 text-sky-700 border border-sky-200',
    };
  }
  if (modificado || (fila.estadoServidor === 'borrador' && fila.texto.trim())) {
    return {
      tipo: 'borrador',
      label: 'Borrador',
      className: 'bg-amber-50 text-amber-800 border border-amber-200',
    };
  }
  return {
    tipo: 'faltante',
    label: 'Sin observación',
    className: 'bg-slate-100 text-slate-600 border border-slate-200',
  };
};

export default function DocenteObservacionesBoletin() {
  const navigate = useNavigate();
  const [secciones, setSecciones] = useState([]);
  const [loadingSecciones, setLoadingSecciones] = useState(true);
  const [seccionKey, setSeccionKey] = useState('');
  const [lapsoId, setLapsoId] = useState('');

  const [filas, setFilas] = useState([]);
  const [puedeEditar, setPuedeEditar] = useState(true);
  const [gradoNombre, setGradoNombre] = useState('');
  const [lapsoNombre, setLapsoNombre] = useState('');
  const [loadingObs, setLoadingObs] = useState(false);

  const [savingMode, setSavingMode] = useState(null); // null | 'borrador' | 'listo'
  const [filtro, setFiltro] = useState('todos'); // 'todos' | 'faltantes' | 'conflictos'
  const [modalListoOpen, setModalListoOpen] = useState(false);

  const cargarSecciones = useCallback(async (signal) => {
    setLoadingSecciones(true);
    try {
      const res = await getMisSeccionesGuia(signal);
      if (signal?.aborted) return;
      const lista = res.data?.secciones || [];
      setSecciones(lista);
      if (lista.length > 0) {
        const primera = lista[0];
        setSeccionKey((actual) => {
          if (lista.some((s) => claveSeccion(s) === actual)) return actual;
          return claveSeccion(primera);
        });
      } else {
        setSeccionKey('');
        setLapsoId('');
      }
    } catch (error) {
      if (error.code !== 'ERR_CANCELED' && !signal?.aborted) {
        setSecciones([]);
        toast.error(extraerMensajeError(error, 'No se pudieron cargar tus secciones guía.'));
      }
    } finally {
      if (!signal?.aborted) setLoadingSecciones(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    cargarSecciones(controller.signal);
    return () => controller.abort();
  }, [cargarSecciones]);

  const seccionActiva = useMemo(
    () => secciones.find((s) => claveSeccion(s) === seccionKey) || null,
    [secciones, seccionKey],
  );

  // Al cambiar de sección guía, seleccionar el lapso activo o el primero disponible
  useEffect(() => {
    if (!seccionActiva) {
      setLapsoId('');
      return;
    }
    const lapsos = seccionActiva.lapsos || [];
    setLapsoId((actual) => {
      if (lapsos.some((l) => String(l.id) === String(actual))) return actual;
      const activo = lapsos.find((l) => l.activo);
      return activo ? String(activo.id) : lapsos[0] ? String(lapsos[0].id) : '';
    });
  }, [seccionActiva]);

  const cargarObservaciones = useCallback(async (signal) => {
    if (!seccionActiva || !lapsoId) {
      setFilas([]);
      return;
    }
    setLoadingObs(true);
    try {
      const res = await getObservacionesBoletin(
        {
          periodo_id: seccionActiva.periodo_id,
          grado_id: seccionActiva.grado_id,
          lapso_id: lapsoId,
        },
        signal,
      );
      if (signal?.aborted) return;
      const data = res.data || {};
      setPuedeEditar(data.puede_editar !== false);
      setGradoNombre(data.grado_nombre || seccionActiva.grado_nombre || '');
      setLapsoNombre(data.lapso_nombre || '');
      setFilas((data.observaciones || []).map((item) => normalizarFila(item)));
      setFiltro('todos');
    } catch (error) {
      if (error.code !== 'ERR_CANCELED' && !signal?.aborted) {
        setFilas([]);
        toast.error(extraerMensajeError(error, 'No se pudieron cargar las observaciones del boletín.'));
      }
    } finally {
      if (!signal?.aborted) setLoadingObs(false);
    }
  }, [seccionActiva, lapsoId]);

  useEffect(() => {
    const controller = new AbortController();
    cargarObservaciones(controller.signal);
    return () => controller.abort();
  }, [cargarObservaciones]);

  const metricas = useMemo(() => {
    const total = filas.length;
    let listas = 0;
    let borrador = 0;
    let faltantes = 0;
    let conflictos = 0;
    let modificadas = 0;

    filas.forEach((f) => {
      if (f.conflicto) conflictos += 1;
      const tieneTexto = f.texto.trim().length > 0;
      const modificada = f.texto !== f.textoServidor;
      if (modificada) modificadas += 1;

      if (!tieneTexto) {
        faltantes += 1;
      } else if (!modificada && f.estadoServidor === 'listo' && !f.conflicto) {
        listas += 1;
      } else {
        borrador += 1;
      }
    });

    const conObservacion = total - faltantes;
    const porcentaje = total > 0 ? Math.round((listas / total) * 100) : 0;
    return { total, conObservacion, listas, borrador, faltantes, conflictos, modificadas, porcentaje };
  }, [filas]);

  const filasFiltradas = useMemo(() => {
    if (filtro === 'faltantes') {
      return filas.filter((f) => !f.texto.trim());
    }
    if (filtro === 'conflictos') {
      return filas.filter((f) => Boolean(f.conflicto));
    }
    return filas;
  }, [filas, filtro]);

  const handleTextoChange = (alumnoId, nuevoTexto) => {
    setFilas((prev) =>
      prev.map((fila) =>
        fila.alumno_id === alumnoId
          ? { ...fila, texto: nuevoTexto, guardadoReciente: false }
          : fila,
      ),
    );
  };

  const handleAceptarServidor = (alumnoId) => {
    setFilas((prev) =>
      prev.map((fila) => {
        if (fila.alumno_id !== alumnoId || !fila.conflicto) return fila;
        const c = fila.conflicto;
        return {
          ...fila,
          texto: c.texto_actual ?? '',
          textoServidor: c.texto_actual ?? '',
          estadoServidor: c.estado_actual || 'borrador',
          version: Number(c.version_actual ?? fila.version),
          actualizado_por_nombre: c.actualizado_por_nombre || fila.actualizado_por_nombre,
          actualizado_en: c.actualizado_en || fila.actualizado_en,
          guardadoReciente: true,
          conflicto: null,
        };
      }),
    );
    toast.info('Se aplicó la versión guardada en el servidor.');
  };

  const handleMantenerMiTexto = (alumnoId) => {
    setFilas((prev) =>
      prev.map((fila) => {
        if (fila.alumno_id !== alumnoId || !fila.conflicto) return fila;
        const c = fila.conflicto;
        return {
          ...fila,
          textoServidor: c.texto_actual ?? '',
          estadoServidor: c.estado_actual || fila.estadoServidor,
          version: Number(c.version_actual ?? fila.version),
          actualizado_por_nombre: c.actualizado_por_nombre || fila.actualizado_por_nombre,
          actualizado_en: c.actualizado_en || fila.actualizado_en,
          guardadoReciente: false,
          conflicto: null,
        };
      }),
    );
    toast.info('Tu texto se conservó sobre la nueva versión. Presiona guardar para confirmar.');
  };

  const enviarGuardado = async ({ marcarListo }) => {
    if (!seccionActiva || !lapsoId || !puedeEditar) return false;

    if (metricas.conflictos > 0) {
      toast.error('Resuelve primero los conflictos de edición antes de guardar.');
      setFiltro('conflictos');
      return false;
    }

    const filasObjetivo = marcarListo
      ? filas
      : filas.filter((f) => f.texto !== f.textoServidor);

    if (!marcarListo && filasObjetivo.length === 0) {
      toast.info('No hay cambios pendientes por guardar.');
      return true;
    }

    const idsGuardados = new Set(filasObjetivo.map((f) => f.alumno_id));
    const payload = {
      periodo_id: Number(seccionActiva.periodo_id) || seccionActiva.periodo_id,
      grado_id: Number(seccionActiva.grado_id) || seccionActiva.grado_id,
      lapso_id: Number(lapsoId) || lapsoId,
      marcar_listo: Boolean(marcarListo),
      observaciones: filasObjetivo.map((f) => ({
        alumno_id: f.alumno_id,
        texto: f.texto,
        estado: marcarListo ? 'listo' : 'borrador',
        version: f.version,
      })),
    };

    setSavingMode(marcarListo ? 'listo' : 'borrador');
    try {
      const res = await saveObservacionesBoletin(payload);
      const data = res.data || {};
      const nuevasObs = data.observaciones || [];

      if (nuevasObs.length > 0) {
        const mapaNuevas = new Map(nuevasObs.map((item) => [item.alumno_id, item]));
        setFilas((prev) =>
          prev.map((fila) => {
            const actualizada = mapaNuevas.get(fila.alumno_id);
            if (!actualizada) return fila;
            const fueEnviada = idsGuardados.has(fila.alumno_id);
            if (fueEnviada) {
              return normalizarFila(actualizada, { guardadoReciente: !marcarListo });
            }
            // Preservar edición local en filas no enviadas, si las hubiera
            if (fila.texto !== fila.textoServidor) {
              return {
                ...fila,
                textoServidor: actualizada.texto ?? '',
                estadoServidor: actualizada.estado || fila.estadoServidor,
                version: Number(actualizada.version ?? fila.version),
              };
            }
            return normalizarFila(actualizada, { guardadoReciente: fila.guardadoReciente });
          }),
        );
      } else {
        setFilas((prev) =>
          prev.map((fila) =>
            idsGuardados.has(fila.alumno_id)
              ? {
                  ...fila,
                  textoServidor: fila.texto,
                  estadoServidor: marcarListo ? 'listo' : 'borrador',
                  version: fila.version + 1,
                  guardadoReciente: !marcarListo,
                  conflicto: null,
                }
              : fila,
          ),
        );
      }

      if (marcarListo) {
        setModalListoOpen(false);
        toast.success('Todas las observaciones fueron marcadas como listas.');
      } else {
        toast.success('Borrador guardado correctamente.');
      }
      return true;
    } catch (error) {
      const status = error?.response?.status;
      const data = error?.response?.data;
      if (status === 409 && data?.codigo === 'VERSION_CONFLICT' && Array.isArray(data?.conflictos)) {
        const mapaConflictos = new Map(data.conflictos.map((c) => [c.alumno_id, c]));
        setFilas((prev) =>
          prev.map((fila) => {
            const conflicto = mapaConflictos.get(fila.alumno_id);
            return conflicto ? { ...fila, conflicto, guardadoReciente: false } : fila;
          }),
        );
        setModalListoOpen(false);
        toast.error(
          data.error ||
            'Otro profesor guía actualizó una o más observaciones. Revisa los conflictos sin perder tu texto.',
        );
      } else {
        toast.error(extraerMensajeError(error, 'No se pudieron guardar las observaciones.'));
      }
      return false;
    } finally {
      setSavingMode(null);
    }
  };

  const [accionPendiente, setAccionPendiente] = useState(null);
  const hayCambiosSinGuardar = puedeEditar && metricas.modificadas > 0;

  const confirmarSiHayCambios = (accion) => {
    if (hayCambiosSinGuardar) setAccionPendiente(() => accion);
    else accion();
  };

  const cerrarConfirmacionNavegacion = useCallback(() => setAccionPendiente(null), []);

  const descartarYContinuar = () => {
    const accion = accionPendiente;
    setAccionPendiente(null);
    setFilas((prev) => prev.map((fila) => ({ ...fila, texto: fila.textoServidor })));
    accion?.();
  };

  const guardarBorradorYContinuar = async () => {
    const accion = accionPendiente;
    if (await enviarGuardado({ marcarListo: false })) {
      setAccionPendiente(null);
      accion?.();
    }
  };

  useEffect(() => {
    if (!hayCambiosSinGuardar) return undefined;
    const handleBeforeUnload = (event) => {
      event.preventDefault();
      event.returnValue = '';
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

  const guardando = savingMode !== null;

  return (
    <div className="space-y-5 min-w-0 max-w-full overflow-x-hidden animate-fadeIn">
      <PageHeader
        titulo="Observaciones del Boletín"
        descripcion="Redacta y revisa las observaciones cualitativas de tu sección guía en una sola pantalla."
        acciones={
          seccionActiva && lapsoId ? (
            <button
              type="button"
              onClick={() => cargarObservaciones()}
              disabled={loadingObs || guardando}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-3.5 py-2.5 rounded-lg text-sm font-medium min-h-[44px] bg-white disabled:opacity-60"
              style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
            >
              <RefreshCw size={16} className={loadingObs ? 'animate-spin' : ''} aria-hidden="true" />
              Actualizar
            </button>
          ) : null
        }
      />

      {loadingSecciones ? (
        <SkeletonObservaciones />
      ) : secciones.length === 0 ? (
        <Card>
          <div className="py-12 px-4 text-center space-y-2.5">
            <FileText size={36} className="mx-auto opacity-40" style={{ color: 'var(--ash)' }} aria-hidden="true" />
            <p className="text-sm sm:text-base font-semibold" style={{ color: 'var(--jet)' }}>
              No tienes secciones guía asignadas
            </p>
            <p className="text-xs sm:text-sm max-w-md mx-auto" style={{ color: 'var(--ash)' }}>
              Solo los profesores guía asignados a una sección pueden redactar observaciones del boletín. Si consideras que deberías tener una sección asignada, comunícate con Coordinación o Dirección.
            </p>
          </div>
        </Card>
      ) : (
        <>
          {/* Selectores de sección guía y lapso */}
          <Card>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label
                  htmlFor="docente-obs-seccion"
                  className="mb-1.5 block text-xs font-medium"
                  style={{ color: 'var(--jet-mid)' }}
                >
                  Sección guía
                </label>
                <select
                  id="docente-obs-seccion"
                  value={seccionKey}
                  onChange={(e) => {
                    const siguiente = e.target.value;
                    confirmarSiHayCambios(() => setSeccionKey(siguiente));
                  }}
                  className="w-full min-h-[44px] rounded-lg px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
                  style={INPUT_STYLE}
                >
                  {secciones.map((sec) => (
                    <option key={claveSeccion(sec)} value={claveSeccion(sec)}>
                      {sec.grado_nombre} — {sec.periodo_nombre} ({sec.es_principal ? 'Guía principal' : 'Guía adicional'})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label
                  htmlFor="docente-obs-lapso"
                  className="mb-1.5 block text-xs font-medium"
                  style={{ color: 'var(--jet-mid)' }}
                >
                  Lapso
                </label>
                <select
                  id="docente-obs-lapso"
                  value={lapsoId}
                  onChange={(e) => {
                    const siguiente = e.target.value;
                    confirmarSiHayCambios(() => setLapsoId(siguiente));
                  }}
                  disabled={!seccionActiva || !(seccionActiva.lapsos || []).length}
                  className="w-full min-h-[44px] rounded-lg px-3 py-2 text-sm outline-none disabled:opacity-60 focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
                  style={INPUT_STYLE}
                >
                  {(seccionActiva?.lapsos || []).length === 0 && (
                    <option value="">Sin lapsos configurados</option>
                  )}
                  {(seccionActiva?.lapsos || []).map((lapso) => (
                    <option key={lapso.id} value={lapso.id}>
                      {lapso.nombre}{lapso.activo ? ' (Activo)' : ''}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </Card>

          {loadingObs ? (
            <SkeletonObservaciones />
          ) : (
            <>
              {/* Resumen de progreso y filtros rápidos */}
              <Card>
                <div className="space-y-4">
                  <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                    <div>
                      <p className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>
                        Progreso de observaciones{gradoNombre ? ` — ${gradoNombre}` : ''}{lapsoNombre ? ` · ${lapsoNombre}` : ''}
                      </p>
                      <p className="text-xs" style={{ color: 'var(--ash)' }}>
                        {metricas.listas} de {metricas.total} listas ({metricas.porcentaje}%)
                      </p>
                    </div>
                    {!puedeEditar && (
                      <div className="flex flex-col sm:items-end gap-0.5 self-start sm:self-auto">
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-slate-100 text-slate-700">
                          Solo lectura
                        </span>
                        <span className="text-[11px]" style={{ color: 'var(--ash)' }}>
                          La edición está cerrada para este lapso o sección.
                        </span>
                      </div>
                    )}
                  </div>

                  {/* Barra de progreso */}
                  <div
                    role="progressbar"
                    aria-label="Porcentaje de observaciones listas"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={metricas.porcentaje}
                    className="w-full h-2.5 rounded-full overflow-hidden"
                    style={{ background: 'var(--border)' }}
                  >
                    <div
                      className="h-full rounded-full transition-all duration-300"
                      style={{
                        width: `${metricas.porcentaje}%`,
                        background: metricas.porcentaje === 100 ? '#059669' : 'var(--docente-primary, var(--pb))',
                      }}
                    />
                  </div>

                  {/* Contadores */}
                  <div className="grid grid-cols-2 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                    <div className="p-3 rounded-xl border" style={{ borderColor: 'var(--border)', background: 'var(--surface)' }}>
                      <p className="text-xs" style={{ color: 'var(--ash)' }}>Total estudiantes</p>
                      <p className="text-lg font-bold mt-0.5" style={{ color: 'var(--jet)' }}>{metricas.total}</p>
                    </div>
                    <div className="p-3 rounded-xl border border-emerald-200 bg-emerald-50/50">
                      <p className="text-xs text-emerald-800">Listas</p>
                      <p className="text-lg font-bold mt-0.5 text-emerald-700">{metricas.listas}</p>
                    </div>
                    <div className="p-3 rounded-xl border border-amber-200 bg-amber-50/50">
                      <p className="text-xs text-amber-800">En borrador</p>
                      <p className="text-lg font-bold mt-0.5 text-amber-700">{metricas.borrador}</p>
                    </div>
                    <div className="p-3 rounded-xl border border-slate-200 bg-slate-50">
                      <p className="text-xs text-slate-600">Faltantes</p>
                      <p className="text-lg font-bold mt-0.5 text-slate-800">{metricas.faltantes}</p>
                    </div>
                  </div>

                  {/* Alerta de conflictos si existen */}
                  {metricas.conflictos > 0 && (
                    <div
                      role="alert"
                      className="p-3.5 rounded-xl bg-red-50 border border-red-200 flex items-start gap-2.5 text-xs sm:text-sm text-red-800"
                    >
                      <AlertTriangle size={18} className="shrink-0 mt-0.5 text-red-600" aria-hidden="true" />
                      <div>
                        <p className="font-semibold">
                          Se detectaron {metricas.conflictos} conflicto{metricas.conflictos === 1 ? '' : 's'} de edición concurrente.
                        </p>
                        <p className="text-xs mt-0.5 text-red-700">
                          Tu texto no se perdió. Revisa cada estudiante marcado en rojo para aceptar la versión del servidor o mantener tu redacción.
                        </p>
                      </div>
                    </div>
                  )}

                  {/* Filtros rápidos + Acciones principales */}
                  <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between pt-1">
                    <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Filtrar estudiantes">
                      {[
                        { id: 'todos', label: `Todos (${metricas.total})` },
                        { id: 'faltantes', label: `Faltantes (${metricas.faltantes})` },
                        { id: 'conflictos', label: `Con conflicto (${metricas.conflictos})` },
                      ].map((op) => {
                        const activo = filtro === op.id;
                        return (
                          <button
                            key={op.id}
                            type="button"
                            onClick={() => setFiltro(op.id)}
                            aria-pressed={activo}
                            className="px-3 py-2 min-h-[40px] rounded-lg text-xs sm:text-sm font-medium transition-colors"
                            style={
                              activo
                                ? { background: 'var(--pb)', color: '#fff' }
                                : { background: 'var(--surface)', border: '1px solid var(--border-md)', color: 'var(--jet-mid)' }
                            }
                          >
                            {op.label}
                          </button>
                        );
                      })}
                    </div>

                    {puedeEditar && filas.length > 0 && (
                      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-3">
                        <button
                          type="button"
                          onClick={() => enviarGuardado({ marcarListo: false })}
                          disabled={guardando}
                          className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2.5 min-h-[44px] rounded-lg text-sm font-medium transition-colors disabled:opacity-60"
                          style={{
                            background: 'var(--surface)',
                            border: '1px solid var(--border-md)',
                            color: 'var(--jet)',
                          }}
                        >
                          {savingMode === 'borrador' ? (
                            <Loader2 size={16} className="animate-spin" aria-hidden="true" />
                          ) : (
                            <Save size={16} aria-hidden="true" />
                          )}
                          Guardar borrador
                        </button>
                        <button
                          type="button"
                          onClick={() => setModalListoOpen(true)}
                          disabled={guardando}
                          className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2.5 min-h-[44px] rounded-lg text-sm font-semibold text-white transition-colors disabled:opacity-60"
                          style={{ background: 'var(--pb)' }}
                        >
                          {savingMode === 'listo' ? (
                            <Loader2 size={16} className="animate-spin" aria-hidden="true" />
                          ) : (
                            <ShieldCheck size={16} aria-hidden="true" />
                          )}
                          Marcar conjunto como listo
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              </Card>

              {/* Lista completa de estudiantes */}
              {filas.length === 0 ? (
                <Card>
                  <div className="py-10 text-center text-sm" style={{ color: 'var(--ash)' }}>
                    No hay estudiantes inscritos en esta sección para el lapso seleccionado.
                  </div>
                </Card>
              ) : filasFiltradas.length === 0 ? (
                <Card>
                  <div className="py-8 text-center space-y-2">
                    <CheckCircle2 size={28} className="mx-auto text-emerald-600" aria-hidden="true" />
                    <p className="text-sm font-medium" style={{ color: 'var(--jet)' }}>
                      No hay estudiantes que coincidan con el filtro seleccionado.
                    </p>
                  </div>
                </Card>
              ) : (
                <div className="space-y-3">
                  {filasFiltradas.map((fila) => {
                    const badge = obtenerEstadoFila(fila);
                    const fechaAct = formatearFechaHora(fila.actualizado_en);
                    const textareaId = `obs-alumno-${fila.alumno_id}`;

                    return (
                      <Card
                        key={fila.alumno_id}
                        className={fila.conflicto ? 'border-red-300 ring-1 ring-red-200' : ''}
                      >
                        <div className="space-y-3">
                          {/* Cabecera estudiante + badge de estado */}
                          <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                            <div className="min-w-0">
                              <label
                                htmlFor={textareaId}
                                className="block text-sm sm:text-base font-semibold truncate"
                                style={{ color: 'var(--jet)' }}
                              >
                                {fila.alumno_nombre}
                              </label>
                              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs mt-0.5" style={{ color: 'var(--ash)' }}>
                                {fila.cedula_escolar && (
                                  <span>Cédula escolar: {fila.cedula_escolar}</span>
                                )}
                                {fila.actualizado_por_nombre && (
                                  <span>
                                    Actualizado por {fila.actualizado_por_nombre}
                                    {fechaAct ? ` · ${fechaAct}` : ''}
                                  </span>
                                )}
                              </div>
                            </div>

                            <span
                              className={`inline-flex items-center px-2.5 py-1 rounded-full text-xs font-semibold shrink-0 self-start ${badge.className}`}
                            >
                              {badge.label}
                            </span>
                          </div>

                          {/* Bloque de resolución de conflicto 409 */}
                          {fila.conflicto && (
                            <div
                              role="alert"
                              className="p-3.5 rounded-xl bg-red-50 border border-red-200 space-y-2.5"
                            >
                              <div className="flex items-start gap-2 text-xs text-red-800">
                                <AlertTriangle size={16} className="shrink-0 mt-0.5 text-red-600" aria-hidden="true" />
                                <div className="space-y-1">
                                  <p className="font-semibold">
                                    Conflicto de versión (servidor v{fila.conflicto.version_actual} vs enviada v{fila.conflicto.version_enviada})
                                  </p>
                                  <p>
                                    Guardado por{' '}
                                    <span className="font-semibold">
                                      {fila.conflicto.actualizado_por_nombre || 'otro profesor guía'}
                                    </span>
                                    {fila.conflicto.actualizado_en
                                      ? ` el ${formatearFechaHora(fila.conflicto.actualizado_en)}`
                                      : ''}
                                    :
                                  </p>
                                </div>
                              </div>

                              <div className="p-2.5 rounded-lg bg-white border border-red-200 text-xs sm:text-sm text-slate-800 whitespace-pre-wrap">
                                {fila.conflicto.texto_actual || '(Sin texto en el servidor)'}
                              </div>

                              <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                                <button
                                  type="button"
                                  onClick={() => handleAceptarServidor(fila.alumno_id)}
                                  className="w-full sm:w-auto px-3.5 py-2 min-h-[44px] rounded-lg text-xs sm:text-sm font-medium bg-white text-red-700 border border-red-300 hover:bg-red-50 transition-colors"
                                >
                                  Aceptar versión del servidor
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleMantenerMiTexto(fila.alumno_id)}
                                  className="w-full sm:w-auto px-3.5 py-2 min-h-[44px] rounded-lg text-xs sm:text-sm font-semibold text-white bg-red-600 hover:bg-red-700 transition-colors"
                                >
                                  Mantener mi texto sobre la nueva versión
                                </button>
                              </div>
                            </div>
                          )}

                          {/* Textarea de observación */}
                          <div>
                            <textarea
                              id={textareaId}
                              rows={3}
                              value={fila.texto}
                              onChange={(e) => handleTextoChange(fila.alumno_id, e.target.value)}
                              disabled={!puedeEditar || guardando}
                              placeholder="Escribe la observación cualitativa del estudiante para el boletín..."
                              className="w-full rounded-lg px-3 py-2.5 text-sm outline-none resize-y disabled:opacity-60 focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
                              style={INPUT_STYLE}
                            />
                            <div className="mt-1 flex justify-end">
                              <span
                                className="text-[11px] tabular-nums"
                                style={{
                                  color: fila.texto.length > 450 ? '#b45309' : 'var(--ash)',
                                }}
                              >
                                {fila.texto.length} / 450 recomendado
                              </span>
                            </div>
                          </div>
                        </div>
                      </Card>
                    );
                  })}
                </div>
              )}

              {/* Barra sticky inferior de cambios sin guardar */}
              {puedeEditar && metricas.modificadas > 0 && (
                <div
                  role="status"
                  aria-live="polite"
                  className="sticky bottom-3 z-20 rounded-xl border border-amber-200 bg-white/95 backdrop-blur px-4 py-3 shadow-lg flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between"
                >
                  <p className="text-xs sm:text-sm font-medium text-amber-800">
                    {metricas.modificadas} {metricas.modificadas === 1 ? 'cambio' : 'cambios'} sin guardar
                  </p>
                  <button
                    type="button"
                    aria-label="Guardar cambios pendientes como borrador"
                    onClick={() => enviarGuardado({ marcarListo: false })}
                    disabled={guardando}
                    className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2 min-h-[40px] rounded-lg text-sm font-semibold text-white transition-colors disabled:opacity-60"
                    style={{ background: 'var(--pb)' }}
                  >
                    {savingMode === 'borrador' ? (
                      <Loader2 size={15} className="animate-spin" aria-hidden="true" />
                    ) : (
                      <Save size={15} aria-hidden="true" />
                    )}
                    Guardar borrador
                  </button>
                </div>
              )}
            </>
          )}
        </>
      )}

      {/* Modal de confirmación para marcar conjunto como listo */}
      <Modal
        open={modalListoOpen}
        onClose={() => !guardando && setModalListoOpen(false)}
        titulo={
          metricas.faltantes > 0
            ? 'Faltan observaciones por completar'
            : 'Confirmar observaciones listas'
        }
        size="sm"
        footer={
          metricas.faltantes > 0 ? (
            <>
              <button
                type="button"
                onClick={() => setModalListoOpen(false)}
                className="w-full sm:w-auto px-4 py-2.5 min-h-[44px] rounded-lg text-sm font-medium"
                style={{ background: 'var(--surface)', border: '1px solid var(--border-md)', color: 'var(--jet)' }}
              >
                Cerrar
              </button>
              <button
                type="button"
                onClick={() => {
                  setFiltro('faltantes');
                  setModalListoOpen(false);
                }}
                className="w-full sm:w-auto px-4 py-2.5 min-h-[44px] rounded-lg text-sm font-semibold text-white"
                style={{ background: 'var(--pb)' }}
              >
                Ver faltantes ({metricas.faltantes})
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                onClick={() => setModalListoOpen(false)}
                disabled={guardando}
                className="w-full sm:w-auto px-4 py-2.5 min-h-[44px] rounded-lg text-sm font-medium"
                style={{ background: 'var(--surface)', border: '1px solid var(--border-md)', color: 'var(--jet)' }}
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={() => enviarGuardado({ marcarListo: true })}
                disabled={guardando}
                className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2.5 min-h-[44px] rounded-lg text-sm font-semibold text-white disabled:opacity-60"
                style={{ background: 'var(--pb)' }}
              >
                {savingMode === 'listo' && <Loader2 size={16} className="animate-spin" aria-hidden="true" />}
                Confirmar y marcar listas
              </button>
            </>
          )
        }
      >
        {metricas.faltantes > 0 ? (
          <div className="space-y-3 text-sm" style={{ color: 'var(--jet-mid)' }}>
            <p>
              No se puede marcar el conjunto como listo porque hay{' '}
              <strong style={{ color: 'var(--jet)' }}>
                {metricas.faltantes} estudiante{metricas.faltantes === 1 ? '' : 's'}
              </strong>{' '}
              sin observación redactada.
            </p>
            <p className="text-xs" style={{ color: 'var(--ash)' }}>
              Completa las observaciones pendientes o guarda un borrador para continuar más tarde.
            </p>
          </div>
        ) : (
          <div className="space-y-3 text-sm" style={{ color: 'var(--jet-mid)' }}>
            <p>
              Se guardarán y marcarán como <strong style={{ color: 'var(--jet)' }}>listas</strong> las{' '}
              <strong style={{ color: 'var(--jet)' }}>{metricas.total} observaciones</strong> de{' '}
              <strong style={{ color: 'var(--jet)' }}>{gradoNombre || 'esta sección'}</strong>
              {lapsoNombre ? ` (${lapsoNombre})` : ''}.
            </p>
            <p className="text-xs" style={{ color: 'var(--ash)' }}>
              Esto indicará a Control de Estudios y Dirección que las observaciones cualitativas están completas para el boletín.
            </p>
          </div>
        )}
      </Modal>

      <Modal
        open={accionPendiente !== null}
        onClose={cerrarConfirmacionNavegacion}
        size="sm"
        titulo={<><AlertTriangle size={18} aria-hidden="true" /> Cambios sin guardar</>}
        footer={
          <>
            <button
              type="button"
              onClick={cerrarConfirmacionNavegacion}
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
              onClick={guardarBorradorYContinuar}
              disabled={guardando || metricas.conflictos > 0}
              className="w-full sm:w-auto min-h-[44px] px-4 rounded-xl text-sm font-semibold text-white flex items-center justify-center gap-2 bg-[var(--docente-primary)] hover:bg-[var(--docente-primary-dark)] transition-colors disabled:opacity-50"
            >
              {guardando ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <Save size={16} aria-hidden="true" />}
              {guardando ? 'Guardando...' : 'Guardar borrador y continuar'}
            </button>
          </>
        }
      >
        <p className="text-sm" style={{ color: 'var(--jet)' }}>
          Hay {metricas.modificadas === 1 ? '1 observación modificada' : `${metricas.modificadas} observaciones modificadas`} que todavía no se guardaron. Si continúas sin guardar, esos cambios se pierden.
        </p>
        {metricas.conflictos > 0 && (
          <p className="mt-2 text-xs" style={{ color: 'var(--red)' }}>
            Resuelve primero los conflictos de edición antes de guardar.
          </p>
        )}
      </Modal>
    </div>
  );
}
