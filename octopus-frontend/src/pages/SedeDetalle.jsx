import { useEffect } from 'react';
import { useParams, useNavigate, useSearchParams } from 'react-router-dom';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import {
  Users,
  AlertTriangle,
  DollarSign,
  TrendingUp,
  ArrowLeft,
  RefreshCw,
  GraduationCap,
  AlertCircle,
  CreditCard,
} from 'lucide-react';
import { fmt } from '../utils/format';
import { useSede } from '../context/SedeContext';
import { useSedeDetalle } from '../hooks/useSedeDetalle';
import { PageHeader } from '../components/ui/PageHeader';
import PagosTable from '../components/multisede/PagosTable';
import MorososList from '../components/multisede/MorososList';
import { calcularMetricasSede } from '../api/multisede.service';

// ── Skeleton ──────────────────────────────────────────────────────────────────
const SkeletonCards = () => (
  <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4 mb-6">
    {[1, 2, 3, 4].map((i) => (
      <div
        key={i}
        className="rounded-[var(--radius-card)] p-4 animate-pulse"
        style={{ background: 'var(--porcelain)', border: '1px solid var(--border)' }}
      >
        <div className="h-3 w-20 rounded mb-3" style={{ background: 'var(--border-md)' }} />
        <div className="h-7 w-28 rounded mb-2" style={{ background: 'var(--border-md)' }} />
        <div className="h-3 w-32 rounded" style={{ background: 'var(--border)' }} />
      </div>
    ))}
  </div>
);

// ── MetricCard (sin side-tab borderLeft) ──────────────────────────────────────
const MetricCard = ({ icon: Icon, label, value, detail, color, accent, tooltip }) => (
  <div
    className="rounded-[var(--radius-card)] p-4 flex flex-col justify-between gap-2"
    title={tooltip}
    style={{
      background: 'var(--porcelain)',
      border: '1px solid var(--border)',
    }}
  >
    <div className="flex items-start justify-between gap-2">
      <p className="text-xs font-medium" style={{ color: 'var(--jet-mid)' }}>
        {label}
      </p>
      <div
        className="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0"
        style={{ background: accent, color }}
      >
        <Icon size={16} aria-hidden="true" />
      </div>
    </div>
    <p className="text-xl font-bold tabular-nums tracking-tight" style={{ color: 'var(--jet)' }}>
      {value}
    </p>
    {detail && (
      <p className="text-xs tabular-nums" style={{ color: 'var(--jet-mid)' }}>
        {detail}
      </p>
    )}
  </div>
);

// ── Panel ─────────────────────────────────────────────────────────────────────
const Panel = ({ title, icon: Icon, iconColor, action, children, className = '' }) => (
  <div
    className={`rounded-[var(--radius-card)] p-4 ${className}`}
    style={{ background: 'var(--porcelain)', border: '1px solid var(--border)' }}
  >
    {title && (
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-sm font-semibold flex items-center gap-2" style={{ color: 'var(--jet)' }}>
          {Icon && <Icon size={15} style={{ color: iconColor }} aria-hidden="true" />}
          {title}
        </h2>
        {action}
      </div>
    )}
    {children}
  </div>
);

// ── Estado de error ───────────────────────────────────────────────────────────
const ErrorState = ({ onRetry }) => (
  <div className="flex flex-col items-center justify-center py-16 gap-3">
    <AlertCircle size={32} style={{ color: 'var(--red)' }} aria-hidden="true" />
    <p className="text-sm" style={{ color: 'var(--jet)' }}>
      No se pudieron cargar los datos de la sede
    </p>
    <button
      type="button"
      onClick={onRetry}
      className="px-4 py-2 min-h-[44px] rounded-lg text-sm font-medium cursor-pointer"
      style={{
        background: 'var(--porcelain)',
        border: '1px solid var(--border-md)',
        color: 'var(--jet)',
      }}
    >
      Reintentar
    </button>
  </div>
);

// ── Página ────────────────────────────────────────────────────────────────────
const SedeDetalle = () => {
  const { sedeId } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const sedeCtx = useSede();
  const cambiarSede = sedeCtx?.cambiarSede;

  const mesParam = searchParams.get('mes') ? Number(searchParams.get('mes')) : undefined;
  const anioParam = searchParams.get('anio') ? Number(searchParams.get('anio')) : undefined;

  const {
    loading,
    refreshing,
    error,
    consultadoEn,
    cargar,
    mes,
    anio,
    sede,
    metricas,
    ultimosPagos,
    alumnosPorGrado,
    morosos,
  } = useSedeDetalle(sedeId, { mes: mesParam, anio: anioParam });

  // Sincronizar contexto de sede al abrir el detalle
  useEffect(() => {
    if (sede?.id && cambiarSede) {
      cambiarSede({ id: sede.id, nombre: sede.nombre });
    }
  }, [sede?.id, sede?.nombre, cambiarSede]);

  const sincronizarYNavegar = (rutaBase) => {
    const idEfectivo = sede?.id ?? sedeId;
    if (idEfectivo && cambiarSede) {
      cambiarSede({ id: idEfectivo, nombre: sede?.nombre || `Sede #${idEfectivo}` });
    }
    navigate(idEfectivo ? `${rutaBase}?sede=${idEfectivo}` : rutaBase);
  };

  const m = calcularMetricasSede(metricas);

  const ubicacion = [sede.municipio, sede.estado].filter(Boolean).join(', ');
  const periodoFecha =
    anio && mes ? new Date(anio, mes - 1, 1) : new Date();
  const periodoTexto = format(periodoFecha, 'MMMM yyyy', { locale: es });
  const horaConsulta = consultadoEn ? format(consultadoEn, 'HH:mm', { locale: es }) : null;

  const descripcion = [
    ubicacion || null,
    periodoTexto.charAt(0).toUpperCase() + periodoTexto.slice(1),
    horaConsulta ? `Consultado ${horaConsulta}` : null,
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <div className="min-h-[calc(100dvh-var(--topbar-h))] pb-8 max-w-5xl mx-auto">
      <PageHeader
        titulo={loading ? 'Cargando sede...' : sede.nombre || `Sede #${sedeId}`}
        descripcion={descripcion}
        acciones={
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:flex-wrap">
            <button
              type="button"
              onClick={() => navigate('/multisede')}
              aria-label="Volver a multisede"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-2 min-h-[44px] rounded-lg text-sm font-medium cursor-pointer"
              style={{
                background: 'var(--porcelain)',
                border: '1px solid var(--border-md)',
                color: 'var(--jet)',
              }}
            >
              <ArrowLeft size={14} aria-hidden="true" />
              Volver
            </button>

            <button
              type="button"
              onClick={cargar}
              disabled={loading || refreshing}
              aria-label="Actualizar datos de la sede"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-2 min-h-[44px] rounded-lg text-sm font-medium cursor-pointer disabled:opacity-50"
              style={{
                background: 'var(--porcelain)',
                border: '1px solid var(--border-md)',
                color: 'var(--jet)',
              }}
            >
              <RefreshCw size={14} className={refreshing ? 'animate-spin' : ''} aria-hidden="true" />
              Actualizar
            </button>

            <button
              type="button"
              onClick={() => sincronizarYNavegar('/morosos')}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-2 min-h-[44px] rounded-lg text-sm font-medium cursor-pointer"
              style={{
                background: 'var(--red-light)',
                color: 'var(--red)',
              }}
            >
              <AlertTriangle size={14} aria-hidden="true" />
              Ver morosos
            </button>

            <button
              type="button"
              onClick={() => sincronizarYNavegar('/cobranza/dashboard')}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-4 py-2 min-h-[44px] rounded-lg text-sm font-medium cursor-pointer"
              style={{ background: 'var(--pb)', color: '#ffffff' }}
            >
              <CreditCard size={14} aria-hidden="true" />
              Ver cobranza
            </button>
          </div>
        }
      />

      {/* Error state */}
      {!loading && error && <ErrorState onRetry={cargar} />}

      {!error && (
        <>
          {/* Métricas normalizadas + absolutas */}
          {loading ? (
            <SkeletonCards />
          ) : (
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4 mb-6">
              <MetricCard
                icon={Users}
                label="Alumnos activos"
                value={fmt(m.alumnos)}
                detail={
                  metricas.becados != null
                    ? `Base cobrable: ${fmt(m.baseCobrable)} · Becados: ${fmt(metricas.becados)}`
                    : `Base cobrable: ${fmt(m.baseCobrable)}`
                }
                color="var(--pb-mid)"
                accent="var(--pb-light)"
                tooltip="Total de alumnos con matrícula activa en esta sede"
              />
              <MetricCard
                icon={AlertTriangle}
                label="Morosidad"
                value={`${fmt(m.tasaMorosidad, 1)}%`}
                detail={`${fmt(m.morosos)} alumnos en mora`}
                color="var(--red)"
                accent="var(--red-light)"
                tooltip="Porcentaje de alumnos en mora sobre la base cobrable"
              />
              <MetricCard
                icon={DollarSign}
                label="Deuda USD"
                value={`$${fmt(m.deudaTotal, 2)}`}
                detail={`$${fmt(m.deudaPorAlumno, 2)} / alumno`}
                color="var(--red)"
                accent="var(--red-light)"
                tooltip="Suma total de deuda en dólares y promedio por alumno"
              />
              <MetricCard
                icon={TrendingUp}
                label="Recaudación del mes"
                value={`$${fmt(m.pagosMes, 2)}`}
                detail={
                  `$${fmt(m.recaudPorAlumno, 2)} / alumno` +
                  (m.cumplimiento != null ? ` · ${fmt(m.cumplimiento, 1)}%` : '')
                }
                color="var(--green)"
                accent="var(--green-light)"
                tooltip="Total recaudado en el período y promedio por alumno"
              />
            </div>
          )}

          {/* Grid de secciones */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Últimos pagos */}
            <Panel title="Últimos pagos" className="lg:col-span-2">
              <PagosTable
                pagos={ultimosPagos}
                loading={loading}
                sedeId={sede?.id ?? sedeId}
                onVerCobranza={() => sincronizarYNavegar('/cobranza')}
              />
            </Panel>

            {/* Columna derecha */}
            <div className="flex flex-col gap-4">
              {/* Alumnos por grado */}
              <Panel title="Alumnos por grado" icon={GraduationCap} iconColor="var(--pb-mid)">
                {loading ? (
                  <div className="space-y-2">
                    {[1, 2, 3].map((i) => (
                      <div key={i} className="h-3 rounded animate-pulse" style={{ background: 'var(--border-md)' }} />
                    ))}
                  </div>
                ) : alumnosPorGrado.length === 0 ? (
                  <p className="text-xs" style={{ color: 'var(--jet-mid)' }}>Sin datos</p>
                ) : (
                  <ul className="space-y-1.5">
                    {alumnosPorGrado.map((g) => (
                      <li key={g.grado_seccion} className="flex items-center justify-between">
                        <span
                          className="text-xs truncate"
                          title={g.grado_seccion}
                          style={{ color: 'var(--jet)' }}
                        >
                          {g.grado_seccion}
                        </span>
                        <span
                          className="text-[11px] px-2 py-0.5 rounded-full font-medium ml-2 flex-shrink-0 tabular-nums"
                          style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)' }}
                        >
                          {g.total}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>

              {/* Morosos */}
              <Panel title="Morosos" icon={AlertTriangle} iconColor="var(--red)">
                <MorososList
                  morosos={morosos}
                  loading={loading}
                  sedeId={sede?.id ?? sedeId}
                  onVerMorosos={() => sincronizarYNavegar('/morosos')}
                />
              </Panel>
            </div>
          </div>
        </>
      )}
    </div>
  );
};

export default SedeDetalle;
