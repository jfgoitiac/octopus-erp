import { useCallback, useContext, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  FileDown,
  Lock,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Settings,
  ShieldAlert,
  Users,
} from 'lucide-react';
import { toast } from 'react-toastify';
import apiClient from '../api/apiClient';
import { AuthContext } from '../context/AuthContext';
import { PageHeader } from '../components/ui/PageHeader';
import { Card } from '../components/ui/Card';
import { Modal } from '../components/ui/Modal';
import { TablaScroll } from '../components/ui/TablaScroll';
import { PeriodoEscolarSelect } from '../components/academico/PeriodoEscolarSelect';
import { useContextoAcademico } from '../hooks/useContextoAcademico';
import MatrizConsejo from '../components/consejo/MatrizConsejo';
import {
  cerrarConsejo,
  crearConfiguracionConsejo,
  crearConsejo,
  descargarActaPdfConsejo,
  generarActaConsejo,
  iniciarSesionConsejo,
  listarConfiguracionesConsejo,
  listarConsejos,
  obtenerPreparacionConsejo,
  prepararConsejo,
  previsualizarCierreConsejo,
  reabrirConsejo,
} from '../services/consejoEvaluacionService';
import {
  guardarIndiceConsejosLocal,
  leerIndiceConsejosLocal,
} from '../utils/consejoOfflineStore';

const ESTADO_BADGE = {
  borrador: { label: 'Borrador', bg: 'var(--ash-light)', fg: 'var(--jet-mid)' },
  preparado: { label: 'Preparado', bg: 'var(--pb-light)', fg: 'var(--pb-mid)' },
  en_sesion: { label: 'En sesión', bg: 'var(--green-light)', fg: 'var(--green)' },
  suspendido: { label: 'Suspendido', bg: 'var(--yellow-light)', fg: 'var(--amber-ink)' },
  cerrado: { label: 'Cerrado', bg: 'var(--jet-light)', fg: 'var(--jet)' },
  anulado: { label: 'Anulado', bg: 'var(--red-light)', fg: 'var(--red)' },
};

const INPUT_CLASS =
  'w-full px-3 py-2.5 rounded-lg text-sm bg-white outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40 min-h-[44px]';

const INPUT_STYLE = {
  border: '0.5px solid var(--border-md)',
  color: 'var(--jet)',
};

export default function ConsejoEvaluacion() {
  const auth = useContext(AuthContext);
  const user = auth?.user;
  const userScopeId = user?.username || user?.id || 'anon';
  const contexto = useContextoAcademico();
  const [consejos, setConsejos] = useState([]);
  const [configuraciones, setConfiguraciones] = useState([]);
  const [secciones, setSecciones] = useState([]);
  const [lapsos, setLapsos] = useState([]);
  const [loading, setLoading] = useState(true);
  const [errorCarga, setErrorCarga] = useState('');

  const [consejoActivo, setConsejoActivo] = useState(null);
  const [preparacion, setPreparacion] = useState(null);
  const [loadingPrep, setLoadingPrep] = useState(false);
  const [ejecutandoAccion, setEjecutandoAccion] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);

  // Modal crear consejo
  const [modalCrear, setModalCrear] = useState(false);
  const [formCrear, setFormCrear] = useState({ grado: '', lapso: '', configuracion: '' });

  // AUD-08: Modal crear/versionar configuración institucional desde la UI
  const [modalConfig, setModalConfig] = useState(false);
  const [formConfig, setFormConfig] = useState({
    nombre: '',
    escala_minima: '0.00',
    escala_maxima: '20.00',
    umbral_aprobatorio: '10.00',
    max_ajuste_por_materia: '2.00',
    max_ajuste_por_estudiante: '4.00',
    politica_aprobacion: 'coordinador_o_docente',
    orden_discusion: 'apellido',
    permitir_inicio_incompleto: true,
    permitir_reapertura: true,
  });

  // Modal override auditado (solo si política institucional lo permite)
  const [modalOverride, setModalOverride] = useState(false);
  const [justificacionOverride, setJustificacionOverride] = useState('');

  // F7: cierre atómico, acta PDF y reapertura excepcional
  const [modalCierre, setModalCierre] = useState(false);
  const [previewCierre, setPreviewCierre] = useState(null);
  const [modalReapertura, setModalReapertura] = useState(false);
  const [motivoReapertura, setMotivoReapertura] = useState('');

  const cargarDatos = useCallback(async () => {
    setLoading(true);
    setErrorCarga('');
    try {
      const params = {};
      if (contexto.sedeId) params.sede_id = contexto.sedeId;
      if (contexto.periodoId) params.periodo_id = contexto.periodoId;

      const [resConsejos, resConfigs, resSecciones, resLapsos] = await Promise.all([
        listarConsejos(params),
        listarConfiguracionesConsejo(contexto.sedeId ? { sede_id: contexto.sedeId, activa: 'true' } : { activa: 'true' }),
        apiClient.get('academico/secciones/', { params: contexto.periodoId ? { periodo_id: contexto.periodoId } : {} }),
        apiClient.get('academico/lapsos/', { params: contexto.periodoId ? { periodo_id: contexto.periodoId } : {} }),
      ]);

      const listaConsejos = Array.isArray(resConsejos.data) ? resConsejos.data : [];
      const listaConfigs = Array.isArray(resConfigs.data) ? resConfigs.data : [];
      setConsejos(listaConsejos);
      setConfiguraciones(listaConfigs);
      setSecciones(Array.isArray(resSecciones.data) ? resSecciones.data : []);
      setLapsos(Array.isArray(resLapsos.data) ? resLapsos.data : []);

      if (listaConfigs.length > 0) {
        setFormCrear((prev) => ({
          ...prev,
          configuracion: prev.configuracion || String(listaConfigs[0].id),
        }));
      }
      setConsejoActivo((prev) => {
        const next = !prev
          ? (listaConsejos[0] || null)
          : (listaConsejos.find((c) => c.id === prev.id) || listaConsejos[0] || null);
        guardarIndiceConsejosLocal({ userId: userScopeId, consejos: listaConsejos, activoId: next?.id ?? null });
        return next;
      });
      setRefreshKey((k) => k + 1);
    } catch (err) {
      // AUD-04: hidratación completa tras reload sin conexión desde IndexedDB
      const cache = await leerIndiceConsejosLocal({ userId: userScopeId });
      if (cache?.consejos?.length) {
        setConsejos(cache.consejos);
        const activoLocal = cache.consejos.find((c) => c.id === cache.activoId) || cache.consejos[0];
        setConsejoActivo(activoLocal);
        setErrorCarga('');
      } else {
        const msg = err?.response?.data?.error || 'No se pudo cargar la información del consejo de evaluación.';
        setErrorCarga(msg);
        toast.error(msg);
      }
    } finally {
      setLoading(false);
    }
  }, [contexto.periodoId, contexto.sedeId, userScopeId]);

  useEffect(() => {
    let cancelado = false;
    (async () => {
      if (!cancelado) await cargarDatos();
    })();
    return () => {
      cancelado = true;
    };
  }, [cargarDatos]);

  const cargarPreparacion = useCallback(async (councilId) => {
    if (!councilId) {
      setPreparacion(null);
      return;
    }
    setLoadingPrep(true);
    try {
      const { data } = await obtenerPreparacionConsejo(councilId);
      setPreparacion(data);
    } catch (err) {
      if (typeof navigator !== 'undefined' && navigator.onLine !== false) {
        toast.error(err?.response?.data?.error || 'No se pudo diagnosticar la preparación del consejo.');
      }
      setPreparacion(null);
    } finally {
      setLoadingPrep(false);
    }
  }, []);

  useEffect(() => {
    let cancelado = false;
    (async () => {
      if (cancelado) return;
      if (consejoActivo?.id) {
        await cargarPreparacion(consejoActivo.id);
      } else {
        setPreparacion(null);
      }
    })();
    return () => {
      cancelado = true;
    };
  }, [consejoActivo?.id, cargarPreparacion]);

  const sedeEfectiva = useMemo(() => {
    if (contexto.sedeId) return Number(contexto.sedeId);
    const periodoObj = (contexto.periodos || []).find((p) => String(p.id) === String(contexto.periodoId));
    return periodoObj?.sede || configuraciones[0]?.sede || null;
  }, [contexto.sedeId, contexto.periodos, contexto.periodoId, configuraciones]);

  const handleCrearConfiguracion = async (e) => {
    e.preventDefault();
    if (!sedeEfectiva || !formConfig.nombre.trim()) {
      toast.warning('Indica un nombre para la versión de configuración.');
      return;
    }
    setEjecutandoAccion(true);
    try {
      const { data } = await crearConfiguracionConsejo({
        sede: sedeEfectiva,
        ...formConfig,
      });
      toast.success(`Configuración v${data.version} creada y activada.`);
      setModalConfig(false);
      await cargarDatos();
    } catch (err) {
      toast.error(err?.response?.data?.error || 'No se pudo guardar la configuración.');
    } finally {
      setEjecutandoAccion(false);
    }
  };

  const handleCrearConsejo = async (e) => {
    e.preventDefault();
    if (!sedeEfectiva || !contexto.periodoId || !formCrear.grado || !formCrear.lapso) {
      toast.warning('Selecciona período, sección y lapso antes de crear el consejo.');
      return;
    }
    setEjecutandoAccion(true);
    try {
      const { data } = await crearConsejo({
        sede: sedeEfectiva,
        periodo: Number(contexto.periodoId),
        grado: Number(formCrear.grado),
        lapso: Number(formCrear.lapso),
        configuracion: formCrear.configuracion ? Number(formCrear.configuracion) : undefined,
      });
      toast.success('Consejo creado en borrador.');
      setModalCrear(false);
      setFormCrear({ grado: '', lapso: '', configuracion: configuraciones[0]?.id ? String(configuraciones[0].id) : '' });
      setConsejoActivo(data);
      await cargarDatos();
    } catch (err) {
      toast.error(err?.response?.data?.error || 'No se pudo crear el consejo.');
    } finally {
      setEjecutandoAccion(false);
    }
  };

  const handlePreparar = async ({ override = false, justificacion = '' } = {}) => {
    if (!consejoActivo) return;
    setEjecutandoAccion(true);
    try {
      const { data } = await prepararConsejo(consejoActivo.id, {
        expected_version: consejoActivo.version,
        override,
        justificacion,
      });
      setConsejoActivo(data.council);
      setPreparacion(data.preparacion);
      setModalOverride(false);
      setJustificacionOverride('');
      toast.success('Snapshot de calificaciones congelado. Consejo listo para iniciar.');
      await cargarDatos();
    } catch (err) {
      toast.error(err?.response?.data?.error || 'No se pudo preparar el consejo.');
    } finally {
      setEjecutandoAccion(false);
    }
  };

  const handleIniciarSesion = async () => {
    if (!consejoActivo) return;
    setEjecutandoAccion(true);
    try {
      const { data } = await iniciarSesionConsejo(consejoActivo.id, consejoActivo.version);
      setConsejoActivo(data.council);
      toast.success('Sesión del consejo iniciada con configuración congelada.');
      await cargarDatos();
    } catch (err) {
      toast.error(err?.response?.data?.error || 'No se pudo iniciar la sesión.');
    } finally {
      setEjecutandoAccion(false);
    }
  };

  const handleHabilitarAjustes = async () => {
    if (!consejoActivo) return;
    setEjecutandoAccion(true);
    try {
      let versionActual = consejoActivo.version;
      if (consejoActivo.estado === 'borrador') {
        const necesitaOverride = !preparacion?.listo_para_iniciar;
        const { data: prepData } = await prepararConsejo(consejoActivo.id, {
          expected_version: versionActual,
          override: necesitaOverride,
          justificacion: necesitaOverride
            ? 'Habilitación de ajustes con notas parcialmente cargadas'
            : '',
        });
        setConsejoActivo(prepData.council);
        setPreparacion(prepData.preparacion);
        versionActual = prepData.council.version;
      }
      const { data: sesionData } = await iniciarSesionConsejo(consejoActivo.id, versionActual);
      setConsejoActivo(sesionData.council);
      toast.success('Ajustes habilitados. Ya puedes editar las calificaciones cargadas.');
      await cargarDatos();
    } catch (err) {
      toast.error(err?.response?.data?.error || 'No se pudieron habilitar los ajustes.');
    } finally {
      setEjecutandoAccion(false);
    }
  };

  const handleAbrirPrevisualizarCierre = async () => {
    if (!consejoActivo) return;
    setEjecutandoAccion(true);
    try {
      const { data } = await previsualizarCierreConsejo(consejoActivo.id);
      setPreviewCierre(data);
      setModalCierre(true);
    } catch (err) {
      toast.error(err?.response?.data?.error || 'No se pudo previsualizar el cierre.');
    } finally {
      setEjecutandoAccion(false);
    }
  };

  const handleConfirmarCierre = async () => {
    if (!consejoActivo) return;
    setEjecutandoAccion(true);
    try {
      const { data } = await cerrarConsejo(consejoActivo.id, consejoActivo.version);
      setConsejoActivo(data.council);
      setModalCierre(false);
      toast.success('Consejo cerrado oficialmente. Puedes generar y descargar el acta PDF.');
      await cargarDatos();
    } catch (err) {
      toast.error(err?.response?.data?.error || 'No se pudo cerrar el consejo.');
    } finally {
      setEjecutandoAccion(false);
    }
  };

  const handleDescargarActaPdf = async () => {
    if (!consejoActivo) return;
    setEjecutandoAccion(true);
    try {
      await generarActaConsejo(consejoActivo.id);
      const { data } = await descargarActaPdfConsejo(consejoActivo.id);
      const url = URL.createObjectURL(new Blob([data], { type: 'application/pdf' }));
      const a = document.createElement('a');
      a.href = url;
      a.download = `Acta_Consejo_${consejoActivo.id}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
      toast.success('Acta PDF generada y descargada.');
    } catch (err) {
      toast.error(err?.response?.data?.error || 'No se pudo generar el acta PDF.');
    } finally {
      setEjecutandoAccion(false);
    }
  };

  const handleConfirmarReapertura = async () => {
    if (!consejoActivo || !motivoReapertura.trim()) return;
    setEjecutandoAccion(true);
    try {
      const { data } = await reabrirConsejo(consejoActivo.id, motivoReapertura, consejoActivo.version);
      setConsejoActivo(data);
      setModalReapertura(false);
      setMotivoReapertura('');
      toast.warning('Consejo reabierto excepcionalmente (acción auditada).');
      await cargarDatos();
    } catch (err) {
      toast.error(err?.response?.data?.error || 'No se pudo reabrir el consejo.');
    } finally {
      setEjecutandoAccion(false);
    }
  };

  const badge = ESTADO_BADGE[consejoActivo?.estado] || ESTADO_BADGE.borrador;

  return (
    <div className="space-y-6 min-w-0 max-w-full overflow-x-hidden animate-fadeIn">
      <PageHeader
        titulo="Consejo de Evaluación Digital"
        descripcion="Prepara, valida requisitos previos y gestiona sesiones de discusión de calificaciones por sección y lapso"
        acciones={(
          <div className="flex flex-col sm:flex-row gap-2 w-full sm:w-auto">
            <button
              type="button"
              onClick={cargarDatos}
              disabled={loading}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-3.5 py-2.5 rounded-lg text-sm font-medium min-h-[44px] bg-white"
              style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
            >
              <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
              Actualizar
            </button>
            <button
              type="button"
              onClick={() => setModalConfig(true)}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-3.5 py-2.5 rounded-lg text-sm font-medium min-h-[44px] bg-white"
              style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
            >
              <Settings size={16} />
              Configurar reglas
            </button>
            <button
              type="button"
              onClick={() => setModalCrear(true)}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-sm font-medium text-white min-h-[44px]"
              style={{ background: 'var(--pb)' }}
            >
              <Plus size={16} />
              Nuevo consejo
            </button>
          </div>
        )}
      />

      {/* Filtros de contexto */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        <PeriodoEscolarSelect
          id="consejo-periodo"
          periodos={contexto.periodos}
          value={contexto.periodoId}
          onChange={contexto.setPeriodoId}
          loading={contexto.loadingPeriodos}
        />
        <div>
          <label
            htmlFor="consejo-selector"
            className="block text-[11px] uppercase tracking-widest mb-1.5"
            style={{ color: 'var(--ash)' }}
          >
            Consejo activo
          </label>
          <select
            id="consejo-selector"
            value={consejoActivo?.id || ''}
            onChange={(e) => {
              const found = consejos.find((c) => String(c.id) === e.target.value);
              setConsejoActivo(found || null);
            }}
            className={INPUT_CLASS}
            style={INPUT_STYLE}
            disabled={!consejos.length}
          >
            {!consejos.length && <option value="">Sin consejos en este período</option>}
            {consejos.map((c) => (
              <option key={c.id} value={c.id}>
                {c.grado_nombre} — {c.lapso_nombre} ({ESTADO_BADGE[c.estado]?.label || c.estado})
              </option>
            ))}
          </select>
        </div>
      </div>

      {errorCarga && (
        <div
          role="alert"
          className="rounded-xl p-4 flex items-start gap-3 text-sm"
          style={{ background: 'var(--red-light)', color: 'var(--red)' }}
        >
          <AlertTriangle size={18} className="shrink-0 mt-0.5" />
          <span>{errorCarga}</span>
        </div>
      )}

      {!loading && !consejoActivo && !errorCarga && (
        <Card>
          <div className="py-10 text-center space-y-2">
            <ClipboardCheck size={32} className="mx-auto" style={{ color: 'var(--ash)' }} />
            <h2 className="text-base font-semibold" style={{ color: 'var(--jet)' }}>
              Aún no hay consejos creados en este período
            </h2>
            <p className="text-sm" style={{ color: 'var(--ash)' }}>
              Crea un consejo para diagnosticar notas faltantes, inconsistencias y preparar la discusión de la sección.
            </p>
          </div>
        </Card>
      )}

      {consejoActivo && (
        <div className="space-y-6">
          {/* Cabecera del consejo seleccionado */}
          <Card>
            <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-lg sm:text-xl font-semibold" style={{ color: 'var(--jet)' }}>
                    {consejoActivo.grado_nombre} · {consejoActivo.lapso_nombre}
                  </h2>
                  <span
                    className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium"
                    style={{ background: badge.bg, color: badge.fg }}
                  >
                    {badge.label}
                  </span>
                </div>
                <p className="text-xs sm:text-sm" style={{ color: 'var(--ash)' }}>
                  Configuración v{consejoActivo.configuracion_efectiva?.version} · Escala{' '}
                  {consejoActivo.configuracion_efectiva?.escala_minima}–{consejoActivo.configuracion_efectiva?.escala_maxima} ·
                  Umbral aprobatorio {consejoActivo.configuracion_efectiva?.umbral_aprobatorio} · Máx. ajuste por materia{' '}
                  {consejoActivo.configuracion_efectiva?.max_ajuste_por_materia} pts
                </p>
              </div>

              <div className="flex flex-col sm:flex-row gap-2 w-full lg:w-auto">
                {(consejoActivo.estado === 'borrador' || consejoActivo.estado === 'preparado') && (
                  <button
                    type="button"
                    disabled={ejecutandoAccion || loadingPrep || (!preparacion?.listo_para_iniciar && !preparacion?.puede_override)}
                    onClick={() => {
                      if (preparacion?.listo_para_iniciar) {
                        handlePreparar();
                      } else if (preparacion?.puede_override) {
                        setModalOverride(true);
                      }
                    }}
                    className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-sm font-medium text-white min-h-[44px] disabled:opacity-50"
                    style={{ background: 'var(--pb)' }}
                  >
                    <ClipboardCheck size={16} />
                    {preparacion?.listo_para_iniciar
                      ? 'Congelar snapshot y preparar'
                      : 'Preparar con excepción auditada'}
                  </button>
                )}

                {consejoActivo.estado === 'preparado' && (
                  <button
                    type="button"
                    disabled={ejecutandoAccion}
                    onClick={handleIniciarSesion}
                    className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-sm font-medium text-white min-h-[44px] disabled:opacity-50"
                    style={{ background: 'var(--green)' }}
                  >
                    <Play size={16} />
                    Iniciar sesión
                  </button>
                )}

                {consejoActivo.estado === 'en_sesion' && (
                  <button
                    type="button"
                    disabled={ejecutandoAccion}
                    onClick={handleAbrirPrevisualizarCierre}
                    className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-sm font-medium text-white min-h-[44px] disabled:opacity-50"
                    style={{ background: 'var(--jet)' }}
                  >
                    <Lock size={16} />
                    Cerrar consejo
                  </button>
                )}

                {consejoActivo.estado === 'cerrado' && (
                  <>
                    <button
                      type="button"
                      disabled={ejecutandoAccion}
                      onClick={handleDescargarActaPdf}
                      className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-sm font-medium text-white min-h-[44px] disabled:opacity-50"
                      style={{ background: 'var(--pb)' }}
                    >
                      <FileDown size={16} />
                      Descargar acta PDF
                    </button>
                    {consejoActivo.configuracion_efectiva?.permitir_reapertura && (
                      <button
                        type="button"
                        disabled={ejecutandoAccion}
                        onClick={() => setModalReapertura(true)}
                        className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-sm font-medium min-h-[44px] bg-white disabled:opacity-50"
                        style={{ border: '0.5px solid var(--border-md)', color: 'var(--red)' }}
                      >
                        <RotateCcw size={16} />
                        Reabrir consejo
                      </button>
                    )}
                  </>
                )}
              </div>
            </div>
          </Card>

          {/* Vista administrativa siempre disponible; los ajustes se habilitan al preparar. */}
          {['borrador', 'preparado', 'en_sesion', 'suspendido', 'cerrado'].includes(consejoActivo.estado) && (
            <MatrizConsejo
              councilId={consejoActivo.id}
              esGestor
              refreshKey={refreshKey}
              onHabilitarAjustes={
                ['borrador', 'preparado'].includes(consejoActivo.estado)
                  ? handleHabilitarAjustes
                  : null
              }
              habilitandoAjustes={ejecutandoAccion}
            />
          )}

          {/* Indicadores de preparación */}
          {loadingPrep && (
            <div className="grid grid-cols-2 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              {[...Array(4)].map((_, i) => (
                <div key={i} className="h-24 rounded-xl animate-pulse" style={{ background: 'var(--border)' }} />
              ))}
            </div>
          )}

          {!loadingPrep && preparacion && (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <Card>
                  <p className="text-xs uppercase tracking-wider" style={{ color: 'var(--ash)' }}>Estudiantes</p>
                  <p className="text-2xl font-semibold mt-1 tabular-nums" style={{ color: 'var(--jet)' }}>
                    {preparacion.resumen.total_estudiantes}
                  </p>
                  <p className="text-xs mt-1" style={{ color: 'var(--ash)' }}>
                    {preparacion.resumen.aprobados} aprob. · {preparacion.resumen.reprobados} reprob.
                  </p>
                </Card>

                <Card>
                  <p className="text-xs uppercase tracking-wider" style={{ color: 'var(--ash)' }}>Materias elegibles</p>
                  <p className="text-2xl font-semibold mt-1 tabular-nums" style={{ color: 'var(--jet)' }}>
                    {preparacion.resumen.total_materias}
                  </p>
                  <p className="text-xs mt-1" style={{ color: 'var(--ash)' }}>
                    {preparacion.resumen.materias_incompletas} incompletas
                  </p>
                </Card>

                <Card>
                  <p className="text-xs uppercase tracking-wider" style={{ color: 'var(--ash)' }}>Notas faltantes</p>
                  <p
                    className="text-2xl font-semibold mt-1 tabular-nums"
                    style={{ color: preparacion.resumen.notas_faltantes > 0 ? 'var(--red)' : 'var(--green)' }}
                  >
                    {preparacion.resumen.notas_faltantes}
                  </p>
                  <p className="text-xs mt-1" style={{ color: 'var(--ash)' }}>
                    {preparacion.resumen.inconsistencias} inconsistencias
                  </p>
                </Card>

                <Card>
                  <p className="text-xs uppercase tracking-wider" style={{ color: 'var(--ash)' }}>Estado de preparación</p>
                  <div className="flex items-center gap-2 mt-2">
                    {preparacion.listo_para_iniciar ? (
                      <>
                        <CheckCircle2 size={20} style={{ color: 'var(--green)' }} />
                        <span className="text-sm font-semibold" style={{ color: 'var(--green)' }}>
                          Listo para iniciar
                        </span>
                      </>
                    ) : preparacion.puede_override ? (
                      <>
                        <AlertTriangle size={20} style={{ color: 'var(--amber-ink)' }} />
                        <span className="text-sm font-semibold" style={{ color: 'var(--amber-ink)' }}>
                          Notas parciales (permite excepción)
                        </span>
                      </>
                    ) : (
                      <>
                        <ShieldAlert size={20} style={{ color: 'var(--red)' }} />
                        <span className="text-sm font-semibold" style={{ color: 'var(--red)' }}>
                          Requisitos pendientes
                        </span>
                      </>
                    )}
                  </div>
                </Card>
              </div>

              {/* Detalle de materias incompletas / notas faltantes */}
              {!preparacion.listo_para_iniciar && (
                <Card>
                  <div className="flex items-center gap-2 mb-3">
                    <AlertTriangle size={18} style={{ color: 'var(--amber-ink)' }} />
                    <h3 className="text-base font-semibold" style={{ color: 'var(--jet)' }}>
                      Requisitos pendientes antes de iniciar
                    </h3>
                  </div>

                  {preparacion.puede_override ? (
                    <p
                      className="text-xs sm:text-sm mb-3 p-3 rounded-lg"
                      style={{ background: 'var(--yellow-light)', color: 'var(--amber-ink)' }}
                    >
                      Puedes continuar con <strong>Preparar con excepción auditada</strong> para ajustar las materias que ya
                      tienen calificación cargada; las notas faltantes se mostrarán como «—» y no admitirán ajuste.
                    </p>
                  ) : preparacion.bloqueos?.includes('notas_faltantes') ? (
                    <p
                      className="text-xs sm:text-sm mb-3 p-3 rounded-lg"
                      style={{ background: 'var(--red-light)', color: 'var(--red)' }}
                    >
                      La política actual exige todas las notas cargadas. Para permitir ajustes con notas parciales, crea una
                      nueva versión de configuración activando <strong>Permitir preparar consejo con notas faltantes</strong>.
                    </p>
                  ) : null}

                  {preparacion.materias_incompletas.length > 0 && (
                    <TablaScroll>
                      <table className="w-full min-w-[540px] text-sm text-left border-collapse">
                        <thead>
                          <tr style={{ borderBottom: '0.5px solid var(--border-md)', color: 'var(--ash)' }}>
                            <th className="py-2.5 pr-4 font-medium">Materia</th>
                            <th className="py-2.5 pr-4 font-medium">Docente titular</th>
                            <th className="py-2.5 font-medium text-right">Estudiantes incompletos</th>
                          </tr>
                        </thead>
                        <tbody>
                          {preparacion.materias_incompletas.map((m) => (
                            <tr key={m.materia_id} style={{ borderBottom: '0.5px solid var(--border)' }}>
                              <td className="py-2.5 pr-4 font-medium" style={{ color: 'var(--jet)' }}>
                                {m.materia_nombre}
                              </td>
                              <td className="py-2.5 pr-4" style={{ color: 'var(--jet-mid)' }}>
                                {m.docente_nombre || 'Sin docente asignado'}
                              </td>
                              <td className="py-2.5 text-right font-semibold tabular-nums" style={{ color: 'var(--red)' }}>
                                {m.alumnos_incompletos}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </TablaScroll>
                  )}
                </Card>
              )}

              {/* Vista previa de estudiantes ordenados según política */}
              <Card>
                <div className="flex items-center justify-between gap-2 mb-3">
                  <div className="flex items-center gap-2">
                    <Users size={18} style={{ color: 'var(--pb)' }} />
                    <h3 className="text-base font-semibold" style={{ color: 'var(--jet)' }}>
                      Estudiantes de la sección ({preparacion.estudiantes_preview.length})
                    </h3>
                  </div>
                </div>
                <TablaScroll>
                  <table className="w-full min-w-[560px] text-sm text-left border-collapse">
                    <thead>
                      <tr style={{ borderBottom: '0.5px solid var(--border-md)', color: 'var(--ash)' }}>
                        <th className="py-2.5 pr-4 font-medium">Estudiante</th>
                        <th className="py-2.5 pr-4 font-medium text-right">Promedio</th>
                        <th className="py-2.5 pr-4 font-medium text-right">Reprobadas</th>
                        <th className="py-2.5 font-medium text-right">Asistencia</th>
                      </tr>
                    </thead>
                    <tbody>
                      {preparacion.estudiantes_preview.map((est) => (
                        <tr key={est.alumno_id} style={{ borderBottom: '0.5px solid var(--border)' }}>
                          <td className="py-2.5 pr-4 font-medium" style={{ color: 'var(--jet)' }}>
                            {est.alumno_nombre}
                          </td>
                          <td className="py-2.5 pr-4 text-right tabular-nums" style={{ color: 'var(--jet)' }}>
                            {est.promedio_original ?? '—'}
                          </td>
                          <td
                            className="py-2.5 pr-4 text-right tabular-nums font-medium"
                            style={{ color: est.materias_reprobadas > 0 ? 'var(--red)' : 'var(--green)' }}
                          >
                            {est.materias_reprobadas}
                          </td>
                          <td className="py-2.5 text-right tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                            {est.asistencia_porcentaje != null ? `${est.asistencia_porcentaje}%` : '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </TablaScroll>
              </Card>
            </>
          )}
        </div>
      )}

      {/* Modal: crear consejo */}
      <Modal
        open={modalCrear}
        onClose={() => setModalCrear(false)}
        titulo="Nuevo Consejo de Evaluación"
        size="md"
        footer={(
          <div className="flex flex-col sm:flex-row justify-end gap-2 w-full">
            <button
              type="button"
              onClick={() => setModalCrear(false)}
              className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium min-h-[44px]"
              style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
            >
              Cancelar
            </button>
            <button
              type="submit"
              form="form-crear-consejo"
              disabled={ejecutandoAccion}
              className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium text-white min-h-[44px] disabled:opacity-50"
              style={{ background: 'var(--pb)' }}
            >
              {ejecutandoAccion ? 'Creando...' : 'Crear consejo'}
            </button>
          </div>
        )}
      >
        <form id="form-crear-consejo" onSubmit={handleCrearConsejo} className="space-y-4">
          <div>
            <label htmlFor="crear-grado" className="block text-xs font-medium mb-1" style={{ color: 'var(--jet)' }}>
              Sección / Grado
            </label>
            <select
              id="crear-grado"
              value={formCrear.grado}
              onChange={(e) => setFormCrear((p) => ({ ...p, grado: e.target.value }))}
              className={INPUT_CLASS}
              style={INPUT_STYLE}
              required
            >
              <option value="">Selecciona una sección</option>
              {secciones.map((s) => (
                <option key={s.id} value={s.id}>{s.nombre}</option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="crear-lapso" className="block text-xs font-medium mb-1" style={{ color: 'var(--jet)' }}>
              Lapso académico
            </label>
            <select
              id="crear-lapso"
              value={formCrear.lapso}
              onChange={(e) => setFormCrear((p) => ({ ...p, lapso: e.target.value }))}
              className={INPUT_CLASS}
              style={INPUT_STYLE}
              required
            >
              <option value="">Selecciona un lapso</option>
              {lapsos.map((l) => (
                <option key={l.id} value={l.id}>{l.nombre} ({l.periodo_escolar})</option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="crear-config" className="block text-xs font-medium mb-1" style={{ color: 'var(--jet)' }}>
              Configuración institucional aplicable
            </label>
            <select
              id="crear-config"
              value={formCrear.configuracion}
              onChange={(e) => setFormCrear((p) => ({ ...p, configuracion: e.target.value }))}
              className={INPUT_CLASS}
              style={INPUT_STYLE}
              required
            >
              {!configuraciones.length && <option value="">Sin configuración activa</option>}
              {configuraciones.map((cfg) => (
                <option key={cfg.id} value={cfg.id}>
                  {cfg.nombre} (v{cfg.version})
                </option>
              ))}
            </select>
          </div>
        </form>
      </Modal>

      {/* Modal: override auditado */}
      <Modal
        open={modalOverride}
        onClose={() => setModalOverride(false)}
        titulo="Preparar con excepción auditada"
        size="md"
        footer={(
          <div className="flex flex-col sm:flex-row justify-end gap-2 w-full">
            <button
              type="button"
              onClick={() => setModalOverride(false)}
              className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium min-h-[44px]"
              style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
            >
              Cancelar
            </button>
            <button
              type="button"
              disabled={ejecutandoAccion || !justificacionOverride.trim()}
              onClick={() => handlePreparar({ override: true, justificacion: justificacionOverride })}
              className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium text-white min-h-[44px] disabled:opacity-50"
              style={{ background: 'var(--red)' }}
            >
              Confirmar excepción
            </button>
          </div>
        )}
      >
        <div className="space-y-3">
          <p className="text-sm" style={{ color: 'var(--jet-mid)' }}>
            Existen requisitos pendientes. Esta excepción quedará registrada permanentemente en la auditoría del consejo.
          </p>
          <label htmlFor="justificacion-override" className="block text-xs font-medium" style={{ color: 'var(--jet)' }}>
            Justificación institucional obligatoria
          </label>
          <textarea
            id="justificacion-override"
            rows={3}
            value={justificacionOverride}
            onChange={(e) => setJustificacionOverride(e.target.value)}
            className="w-full p-3 rounded-lg text-sm bg-white outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
            style={INPUT_STYLE}
            placeholder="Describe el motivo institucional autorizado..."
          />
        </div>
      </Modal>

      {/* Modal F7: Previsualización y confirmación de cierre atómico */}
      <Modal
        open={modalCierre}
        onClose={() => setModalCierre(false)}
        titulo="Previsualizar cierre oficial del consejo"
        size="md"
        footer={(
          <div className="flex flex-col sm:flex-row justify-end gap-2 w-full">
            <button
              type="button"
              onClick={() => setModalCierre(false)}
              className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium min-h-[44px]"
              style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
            >
              Cancelar
            </button>
            <button
              type="button"
              disabled={ejecutandoAccion || !previewCierre?.puede_cerrar}
              onClick={handleConfirmarCierre}
              className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium text-white min-h-[44px] disabled:opacity-50"
              style={{ background: 'var(--jet)' }}
            >
              {ejecutandoAccion ? 'Cerrando...' : 'Confirmar cierre oficial'}
            </button>
          </div>
        )}
      >
        {previewCierre && (
          <div className="space-y-3 text-sm">
            <div className="grid grid-cols-2 gap-3">
              <div className="p-3 rounded-lg" style={{ background: 'var(--bg)' }}>
                <p className="text-xs" style={{ color: 'var(--ash)' }}>Estudiantes revisados</p>
                <p className="text-base font-semibold tabular-nums">
                  {previewCierre.resumen.estudiantes_revisados} / {previewCierre.resumen.total_estudiantes}
                </p>
              </div>
              <div className="p-3 rounded-lg" style={{ background: 'var(--bg)' }}>
                <p className="text-xs" style={{ color: 'var(--ash)' }}>Ajustes aprobados</p>
                <p className="text-base font-semibold tabular-nums">{previewCierre.resumen.ajustes_aprobados}</p>
              </div>
            </div>
            {!previewCierre.puede_cerrar ? (
              <div className="p-3 rounded-lg text-xs" style={{ background: 'var(--red-light)', color: 'var(--red)' }}>
                No se puede cerrar todavía: {previewCierre.resumen.estudiantes_sin_revisar} estudiante(s) sin revisar y{' '}
                {previewCierre.resumen.propuestas_pendientes} propuesta(s) pendiente(s).
              </div>
            ) : (
              <p className="text-xs" style={{ color: 'var(--green)' }}>
                Todos los requisitos de cierre se cumplen. Al confirmar se publicarán los ajustes aprobados y se bloqueará la edición.
              </p>
            )}
          </div>
        )}
      </Modal>

      {/* Modal F7: Reapertura excepcional */}
      <Modal
        open={modalReapertura}
        onClose={() => setModalReapertura(false)}
        titulo="Reapertura excepcional del consejo"
        size="md"
        footer={(
          <div className="flex flex-col sm:flex-row justify-end gap-2 w-full">
            <button
              type="button"
              onClick={() => setModalReapertura(false)}
              className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium min-h-[44px]"
              style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
            >
              Cancelar
            </button>
            <button
              type="button"
              disabled={ejecutandoAccion || !motivoReapertura.trim()}
              onClick={handleConfirmarReapertura}
              className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium text-white min-h-[44px] disabled:opacity-50"
              style={{ background: 'var(--red)' }}
            >
              Confirmar reapertura
            </button>
          </div>
        )}
      >
        <div className="space-y-3">
          <p className="text-sm" style={{ color: 'var(--jet-mid)' }}>
            Esta acción quedará registrada permanentemente en la bitácora de auditoría institucional.
          </p>
          <label htmlFor="motivo-reapertura" className="block text-xs font-medium" style={{ color: 'var(--jet)' }}>
            Motivo de reapertura obligatorio
          </label>
          <textarea
            id="motivo-reapertura"
            rows={3}
            value={motivoReapertura}
            onChange={(e) => setMotivoReapertura(e.target.value)}
            className="w-full p-3 rounded-lg text-sm bg-white outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
            style={INPUT_STYLE}
            placeholder="Indica la resolución o motivo institucional..."
          />
        </div>
      </Modal>

      {/* Modal AUD-08: Crear/versionar configuración institucional */}
      <Modal
        open={modalConfig}
        onClose={() => setModalConfig(false)}
        titulo="Configuración versionada del Consejo"
        size="md"
        footer={(
          <div className="flex flex-col sm:flex-row justify-end gap-2 w-full">
            <button
              type="button"
              onClick={() => setModalConfig(false)}
              className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium min-h-[44px]"
              style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
            >
              Cancelar
            </button>
            <button
              type="submit"
              form="form-config-consejo"
              disabled={ejecutandoAccion}
              className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium text-white min-h-[44px] disabled:opacity-50"
              style={{ background: 'var(--pb)' }}
            >
              Guardar nueva versión
            </button>
          </div>
        )}
      >
        <form id="form-config-consejo" onSubmit={handleCrearConfiguracion} className="space-y-3">
          <div>
            <label htmlFor="cfg-nombre" className="block text-xs font-medium mb-1">Nombre de la política</label>
            <input
              id="cfg-nombre"
              type="text"
              required
              value={formConfig.nombre}
              onChange={(e) => setFormConfig((p) => ({ ...p, nombre: e.target.value }))}
              className={INPUT_CLASS}
              style={INPUT_STYLE}
              placeholder="Ej. Política Consejo 2025-2026"
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <div>
              <label htmlFor="cfg-min" className="block text-xs font-medium mb-1">Escala mín.</label>
              <input id="cfg-min" type="number" step="0.01" required value={formConfig.escala_minima} onChange={(e) => setFormConfig((p) => ({ ...p, escala_minima: e.target.value }))} className={INPUT_CLASS} style={INPUT_STYLE} />
            </div>
            <div>
              <label htmlFor="cfg-max" className="block text-xs font-medium mb-1">Escala máx.</label>
              <input id="cfg-max" type="number" step="0.01" required value={formConfig.escala_maxima} onChange={(e) => setFormConfig((p) => ({ ...p, escala_maxima: e.target.value }))} className={INPUT_CLASS} style={INPUT_STYLE} />
            </div>
            <div>
              <label htmlFor="cfg-umbral" className="block text-xs font-medium mb-1">Umbral aprob.</label>
              <input id="cfg-umbral" type="number" step="0.01" required value={formConfig.umbral_aprobatorio} onChange={(e) => setFormConfig((p) => ({ ...p, umbral_aprobatorio: e.target.value }))} className={INPUT_CLASS} style={INPUT_STYLE} />
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <div>
              <label htmlFor="cfg-max-mat" className="block text-xs font-medium mb-1">Máx. ajuste/materia</label>
              <input id="cfg-max-mat" type="number" step="0.01" required value={formConfig.max_ajuste_por_materia} onChange={(e) => setFormConfig((p) => ({ ...p, max_ajuste_por_materia: e.target.value }))} className={INPUT_CLASS} style={INPUT_STYLE} />
            </div>
            <div>
              <label htmlFor="cfg-max-est" className="block text-xs font-medium mb-1">Máx. ajuste/estudiante</label>
              <input id="cfg-max-est" type="number" step="0.01" required value={formConfig.max_ajuste_por_estudiante} onChange={(e) => setFormConfig((p) => ({ ...p, max_ajuste_por_estudiante: e.target.value }))} className={INPUT_CLASS} style={INPUT_STYLE} />
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <div>
              <label htmlFor="cfg-politica" className="block text-xs font-medium mb-1">Política de aprobación</label>
              <select id="cfg-politica" value={formConfig.politica_aprobacion} onChange={(e) => setFormConfig((p) => ({ ...p, politica_aprobacion: e.target.value }))} className={INPUT_CLASS} style={INPUT_STYLE}>
                <option value="coordinador_o_docente">Acceso total (gestión académica o docente titular)</option>
                <option value="docente_requerido">Docente titular o gestión académica</option>
                <option value="doble_confirmacion">Doble confirmación (dos usuarios autorizados)</option>
              </select>
            </div>
            <div>
              <label htmlFor="cfg-orden" className="block text-xs font-medium mb-1">Orden de discusión</label>
              <select id="cfg-orden" value={formConfig.orden_discusion} onChange={(e) => setFormConfig((p) => ({ ...p, orden_discusion: e.target.value }))} className={INPUT_CLASS} style={INPUT_STYLE}>
                <option value="apellido">Alfabético por apellido</option>
                <option value="promedio_asc">Menor a mayor promedio</option>
                <option value="promedio_desc">Mayor a menor promedio</option>
                <option value="reprobadas_desc">Más materias reprobadas</option>
              </select>
            </div>
          </div>
          <label
            htmlFor="cfg-inicio-incompleto"
            className="flex items-start gap-2.5 p-3 rounded-lg cursor-pointer"
            style={{ background: 'var(--bg)', border: '0.5px solid var(--border-md)' }}
          >
            <input
              id="cfg-inicio-incompleto"
              type="checkbox"
              checked={Boolean(formConfig.permitir_inicio_incompleto)}
              onChange={(e) => setFormConfig((p) => ({ ...p, permitir_inicio_incompleto: e.target.checked }))}
              className="mt-0.5 h-4 w-4 rounded accent-[var(--pb)]"
            />
            <span className="text-xs leading-relaxed" style={{ color: 'var(--jet)' }}>
              <span className="font-semibold block">Permitir preparar consejo con notas faltantes</span>
              <span style={{ color: 'var(--ash)' }}>
                Habilita preparar con excepción auditada para ajustar las materias ya cargadas sin esperar al 100% de las notas.
              </span>
            </span>
          </label>
        </form>
      </Modal>
    </div>
  );
}
