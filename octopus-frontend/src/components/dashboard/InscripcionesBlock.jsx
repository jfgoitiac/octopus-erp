import { memo, useState } from 'react';
import {
    TrendingUp, TrendingDown, Minus, AlertTriangle, RefreshCw, ChevronDown,
} from 'lucide-react';
import { useInscripcionesStats } from '../../hooks/useInscripcionesStats';
import InscripcionesSkeleton from './InscripcionesSkeleton';
import { Card } from '../ui/Card';
import { Tabla } from '../ui/Tabla';

const TendenciaIndicador = memo(({ tendencia, variacionPct }) => {
    if (tendencia === 'neutral') {
        return (
            <span className="inline-flex items-center gap-1 text-[11px] font-medium" style={{ color: 'var(--jet-mid)' }}>
                <Minus size={12} aria-hidden="true" />
                Sin variación previa
            </span>
        );
    }
    const up = tendencia === 'up';
    const Icon = up ? TrendingUp : TrendingDown;
    const color = up ? '#15803d' : 'var(--red)';
    return (
        <span className="inline-flex items-center gap-1 text-[11px] font-semibold tabular-nums" style={{ color }}>
            <Icon size={12} aria-hidden="true" />
            {Math.abs(variacionPct).toFixed(1)}% vs. mes ant.
        </span>
    );
});
TendenciaIndicador.displayName = 'TendenciaIndicador';

const InscripcionesBlock = () => {
    const {
        loading, error, retry, visible, periodoEscolar, kpi, mesActual, gradoData, ocupacionGlobalPct,
    } = useInscripcionesStats();
    const [ocupacionAbierta, setOcupacionAbierta] = useState(false);

    if (loading) return <InscripcionesSkeleton />;

    if (!error && !visible) return null;

    if (error) return (
        <Card titulo="Inscripciones" className="anim-scale-in">
            <div className="flex flex-col items-center gap-3 py-8">
                <AlertTriangle size={28} style={{ color: 'var(--red)' }} aria-hidden="true" />
                <p className="text-sm text-center" style={{ color: 'var(--jet-mid)' }}>
                    No se pudo cargar el resumen de inscripciones.
                </p>
                <button
                    type="button"
                    onClick={retry}
                    className="flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium min-h-[44px]"
                    style={{ background: 'var(--pb)', color: '#fff' }}
                >
                    <RefreshCw size={14} />
                    Reintentar
                </button>
            </div>
        </Card>
    );

    const docsPendientesNum = Number(String(kpi.documentosPendientes).replace(/[^\d]/g, '')) || 0;

    return (
        <Card
            className="anim-scale-in flex flex-col justify-between"
            titulo="Inscripciones"
            subtitulo={`Período ${periodoEscolar}`}
            accion={
                <span
                    className="inline-flex items-center text-xs font-medium px-2.5 py-1 rounded-full tabular-nums w-fit"
                    style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)' }}
                >
                    Ocupación {Number(ocupacionGlobalPct || 0).toFixed(0)}%
                </span>
            }
        >
            <div className="flex flex-col gap-3">
                {/* Resumen compacto en 3 celdas (sin duplicar los 4 KPIs de Banda 1) */}
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                    <div
                        className="rounded-xl p-3"
                        style={{ background: 'var(--bg)', border: '1px solid var(--border)' }}
                    >
                        <p className="text-[11px] font-medium" style={{ color: 'var(--jet-mid)' }}>
                            Total inscritos
                        </p>
                        <p className="text-lg font-semibold tabular-nums mt-0.5" style={{ color: 'var(--jet)' }}>
                            {kpi.totalInscritos}
                        </p>
                        <p className="text-[11px] mt-0.5 tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                            {kpi.nuevoIngresoPct}% nuevo · {kpi.regularPct}% regular
                        </p>
                    </div>

                    <div
                        className="rounded-xl p-3"
                        style={{ background: 'var(--bg)', border: '1px solid var(--border)' }}
                    >
                        <p className="text-[11px] font-medium" style={{ color: 'var(--jet-mid)' }}>
                            Inscritos este mes
                        </p>
                        <p className="text-lg font-semibold tabular-nums mt-0.5" style={{ color: 'var(--jet)' }}>
                            {mesActual.cantidad}
                        </p>
                        <div className="mt-0.5">
                            <TendenciaIndicador tendencia={mesActual.tendencia} variacionPct={mesActual.variacionPct} />
                        </div>
                    </div>

                    <div
                        className="rounded-xl p-3"
                        style={{ background: 'var(--bg)', border: '1px solid var(--border)' }}
                    >
                        <p className="text-[11px] font-medium" style={{ color: 'var(--jet-mid)' }}>
                            Docs. pendientes
                        </p>
                        <p
                            className="text-lg font-semibold tabular-nums mt-0.5"
                            style={{ color: docsPendientesNum > 0 ? '#b45309' : 'var(--jet)' }}
                        >
                            {kpi.documentosPendientes}
                        </p>
                        <p className="text-[11px] mt-0.5" style={{ color: 'var(--jet-mid)' }}>
                            {docsPendientesNum > 0 ? 'Expedientes incompletos' : 'Expedientes al día'}
                        </p>
                    </div>
                </div>

                {/* Ocupación por grado — colapsable */}
                <div style={{ borderTop: '1px solid var(--border)' }} className="pt-2.5">
                    <button
                        type="button"
                        onClick={() => setOcupacionAbierta((v) => !v)}
                        aria-expanded={ocupacionAbierta}
                        className="w-full flex items-center justify-between gap-2 text-xs font-medium py-1.5 min-h-[36px]"
                        style={{ color: 'var(--jet)' }}
                    >
                        <span>Ocupación por grado ({gradoData.length})</span>
                        <span className="inline-flex items-center gap-1" style={{ color: 'var(--pb-mid)' }}>
                            {ocupacionAbierta ? 'Ocultar' : 'Ver detalle'}
                            <ChevronDown
                                size={15}
                                style={{
                                    transform: ocupacionAbierta ? 'rotate(180deg)' : 'rotate(0deg)',
                                    transition: 'transform 0.25s ease',
                                }}
                                aria-hidden="true"
                            />
                        </span>
                    </button>

                    <div
                        style={{
                            display: 'grid',
                            gridTemplateRows: ocupacionAbierta ? '1fr' : '0fr',
                            transition: 'grid-template-rows 0.25s ease',
                        }}
                    >
                        <div style={{ overflow: 'hidden' }}>
                            <div className="pt-2">
                                {gradoData.length === 0 ? (
                                    <p className="text-xs text-center py-6" style={{ color: 'var(--jet-mid)' }}>
                                        Sin grados configurados
                                    </p>
                                ) : (
                                    <Tabla
                                        minWidth={480}
                                        columnas={[
                                            { key: 'grado', label: 'Grado / Sección' },
                                            { key: 'inscritos', label: 'Inscritos', align: 'right' },
                                            { key: 'cupos', label: 'Cupos', align: 'right' },
                                            { key: 'disponibles', label: 'Disp.', align: 'right' },
                                            { key: 'pct', label: '%', align: 'right' },
                                        ]}
                                    >
                                        {gradoData.map((g) => (
                                            <tr
                                                key={g.grado_seccion}
                                                style={g.sinCupos ? { background: 'var(--red-light)' } : undefined}
                                            >
                                                <td className="px-3 py-2.5 font-medium" style={{ color: g.sinCupos ? 'var(--red)' : 'var(--jet)' }}>
                                                    {g.grado_seccion}
                                                </td>
                                                <td className="px-3 py-2.5 text-right tabular-nums" style={{ color: g.sinCupos ? 'var(--red)' : 'var(--jet-mid)' }}>
                                                    {g.inscritos}
                                                </td>
                                                <td className="px-3 py-2.5 text-right tabular-nums" style={{ color: g.sinCupos ? 'var(--red)' : 'var(--jet-mid)' }}>
                                                    {g.cupos_maximos}
                                                </td>
                                                <td className="px-3 py-2.5 text-right tabular-nums font-semibold" style={{ color: g.sinCupos ? 'var(--red)' : 'var(--jet)' }}>
                                                    {g.cupos_disponibles}
                                                </td>
                                                <td className="px-3 py-2.5 text-right tabular-nums" style={{ color: g.sinCupos ? 'var(--red)' : 'var(--jet-mid)' }}>
                                                    {g.pct}%
                                                </td>
                                            </tr>
                                        ))}
                                    </Tabla>
                                )}
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </Card>
    );
};

export default InscripcionesBlock;
