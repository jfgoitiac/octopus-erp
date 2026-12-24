import { AlertTriangle, CheckCircle2, RefreshCw } from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  Cell,
  CartesianGrid,
} from 'recharts';
import { Card } from '../ui/Card';
import { TablaScroll } from '../ui/TablaScroll';
import { fmt } from '../../utils/format';

const BUCKET_META = {
  por_vencer_5d: { label: 'Por vencer (≤5d)', color: '#0fa3b1' },
  '1_15_dias':   { label: '1–15 días',        color: '#d97706' },
  '16_30_dias':  { label: '16–30 días',       color: '#c2410c' },
  '31_60_dias':  { label: '31–60 días',       color: '#b91c1c' },
  mas_60_dias:   { label: '+60 días',         color: '#9e2b25' },
};

const ORDEN_CLAVES = [
  'por_vencer_5d',
  '1_15_dias',
  '16_30_dias',
  '31_60_dias',
  'mas_60_dias',
];

const SkeletonAging = () => (
  <div className="space-y-4 animate-pulse" aria-label="Cargando antigüedad de cartera">
    <div className="h-[200px] w-full rounded-xl" style={{ background: 'var(--border)' }} />
    <div className="space-y-2">
      {[1, 2, 3, 4, 5].map((i) => (
        <div key={i} className="h-8 w-full rounded-lg" style={{ background: 'var(--border)' }} />
      ))}
    </div>
  </div>
);

const CustomTooltip = ({ active, payload }) => {
  if (!active || !payload?.length) return null;
  const item = payload[0]?.payload;
  if (!item) return null;

  return (
    <div
      className="rounded-lg px-3 py-2 text-xs shadow-md"
      style={{
        background: 'var(--porcelain)',
        border: '1px solid var(--border-md)',
        color: 'var(--jet)',
      }}
    >
      <p className="font-semibold mb-1">{item.etiqueta}</p>
      <p className="tabular-nums">Monto: <strong>${fmt(item.saldo_usd, 2)}</strong></p>
      <p className="tabular-nums" style={{ color: 'var(--ash)' }}>
        {fmt(item.alumnos)} alumnos · {fmt(item.cuotas)} cuotas ({fmt(item.pct_cartera, 1)}%)
      </p>
    </div>
  );
};

export function AgingCarteraBlock({
  aging,
  loading,
  error,
  onReintentar,
  destacarPorVencer = false,
}) {
  const bucketsRaw = Array.isArray(aging?.buckets) ? aging.buckets : [];
  const bucketsByClave = new Map(bucketsRaw.map((b) => [b.clave, b]));

  const buckets = (bucketsRaw.length > 0
    ? ORDEN_CLAVES.map((clave) => {
        const b = bucketsByClave.get(clave);
        const meta = BUCKET_META[clave] ?? { label: clave, color: '#0fa3b1' };
        return {
          clave,
          etiqueta: b?.etiqueta || meta.label,
          cuotas: Number(b?.cuotas ?? 0),
          alumnos: Number(b?.alumnos ?? 0),
          saldo_usd: Number(b?.saldo_usd ?? 0),
          pct_cartera: Number(b?.pct_cartera ?? 0),
          color: meta.color,
        };
      })
    : []
  );

  const totalVencido = Number(aging?.total_vencido_usd ?? 0);
  const totalPorVencer = Number(aging?.por_vencer_30d_usd ?? 0);
  const sumaBuckets = buckets.reduce((acc, b) => acc + b.saldo_usd, 0);
  const sinCartera = !loading && !error && totalVencido === 0 && totalPorVencer === 0 && sumaBuckets === 0;

  const subtitulo = !loading && !error && aging
    ? `Vencido: $${fmt(totalVencido, 2)} (${fmt(aging.total_vencido_alumnos)} alumnos · ${fmt(aging.total_vencido_cuotas)} cuotas)`
    : 'Distribución por tramo de vencimiento y mora';

  const accion = destacarPorVencer ? (
    <span
      className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-medium"
      style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)' }}
    >
      Foco: Próximos vencimientos
    </span>
  ) : null;

  return (
    <Card titulo="Antigüedad de cartera (Aging)" subtitulo={subtitulo} accion={accion}>
      {loading ? (
        <SkeletonAging />
      ) : error ? (
        <div
          className="rounded-xl p-6 text-center flex flex-col items-center gap-3"
          style={{ background: 'var(--bg)', border: '1px solid var(--border)' }}
        >
          <AlertTriangle size={24} style={{ color: 'var(--red)' }} aria-hidden="true" />
          <p className="text-sm" style={{ color: 'var(--jet)' }}>
            No se pudo cargar la antigüedad de cartera.
          </p>
          <button
            type="button"
            onClick={onReintentar}
            className="inline-flex items-center gap-1.5 px-4 py-2 min-h-[44px] rounded-lg text-sm font-medium cursor-pointer"
            style={{
              background: 'var(--porcelain)',
              border: '1px solid var(--border-md)',
              color: 'var(--jet)',
            }}
          >
            <RefreshCw size={14} aria-hidden="true" />
            Reintentar
          </button>
        </div>
      ) : sinCartera ? (
        <div
          className="rounded-xl p-8 text-center flex flex-col items-center gap-2"
          style={{ background: 'var(--green-light)' }}
        >
          <CheckCircle2 size={28} style={{ color: 'var(--green)' }} aria-hidden="true" />
          <p className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>
            Sin cartera vencida
          </p>
          <p className="text-xs" style={{ color: 'var(--jet-mid)' }}>
            No hay cuotas vencidas ni próximas a vencer en los próximos 30 días.
          </p>
        </div>
      ) : (
        <div className="space-y-5">
          {/* Gráfico de barras por tramo */}
          <div className="w-full h-[220px]" aria-label="Gráfico de antigüedad de cartera">
            <ResponsiveContainer width="100%" height="100%" minWidth={0}>
              <BarChart data={buckets} margin={{ top: 8, right: 8, left: 0, bottom: 4 }}>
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
                <Tooltip content={<CustomTooltip />} />
                <Bar dataKey="saldo_usd" radius={[6, 6, 0, 0]} maxBarSize={48}>
                  {buckets.map((entry) => (
                    <Cell
                      key={entry.clave}
                      fill={entry.color}
                      fillOpacity={destacarPorVencer && entry.clave !== 'por_vencer_5d' ? 0.55 : 1}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>

          {/* Tabla detallada */}
          <TablaScroll>
            <table className="w-full min-w-[520px] text-left border-collapse text-sm">
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border-md)' }}>
                  <th className="py-2.5 pr-3 text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--jet-mid)' }}>
                    Tramo
                  </th>
                  <th className="py-2.5 px-3 text-xs font-semibold uppercase tracking-wider text-right" style={{ color: 'var(--jet-mid)' }}>
                    Monto USD
                  </th>
                  <th className="py-2.5 px-3 text-xs font-semibold uppercase tracking-wider text-right" style={{ color: 'var(--jet-mid)' }}>
                    Alumnos
                  </th>
                  <th className="py-2.5 px-3 text-xs font-semibold uppercase tracking-wider text-right" style={{ color: 'var(--jet-mid)' }}>
                    Cuotas
                  </th>
                  <th className="py-2.5 pl-3 text-xs font-semibold uppercase tracking-wider text-right" style={{ color: 'var(--jet-mid)' }}>
                    % Cartera
                  </th>
                </tr>
              </thead>
              <tbody>
                {buckets.map((b) => {
                  const destacado = destacarPorVencer && b.clave === 'por_vencer_5d';
                  return (
                    <tr
                      key={b.clave}
                      style={{
                        borderBottom: '1px solid var(--border)',
                        background: destacado ? 'var(--pb-light)' : 'transparent',
                      }}
                    >
                      <td className="py-2.5 pr-3 font-medium" style={{ color: 'var(--jet)' }}>
                        <span className="inline-flex items-center gap-2">
                          <span
                            className="w-2.5 h-2.5 rounded-full flex-shrink-0"
                            style={{ background: b.color }}
                            aria-hidden="true"
                          />
                          {b.etiqueta}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-right font-semibold tabular-nums" style={{ color: 'var(--jet)' }}>
                        ${fmt(b.saldo_usd, 2)}
                      </td>
                      <td className="py-2.5 px-3 text-right tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                        {fmt(b.alumnos)}
                      </td>
                      <td className="py-2.5 px-3 text-right tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                        {fmt(b.cuotas)}
                      </td>
                      <td className="py-2.5 pl-3 text-right tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                        {fmt(b.pct_cartera, 1)}%
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </TablaScroll>
        </div>
      )}
    </Card>
  );
}

export default AgingCarteraBlock;
