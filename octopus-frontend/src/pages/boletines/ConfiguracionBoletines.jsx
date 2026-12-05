import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ArrowLeft, ListOrdered, ShieldAlert, SlidersHorizontal, Users } from 'lucide-react';
import { toast } from 'react-toastify';
import { PageHeader } from '../../components/ui/PageHeader';
import { Card } from '../../components/ui/Card';
import { PeriodoEscolarSelect } from '../../components/academico/PeriodoEscolarSelect';
import { FormularioConfigGlobal } from '../../components/boletines/FormularioConfigGlobal';
import { OrdenadorMateriasPanel } from '../../components/boletines/OrdenadorMateriasPanel';
import { ProfesoresGuiaPanel } from '../../components/boletines/ProfesoresGuiaPanel';
import { ExcepcionesNEPanel } from '../../components/boletines/ExcepcionesNEPanel';
import { useContextoAcademico } from '../../hooks/useContextoAcademico';
import { getGradosSecciones, getLapsos, listarDocentes } from '../../api/academico.service';
import {
  createExcepcionNE,
  getChecklistBoletin,
  getConfiguracionBoletin,
  getExcepcionesNE,
  getOrdenMateriasBoletin,
  getProfesoresGuiaBoletin,
  revokeExcepcionNE,
  saveOrdenMateriasBoletin,
  saveProfesoresGuiaBoletin,
  updateConfiguracionBoletin,
} from '../../api/boletines.service';
import { INPUT_STYLE } from '../../constants/styles';

const TABS = [
  { id: 'global', label: 'Formato y firmante', icon: SlidersHorizontal },
  { id: 'orden', label: 'Orden de materias', icon: ListOrdered },
  { id: 'guias', label: 'Profesores guía', icon: Users },
  { id: 'excepciones', label: 'Excepciones N/E', icon: ShieldAlert },
];

const extraerMensajeError = (error, fallback) => {
  const data = error?.response?.data;
  if (!data) return fallback;
  if (typeof data.error === 'string' && data.error.trim()) {
    if (data.campos && typeof data.campos === 'object') {
      const primerDetalle = Object.values(data.campos).find(Boolean);
      if (primerDetalle) return `${data.error} ${primerDetalle}`;
    }
    return data.error;
  }
  if (typeof data.detail === 'string' && data.detail.trim()) return data.detail;
  return fallback;
};

const etiquetaGrado = (grado) => {
  if (!grado) return '';
  return grado.nombre || grado.grado_seccion || `${grado.grado || ''} ${grado.seccion || ''}`.trim() || `Grado #${grado.id}`;
};

export default function ConfiguracionBoletines() {
  const [searchParams] = useSearchParams();
  const { sedeId, periodos, periodoId, setPeriodoId, loadingPeriodos } = useContextoAcademico();

  const [tabActiva, setTabActiva] = useState(() => {
    const tabParam = searchParams.get('tab');
    return TABS.some((t) => t.id === tabParam) ? tabParam : 'global';
  });

  // Catálogos auxiliares
  const [grados, setGrados] = useState([]);
  const [gradoId, setGradoId] = useState(() => searchParams.get('grado_id') || '');
  const [loadingGrados, setLoadingGrados] = useState(false);

  const [docentes, setDocentes] = useState([]);
  const [loadingDocentes, setLoadingDocentes] = useState(false);

  const [lapsos, setLapsos] = useState([]);
  const [lapsoId, setLapsoId] = useState(() => searchParams.get('lapso_id') || '');
  const [loadingLapsos, setLoadingLapsos] = useState(false);

  // Estado Tab 1: Configuración global
  const [configGlobal, setConfigGlobal] = useState(null);
  const [loadingConfig, setLoadingConfig] = useState(true);
  const [savingConfig, setSavingConfig] = useState(false);

  // Estado Tab 2: Orden de materias
  const [ordenData, setOrdenData] = useState({ grado_nombre: '', materias: [] });
  const [loadingOrden, setLoadingOrden] = useState(false);
  const [savingOrden, setSavingOrden] = useState(false);

  // Estado Tab 3: Profesores guía
  const [guiasData, setGuiasData] = useState({ guias: [] });
  const [loadingGuias, setLoadingGuias] = useState(false);
  const [savingGuias, setSavingGuias] = useState(false);

  // Estado Tab 4: Excepciones N/E y checklist
  const [checklistData, setChecklistData] = useState(null);
  const [excepcionesData, setExcepcionesData] = useState([]);
  const [loadingExcepciones, setLoadingExcepciones] = useState(false);
  const [savingExcepcion, setSavingExcepcion] = useState(false);

  const tabRefs = useRef({});

  // Cargar configuración global
  const cargarConfigGlobal = useCallback(async (signal) => {
    setLoadingConfig(true);
    try {
      const res = await getConfiguracionBoletin(
        { sede: sedeId || undefined, nivel: 'media_general' },
        signal,
      );
      if (signal?.aborted) return;
      setConfigGlobal(res.data || null);
    } catch (error) {
      if (error.code !== 'ERR_CANCELED' && !signal?.aborted) {
        toast.error(extraerMensajeError(error, 'No se pudo cargar la configuración del boletín.'));
      }
    } finally {
      if (!signal?.aborted) setLoadingConfig(false);
    }
  }, [sedeId]);

  useEffect(() => {
    const controller = new AbortController();
    cargarConfigGlobal(controller.signal);
    return () => controller.abort();
  }, [cargarConfigGlobal]);

  // Cargar grados-secciones al cambiar período o sede
  useEffect(() => {
    if (!periodoId) {
      setGrados([]);
      setGradoId('');
      return undefined;
    }
    const controller = new AbortController();
    setLoadingGrados(true);
    getGradosSecciones(
      { periodo_id: periodoId, ...(sedeId ? { sede: sedeId } : {}), activo: 'true' },
      controller.signal,
    )
      .then((res) => {
        if (controller.signal.aborted) return;
        const lista = res.data?.results || res.data || [];
        setGrados(lista);
        setGradoId((actual) => {
          if (lista.some((g) => String(g.id) === String(actual))) return actual;
          return lista[0] ? String(lista[0].id) : '';
        });
      })
      .catch((error) => {
        if (error.code !== 'ERR_CANCELED' && !controller.signal.aborted) {
          setGrados([]);
          setGradoId('');
          toast.error(extraerMensajeError(error, 'No se pudieron cargar los grados y secciones.'));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingGrados(false);
      });
    return () => controller.abort();
  }, [periodoId, sedeId]);

  // Cargar docentes activos de la sede
  useEffect(() => {
    const controller = new AbortController();
    setLoadingDocentes(true);
    listarDocentes(sedeId ? { sede: sedeId } : {}, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        const lista = res.data?.results || res.data || [];
        setDocentes(lista);
      })
      .catch((error) => {
        if (error.code !== 'ERR_CANCELED' && !controller.signal.aborted) {
          setDocentes([]);
          toast.error(extraerMensajeError(error, 'No se pudo cargar la lista de docentes.'));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingDocentes(false);
      });
    return () => controller.abort();
  }, [sedeId]);

  // Cargar orden de materias cuando la pestaña está activa
  useEffect(() => {
    if (tabActiva !== 'orden' || !periodoId || !gradoId) return undefined;
    const controller = new AbortController();
    setLoadingOrden(true);
    getOrdenMateriasBoletin({ periodo_id: periodoId, grado_id: gradoId }, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        setOrdenData({
          grado_nombre: res.data?.grado_nombre || '',
          materias: res.data?.materias || [],
        });
      })
      .catch((error) => {
        if (error.code !== 'ERR_CANCELED' && !controller.signal.aborted) {
          setOrdenData({ grado_nombre: '', materias: [] });
          toast.error(extraerMensajeError(error, 'No se pudo cargar el orden de materias.'));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingOrden(false);
      });
    return () => controller.abort();
  }, [tabActiva, periodoId, gradoId]);

  // Cargar profesores guía cuando la pestaña está activa
  useEffect(() => {
    if (tabActiva !== 'guias' || !periodoId || !gradoId) return undefined;
    const controller = new AbortController();
    setLoadingGuias(true);
    getProfesoresGuiaBoletin({ periodo_id: periodoId, grado_id: gradoId }, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        setGuiasData({ guias: res.data?.guias || [] });
      })
      .catch((error) => {
        if (error.code !== 'ERR_CANCELED' && !controller.signal.aborted) {
          setGuiasData({ guias: [] });
          toast.error(extraerMensajeError(error, 'No se pudieron cargar los profesores guía.'));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingGuias(false);
      });
    return () => controller.abort();
  }, [tabActiva, periodoId, gradoId]);

  // Cargar lapsos del período seleccionado (usado en Excepciones N/E)
  useEffect(() => {
    if (!periodoId) {
      setLapsos([]);
      setLapsoId('');
      return undefined;
    }
    const controller = new AbortController();
    setLoadingLapsos(true);
    getLapsos(
      { periodo_escolar: periodoId, ...(sedeId ? { sede: sedeId } : {}) },
      controller.signal,
    )
      .then((res) => {
        if (controller.signal.aborted) return;
        const lista = res.data?.results || res.data || [];
        setLapsos(lista);
        setLapsoId((actual) => {
          if (lista.some((l) => String(l.id) === String(actual))) return actual;
          const activo = lista.find((l) => l.activo);
          return activo ? String(activo.id) : lista[0] ? String(lista[0].id) : '';
        });
      })
      .catch((error) => {
        if (error.code !== 'ERR_CANCELED' && !controller.signal.aborted) {
          setLapsos([]);
          setLapsoId('');
          toast.error(extraerMensajeError(error, 'No se pudieron cargar los lapsos del período.'));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingLapsos(false);
      });
    return () => controller.abort();
  }, [periodoId, sedeId]);

  // Cargar checklist y excepciones N/E cuando la pestaña está activa
  const cargarExcepcionesYChecklist = useCallback(async (signal) => {
    if (!periodoId || !gradoId || !lapsoId) {
      setChecklistData(null);
      setExcepcionesData([]);
      return;
    }
    setLoadingExcepciones(true);
    try {
      const [resChecklist, resExcepciones, resOrden] = await Promise.all([
        getChecklistBoletin({ periodo_id: periodoId, grado_id: gradoId, lapso_id: lapsoId }, signal),
        getExcepcionesNE(
          { periodo_id: periodoId, grado_id: gradoId, lapso_id: lapsoId, solo_activas: 'true' },
          signal,
        ),
        getOrdenMateriasBoletin({ periodo_id: periodoId, grado_id: gradoId }, signal).catch(() => null),
      ]);
      if (signal?.aborted) return;
      setChecklistData(resChecklist.data || null);
      setExcepcionesData(resExcepciones.data?.excepciones || []);
      if (resOrden?.data?.materias) {
        setOrdenData((prev) => ({
          grado_nombre: resOrden.data?.grado_nombre || prev.grado_nombre,
          materias: resOrden.data?.materias || prev.materias,
        }));
      }
    } catch (error) {
      if (error.code !== 'ERR_CANCELED' && !signal?.aborted) {
        setChecklistData(null);
        setExcepcionesData([]);
        toast.error(extraerMensajeError(error, 'No se pudo cargar el checklist y las excepciones N/E.'));
      }
    } finally {
      if (!signal?.aborted) setLoadingExcepciones(false);
    }
  }, [periodoId, gradoId, lapsoId]);

  useEffect(() => {
    if (tabActiva !== 'excepciones') return undefined;
    const controller = new AbortController();
    cargarExcepcionesYChecklist(controller.signal);
    return () => controller.abort();
  }, [tabActiva, cargarExcepcionesYChecklist]);

  const gradoSeleccionado = useMemo(
    () => grados.find((g) => String(g.id) === String(gradoId)) || null,
    [grados, gradoId],
  );

  const lapsoSeleccionado = useMemo(
    () => lapsos.find((l) => String(l.id) === String(lapsoId)) || null,
    [lapsos, lapsoId],
  );

  const handleGuardarConfigGlobal = async (payload) => {
    setSavingConfig(true);
    try {
      const res = await updateConfiguracionBoletin(payload);
      setConfigGlobal(res.data || payload);
      toast.success('Configuración del boletín guardada correctamente.');
      return true;
    } catch (error) {
      toast.error(extraerMensajeError(error, 'No se pudo guardar la configuración del boletín.'));
      return false;
    } finally {
      setSavingConfig(false);
    }
  };

  const handleGuardarOrdenMaterias = async (materiasPayload) => {
    setSavingOrden(true);
    try {
      const res = await saveOrdenMateriasBoletin({
        periodo_id: Number(periodoId) || periodoId,
        grado_id: Number(gradoId) || gradoId,
        materias: materiasPayload,
      });
      setOrdenData({
        grado_nombre: res.data?.grado_nombre || etiquetaGrado(gradoSeleccionado),
        materias: res.data?.materias || [],
      });
      toast.success('Orden de materias guardado correctamente.');
      return true;
    } catch (error) {
      toast.error(extraerMensajeError(error, 'No se pudo guardar el orden de materias.'));
      return false;
    } finally {
      setSavingOrden(false);
    }
  };

  const handleGuardarProfesoresGuia = async ({ principal_docente_id, adicionales_docente_ids }) => {
    setSavingGuias(true);
    try {
      const res = await saveProfesoresGuiaBoletin({
        periodo_id: Number(periodoId) || periodoId,
        grado_id: Number(gradoId) || gradoId,
        principal_docente_id,
        adicionales_docente_ids,
      });
      setGuiasData({ guias: res.data?.guias || [] });
      toast.success('Profesores guía guardados correctamente.');
      return true;
    } catch (error) {
      toast.error(extraerMensajeError(error, 'No se pudieron guardar los profesores guía.'));
      return false;
    } finally {
      setSavingGuias(false);
    }
  };

  const handleCrearExcepcionNE = async (payload) => {
    setSavingExcepcion(true);
    try {
      await createExcepcionNE(payload);
      toast.success('Excepción N/E autorizada correctamente.');
      await cargarExcepcionesYChecklist();
      return true;
    } catch (error) {
      toast.error(extraerMensajeError(error, 'No se pudo autorizar la excepción N/E.'));
      return false;
    } finally {
      setSavingExcepcion(false);
    }
  };

  const handleRevocarExcepcionNE = async (id, motivo = '') => {
    setSavingExcepcion(true);
    try {
      await revokeExcepcionNE(id, motivo);
      toast.success('Excepción N/E revocada correctamente.');
      await cargarExcepcionesYChecklist();
      return true;
    } catch (error) {
      toast.error(extraerMensajeError(error, 'No se pudo revocar la excepción N/E.'));
      return false;
    } finally {
      setSavingExcepcion(false);
    }
  };

  const handleTabKeyDown = (e, idx) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    e.preventDefault();
    const siguiente = e.key === 'ArrowRight'
      ? (idx + 1) % TABS.length
      : (idx - 1 + TABS.length) % TABS.length;
    const nextTab = TABS[siguiente];
    setTabActiva(nextTab.id);
    tabRefs.current[nextTab.id]?.focus();
  };

  return (
    <div className="animate-fadeIn pb-20">
      <PageHeader
        titulo="Parámetros del Boletín"
        descripcion="Configura el formato institucional, el orden de materias y los profesores guía de Media General."
        acciones={
          <Link
            to="/boletin"
            className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2 min-h-[44px] rounded-lg text-sm font-medium transition-colors"
            style={{
              background: 'var(--surface)',
              border: '1px solid var(--border-md)',
              color: 'var(--jet)',
            }}
          >
            <ArrowLeft size={16} />
            Volver a boletines
          </Link>
        }
      />

      {/* Barra de pestañas accesible */}
      <div
        role="tablist"
        aria-label="Secciones de configuración de boletines"
        className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2 p-1.5 rounded-xl mb-5"
        style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
      >
        {TABS.map((tab, idx) => {
          const Icon = tab.icon;
          const activa = tabActiva === tab.id;
          return (
            <button
              key={tab.id}
              ref={(el) => { tabRefs.current[tab.id] = el; }}
              id={`tab-${tab.id}`}
              type="button"
              role="tab"
              aria-selected={activa}
              aria-controls={`panel-${tab.id}`}
              tabIndex={activa ? 0 : -1}
              onClick={() => setTabActiva(tab.id)}
              onKeyDown={(e) => handleTabKeyDown(e, idx)}
              className="flex items-center justify-center gap-2 px-3 py-2.5 min-h-[44px] rounded-lg text-sm font-medium transition-all outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/50"
              style={
                activa
                  ? { background: 'var(--pb)', color: '#fff', boxShadow: 'var(--shadow-sm)' }
                  : { background: 'transparent', color: 'var(--jet-mid)' }
              }
            >
              <Icon size={16} aria-hidden="true" />
              <span className="truncate">{tab.label}</span>
            </button>
          );
        })}
      </div>

      {/* Filtros compartidos para pestañas por sección */}
      {tabActiva !== 'global' && (
        <Card className="mb-5">
          <div className={`grid grid-cols-1 sm:grid-cols-2 ${tabActiva === 'excepciones' ? 'lg:grid-cols-3' : ''} gap-4`}>
            <PeriodoEscolarSelect
              id="config-boletin-periodo"
              periodos={periodos}
              value={periodoId}
              onChange={setPeriodoId}
              loading={loadingPeriodos}
            />
            <div>
              <label
                htmlFor="config-boletin-grado"
                className="mb-1.5 block text-xs font-medium"
                style={{ color: 'var(--jet-mid)' }}
              >
                Grado y sección
              </label>
              <select
                id="config-boletin-grado"
                value={gradoId}
                onChange={(e) => setGradoId(e.target.value)}
                disabled={loadingGrados || !periodoId}
                className="w-full min-h-11 rounded-lg bg-white px-3 py-2 text-sm outline-none disabled:cursor-wait disabled:opacity-60 focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
                style={INPUT_STYLE}
              >
                <option value="">
                  {loadingGrados ? 'Cargando secciones...' : 'Seleccionar grado-sección...'}
                </option>
                {grados.map((grado) => (
                  <option key={grado.id} value={grado.id}>
                    {etiquetaGrado(grado)}
                  </option>
                ))}
              </select>
            </div>
            {tabActiva === 'excepciones' && (
              <div>
                <label
                  htmlFor="config-boletin-lapso"
                  className="mb-1.5 block text-xs font-medium"
                  style={{ color: 'var(--jet-mid)' }}
                >
                  Lapso
                </label>
                <select
                  id="config-boletin-lapso"
                  value={lapsoId}
                  onChange={(e) => setLapsoId(e.target.value)}
                  disabled={loadingLapsos || !periodoId}
                  className="w-full min-h-11 rounded-lg bg-white px-3 py-2 text-sm outline-none disabled:cursor-wait disabled:opacity-60 focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
                  style={INPUT_STYLE}
                >
                  <option value="">
                    {loadingLapsos ? 'Cargando lapsos...' : 'Seleccionar lapso...'}
                  </option>
                  {lapsos.map((lapso) => (
                    <option key={lapso.id} value={lapso.id}>
                      {lapso.nombre}{lapso.activo ? ' (Activo)' : ''}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
        </Card>
      )}

      {/* Panel 1: Formato y firmante */}
      {tabActiva === 'global' && (
        <div role="tabpanel" id="panel-global" aria-labelledby="tab-global">
          <FormularioConfigGlobal
            config={configGlobal}
            loading={loadingConfig}
            saving={savingConfig}
            sedeId={sedeId}
            onGuardar={handleGuardarConfigGlobal}
          />
        </div>
      )}

      {/* Panel 2: Orden de materias */}
      {tabActiva === 'orden' && (
        <div role="tabpanel" id="panel-orden" aria-labelledby="tab-orden">
          <OrdenadorMateriasPanel
            materias={ordenData.materias}
            gradoNombre={ordenData.grado_nombre || etiquetaGrado(gradoSeleccionado)}
            gradoId={gradoId}
            loading={loadingOrden || loadingGrados}
            saving={savingOrden}
            onGuardar={handleGuardarOrdenMaterias}
          />
        </div>
      )}

      {/* Panel 3: Profesores guía */}
      {tabActiva === 'guias' && (
        <div role="tabpanel" id="panel-guias" aria-labelledby="tab-guias">
          <ProfesoresGuiaPanel
            guias={guiasData.guias}
            docentes={docentes}
            gradoId={gradoId}
            gradoNombre={etiquetaGrado(gradoSeleccionado)}
            loading={loadingGuias || loadingDocentes || loadingGrados}
            saving={savingGuias}
            onGuardar={handleGuardarProfesoresGuia}
          />
        </div>
      )}

      {/* Panel 4: Excepciones N/E */}
      {tabActiva === 'excepciones' && (
        <div role="tabpanel" id="panel-excepciones" aria-labelledby="tab-excepciones">
          <ExcepcionesNEPanel
            periodoId={periodoId}
            gradoId={gradoId}
            gradoNombre={etiquetaGrado(gradoSeleccionado)}
            lapsoId={lapsoId}
            lapsoNombre={lapsoSeleccionado?.nombre || ''}
            checklist={checklistData}
            excepciones={excepcionesData}
            materias={ordenData.materias}
            loading={loadingExcepciones || loadingGrados || loadingLapsos}
            saving={savingExcepcion}
            onCrearExcepcion={handleCrearExcepcionNE}
            onRevocarExcepcion={handleRevocarExcepcionNE}
          />
        </div>
      )}
    </div>
  );
}
