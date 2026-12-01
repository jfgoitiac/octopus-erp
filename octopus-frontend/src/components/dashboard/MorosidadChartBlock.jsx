import { useContext, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
    ResponsiveContainer, AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ReferenceLine,
} from 'recharts';
import {
    TrendingDown, TrendingUp, Minus, AlertTriangle, RefreshCw, ArrowRight,
} from 'lucide-react';
import { AuthContext } from '../../context/AuthContext';
import { ROLE_GROUPS } from '../../constants/roles';
import { useDashboardMorosidad } from '../../hooks/useDashboardMorosidad';
import { fmt } from '../../utils/format';
import { Card } from '../ui/Card';

const GRANULARIDADES = [
    { id: 'dia', label: 'Por día' },
    { id: 'semana', label: 'Por semana' },
    { id: 'mes', label: 'Por mes' },
];

const RANGOS_DIA = [
    { id: '15', label: 'Últimos 15 días', dias: 15 },
    { id: '30', label: 'Últimos 30 días', dias: 30 },
    { id: '60', label: 'Últimos 60 días', dias: 60 },
    { id: 'mes_actual', label: 'Mes en curso', mesActual: true },
];

const RANGOS_SEMANA = [
    { id: '8', label: '8 semanas', semanas: 8 },
    { id: '12', label: '12 semanas', semanas: 12 },
    { id: '20', label: '20 semanas', semanas: 20 },
];

const SelectStyle = {
    background: 'var(--bg)',
    border: '0.5px solid var(--border-md)',
    borderRadius: '8px',
    color: 'var(--jet)',
    fontSize: '12px',
    padding: '6px 10px',
    outline: 'none',
};

const colorMorosidad = (pct) => {
    if (pct < 15) return '#16a34a';
    if (pct < 30) return '#d97706';
    return '#dc2626';
};

const MorosidadSkeleton = () => (
    <Card titulo="Índice de morosidad" className="anim-scale-in">
        <div className="space-y-4 animate-pulse">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                {[0, 1, 2].map((i) => (
                    <div
                        key={i}
                        className="h-16 rounded-xl"
                        style={{ background: 'var(--bg)', border: '0.5px solid var(--border)' }}
                    />
                ))}
            </div>
            <div className="h-64 w-full rounded-xl" style={{ background: 'var(--bg)' }} />
        </div>
    </Card>
);

const TooltipMorosidad = ({ active, payload, modo }) => {
    if (!active || !payload?.length) return null;
    const p = payload[0].payload;
    return (
        <div
            className="rounded-lg px-3 py-2.5 text-xs space-y-1"
            style={{ background: 'var(--jet)', color: '#fff', boxShadow: '0 8px 24px rgba(0,0,0,0.18)' }}
        >
            <p className="font-semibold">{p.etiqueta}</p>
            <p className="tabular-nums">
                Índice de morosidad: <strong>{p.indice_morosidad_pct.toFixed(1)}%</strong>
            </p>
            <p className="tabular-nums opacity-90">
                En mora: {fmt(p.en_mora)} de {fmt(p.total)} ({fmt(p.al_dia)} al día)
            </p>
            <p className="tabular-nums opacity-90">
                Monto vencido: <strong>${fmt(p.monto_vencido_usd, 2)}</strong>
                {modo === 'usd' && p.monto_facturado_usd > 0
                    ? ` / $${fmt(p.monto_facturado_usd, 2)}`
                    : ''}
            </p>
        </div>
    );
};

const MorosidadChartBlock = () => {
    const { user } = useContext(AuthContext);
    const rol = (user?.rol || '').toLowerCase().trim();
    const visible = ROLE_GROUPS.SOLVENCIA_DASHBOARD.includes(rol);
    const navigate = useNavigate();

    const [granularidad, setGranularidad] = useState('mes');
    const [rangoDia, setRangoDia] = useState('30');
    const [rangoSemana, setRangoSemana] = useState('12');
    const [modoMetrica, setModoMetrica] = useState('pct'); // 'pct' | 'usd'

    const hoy = useMemo(() => new Date(), []);

    const queryParams = useMemo(() => {
        if (granularidad === 'dia') {
            if (rangoDia === 'mes_actual') {
                return {
                    granularidad: 'dia',
                    mes: hoy.getMonth() + 1,
                    anio: hoy.getFullYear(),
                    enabled: visible,
                };
            }
            const cfg = RANGOS_DIA.find((r) => r.id === rangoDia);
            return { granularidad: 'dia', dias: cfg?.dias ?? 30, enabled: visible };
        }
        if (granularidad === 'semana') {
            const cfg = RANGOS_SEMANA.find((r) => r.id === rangoSemana);
            return { granularidad: 'semana', semanas: cfg?.semanas ?? 12, enabled: visible };
        }
        return { granularidad: 'mes', enabled: visible };
    }, [granularidad, rangoDia, rangoSemana, hoy, visible]);

    const {
        serie,
        indiceActualPct,
        variacionPp,
        enMoraActual,
        totalActual,
        montoVencidoActualUsd,
        periodoEscolar,
        loading,
        error,
        retry,
    } = useDashboardMorosidad(queryParams);

    if (!visible) return null;
    if (loading && serie.length === 0) return <MorosidadSkeleton />;

    if (error) {
        return (
            <Card titulo="Índice de morosidad" className="anim-scale-in card-lift">
                <div className="flex flex-col items-center gap-3 py-8">
                    <AlertTriangle size={24} style={{ color: '#dc2626' }} />
                    <p className="text-sm text-center" style={{ color: 'var(--ash)' }}>
                        No se pudo cargar la evolución del índice de morosidad.
                    </p>
                    <button
                        type="button"
                        onClick={retry}
                        className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-medium min-h-[40px]"
                        style={{ background: 'var(--pb)', color: '#fff' }}
                    >
                        <RefreshCw size={13} />
                        Reintentar
                    </button>
                </div>
            </Card>
        );
    }

    const colorActual = colorMorosidad(indiceActualPct);
    const strokeColor = modoMetrica === 'pct' ? colorActual : '#4f6ef7';
    const dataKey = modoMetrica === 'pct' ? 'indice_morosidad_pct' : 'monto_vencido_usd';

    const renderVariacion = () => {
        if (variacionPp === null || variacionPp === undefined) return null;
        if (variacionPp === 0) {
            return (
                <span className="inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-full"
                    style={{ background: 'var(--border)', color: 'var(--ash)' }}>
                    <Minus size={11} /> Sin cambio
                </span>
            );
        }
        // En morosidad, bajar es positivo (verde) y subir es negativo (rojo)
        const mejoro = variacionPp < 0;
        const Icon = mejoro ? TrendingDown : TrendingUp;
        return (
            <span
                className="inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-full tabular-nums"
                style={{
                    background: mejoro ? '#dcfce7' : 'var(--red-light)',
                    color: mejoro ? '#166534' : '#dc2626',
                }}
            >
                <Icon size={11} />
                {variacionPp > 0 ? '+' : ''}{variacionPp.toFixed(1)} pp
            </span>
        );
    };

    const subtitulo = granularidad === 'mes' && periodoEscolar
        ? `Período ${periodoEscolar} · Evolución mensual`
        : granularidad === 'semana'
            ? `Cortes semanales (${RANGOS_SEMANA.find((r) => r.id === rangoSemana)?.label ?? ''})`
            : `Evolución diaria (${RANGOS_DIA.find((r) => r.id === rangoDia)?.label ?? ''})`;

    return (
        <Card
            className="anim-scale-in card-lift"
            titulo="Índice de morosidad"
            subtitulo={subtitulo}
            accion={
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                    {/* Selector de granularidad: Día / Semana / Mes */}
                    <div
                        role="group"
                        aria-label="Granularidad del índice de morosidad"
                        className="inline-flex rounded-lg p-0.5 w-full sm:w-auto"
                        style={{ background: 'var(--bg)', border: '0.5px solid var(--border-md)' }}
                    >
                        {GRANULARIDADES.map((g) => {
                            const selected = granularidad === g.id;
                            return (
                                <button
                                    key={g.id}
                                    type="button"
                                    onClick={() => setGranularidad(g.id)}
                                    aria-pressed={selected}
                                    className="flex-1 sm:flex-initial px-2.5 py-1.5 rounded-md text-xs font-medium transition-colors min-h-[32px]"
                                    style={{
                                        background: selected ? 'var(--pb)' : 'transparent',
                                        color: selected ? '#fff' : 'var(--ash)',
                                    }}
                                >
                                    {g.label}
                                </button>
                            );
                        })}
                    </div>

                    {/* Selector de rango según granularidad */}
                    {granularidad === 'dia' && (
                        <select
                            aria-label="Rango de días"
                            value={rangoDia}
                            onChange={(e) => setRangoDia(e.target.value)}
                            style={SelectStyle}
                            className="w-full sm:w-auto min-h-[34px]"
                        >
                            {RANGOS_DIA.map((r) => (
                                <option key={r.id} value={r.id}>{r.label}</option>
                            ))}
                        </select>
                    )}

                    {granularidad === 'semana' && (
                        <select
                            aria-label="Rango de semanas"
                            value={rangoSemana}
                            onChange={(e) => setRangoSemana(e.target.value)}
                            style={SelectStyle}
                            className="w-full sm:w-auto min-h-[34px]"
                        >
                            {RANGOS_SEMANA.map((r) => (
                                <option key={r.id} value={r.id}>{r.label}</option>
                            ))}
                        </select>
                    )}

                    {/* Toggle % vs USD */}
                    <div
                        role="group"
                        aria-label="Unidad de la gráfica"
                        className="inline-flex rounded-lg p-0.5 w-full sm:w-auto"
                        style={{ background: 'var(--bg)', border: '0.5px solid var(--border-md)' }}
                    >
                        <button
                            type="button"
                            onClick={() => setModoMetrica('pct')}
                            aria-pressed={modoMetrica === 'pct'}
                            className="flex-1 sm:flex-initial px-2.5 py-1 rounded-md text-xs font-medium min-h-[30px]"
                            style={{
                                background: modoMetrica === 'pct' ? 'var(--jet)' : 'transparent',
                                color: modoMetrica === 'pct' ? '#fff' : 'var(--ash)',
                            }}
                        >
                            %
                        </button>
                        <button
                            type="button"
                            onClick={() => setModoMetrica('usd')}
                            aria-pressed={modoMetrica === 'usd'}
                            className="flex-1 sm:flex-initial px-2.5 py-1 rounded-md text-xs font-medium min-h-[30px]"
                            style={{
                                background: modoMetrica === 'usd' ? 'var(--jet)' : 'transparent',
                                color: modoMetrica === 'usd' ? '#fff' : 'var(--ash)',
                            }}
                        >
                            USD
                        </button>
                    </div>
                </div>
            }
        >
            <div className={`space-y-4 transition-opacity ${loading ? 'opacity-60' : 'opacity-100'}`}>
                {/* KPIs resumen */}
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div
                        className="rounded-xl p-3 sm:p-3.5 flex items-center justify-between gap-2"
                        style={{ background: 'var(--bg)', border: '0.5px solid var(--border)' }}
                    >
                        <div>
                            <p className="text-[11px]" style={{ color: 'var(--ash)' }}>Índice actual</p>
                            <p className="text-xl sm:text-2xl font-bold tabular-nums mt-0.5" style={{ color: colorActual }}>
                                {indiceActualPct.toFixed(1)}%
                            </p>
                        </div>
                        {renderVariacion()}
                    </div>

                    <div
                        className="rounded-xl p-3 sm:p-3.5"
                        style={{ background: 'var(--bg)', border: '0.5px solid var(--border)' }}
                    >
                        <p className="text-[11px]" style={{ color: 'var(--ash)' }}>
                            {granularidad === 'mes' ? 'Cuotas en mora (último mes)' : 'Alumnos en mora (corte actual)'}
                        </p>
                        <p className="text-lg sm:text-xl font-semibold tabular-nums mt-0.5" style={{ color: 'var(--jet)' }}>
                            {fmt(enMoraActual)}{' '}
                            <span className="text-xs font-normal" style={{ color: 'var(--ash)' }}>
                                de {fmt(totalActual)} exigibles
                            </span>
                        </p>
                    </div>

                    <div
                        className="rounded-xl p-3 sm:p-3.5 flex items-center justify-between gap-2"
                        style={{ background: 'var(--bg)', border: '0.5px solid var(--border)' }}
                    >
                        <div className="min-w-0">
                            <p className="text-[11px]" style={{ color: 'var(--ash)' }}>Monto vencido</p>
                            <p className="text-lg sm:text-xl font-semibold tabular-nums mt-0.5 truncate" style={{ color: 'var(--jet)' }}>
                                ${fmt(montoVencidoActualUsd, 2)}
                            </p>
                        </div>
                        <button
                            type="button"
                            onClick={() => navigate('/morosos')}
                            className="inline-flex items-center gap-1 text-xs font-medium shrink-0 underline underline-offset-2"
                            style={{ color: 'var(--pb)' }}
                        >
                            Detalle
                            <ArrowRight size={12} />
                        </button>
                    </div>
                </div>

                {/* Gráfica temporal */}
                {serie.length === 0 ? (
                    <p className="text-sm text-center py-10" style={{ color: 'var(--ash)' }}>
                        Sin mensualidades registradas en este período para calcular la morosidad.
                    </p>
                ) : (
                    <div className="w-full h-64 sm:h-72">
                        <ResponsiveContainer width="100%" height="100%">
                            <AreaChart data={serie} margin={{ top: 10, right: 12, left: -12, bottom: 0 }}>
                                <defs>
                                    <linearGradient id="morosidadGrad" x1="0" y1="0" x2="0" y2="1">
                                        <stop offset="5%" stopColor={strokeColor} stopOpacity={0.28} />
                                        <stop offset="95%" stopColor={strokeColor} stopOpacity={0.02} />
                                    </linearGradient>
                                </defs>
                                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border)" />
                                <XAxis
                                    dataKey="etiqueta_corta"
                                    tickLine={false}
                                    axisLine={false}
                                    tick={{ fontSize: 11, fill: 'var(--ash)' }}
                                    interval="preserveStartEnd"
                                    minTickGap={20}
                                />
                                <YAxis
                                    tickLine={false}
                                    axisLine={false}
                                    tick={{ fontSize: 11, fill: 'var(--ash)' }}
                                    domain={modoMetrica === 'pct' ? [0, (max) => Math.min(100, Math.max(20, Math.ceil(max / 10) * 10 + 10))] : [0, 'auto']}
                                    tickFormatter={(v) => (modoMetrica === 'pct' ? `${v}%` : `$${fmt(v, 0)}`)}
                                />
                                {modoMetrica === 'pct' && (
                                    <ReferenceLine
                                        y={15}
                                        stroke="#16a34a"
                                        strokeDasharray="4 4"
                                        strokeOpacity={0.45}
                                    />
                                )}
                                <Tooltip content={<TooltipMorosidad modo={modoMetrica} />} />
                                <Area
                                    type="monotone"
                                    dataKey={dataKey}
                                    stroke={strokeColor}
                                    strokeWidth={2.25}
                                    fill="url(#morosidadGrad)"
                                    dot={serie.length <= 16 ? { r: 3.5, fill: strokeColor, strokeWidth: 0 } : false}
                                    activeDot={{ r: 5, fill: strokeColor, stroke: '#fff', strokeWidth: 2 }}
                                    isAnimationActive={false}
                                />
                            </AreaChart>
                        </ResponsiveContainer>
                    </div>
                )}
            </div>
        </Card>
    );
};

export default MorosidadChartBlock;
