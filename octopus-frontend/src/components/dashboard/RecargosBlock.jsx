import { useContext, useMemo, useState } from 'react';
import { format, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';
import { useNavigate } from 'react-router-dom';
import {
    BadgeDollarSign, Clock, Target, CalendarCheck2, RefreshCw, AlertTriangle, ArrowRight,
} from 'lucide-react';
import { AuthContext } from '../../context/AuthContext';
import { ROLE_GROUPS } from '../../constants/roles';
import { useDashboardRecargos } from '../../hooks/useDashboardRecargos';
import { fmt } from '../../utils/format';
import { Card } from '../ui/Card';

const PERIODOS = [
    { id: 'mes', label: 'Mes actual' },
    { id: 'anio_escolar', label: 'Año escolar' },
    { id: 'hoy', label: 'Hoy' },
];

const colorAvance = (pct) => {
    if (pct >= 70) return '#15803d';
    if (pct >= 40) return '#b45309';
    return 'var(--pb)';
};

const RecargosSkeleton = () => (
    <Card titulo="Cobro de recargos" className="anim-scale-in">
        <div className="space-y-3 animate-pulse">
            <div className="h-4 w-56 rounded" style={{ background: 'var(--border)' }} />
            <div className="h-2.5 w-full rounded-full" style={{ background: 'var(--border)' }} />
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5">
                {[0, 1, 2, 3].map((i) => (
                    <div
                        key={i}
                        className="h-16 rounded-xl"
                        style={{ background: 'var(--bg)', border: '1px solid var(--border)' }}
                    />
                ))}
            </div>
        </div>
    </Card>
);

const describirRegla = (regla) => {
    if (!regla) return '';
    const valorTxt = regla.modo_calculo === 'porcentaje'
        ? `${fmt(regla.valor, 1)}%`
        : `$${fmt(regla.valor, 2)} fijo`;
    const frecuencia = regla.frecuencia_recargo === 'recurrente' && regla.cada_dias
        ? `cada ${regla.cada_dias} días`
        : 'cargo único';
    let vigencia = '';
    if (regla.vigente_desde) {
        try {
            vigencia = ` · vigente desde ${format(parseISO(regla.vigente_desde), 'd MMM yyyy', { locale: es })}`;
        } catch {
            vigencia = '';
        }
    }
    return `${regla.nombre} (${valorTxt}, ${frecuencia}${vigencia})`;
};

const MiniStat = ({ icon: Icon, label, value, sub, color, bg }) => (
    <div
        className="flex items-start gap-2.5 rounded-xl p-2.5 sm:p-3"
        style={{ background: 'var(--bg)', border: '1px solid var(--border)' }}
    >
        <div className="p-1.5 rounded-lg shrink-0" style={{ background: bg, color }} aria-hidden="true">
            <Icon size={14} />
        </div>
        <div className="min-w-0">
            <p className="text-[11px] font-medium truncate" style={{ color: 'var(--jet-mid)' }}>{label}</p>
            <p className="text-sm sm:text-base font-semibold tabular-nums leading-tight mt-0.5" style={{ color: 'var(--jet)' }}>
                {value}
            </p>
            {sub && (
                <p className="text-[11px] mt-0.5 truncate tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                    {sub}
                </p>
            )}
        </div>
    </div>
);

const RecargosBlock = () => {
    const { user } = useContext(AuthContext) || {};
    const rol = (user?.rol || '').toLowerCase().trim();
    const visible = ROLE_GROUPS.SOLVENCIA_DASHBOARD.includes(rol);
    const canMorosos = ROLE_GROUPS.MORA.includes(rol);
    const navigate = useNavigate();

    const [periodo, setPeriodo] = useState('mes');
    const { activo, periodoEtiqueta, regla, resumen, loading, error, retry } =
        useDashboardRecargos({ periodo, enabled: visible });

    const subtituloRegla = useMemo(() => describirRegla(regla), [regla]);

    if (!visible) return null;
    if (loading && !resumen) return <RecargosSkeleton />;

    if (error) {
        return (
            <Card titulo="Cobro de recargos" className="anim-scale-in">
                <div className="flex flex-col items-center gap-3 py-6">
                    <AlertTriangle size={24} style={{ color: 'var(--red)' }} aria-hidden="true" />
                    <p className="text-sm text-center" style={{ color: 'var(--jet-mid)' }}>
                        No se pudo cargar el resumen de recargos.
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

    // Solo mostrar si los cobros por recargo están activados
    if (!activo || !resumen) return null;

    const pct = Math.min(Math.max(resumen.porcentaje_cobrado ?? 0, 0), 100);
    const barColor = colorAvance(pct);

    return (
        <Card
            className="anim-scale-in"
            titulo="Cobro de recargos"
            subtitulo={subtituloRegla || periodoEtiqueta}
            accion={
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                    <div
                        role="group"
                        aria-label="Período de recargos"
                        className="inline-flex rounded-lg p-0.5 w-full sm:w-auto"
                        style={{ background: 'var(--bg)', border: '1px solid var(--border-md)' }}
                    >
                        {PERIODOS.map((p) => {
                            const selected = periodo === p.id;
                            return (
                                <button
                                    key={p.id}
                                    type="button"
                                    onClick={() => setPeriodo(p.id)}
                                    aria-pressed={selected}
                                    className="flex-1 sm:flex-initial px-2.5 py-1.5 rounded-md text-xs font-medium transition-colors min-h-[32px]"
                                    style={{
                                        background: selected ? 'var(--pb)' : 'transparent',
                                        color: selected ? '#fff' : 'var(--jet-mid)',
                                    }}
                                >
                                    {p.label}
                                </button>
                            );
                        })}
                    </div>
                    {canMorosos && (
                        <button
                            type="button"
                            onClick={() => navigate('/morosos')}
                            className="inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium min-h-[34px] w-full sm:w-auto"
                            style={{ border: '1px solid var(--border-md)', color: 'var(--pb-mid)' }}
                        >
                            Ver morosos
                            <ArrowRight size={13} />
                        </button>
                    )}
                </div>
            }
        >
            <div className={`space-y-3 transition-opacity ${loading ? 'opacity-60' : 'opacity-100'}`}>
                <div
                    className="rounded-xl p-3"
                    style={{ background: 'var(--bg)', border: '1px solid var(--border)' }}
                >
                    <div className="flex flex-col gap-1 sm:flex-row sm:items-baseline sm:justify-between">
                        <p className="text-sm font-semibold tabular-nums" style={{ color: 'var(--jet)' }}>
                            <span style={{ color: '#15803d' }}>${fmt(resumen.recolectado_usd, 2)}</span>
                            <span className="font-normal text-xs mx-1.5" style={{ color: 'var(--jet-mid)' }}>
                                recolectados de
                            </span>
                            <span>${fmt(resumen.total_esperado_usd, 2)}</span>
                            <span className="font-normal text-xs ml-1" style={{ color: 'var(--jet-mid)' }}>
                                esperados ({periodoEtiqueta})
                            </span>
                        </p>
                        <span
                            className="text-xs font-bold tabular-nums"
                            style={{ color: barColor }}
                        >
                            {pct.toFixed(1)}% recaudado
                        </span>
                    </div>

                    <div
                        className="w-full h-2 rounded-full overflow-hidden mt-2"
                        style={{ background: 'var(--border)' }}
                        role="progressbar"
                        aria-valuenow={pct}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-label="Porcentaje de recargos recolectados"
                    >
                        <div
                            className="h-full rounded-full transition-all duration-300"
                            style={{ width: `${pct}%`, background: barColor }}
                        />
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 mt-1.5 text-[11px] tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                        <span>
                            Pendiente por cobrar:{' '}
                            <strong style={{ color: 'var(--jet)' }}>${fmt(resumen.pendiente_usd, 2)}</strong>
                        </span>
                        <span>
                            {resumen.cantidad_cobrados} cobrado{resumen.cantidad_cobrados === 1 ? '' : 's'} ·{' '}
                            {resumen.cantidad_pendientes} pendiente{resumen.cantidad_pendientes === 1 ? '' : 's'}
                        </span>
                    </div>
                </div>

                <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5">
                    <MiniStat
                        icon={BadgeDollarSign}
                        label="Recolectado"
                        value={`$${fmt(resumen.recolectado_usd, 2)}`}
                        sub={`${resumen.alumnos_cobrados} alumno${resumen.alumnos_cobrados === 1 ? '' : 's'} · ${resumen.cantidad_cobrados} cobro${resumen.cantidad_cobrados === 1 ? '' : 's'}`}
                        color="#15803d"
                        bg="var(--green-light)"
                    />
                    <MiniStat
                        icon={Clock}
                        label="Pendiente"
                        value={`$${fmt(resumen.pendiente_usd, 2)}`}
                        sub={`${resumen.alumnos_pendientes} alumno${resumen.alumnos_pendientes === 1 ? '' : 's'} · ${resumen.cantidad_pendientes} cuota${resumen.cantidad_pendientes === 1 ? '' : 's'}`}
                        color="#b45309"
                        bg="var(--yellow-light)"
                    />
                    <MiniStat
                        icon={Target}
                        label="Total devengado"
                        value={`$${fmt(resumen.total_esperado_usd, 2)}`}
                        sub={`${pct.toFixed(1)}% efectividad`}
                        color="var(--pb-mid)"
                        bg="var(--pb-light)"
                    />
                    <MiniStat
                        icon={CalendarCheck2}
                        label="Cobrado hoy"
                        value={`$${fmt(resumen.cobrado_hoy_usd, 2)}`}
                        sub={`${resumen.cantidad_cobrados_hoy} recargo${resumen.cantidad_cobrados_hoy === 1 ? '' : 's'} hoy`}
                        color="var(--violet)"
                        bg="var(--violet-light)"
                    />
                </div>
            </div>
        </Card>
    );
};

export default RecargosBlock;
