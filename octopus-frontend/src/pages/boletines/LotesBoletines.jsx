import { useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { format, isValid, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  ClipboardCheck,
  Eye,
  FileStack,
  FolderOpen,
  Globe,
  History,
  Info,
  Loader2,
  Lock,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Settings,
  ShieldCheck,
  UserCheck,
  UserMinus,
  Users,
} from 'lucide-react';
import { toast } from 'react-toastify';
import { AuthContext } from '../../context/AuthContext';
import { PageHeader } from '../../components/ui/PageHeader';
import { Card } from '../../components/ui/Card';
import { TablaScroll } from '../../components/ui/TablaScroll';
import { PeriodoEscolarSelect } from '../../components/academico/PeriodoEscolarSelect';
import { ModalExclusionEstudiante } from '../../components/boletines/ModalExclusionEstudiante';
import { ModalCicloVidaLote } from '../../components/boletines/ModalCicloVidaLote';
import { HistorialVersionesPanel } from '../../components/boletines/HistorialVersionesPanel';
import { VistaPreviaBoletin } from '../../components/boletines/VistaPreviaBoletin';
import { useContextoAcademico } from '../../hooks/useContextoAcademico';
import { useInstitucionPDF } from '../../hooks/useInstitucionPDF';
import { getGradosSecciones, getLapsos } from '../../api/academico.service';
import { detalleCalificacionFaltante } from '../../utils/calificaciones';
import {
  aprobarLoteBoletin,
  createLoteBoletin,
  getLoteBoletinDatosPdf,
  getLoteBoletinDetalle,
  getLotesBoletin,
  publicarLoteBoletin,
  reabrirLoteBoletin,
  registrarDescargaInternaLote,
  updateLoteBoletinEstudiantes,
} from '../../api/boletines.service';
import { generarLoteBoletinesPDF } from '../../utils/boletinPdf';
import { mostrarCedula } from '../../utils/cedulaEscolar';
import { INPUT_STYLE } from '../../constants/styles';

const PASOS_LOTE = [
  { id: 'estudiantes', label: 'Estudiantes', icon: Users },
  { id: 'checklist', label: 'Validación / Checklist', icon: ClipboardCheck },
  { id: 'preview', label: 'Vista previa y PDF', icon: Eye },
  { id: 'versiones', label: 'Versiones y auditoría', icon: History },
];

const FILTROS_ESTADO = [
  { id: '', label: 'Todos' },
  { id: 'borrador', label: 'Borrador' },
  { id: 'incompleto', label: 'Incompleto' },
  { id: 'listo', label: 'Listo' },
  { id: 'aprobado', label: 'Aprobado' },
  { id: 'publicado', label: 'Publicado' },
  { id: 'reabierto', label: 'Reabierto' },
];

const BADGE_ESTADO = {
  borrador: { label: 'Borrador', bg: '#f1f5f9', color: '#334155', border: '#cbd5e1' },
  incompleto: { label: 'Incompleto', bg: '#fef2f2', color: '#991b1b', border: '#fecaca' },
  listo: { label: 'Listo', bg: '#ecfdf5', color: '#065f46', border: '#a7f3d0' },
  aprobado: { label: 'Aprobado', bg: '#eff6ff', color: '#1e40af', border: '#bfdbfe' },
  publicado: { label: 'Publicado', bg: '#f0fdf4', color: '#166534', border: '#86efac' },
  reabierto: { label: 'Reabierto', bg: '#fffbeb', color: '#92400e', border: '#fde68a' },
};

const extraerMensajeError = (error, fallback) => {
  const data = error?.response?.data;
  if (!data) return fallback;
  if (typeof data.error === 'string' && data.error.trim()) return data.error;
  if (typeof data.detail === 'string' && data.detail.trim()) return data.detail;
  return fallback;
};

const etiquetaGrado = (grado) => {
  if (!grado) return '';
  return (
    grado.nombre ||
    grado.grado_seccion ||
    `${grado.grado || ''} ${grado.seccion || ''}`.trim() ||
    `Grado #${grado.id}`
  );
};

const formatearFecha = (iso) => {
  if (!iso) return '—';
  const parsed = typeof iso === 'string' ? parseISO(iso) : new Date(iso);
  if (!isValid(parsed)) return '—';
  return format(parsed, "dd 'de' MMM yyyy, HH:mm", { locale: es });
};

const nombreEstudianteLote = (est) => {
  if (!est) return 'Sin nombre';
  return (
    est.alumno_nombre ||
    est.nombre_completo ||
    [est.apellido, est.nombre].filter(Boolean).join(', ') ||
    'Sin nombre'
  );
};

const conteosLote = (lote) => {
  if (!lote) return { incluidos: 0, excluidos: 0, total: 0 };
  const lista = Array.isArray(lote.estudiantes) ? lote.estudiantes : null;
  const incluidos =
    lote.incluidos_count ??
    lote.total_incluidos ??
    (lista ? lista.filter((e) => e.incluido).length : 0);
  const excluidos =
    lote.excluidos_count ??
    lote.total_excluidos ??
    (lista ? lista.filter((e) => !e.incluido).length : 0);
  const total = lote.total_estudiantes ?? incluidos + excluidos;
  return { incluidos, excluidos, total };
};

const BadgeEstadoLote = ({ estado }) => {
  const cfg = BADGE_ESTADO[estado] || BADGE_ESTADO.borrador;
  return (
    <span
      className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold"
      style={{ background: cfg.bg, color: cfg.color, border: `1px solid ${cfg.border}` }}
    >
      {cfg.label}
    </span>
  );
};

export default function LotesBoletines() {
  const auth = useContext(AuthContext);
  const user = auth?.user;
  const esDirector =
    (user?.rol || '').toLowerCase().trim() === 'director' || Boolean(user?.is_superuser);

  const { sedeId, periodos, periodoId, setPeriodoId, loadingPeriodos } = useContextoAcademico();
  const institucion = useInstitucionPDF(sedeId);

  // Catálogos de selección
  const [lapsos, setLapsos] = useState([]);
  const [lapsoId, setLapsoId] = useState('');
  const [loadingLapsos, setLoadingLapsos] = useState(false);

  const [grados, setGrados] = useState([]);
  const [gradoId, setGradoId] = useState('');
  const [loadingGrados, setLoadingGrados] = useState(false);

  // Lista de lotes del período
  const [lotes, setLotes] = useState([]);
  const [filtroEstado, setFiltroEstado] = useState('');
  const [loadingLotes, setLoadingLotes] = useState(false);
  const [creandoLote, setCreandoLote] = useState(false);

  // Lote activo seleccionado
  const [loteActivo, setLoteActivo] = useState(null);
  const [loadingDetalle, setLoadingDetalle] = useState(false);
  const [pasoActivo, setPasoActivo] = useState('estudiantes');

  // Ciclo de vida editorial (exclusivo Director) e historial
  const [accionCicloVida, setAccionCicloVida] = useState(null);
  const [procesandoCicloVida, setProcesandoCicloVida] = useState(false);
  const [versionesRefreshKey, setVersionesRefreshKey] = useState(0);

  // Gestión de estudiantes del lote
  const [busquedaEstudiante, setBusquedaEstudiante] = useState('');
  const [actualizandoEstudiantes, setActualizandoEstudiantes] = useState(false);
  const [estudianteAExcluir, setEstudianteAExcluir] = useState(null);

  // Vista previa y PDF
  const [datosPdf, setDatosPdf] = useState(null);
  const [loadingPdf, setLoadingPdf] = useState(false);
  const [errorPdf, setErrorPdf] = useState(null);
  const [descargandoPdf, setDescargandoPdf] = useState(false);

  // Cargar lapsos del período
  useEffect(() => {
    if (!periodoId) {
      setLapsos([]);
      setLapsoId('');
      return undefined;
    }
    const controller = new AbortController();
    setLoadingLapsos(true);
    getLapsos(
      { periodo_id: periodoId, ...(sedeId ? { sede: sedeId } : {}) },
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
          toast.error(extraerMensajeError(error, 'No se pudieron cargar los lapsos.'));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingLapsos(false);
      });
    return () => controller.abort();
  }, [periodoId, sedeId]);

  // Cargar grados-secciones del período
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

  // Cargar lista de lotes existentes del período
  const cargarLotes = useCallback(async (signal) => {
    if (!periodoId) {
      setLotes([]);
      return;
    }
    setLoadingLotes(true);
    try {
      const res = await getLotesBoletin({ periodo_id: periodoId }, signal);
      if (signal?.aborted) return;
      setLotes(res.data?.lotes || []);
    } catch (error) {
      if (error.code !== 'ERR_CANCELED' && !signal?.aborted) {
        setLotes([]);
        toast.error(extraerMensajeError(error, 'No se pudieron cargar los lotes existentes.'));
      }
    } finally {
      if (!signal?.aborted) setLoadingLotes(false);
    }
  }, [periodoId]);

  useEffect(() => {
    const controller = new AbortController();
    setLoteActivo(null);
    setDatosPdf(null);
    setErrorPdf(null);
    cargarLotes(controller.signal);
    return () => controller.abort();
  }, [cargarLotes]);

  // Abrir detalle de un lote
  const abrirLote = useCallback(async (loteId) => {
    if (!loteId) return;
    setLoadingDetalle(true);
    setDatosPdf(null);
    setErrorPdf(null);
    setBusquedaEstudiante('');
    try {
      const res = await getLoteBoletinDetalle(loteId);
      setLoteActivo(res.data || null);
      setPasoActivo('estudiantes');
    } catch (error) {
      toast.error(extraerMensajeError(error, 'No se pudo abrir el detalle del lote.'));
    } finally {
      setLoadingDetalle(false);
    }
  }, []);

  // Crear o abrir lote
  const handleCrearOAbrirLote = async () => {
    if (!periodoId || !gradoId || !lapsoId) {
      toast.error('Selecciona período escolar, lapso y grado-sección.');
      return;
    }
    setCreandoLote(true);
    try {
      const res = await createLoteBoletin({
        periodo_id: Number(periodoId) || periodoId,
        grado_id: Number(gradoId) || gradoId,
        lapso_id: Number(lapsoId) || lapsoId,
        nivel: 'media_general',
      });
      setLoteActivo(res.data || null);
      setDatosPdf(null);
      setErrorPdf(null);
      setPasoActivo('estudiantes');
      toast.success('Lote de boletines creado correctamente.');
      cargarLotes();
    } catch (error) {
      const status = error?.response?.status;
      const data = error?.response?.data;
      if (status === 409 && data?.lote_id) {
        toast.info(data?.error || 'Ya existe un lote para esta sección y lapso. Abriendo lote existente.');
        await abrirLote(data.lote_id);
      } else {
        toast.error(extraerMensajeError(error, 'No se pudo crear el lote de boletines.'));
      }
    } finally {
      setCreandoLote(false);
    }
  };

  // Actualizar inclusión / exclusión de estudiantes
  const aplicarCambiosEstudiantes = async (cambios, mensajeExito) => {
    if (!loteActivo?.id || !cambios.length) return false;
    setActualizandoEstudiantes(true);
    try {
      const res = await updateLoteBoletinEstudiantes(loteActivo.id, cambios);
      setLoteActivo(res.data || null);
      setDatosPdf(null);
      toast.success(mensajeExito);
      cargarLotes();
      return true;
    } catch (error) {
      toast.error(extraerMensajeError(error, 'No se pudieron actualizar los estudiantes del lote.'));
      return false;
    } finally {
      setActualizandoEstudiantes(false);
    }
  };

  const handleConfirmarExclusion = async (motivo) => {
    if (!estudianteAExcluir) return false;
    return aplicarCambiosEstudiantes(
      [
        {
          alumno_id: estudianteAExcluir.alumno_id,
          incluido: false,
          motivo_exclusion: motivo,
        },
      ],
      `${nombreEstudianteLote(estudianteAExcluir)} fue excluido del lote.`,
    );
  };

  const handleReincluirEstudiante = async (est) => {
    await aplicarCambiosEstudiantes(
      [
        {
          alumno_id: est.alumno_id,
          incluido: true,
          motivo_exclusion: '',
        },
      ],
      `${nombreEstudianteLote(est)} fue re-incluido en el lote.`,
    );
  };

  const handleIncluirTodos = async () => {
    const excluidos = (loteActivo?.estudiantes || []).filter((e) => !e.incluido);
    if (!excluidos.length) return;
    await aplicarCambiosEstudiantes(
      excluidos.map((e) => ({
        alumno_id: e.alumno_id,
        incluido: true,
        motivo_exclusion: '',
      })),
      `Se re-incluyeron ${excluidos.length} estudiante(s) en el lote.`,
    );
  };

  // Cargar datos para vista previa y PDF
  const cargarDatosPdf = useCallback(async (loteId, signal) => {
    if (!loteId) return;
    setLoadingPdf(true);
    setErrorPdf(null);
    try {
      const res = await getLoteBoletinDatosPdf(loteId, signal);
      if (signal?.aborted) return;
      setDatosPdf(res.data || null);
      setErrorPdf(null);
    } catch (error) {
      if (error.code !== 'ERR_CANCELED' && !signal?.aborted) {
        const msg = extraerMensajeError(error, 'No se pudieron cargar los datos de vista previa del lote.');
        setDatosPdf(null);
        setErrorPdf(msg);
        toast.error(msg);
      }
    } finally {
      if (!signal?.aborted) setLoadingPdf(false);
    }
  }, []);

  useEffect(() => {
    if (pasoActivo !== 'preview' || !loteActivo?.id || datosPdf || errorPdf) return undefined;
    const controller = new AbortController();
    cargarDatosPdf(loteActivo.id, controller.signal);
    return () => controller.abort();
  }, [pasoActivo, loteActivo?.id, datosPdf, errorPdf, cargarDatosPdf]);

  const handleDescargarPdf = (datos) => {
    if (!datos?.estudiantes?.length) {
      toast.error('No hay estudiantes incluidos para generar el PDF.');
      return;
    }
    setDescargandoPdf(true);
    try {
      generarLoteBoletinesPDF(datos, { descargar: true, institucion });
      if (loteActivo?.id) {
        Promise.resolve(
          registrarDescargaInternaLote(loteActivo.id, {
            version: loteActivo.version_actual || null,
            origen: 'vista_previa',
          }),
        ).catch(() => {});
      }
      toast.success(`PDF generado con ${datos.estudiantes.length} boletín(es).`);
    } catch {
      toast.error('No se pudo generar el archivo PDF del lote.');
    } finally {
      setDescargandoPdf(false);
    }
  };

  // Acciones de ciclo de vida editorial (exclusivo Director)
  const handleConfirmarCicloVida = async (accion, motivo = '') => {
    if (!loteActivo?.id || !esDirector) return false;
    setProcesandoCicloVida(true);
    try {
      let res;
      let mensaje = '';
      if (accion === 'aprobar') {
        res = await aprobarLoteBoletin(loteActivo.id);
        mensaje = 'Lote aprobado y snapshot inmutable generado correctamente.';
      } else if (accion === 'publicar') {
        res = await publicarLoteBoletin(loteActivo.id);
        mensaje = 'Boletines publicados para los representantes.';
      } else if (accion === 'reabrir') {
        res = await reabrirLoteBoletin(loteActivo.id, motivo);
        mensaje = 'Lote reabierto. La publicación para representantes fue suspendida.';
      } else {
        return false;
      }

      const data = res?.data;
      if (data) {
        setLoteActivo((prev) => (Array.isArray(data.estudiantes) ? data : { ...prev, ...data }));
      }
      setDatosPdf(null);
      setVersionesRefreshKey((k) => k + 1);
      toast.success(mensaje);
      cargarLotes();
      return true;
    } catch (error) {
      toast.error(extraerMensajeError(error, 'No se pudo completar la acción sobre el lote.'));
      return false;
    } finally {
      setProcesandoCicloVida(false);
    }
  };

  // Lotes filtrados por estado
  const lotesFiltrados = useMemo(() => {
    if (!filtroEstado) return lotes;
    return lotes.filter((item) => item.estado === filtroEstado);
  }, [lotes, filtroEstado]);

  // Estudiantes filtrados por búsqueda
  const estudiantesFiltrados = useMemo(() => {
    const lista = loteActivo?.estudiantes || [];
    const q = busquedaEstudiante.trim().toLowerCase();
    if (!q) return lista;
    return lista.filter((est) => {
      const nombre = nombreEstudianteLote(est).toLowerCase();
      const cedula = (est.cedula || '').toLowerCase();
      const cedulaEscolar = (est.cedula_escolar || '').toLowerCase();
      return nombre.includes(q) || cedula.includes(q) || cedulaEscolar.includes(q);
    });
  }, [loteActivo?.estudiantes, busquedaEstudiante]);

  const checklist = loteActivo?.checklist || null;
  const faltantesNotas = checklist?.notas?.faltantes || [];
  const faltantesObs = checklist?.observaciones?.faltantes || [];

  const loteCongelado =
    loteActivo?.estado === 'aprobado' || loteActivo?.estado === 'publicado';
  const puedeAprobar =
    loteActivo?.estado === 'listo' ||
    (loteActivo?.estado === 'reabierto' && Boolean(checklist?.listo_para_boletin));
  const puedePublicar = loteActivo?.estado === 'aprobado';
  const puedeReabrir =
    loteActivo?.estado === 'aprobado' || loteActivo?.estado === 'publicado';
  const bloqueadoParaAprobar = Boolean(loteActivo) && !loteCongelado && !puedeAprobar;

  return (
    <div className="animate-fadeIn pb-20 space-y-5">
      <PageHeader
        titulo="Lotes de Boletines — Media General"
        descripcion="Crea lotes por sección y lapso, gestiona exclusiones, valida el checklist y genera el PDF A4 vertical."
        acciones={
          <div className="flex flex-col sm:flex-row gap-2 w-full sm:w-auto">
            <Link
              to="/boletin"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2 min-h-[44px] rounded-lg text-sm font-medium transition-colors"
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--border-md)',
                color: 'var(--jet)',
              }}
            >
              <ArrowLeft size={16} aria-hidden="true" />
              Boletín individual
            </Link>
            <Link
              to="/boletines/configuracion"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2 min-h-[44px] rounded-lg text-sm font-medium transition-colors"
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--border-md)',
                color: 'var(--jet)',
              }}
            >
              <Settings size={16} aria-hidden="true" />
              Configurar boletines
            </Link>
          </div>
        }
      />

      {/* Paso 1: Selección y creación de lote */}
      <Card>
        <div className="flex items-center gap-2 mb-4">
          <FileStack size={18} style={{ color: 'var(--pb)' }} aria-hidden="true" />
          <h2 className="text-sm sm:text-base font-semibold" style={{ color: 'var(--jet)' }}>
            1. Seleccionar sección y crear o abrir lote
          </h2>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 items-end">
          <PeriodoEscolarSelect
            id="lotes-periodo"
            periodos={periodos}
            value={periodoId}
            onChange={setPeriodoId}
            loading={loadingPeriodos}
          />

          <div>
            <label
              htmlFor="lotes-lapso"
              className="mb-1.5 block text-xs font-medium"
              style={{ color: 'var(--jet-mid)' }}
            >
              Lapso
            </label>
            <select
              id="lotes-lapso"
              value={lapsoId}
              onChange={(e) => setLapsoId(e.target.value)}
              disabled={loadingLapsos || !periodoId}
              className="w-full min-h-11 rounded-lg bg-white px-3 py-2 text-sm outline-none disabled:opacity-60 focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={INPUT_STYLE}
            >
              <option value="">
                {loadingLapsos ? 'Cargando lapsos...' : 'Seleccionar lapso...'}
              </option>
              {lapsos.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.nombre}{l.activo ? ' (Activo)' : ''}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="lotes-grado"
              className="mb-1.5 block text-xs font-medium"
              style={{ color: 'var(--jet-mid)' }}
            >
              Grado y sección
            </label>
            <select
              id="lotes-grado"
              value={gradoId}
              onChange={(e) => setGradoId(e.target.value)}
              disabled={loadingGrados || !periodoId}
              className="w-full min-h-11 rounded-lg bg-white px-3 py-2 text-sm outline-none disabled:opacity-60 focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={INPUT_STYLE}
            >
              <option value="">
                {loadingGrados ? 'Cargando secciones...' : 'Seleccionar grado-sección...'}
              </option>
              {grados.map((g) => (
                <option key={g.id} value={g.id}>
                  {etiquetaGrado(g)}
                </option>
              ))}
            </select>
          </div>

          <button
            type="button"
            onClick={handleCrearOAbrirLote}
            disabled={creandoLote || !periodoId || !gradoId || !lapsoId}
            className="w-full min-h-[44px] inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white transition-all disabled:opacity-50"
            style={{ background: 'var(--pb)' }}
          >
            {creandoLote ? (
              <Loader2 size={16} className="animate-spin" aria-hidden="true" />
            ) : (
              <Plus size={16} aria-hidden="true" />
            )}
            {creandoLote ? 'Procesando...' : 'Crear o abrir lote'}
          </button>
        </div>

        {/* Lista de lotes existentes del período */}
        <div className="mt-5 pt-4" style={{ borderTop: '0.5px solid var(--border)' }}>
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between mb-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--ash)' }}>
              Lotes existentes del período ({lotesFiltrados.length}
              {filtroEstado ? ` de ${lotes.length}` : ''})
            </h3>
            <button
              type="button"
              onClick={() => cargarLotes()}
              disabled={loadingLotes}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 text-xs font-medium px-2.5 py-1.5 rounded-lg"
              style={{ color: 'var(--pb)', background: 'var(--surface)' }}
            >
              <RefreshCw size={13} className={loadingLotes ? 'animate-spin' : ''} aria-hidden="true" />
              Actualizar
            </button>
          </div>

          {/* Filtro de estado */}
          {lotes.length > 0 && (
            <div
              role="group"
              aria-label="Filtrar lotes por estado"
              className="flex flex-wrap items-center gap-1.5 mb-3"
            >
              {FILTROS_ESTADO.map((f) => {
                const activo = filtroEstado === f.id;
                const badgeCfg = f.id ? BADGE_ESTADO[f.id] : null;
                return (
                  <button
                    key={f.id || 'todos'}
                    type="button"
                    aria-pressed={activo}
                    onClick={() => setFiltroEstado(f.id)}
                    className="px-3 py-1.5 rounded-full text-xs font-semibold transition-all"
                    style={
                      activo
                        ? {
                            background: 'var(--pb)',
                            color: '#fff',
                            border: '1px solid var(--pb)',
                          }
                        : badgeCfg
                          ? {
                              background: badgeCfg.bg,
                              color: badgeCfg.color,
                              border: `1px solid ${badgeCfg.border}`,
                            }
                          : {
                              background: 'var(--surface)',
                              color: 'var(--jet-mid)',
                              border: '1px solid var(--border)',
                            }
                    }
                  >
                    {f.label}
                  </button>
                );
              })}
            </div>
          )}

          {loadingLotes ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 animate-pulse">
              {[1, 2, 3].map((k) => (
                <div key={k} className="h-20 rounded-xl" style={{ background: 'var(--border)' }} />
              ))}
            </div>
          ) : lotes.length === 0 ? (
            <p className="text-sm py-2" style={{ color: 'var(--ash)' }}>
              Aún no hay lotes creados para este período escolar. Selecciona un lapso y sección para crear el primero.
            </p>
          ) : lotesFiltrados.length === 0 ? (
            <p className="text-sm py-2" style={{ color: 'var(--ash)' }}>
              No hay lotes con el estado seleccionado en este período.
            </p>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {lotesFiltrados.map((item) => {
                const seleccionado = loteActivo?.id === item.id;
                const { incluidos, total } = conteosLote(item);
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => abrirLote(item.id)}
                    className="text-left rounded-xl p-3.5 transition-all outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
                    style={{
                      background: seleccionado ? 'var(--pb-light, #eff6ff)' : '#ffffff',
                      border: seleccionado
                        ? '1.5px solid var(--pb)'
                        : '1px solid var(--border)',
                    }}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="font-semibold text-sm truncate" style={{ color: 'var(--jet)' }}>
                        {item.grado_nombre}
                      </p>
                      <BadgeEstadoLote estado={item.estado} />
                    </div>
                    <p className="text-xs mt-1" style={{ color: 'var(--jet-mid)' }}>
                      {item.lapso_nombre} · {item.periodo_nombre}
                    </p>
                    <div className="mt-2 flex items-center justify-between text-xs" style={{ color: 'var(--ash)' }}>
                      <span>
                        {incluidos} de {total} incluidos
                      </span>
                      <span className="inline-flex items-center gap-1 font-medium" style={{ color: 'var(--pb)' }}>
                        <FolderOpen size={13} aria-hidden="true" />
                        Abrir
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </Card>

      {/* Detalle del lote activo */}
      {loadingDetalle && (
        <Card>
          <div className="space-y-3 animate-pulse" aria-busy="true" aria-label="Cargando detalle del lote">
            <div className="h-6 w-56 rounded" style={{ background: 'var(--border)' }} />
            <div className="h-32 rounded-xl" style={{ background: 'var(--border)' }} />
          </div>
        </Card>
      )}

      {!loadingDetalle && loteActivo && (
        <div className="space-y-4">
          {/* Cabecera resumen del lote activo + selector de pasos + acciones editoriales */}
          <Card>
            <div className="flex flex-col gap-3">
              <div className="flex flex-col gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-base sm:text-lg font-bold" style={{ color: 'var(--jet)' }}>
                      {loteActivo.grado_nombre} — {loteActivo.lapso_nombre}
                    </h2>
                    <BadgeEstadoLote estado={loteActivo.estado} />
                    {Number(loteActivo.version_actual || 0) > 0 && (
                      <span
                        className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-semibold tabular-nums"
                        style={{ background: '#eff6ff', color: '#1e40af', border: '1px solid #bfdbfe' }}
                      >
                        v{loteActivo.version_actual}
                      </span>
                    )}
                  </div>
                  {(() => {
                    const { incluidos, excluidos, total } = conteosLote(loteActivo);
                    return (
                      <p className="text-xs sm:text-sm mt-1" style={{ color: 'var(--ash)' }}>
                        Período {loteActivo.periodo_nombre} ·{' '}
                        <strong>
                          {incluidos} de {total} incluidos
                        </strong>
                        {excluidos > 0 && ` · ${excluidos} excluido(s)`}
                      </p>
                    );
                  })()}
                </div>

                <div
                  role="tablist"
                  aria-label="Pasos del lote de boletines"
                  className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2 w-full"
                >
                  {PASOS_LOTE.map((paso) => {
                    const Icon = paso.icon;
                    const activo = pasoActivo === paso.id;
                    return (
                      <button
                        key={paso.id}
                        type="button"
                        role="tab"
                        aria-selected={activo}
                        onClick={() => setPasoActivo(paso.id)}
                        className="min-h-[44px] inline-flex items-center justify-center gap-2 px-3 py-2 rounded-xl text-xs sm:text-sm font-medium transition-all"
                        style={
                          activo
                            ? { background: 'var(--pb)', color: '#fff' }
                            : {
                                background: '#ffffff',
                                color: 'var(--jet-mid)',
                                border: '1px solid var(--border-md)',
                              }
                        }
                      >
                        <Icon size={15} className="shrink-0" aria-hidden="true" />
                        <span className="truncate">{paso.label}</span>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Barra de acciones editoriales (exclusiva Dirección) */}
              <div
                className="pt-3 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between"
                style={{ borderTop: '0.5px solid var(--border)' }}
              >
                {esDirector ? (
                  <>
                    <div className="text-xs" style={{ color: 'var(--jet-mid)' }}>
                      {bloqueadoParaAprobar ? (
                        <span className="inline-flex items-start gap-1.5" style={{ color: '#991b1b' }}>
                          <AlertCircle size={15} className="shrink-0 mt-0.5" aria-hidden="true" />
                          <span>
                            El lote está incompleto y no puede aprobarse hasta completar calificaciones y observaciones (o autorizar excepciones N/E).
                          </span>
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1.5" style={{ color: 'var(--ash)' }}>
                          <ShieldCheck size={15} aria-hidden="true" />
                          Acciones editoriales de Dirección
                        </span>
                      )}
                    </div>

                    <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-2">
                      {puedeAprobar && (
                        <button
                          type="button"
                          onClick={() => setAccionCicloVida('aprobar')}
                          disabled={procesandoCicloVida}
                          className="w-full sm:w-auto min-h-[44px] inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white transition-all disabled:opacity-50"
                          style={{ background: 'var(--pb)' }}
                        >
                          <ShieldCheck size={16} aria-hidden="true" />
                          Aprobar lote
                        </button>
                      )}

                      {puedePublicar && (
                        <button
                          type="button"
                          onClick={() => setAccionCicloVida('publicar')}
                          disabled={procesandoCicloVida}
                          className="w-full sm:w-auto min-h-[44px] inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white transition-all disabled:opacity-50"
                          style={{ background: '#15803d' }}
                        >
                          <Globe size={16} aria-hidden="true" />
                          Publicar para representantes
                        </button>
                      )}

                      {puedeReabrir && (
                        <button
                          type="button"
                          onClick={() => setAccionCicloVida('reabrir')}
                          disabled={procesandoCicloVida}
                          className="w-full sm:w-auto min-h-[44px] inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors disabled:opacity-50"
                          style={{
                            background: '#fff',
                            border: '1px solid #fecaca',
                            color: '#b91c1c',
                          }}
                        >
                          <RotateCcw size={16} aria-hidden="true" />
                          Reabrir lote
                        </button>
                      )}
                    </div>
                  </>
                ) : (
                  <p
                    className="inline-flex items-center gap-1.5 text-xs"
                    style={{ color: 'var(--ash)' }}
                  >
                    <Info size={14} className="shrink-0" aria-hidden="true" />
                    Aprobación, publicación y reapertura exclusivas de Dirección. Puedes revisar el checklist, previsualizar y descargar PDF internos.
                  </p>
                )}
              </div>
            </div>
          </Card>

          {/* Paso 2: Estudiantes del lote */}
          {pasoActivo === 'estudiantes' && (
            <Card>
              {loteCongelado && (
                <div
                  className="mb-4 rounded-xl p-3.5 flex items-start gap-2.5 text-xs sm:text-sm"
                  style={{
                    background: '#eff6ff',
                    border: '1px solid #bfdbfe',
                    color: '#1e40af',
                  }}
                >
                  <Lock size={17} className="shrink-0 mt-0.5" aria-hidden="true" />
                  <p>
                    Este lote está congelado en estado{' '}
                    <strong>{loteActivo.estado === 'publicado' ? 'Publicado' : 'Aprobado'}</strong>.{' '}
                    Requiere reapertura por Dirección para modificar los estudiantes incluidos.
                  </p>
                </div>
              )}

              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between mb-4">
                <div className="relative flex-1 sm:max-w-md">
                  <label htmlFor="buscar-estudiante-lote" className="sr-only">
                    Buscar estudiante por nombre o cédula
                  </label>
                  <Search
                    size={16}
                    className="absolute left-3 top-1/2 -translate-y-1/2"
                    style={{ color: 'var(--ash)' }}
                    aria-hidden="true"
                  />
                  <input
                    id="buscar-estudiante-lote"
                    type="text"
                    value={busquedaEstudiante}
                    onChange={(e) => setBusquedaEstudiante(e.target.value)}
                    placeholder="Buscar por nombre o cédula..."
                    className="w-full min-h-11 pl-9 pr-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
                    style={INPUT_STYLE}
                  />
                </div>

                {(() => {
                  const { incluidos, excluidos, total } = conteosLote(loteActivo);
                  return (
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-3">
                      <span className="text-xs sm:text-sm font-medium" style={{ color: 'var(--jet-mid)' }}>
                        {incluidos} de {total} incluidos
                      </span>
                      {excluidos > 0 && (
                        <button
                          type="button"
                          onClick={handleIncluirTodos}
                          disabled={actualizandoEstudiantes || loteCongelado}
                          className="w-full sm:w-auto min-h-[44px] inline-flex items-center justify-center gap-2 px-3.5 py-2 rounded-lg text-sm font-medium transition-colors disabled:opacity-50"
                          style={{
                            background: '#ffffff',
                            border: '1px solid var(--border-md)',
                            color: 'var(--pb)',
                          }}
                        >
                          <UserCheck size={16} aria-hidden="true" />
                          Incluir todos
                        </button>
                      )}
                    </div>
                  );
                })()}
              </div>

              <div className="rounded-xl border border-slate-200 overflow-hidden bg-white">
                <TablaScroll>
                  <table className="w-full min-w-[680px] border-collapse text-sm bg-white">
                    <thead>
                      <tr
                        className="bg-slate-50/90"
                        style={{
                          borderBottom: '1px solid #e2e8f0',
                        }}
                      >
                      <th className="px-3 py-2.5 text-left text-xs uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
                        Incluir
                      </th>
                      <th className="px-3 py-2.5 text-left text-xs uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
                        Estudiante
                      </th>
                      <th className="px-3 py-2.5 text-left text-xs uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
                        Cédula
                      </th>
                      <th className="px-3 py-2.5 text-left text-xs uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
                        Estado / Motivo de exclusión
                      </th>
                      <th className="px-3 py-2.5 text-right text-xs uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
                        Acción
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {estudiantesFiltrados.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="px-4 py-8 text-center text-sm" style={{ color: 'var(--ash)' }}>
                          No se encontraron estudiantes con ese criterio de búsqueda.
                        </td>
                      </tr>
                    ) : (
                      estudiantesFiltrados.map((est) => (
                        <tr
                          key={est.alumno_id}
                          style={{
                            borderBottom: '0.5px solid var(--border)',
                            background: est.incluido ? '#fff' : '#fef2f2',
                          }}
                        >
                          <td className="px-3 py-3">
                            <input
                              type="checkbox"
                              checked={Boolean(est.incluido)}
                              disabled={actualizandoEstudiantes || loteCongelado}
                              aria-label={`${est.incluido ? 'Excluir' : 'Incluir'} a ${nombreEstudianteLote(est)}`}
                              onChange={() => {
                                if (loteCongelado) return;
                                if (est.incluido) {
                                  setEstudianteAExcluir(est);
                                } else {
                                  handleReincluirEstudiante(est);
                                }
                              }}
                              className="w-4 h-4 accent-[var(--pb)] cursor-pointer disabled:cursor-not-allowed"
                            />
                          </td>
                          <td className="px-3 py-3 font-medium" style={{ color: 'var(--jet)' }}>
                            {nombreEstudianteLote(est)}
                          </td>
                          <td className="px-3 py-3 text-xs sm:text-sm tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                            {est.cedula || mostrarCedula(est.cedula_escolar, 'N/A')}
                          </td>
                          <td className="px-3 py-3">
                            {est.incluido ? (
                              <span
                                className="inline-flex items-center gap-1 text-xs font-semibold px-2 py-0.5 rounded-full"
                                style={{ background: '#ecfdf5', color: '#065f46' }}
                              >
                                <CheckCircle2 size={12} aria-hidden="true" />
                                Incluido
                              </span>
                            ) : (
                              <div className="space-y-0.5">
                                <span
                                  className="inline-flex items-center gap-1 text-xs font-semibold px-2 py-0.5 rounded-full"
                                  style={{ background: '#fee2e2', color: '#991b1b' }}
                                >
                                  Excluido
                                </span>
                                {est.motivo_exclusion && (
                                  <p className="text-xs" style={{ color: '#7f1d1d' }}>
                                    {est.motivo_exclusion}
                                  </p>
                                )}
                                {(est.excluido_por_nombre || est.excluido_en) && (
                                  <p className="text-[11px]" style={{ color: 'var(--ash)' }}>
                                    {est.excluido_por_nombre ? `Por ${est.excluido_por_nombre}` : ''}
                                    {est.excluido_por_nombre && est.excluido_en ? ' · ' : ''}
                                    {est.excluido_en ? formatearFecha(est.excluido_en) : ''}
                                  </p>
                                )}
                              </div>
                            )}
                          </td>
                          <td className="px-3 py-3 text-right">
                            {est.incluido ? (
                              <button
                                type="button"
                                onClick={() => setEstudianteAExcluir(est)}
                                disabled={actualizandoEstudiantes || loteCongelado}
                                className="min-h-[38px] inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors disabled:opacity-50"
                                style={{
                                  background: '#fff',
                                  border: '1px solid #fecaca',
                                  color: '#b91c1c',
                                }}
                              >
                                <UserMinus size={14} aria-hidden="true" />
                                Excluir
                              </button>
                            ) : (
                              <button
                                type="button"
                                onClick={() => handleReincluirEstudiante(est)}
                                disabled={actualizandoEstudiantes || loteCongelado}
                                className="min-h-[38px] inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors disabled:opacity-50"
                                style={{
                                  background: '#fff',
                                  border: '1px solid #a7f3d0',
                                  color: '#047857',
                                }}
                              >
                                <UserCheck size={14} aria-hidden="true" />
                                Re-incluir
                              </button>
                            )}
                          </td>
                        </tr>
                      ))
                    )}
                    </tbody>
                  </table>
                </TablaScroll>
              </div>
            </Card>
          )}

          {/* Paso 3: Validación / Checklist */}
          {pasoActivo === 'checklist' && !checklist && (
            <Card>
              <div className="py-10 text-center space-y-3">
                <ClipboardCheck size={36} className="mx-auto opacity-40" style={{ color: 'var(--ash)' }} aria-hidden="true" />
                <p className="text-sm font-medium" style={{ color: 'var(--jet)' }}>
                  No hay información de validación disponible para este lote.
                </p>
                <p className="text-xs" style={{ color: 'var(--ash)' }}>
                  Recarga el detalle del lote para calcular el estado de calificaciones y observaciones.
                </p>
                <button
                  type="button"
                  onClick={() => abrirLote(loteActivo.id)}
                  className="min-h-[44px] inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white"
                  style={{ background: 'var(--pb)' }}
                >
                  <RefreshCw size={15} aria-hidden="true" />
                  Recargar checklist
                </button>
              </div>
            </Card>
          )}

          {pasoActivo === 'checklist' && checklist && (
            <div className="space-y-4">
              {/* Banner de estado global del checklist */}
              <div
                className="rounded-xl p-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"
                style={
                  checklist.listo_para_boletin
                    ? { background: '#ecfdf5', border: '1px solid #a7f3d0', color: '#065f46' }
                    : { background: '#fef2f2', border: '1px solid #fecaca', color: '#991b1b' }
                }
              >
                <div className="flex items-start gap-2.5">
                  {checklist.listo_para_boletin ? (
                    <CheckCircle2 size={20} className="shrink-0 mt-0.5" aria-hidden="true" />
                  ) : (
                    <AlertCircle size={20} className="shrink-0 mt-0.5" aria-hidden="true" />
                  )}
                  <div>
                    <p className="font-semibold text-sm">
                      {checklist.listo_para_boletin
                        ? 'Lote Listo para aprobación y emisión oficial'
                        : 'Lote Incompleto — bloqueado para aprobación'}
                    </p>
                    <p className="text-xs mt-0.5 opacity-90">
                      {checklist.listo_para_boletin
                        ? 'Todas las calificaciones y observaciones requeridas están completas o cuentan con excepción N/E.'
                        : 'Faltan calificaciones u observaciones por completar. Puedes autorizar excepciones N/E desde Configuración.'}
                    </p>
                  </div>
                </div>
                <Link
                  to={`/boletines/configuracion?tab=excepciones&grado_id=${loteActivo.grado_id}&lapso_id=${loteActivo.lapso_id}`}
                  className="w-full sm:w-auto min-h-[44px] inline-flex items-center justify-center gap-2 px-3.5 py-2 rounded-lg text-xs sm:text-sm font-medium shrink-0"
                  style={{
                    background: '#fff',
                    border: '1px solid var(--border-md)',
                    color: 'var(--jet)',
                  }}
                >
                  <Settings size={15} aria-hidden="true" />
                  Autorizar N/E en Configuración
                </Link>
              </div>

              {/* Tarjetas resumen */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                <Card>
                  <p className="text-xs uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
                    Calificaciones
                  </p>
                  <p className="text-2xl font-bold mt-1 tabular-nums" style={{ color: 'var(--pb)' }}>
                    {checklist.notas?.completas ?? 0} / {checklist.notas?.total_esperadas ?? checklist.notas?.total_requeridas ?? 0}
                  </p>
                  <p className="text-xs mt-1" style={{ color: 'var(--jet-mid)' }}>
                    Faltantes: <strong>{checklist.notas?.faltantes_count ?? 0}</strong>
                  </p>
                </Card>

                <Card>
                  <p className="text-xs uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
                    Excepciones N/E
                  </p>
                  <p className="text-2xl font-bold mt-1 tabular-nums" style={{ color: '#b45309' }}>
                    {checklist.notas?.con_excepcion_ne ?? checklist.excepciones_ne_activas ?? checklist.excepciones_activas_count ?? 0}
                  </p>
                  <p className="text-xs mt-1" style={{ color: 'var(--jet-mid)' }}>
                    Activas en el lote: <strong>{checklist.excepciones_ne_activas ?? checklist.excepciones_activas_count ?? 0}</strong>
                  </p>
                </Card>

                <Card>
                  <p className="text-xs uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
                    Observaciones del guía
                  </p>
                  <p className="text-2xl font-bold mt-1 tabular-nums" style={{ color: 'var(--pb)' }}>
                    {checklist.observaciones?.listas ?? 0} / {checklist.observaciones?.total_estudiantes ?? 0}
                  </p>
                  <p className="text-xs mt-1" style={{ color: 'var(--jet-mid)' }}>
                    En borrador: <strong>{checklist.observaciones?.en_borrador ?? 0}</strong> · Faltantes:{' '}
                    <strong>{checklist.observaciones?.faltantes_count ?? 0}</strong>
                  </p>
                </Card>
              </div>

              {/* Lista de faltantes */}
              {faltantesNotas.length > 0 && (
                <Card>
                  <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between mb-3">
                    <h3 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>
                      Calificaciones faltantes ({faltantesNotas.length})
                    </h3>
                    <Link
                      to={`/boletines/configuracion?tab=excepciones&grado_id=${loteActivo.grado_id}&lapso_id=${loteActivo.lapso_id}`}
                      className="text-xs font-medium underline"
                      style={{ color: 'var(--pb)' }}
                    >
                      Ir a Excepciones N/E
                    </Link>
                  </div>
                  <TablaScroll>
                    <table className="w-full min-w-[520px] border-collapse text-sm">
                      <thead>
                        <tr style={{ background: 'var(--surface)', borderBottom: '1px solid var(--border-md)' }}>
                          <th className="px-3 py-2 text-left text-xs uppercase font-semibold" style={{ color: 'var(--ash)' }}>
                            Estudiante
                          </th>
                          <th className="px-3 py-2 text-left text-xs uppercase font-semibold" style={{ color: 'var(--ash)' }}>
                            Materia
                          </th>
                          <th className="px-3 py-2 text-left text-xs uppercase font-semibold" style={{ color: 'var(--ash)' }}>
                            Detalle
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {faltantesNotas.map((f, idx) => (
                          <tr
                            key={`${f.alumno_id}-${f.materia_id}-${idx}`}
                            style={{ borderBottom: '0.5px solid var(--border)' }}
                          >
                            <td className="px-3 py-2.5 font-medium" style={{ color: 'var(--jet)' }}>
                              {f.alumno_nombre}
                            </td>
                            <td className="px-3 py-2.5" style={{ color: 'var(--jet-mid)' }}>
                              {f.materia_nombre}
                            </td>
                            <td className="px-3 py-2.5 text-xs" style={{ color: '#991b1b' }}>
                              {detalleCalificacionFaltante(f)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </TablaScroll>
                </Card>
              )}

              {faltantesObs.length > 0 && (
                <Card>
                  <h3 className="text-sm font-semibold mb-3" style={{ color: 'var(--jet)' }}>
                    Observaciones pendientes ({faltantesObs.length})
                  </h3>
                  <ul className="space-y-1.5 text-sm">
                    {faltantesObs.map((f, idx) => (
                      <li
                        key={`${f.alumno_id ?? idx}`}
                        className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg"
                        style={{ background: 'var(--surface)', border: '0.5px solid var(--border)' }}
                      >
                        <span className="font-medium" style={{ color: 'var(--jet)' }}>
                          {f.alumno_nombre}
                        </span>
                        <span className="text-xs" style={{ color: '#92400e' }}>
                          {f.estado || 'Pendiente'}
                        </span>
                      </li>
                    ))}
                  </ul>
                </Card>
              )}
            </div>
          )}

          {/* Paso 4: Vista previa y PDF */}
          {pasoActivo === 'preview' && (
            <VistaPreviaBoletin
              datosPdf={datosPdf}
              institucion={institucion}
              loading={loadingPdf}
              error={errorPdf}
              onReintentar={() => {
                setErrorPdf(null);
                cargarDatosPdf(loteActivo.id);
              }}
              onDescargarPdf={handleDescargarPdf}
              descargando={descargandoPdf}
            />
          )}

          {/* Paso 5: Versiones y auditoría */}
          {pasoActivo === 'versiones' && (
            <HistorialVersionesPanel
              loteId={loteActivo.id}
              refreshKey={versionesRefreshKey}
              institucion={institucion}
            />
          )}
        </div>
      )}

      {/* Modal de exclusión */}
      <ModalExclusionEstudiante
        open={Boolean(estudianteAExcluir)}
        onClose={() => setEstudianteAExcluir(null)}
        estudiante={estudianteAExcluir}
        loading={actualizandoEstudiantes}
        onConfirmar={handleConfirmarExclusion}
      />

      {/* Modal de ciclo de vida editorial (exclusivo Director) */}
      <ModalCicloVidaLote
        open={Boolean(accionCicloVida)}
        onClose={() => setAccionCicloVida(null)}
        accion={accionCicloVida}
        lote={loteActivo}
        loading={procesandoCicloVida}
        onConfirmar={handleConfirmarCicloVida}
      />
    </div>
  );
}
