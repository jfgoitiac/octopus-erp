import { useNavigate, useSearchParams } from 'react-router-dom';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import {
  RefreshCw,
  CreditCard,
  FileCheck2,
  Sparkles,
  TrendingUp,
  AlertTriangle,
  Clock,
  ShieldCheck,
  AlertCircle,
} from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  Legend,
} from 'recharts';
import { PageHeader } from '../components/ui/PageHeader';
import { Card } from '../components/ui/Card';
import { AgingCarteraBlock } from '../components/cobranza/AgingCarteraBlock';
import { ColaTrabajoBlock } from '../components/cobranza/ColaTrabajoBlock';
import { useCobranzaDashboard } from '../hooks/useCobranzaDashboard';
import { fmt } from '../utils/format';

const KpiSkeleton = () => (
  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
    {[1, 2, 3, 4].map((i) => (
      <div
        key={i}
        className="rounded-[var(--radius-card)] p-4 animate-pulse"
        style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
      >
        <div className="h-3 w-28 rounded mb-3" style={{ background: 'var(--border-md)' }} />
        <div className="h-7 w-32 rounded mb-2" style={{ background: 'var(--border-md)' }} />
        <div className="h-3 w-40 rounded" style={{ background: 'var(--border)' }} />
      </div>
    ))}
  </div>
);

const KpiCard = ({ titulo, valor, detalle, extra, icon: Icon, iconBg, iconColor, destacado = false }) => (
  <div
    className="rounded-[var(--radius-card)] p-4 flex flex-col justify-between gap-2"
    style={{
      background: 'var(--surface)',
      border: destacado ? '1.5px solid var(--pb)' : '1px solid var(--border)',
    }}
  >
    <div className="flex items-start justify-between gap-2">
      <p className="text-xs font-medium" style={{ color: 'var(--jet-mid)' }}>
        {titulo}
      </p>
      <div
        className="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0"
        style={{ background: iconBg, color: iconColor }}
      >
        <Icon size={16} aria-hidden="true" />
      </div>
    </div>
    <p className="text-2xl font-bold tabular-nums tracking-tight" style={{ color: 'var(--jet)' }}>
      {valor}
    </p>
    {detalle && (
      <p className="text-xs tabular-nums" style={{ color: 'var(--jet-mid)' }}>
        {detalle}
      </p>
    )}
    {extra && (
      <p className="text-[11px] tabular-nums" style={{ color: 'var(--ash)' }}>
        {extra}
      </p>
    )}
  </div>
);

const TendenciaTooltip = ({ active, payload, label }) => {
  if (!active || !payload?.length) return null;
  return (
    <div
      className="rounded-lg px-3 py-2 text-xs shadow-md"
      style={{
        background: 'var(--porcelain)',
        border: '1px solid var(--border-md)',
        color: 'var(--jet)',
      }}
    >
      <p className="font-semibold mb-1">{label}</p>
      {payload.map((p) => (
        <p key={p.dataKey} className="tabular-nums" style={{ color: p.color }}>
          {p.name}: <strong>${fmt(p.value, 2)}</strong>
        </p>
      ))}
    </div>
  );
};

export default function CobranzaDashboard() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const vista = searchParams.get('vista');
  const sedeParam = searchParams.get('sede');
  const esVistaPorVencer = vista === 'por_vencer';

  const {
    sedeActiva,
    sedeId,
    loading,
    refreshing,
    consultadoEn,
    stats,
    errorStats,
    aging,
    loadingAging,
    errorAging,
    tendencia,
    ciActiva,
    ciDashboard,
    bandeja,
    morososFallback,
    loadingCola,
    errorCola,
    recargar,
    recargarAging,
    recargarCola,
    busqueda,
  } = useCobranzaDashboard({ sedeIdOverride: sedeParam || null });

  const periodoFecha =
    stats?.recaudacion_mes?.anio && stats?.recaudacion_mes?.mes
      ? new Date(stats.recaudacion_mes.anio, stats.recaudacion_mes.mes - 1, 1)
      : new Date();
  const periodoTexto = format(periodoFecha, 'MMMM yyyy', { locale: es });
  const horaConsulta = consultadoEn ? format(consultadoEn, 'HH:mm', { locale: es }) : null;

  const descripcionPartes = [
    periodoTexto.charAt(0).toUpperCase() + periodoTexto.slice(1),
    sedeActiva?.nombre ? `Sede: ${sedeActiva.nombre}` : null,
    horaConsulta ? `Consultado ${horaConsulta}` : null,
  ].filter(Boolean);

  // KPI 1: Recaudado vs. Exigible (mes)
  const recMes = stats?.recaudacion_mes ?? {};
  const cobradoMes = Number(recMes.cobrado_devengo_usd ?? recMes.caja_usd ?? stats?.cobrado_hoy_total_usd ?? 0);
  const exigibleMes = Number(recMes.exigible_usd ?? 0);
  const cumplimientoPct = recMes.cumplimiento_pct != null ? Number(recMes.cumplimiento_pct) : null;
  const variacionCajaPct = recMes.variacion_caja_pct != null ? Number(recMes.variacion_caja_pct) : null;

  // KPI 2: Cartera vencida (en mora)
  const cartera = stats?.cartera ?? {};
  const vencidaUsd = Number(cartera.vencida_usd ?? aging?.total_vencido_usd ?? 0);
  const vencidaAlumnos = Number(cartera.vencida_alumnos ?? stats?.morosos ?? aging?.total_vencido_alumnos ?? 0);
  const vencidaCuotas = Number(cartera.vencida_cuotas ?? aging?.total_vencido_cuotas ?? 0);

  // KPI 3: Cartera pendiente (por vencer ≤30d)
  const porVencer30Usd = Number(cartera.por_vencer_30d_usd ?? aging?.por_vencer_30d_usd ?? 0);
  const porVencer5Usd = Number(cartera.por_vencer_5d_usd ?? 0);
  const porVencer5Al = Number(cartera.por_vencer_5d_alumnos ?? 0);

  // KPI 4: Recuperación / Solvencia
  const solventes = Number(stats?.solventes ?? 0);
  const baseCobrable = Number(stats?.base_cobrable ?? (solventes + Number(stats?.morosos ?? 0)));
  const solvenciaPct =
    stats?.porcentaje_solvencia != null
      ? Number(stats.porcentaje_solvencia)
      : baseCobrable > 0
        ? (solventes / baseCobrable) * 100
        : 0;
  const ciAlVencimiento = ciDashboard?.efectividad?.cobrado_al_vencimiento_pct;
  const ciAtribuido = ciDashboard?.recuperado?.atribuido_usd;

  const comprobantesPend = Number(stats?.pendientes_operativos?.comprobantes_por_revisar ?? 0);
  const serieTendencia = Array.isArray(tendencia?.serie) ? tendencia.serie : [];
  const sedeQuery = sedeId ? `?sede=${sedeId}` : '';

  return (
    <div className="min-h-[calc(100dvh-var(--topbar-h))] pb-8">
      <PageHeader
        titulo="Tablero de Cobranza"
        descripcion={descripcionPartes.join(' · ')}
        acciones={
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:flex-wrap">
            <button
              type="button"
              onClick={recargar}
              disabled={loading || refreshing}
              aria-label="Actualizar datos de cobranza"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-2 min-h-[44px] rounded-lg text-sm font-medium cursor-pointer disabled:opacity-50"
              style={{
                background: 'var(--porcelain)',
                border: '1px solid var(--border-md)',
                color: 'var(--jet)',
              }}
            >
              <RefreshCw
                size={14}
                className={refreshing ? 'animate-spin' : ''}
                aria-hidden="true"
              />
              Actualizar
            </button>

            <button
              type="button"
              onClick={() => navigate(`/comprobantes/revision${sedeQuery}`)}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-2 min-h-[44px] rounded-lg text-sm font-medium cursor-pointer"
              style={{
                background: 'var(--porcelain)',
                border: '1px solid var(--border-md)',
                color: 'var(--jet)',
              }}
            >
              <FileCheck2 size={14} aria-hidden="true" />
              Revisar comprobantes
              {comprobantesPend > 0 && (
                <span
                  className="ml-1 px-1.5 py-0.5 rounded-full text-[11px] font-semibold tabular-nums"
                  style={{ background: 'var(--yellow-light)', color: 'var(--amber-ink)' }}
                >
                  {fmt(comprobantesPend)}
                </span>
              )}
            </button>

            {ciActiva && (
              <button
                type="button"
                onClick={() => navigate(`/cobranza/inteligente${sedeQuery}`)}
                className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-2 min-h-[44px] rounded-lg text-sm font-medium cursor-pointer"
                style={{
                  background: 'var(--pb-light)',
                  color: 'var(--pb-mid)',
                }}
              >
                <Sparkles size={14} aria-hidden="true" />
                Cobranza Inteligente
              </button>
            )}

            <button
              type="button"
              onClick={() => navigate(`/cobranza${sedeQuery}`)}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-4 py-2 min-h-[44px] rounded-lg text-sm font-medium cursor-pointer"
              style={{ background: 'var(--pb)', color: '#ffffff' }}
            >
              <CreditCard size={15} aria-hidden="true" />
              Registrar pago
            </button>
          </div>
        }
      >
        {esVistaPorVencer && (
          <div
            className="rounded-xl px-4 py-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 text-sm"
            style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)' }}
          >
            <span>
              Mostrando foco en <strong>cartera próxima a vencer</strong> (próximos 30 días).
            </span>
            <button
              type="button"
              onClick={() => {
                const next = new URLSearchParams(searchParams);
                next.delete('vista');
                setSearchParams(next, { replace: true });
              }}
              className="text-xs font-semibold underline cursor-pointer self-start sm:self-auto"
            >
              Ver tablero completo
            </button>
          </div>
        )}
      </PageHeader>

      <div className="space-y-6">
        {/* 4 KPIs */}
        {loading ? (
          <KpiSkeleton />
        ) : errorStats ? (
          <div
            className="rounded-[var(--radius-card)] p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
            style={{ background: 'var(--red-light)', border: '1px solid var(--border)' }}
            role="alert"
          >
            <div className="flex items-center gap-2 text-sm" style={{ color: 'var(--red)' }}>
              <AlertCircle size={18} aria-hidden="true" />
              <span>No se pudieron cargar los indicadores de cobranza.</span>
            </div>
            <button
              type="button"
              onClick={recargar}
              className="px-4 py-2 min-h-[44px] rounded-lg text-sm font-medium cursor-pointer"
              style={{ background: 'var(--porcelain)', color: 'var(--jet)', border: '1px solid var(--border-md)' }}
            >
              Reintentar
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <KpiCard
              titulo="Recaudado vs. Exigible (mes)"
              valor={`$${fmt(cobradoMes, 2)}`}
              detalle={
                exigibleMes > 0
                  ? `Exigible: $${fmt(exigibleMes, 2)}${cumplimientoPct != null ? ` · ${fmt(cumplimientoPct, 1)}%` : ''}`
                  : `Hoy: $${fmt(stats?.cobrado_hoy_total_usd, 2)} (${fmt(stats?.pagos_hoy_count)} pagos)`
              }
              extra={
                variacionCajaPct != null
                  ? `${variacionCajaPct >= 0 ? '+' : ''}${fmt(variacionCajaPct, 1)}% vs. mes anterior`
                  : null
              }
              icon={TrendingUp}
              iconBg="var(--green-light)"
              iconColor="var(--green)"
            />

            <KpiCard
              titulo="Cartera vencida (en mora)"
              valor={`$${fmt(vencidaUsd, 2)}`}
              detalle={`${fmt(vencidaAlumnos)} alumnos · ${fmt(vencidaCuotas)} cuotas`}
              extra={
                cartera.mora_mayor_30d_usd != null
                  ? `Mora >30d: $${fmt(cartera.mora_mayor_30d_usd, 2)} (${fmt(cartera.mora_mayor_30d_alumnos)} al.)`
                  : null
              }
              icon={AlertTriangle}
              iconBg="var(--red-light)"
              iconColor="var(--red)"
            />

            <KpiCard
              titulo="Cartera pendiente (por vencer ≤30d)"
              valor={`$${fmt(porVencer30Usd, 2)}`}
              detalle={`Próximos 5d: $${fmt(porVencer5Usd, 2)} (${fmt(porVencer5Al)} al.)`}
              extra="Cuotas vigentes aún no vencidas"
              icon={Clock}
              iconBg="var(--pb-light)"
              iconColor="var(--pb-mid)"
              destacado={esVistaPorVencer}
            />

            <KpiCard
              titulo={ciActiva ? 'Solvencia y recuperación' : 'Solvencia de matrícula'}
              valor={`${fmt(solvenciaPct, 1)}%`}
              detalle={`${fmt(solventes)} de ${fmt(baseCobrable)} alumnos solventes`}
              extra={
                ciActiva && (ciAlVencimiento != null || ciAtribuido != null)
                  ? `Al venc.: ${ciAlVencimiento != null ? `${fmt(ciAlVencimiento, 1)}%` : '—'} · Atribuido: $${fmt(ciAtribuido, 2)}`
                  : null
              }
              icon={ShieldCheck}
              iconBg="var(--teal-light)"
              iconColor="var(--teal)"
            />
          </div>
        )}

        {/* Contenido principal: Aging + Tendencia | Cola de trabajo + Buscador */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          <div className="lg:col-span-7 space-y-6">
            <AgingCarteraBlock
              aging={aging}
              loading={loadingAging}
              error={errorAging}
              onReintentar={recargarAging}
              destacarPorVencer={esVistaPorVencer}
            />

            {serieTendencia.length > 0 && (
              <Card
                titulo="Tendencia de recaudación"
                subtitulo={`Últimos ${serieTendencia.length} meses (Exigible vs. Cobrado)`}
              >
                <div className="w-full h-[220px]" aria-label="Gráfico de tendencia de recaudación">
                  <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                    <BarChart data={serieTendencia} margin={{ top: 8, right: 8, left: 0, bottom: 4 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(43,48,58,0.08)" vertical={false} />
                      <XAxis
                        dataKey="etiqueta"
                        tick={{ fontSize: 11, fill: '#41495a' }}
                        axisLine={{ stroke: 'rgba(43,48,58,0.12)' }}
                        tickLine={false}
                      />
                      <YAxis
                        tick={{ fontSize: 11, fill: '#41495a' }}
                        axisLine={false}
                        tickLine={false}
                        tickFormatter={(v) => `$${fmt(v, 0)}`}
                        width={60}
                      />
                      <Tooltip content={<TendenciaTooltip />} />
                      <Legend wrapperStyle={{ fontSize: 12 }} />
                      <Bar dataKey="exigible_usd" name="Exigible" fill="#9a8c98" radius={[4, 4, 0, 0]} maxBarSize={28} />
                      <Bar dataKey="cobrado_devengo_usd" name="Cobrado" fill="#0fa3b1" radius={[4, 4, 0, 0]} maxBarSize={28} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </Card>
            )}
          </div>

          <div className="lg:col-span-5">
            <ColaTrabajoBlock
              pendientesOperativos={stats?.pendientes_operativos}
              ciActiva={ciActiva}
              bandeja={bandeja}
              morososFallback={morososFallback}
              loading={loadingCola}
              error={errorCola}
              onReintentar={recargarCola}
              busqueda={busqueda}
              sedeId={sedeId}
            />
          </div>
        </div>
      </div>
    </div>
  );
}
