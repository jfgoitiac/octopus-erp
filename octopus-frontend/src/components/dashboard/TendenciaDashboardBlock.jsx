import { useCallback, useEffect, useRef, useState } from 'react';
import {
    ResponsiveContainer, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
} from 'recharts';
import { AlertTriangle, RefreshCw } from 'lucide-react';
import axiosInstance from '../../api/apiClient';
import { useSede } from '../../context/SedeContext';
import { fmt } from '../../utils/format';
import { Card } from '../ui/Card';
import MorosidadChartBlock from './MorosidadChartBlock';

const TABS = [
    { id: 'recaudacion', label: 'Recaudación' },
    { id: 'morosidad', label: 'Morosidad' },
];

const TooltipRecaudacion = ({ active, payload }) => {
    if (!active || !payload?.length) return null;
    const p = payload[0].payload;
    return (
        <div
            className="rounded-lg px-3 py-2.5 text-xs space-y-1"
            style={{ background: 'var(--jet)', color: '#fff', boxShadow: '0 8px 24px rgba(0,0,0,0.18)' }}
        >
            <p className="font-semibold">{p.etiqueta}</p>
            <p className="tabular-nums">
                Exigible: <strong>${fmt(p.exigible_usd, 2)}</strong>
            </p>
            <p className="tabular-nums">
                Cobrado (devengo): <strong>${fmt(p.cobrado_devengo_usd, 2)}</strong>
            </p>
            <p className="tabular-nums opacity-90">
                Caja del mes: ${fmt(p.caja_usd, 2)}
            </p>
            <p className="tabular-nums opacity-90">
                Cumplimiento: <strong>{Number(p.cumplimiento_pct ?? 0).toFixed(1)}%</strong>
                {p.pagos_count != null ? ` · ${fmt(p.pagos_count)} pagos` : ''}
            </p>
        </div>
    );
};

const TendenciaDashboardBlock = () => {
    const sedeCtx = useSede();
    const sedeId = sedeCtx?.sedeActiva?.id ?? null;

    const [activeTab, setActiveTab] = useState('recaudacion');
    const [serie, setSerie] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(false);
    const [notAvailable, setNotAvailable] = useState(false);
    const [refreshTick, setRefreshTick] = useState(0);

    const hasLoadedRef = useRef(false);

    useEffect(() => {
        const controller = new AbortController();
        const run = async () => {
            try {
                const params = { meses: 6 };
                if (sedeId) params.sede = sedeId;
                const res = await axiosInstance.get('cobranza/dashboard/tendencia-recaudacion/', {
                    params,
                    signal: controller.signal,
                });
                const data = res.data ?? {};
                const items = Array.isArray(data.serie) ? data.serie : [];
                hasLoadedRef.current = true;
                setSerie(items);
                setError(false);
                setNotAvailable(false);
            } catch (err) {
                if (err?.name === 'CanceledError' || err?.name === 'AbortError' || err?.code === 'ERR_CANCELED') {
                    return;
                }
                if (err?.response?.status === 404) {
                    setNotAvailable(true);
                    setActiveTab('morosidad');
                } else {
                    setError(true);
                }
            } finally {
                if (!controller.signal.aborted) {
                    setLoading(false);
                }
            }
        };
        void run();
        return () => controller.abort();
    }, [sedeId, refreshTick]);

    const retry = useCallback(() => {
        if (!hasLoadedRef.current) {
            setLoading(true);
        }
        setError(false);
        setNotAvailable(false);
        setRefreshTick((t) => t + 1);
    }, []);

    const ultimo = serie.length > 0 ? serie[serie.length - 1] : null;

    return (
        <Card
            titulo="Tendencia financiera"
            subtitulo={
                activeTab === 'recaudacion'
                    ? 'Exigible vs. cobrado en los últimos 6 meses'
                    : 'Evolución del índice de morosidad'
            }
            className="h-full flex flex-col"
            accion={
                <div
                    role="tablist"
                    aria-label="Vista de tendencia financiera"
                    className="inline-flex rounded-lg p-0.5 w-full sm:w-auto"
                    style={{ background: 'var(--bg)', border: '1px solid var(--border)' }}
                >
                    {TABS.map((tab) => {
                        const selected = activeTab === tab.id;
                        return (
                            <button
                                key={tab.id}
                                type="button"
                                role="tab"
                                aria-selected={selected}
                                onClick={() => setActiveTab(tab.id)}
                                className="flex-1 sm:flex-initial px-3 py-1.5 rounded-md text-xs font-medium transition-colors min-h-[34px]"
                                style={{
                                    background: selected ? 'var(--pb)' : 'transparent',
                                    color: selected ? '#fff' : 'var(--jet-mid)',
                                }}
                            >
                                {tab.label}
                            </button>
                        );
                    })}
                </div>
            }
        >
            {activeTab === 'recaudacion' ? (
                <div className="flex-1 flex flex-col gap-3">
                    {loading && serie.length === 0 ? (
                        <div className="space-y-3 animate-pulse">
                            <div className="h-10 rounded-xl" style={{ background: 'var(--bg)' }} />
                            <div className="h-56 sm:h-64 rounded-xl" style={{ background: 'var(--bg)' }} />
                        </div>
                    ) : notAvailable ? (
                        <div className="flex flex-col items-center justify-center gap-3 py-10 text-center">
                            <p className="text-sm" style={{ color: 'var(--jet-mid)' }}>
                                La serie de tendencia de recaudación no está disponible en esta versión del servidor.
                            </p>
                            <button
                                type="button"
                                onClick={() => setActiveTab('morosidad')}
                                className="px-4 py-2 rounded-lg text-xs font-medium min-h-[40px]"
                                style={{ background: 'var(--pb)', color: '#fff' }}
                            >
                                Ver evolución de morosidad
                            </button>
                        </div>
                    ) : error ? (
                        <div className="flex flex-col items-center justify-center gap-3 py-10 text-center">
                            <AlertTriangle size={24} style={{ color: 'var(--red)' }} aria-hidden="true" />
                            <p className="text-sm" style={{ color: 'var(--jet-mid)' }}>
                                No se pudo cargar la tendencia de recaudación.
                            </p>
                            <div className="flex flex-wrap justify-center gap-2">
                                <button
                                    type="button"
                                    onClick={retry}
                                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-medium min-h-[40px]"
                                    style={{ background: 'var(--pb)', color: '#fff' }}
                                >
                                    <RefreshCw size={13} />
                                    Reintentar
                                </button>
                                <button
                                    type="button"
                                    onClick={() => setActiveTab('morosidad')}
                                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-medium min-h-[40px]"
                                    style={{ border: '1px solid var(--border-md)', color: 'var(--jet)' }}
                                >
                                    Ver morosidad
                                </button>
                            </div>
                        </div>
                    ) : serie.length === 0 ? (
                        <p className="text-sm text-center py-12" style={{ color: 'var(--jet-mid)' }}>
                            Sin datos de recaudación en los últimos meses.
                        </p>
                    ) : (
                        <>
                            {ultimo && (
                                <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5 text-xs">
                                    <div className="flex flex-wrap items-center gap-3">
                                        <span className="inline-flex items-center gap-1.5" style={{ color: 'var(--jet-mid)' }}>
                                            <span className="w-2.5 h-2.5 rounded-sm" style={{ background: 'var(--border-md)' }} />
                                            Exigible
                                        </span>
                                        <span className="inline-flex items-center gap-1.5" style={{ color: 'var(--jet-mid)' }}>
                                            <span className="w-2.5 h-2.5 rounded-sm" style={{ background: 'var(--pb)' }} />
                                            Cobrado (devengo)
                                        </span>
                                    </div>
                                    <span className="tabular-nums font-medium" style={{ color: 'var(--jet)' }}>
                                        {ultimo.etiqueta}: {Number(ultimo.cumplimiento_pct ?? 0).toFixed(1)}% de cumplimiento
                                    </span>
                                </div>
                            )}

                            <div className="w-full h-56 sm:h-64">
                                <ResponsiveContainer width="100%" height="100%">
                                    <BarChart data={serie} margin={{ top: 8, right: 8, left: -12, bottom: 0 }} barGap={4}>
                                        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border)" />
                                        <XAxis
                                            dataKey="etiqueta"
                                            tickLine={false}
                                            axisLine={false}
                                            tick={{ fontSize: 11, fill: 'var(--jet-mid)' }}
                                        />
                                        <YAxis
                                            tickLine={false}
                                            axisLine={false}
                                            tick={{ fontSize: 11, fill: 'var(--jet-mid)' }}
                                            tickFormatter={(v) => `$${fmt(v, 0)}`}
                                        />
                                        <Tooltip content={<TooltipRecaudacion />} />
                                        <Bar
                                            dataKey="exigible_usd"
                                            name="Exigible"
                                            fill="rgba(43,48,58,0.18)"
                                            radius={[4, 4, 0, 0]}
                                            maxBarSize={28}
                                            isAnimationActive={false}
                                        />
                                        <Bar
                                            dataKey="cobrado_devengo_usd"
                                            name="Cobrado"
                                            fill="var(--pb)"
                                            radius={[4, 4, 0, 0]}
                                            maxBarSize={28}
                                            isAnimationActive={false}
                                        />
                                    </BarChart>
                                </ResponsiveContainer>
                            </div>
                        </>
                    )}
                </div>
            ) : (
                <div className="flex-1">
                    <MorosidadChartBlock embedded />
                </div>
            )}
        </Card>
    );
};

export default TendenciaDashboardBlock;
