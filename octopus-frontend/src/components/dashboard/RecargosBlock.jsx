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
    if (pct >= 70) return '#16a34a';
    if (pct >= 40) return '#d97706';
    return '#4f6ef7';
};

const RecargosSkeleton = () => (
    <Card titulo="Cobro de recargos" className="anim-scale-in">
        <div className="space-y-4 animate-pulse">
            <div className="h-4 w-56 rounded" style={{ background: 'var(--border)' }} />
            <div className="h-3 w-full rounded-full" style={{ background: 'var(--border)' }} />
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                {[0, 1, 2, 3].map((i) => (
                    <div
                        key={i}
                        className="h-20 rounded-xl"
                        style={{ background: 'var(--bg)', border: '0.5px solid var(--border)' }}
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
            vigencia = ` · vigente desde ${format(parseISO(regla.vigente_desde), "d MMM yyyy", { locale: es })}`;
        } catch {
            vigencia = '';
        }
    }
    return `${regla.nombre} (${valorTxt}, ${frecuencia}${vigencia})`;
};

const MiniStat = ({ icon: Icon, label, value, sub, color, bg }) => (
    <div
        className="flex items-start gap-3 rounded-xl p-3 sm:p-3.5"
        style={{ background: 'var(--bg)', border: '0.5px solid var(--border)' }}
    >
        <div className="p-2 rounded-lg shrink-0" style={{ background: bg, color }}>
            <Icon size={15} />
        </div>
        <div className="min-w-0">
            <p className="text-[11px] truncate" style={{ color: 'var(--ash)' }}>{label}</p>
            <p className="text-base sm:text-lg font-semibold tabular-nums leading-tight mt-0.5" style={{ color: 'var(--jet)' }}>
                {value}
            </p>
            {sub && (
                <p className="text-[11px] mt-0.5 truncate" style={{ color: 'var(--ash)' }}>
                    {sub}
                </p>
            )}
        </div>
    </div>
);

const RecargosBlock = () => {
    const { user } = useContext(AuthContext);
    const rol = (user?.rol || '').toLowerCase().trim();
    const visible = ROLE_GROUPS.SOLVENCIA_DASHBOARD.includes(rol);
    const navigate = useNavigate();

    const [periodo, setPeriodo] = useState('mes');
    const { activo, periodoEtiqueta, regla, resumen, loading, error, retry } =
        useDashboardRecargos({ periodo, enabled: visible });

    const subtituloRegla = useMemo(() => describirRegla(regla), [regla]);

    if (!visible) return null;
    if (loading && !resumen) return <RecargosSkeleton />;

    if (error) {
        return (
            <Card titulo="Cobro de recargos" className="anim-scale-in card-lift">
                <div className="flex flex-col items-center gap-3 py-6">
                    <AlertTriangle size={24} style={{ color: '#dc2626' }} />
                    <p className="text-sm text-center" style={{ color: 'var(--ash)' }}>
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
            className="anim-scale-in card-lift"
            titulo="Cobro de recargos"
            subtitulo={subtituloRegla || periodoEtiqueta}
            accion={
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                    <div
                        role="group"
                        aria-label="Período de recargos"
                        className="inline-flex rounded-lg p-0.5 w-full sm:w-auto"
                        style={{ background: 'var(--bg)', border: '0.5px solid var(--border-md)' }}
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
                                        color: selected ? '#fff' : 'var(--ash)',
                                    }}
                                >
                                    {p.label}
                                </button>
                            );
                        })}
                    </div>
                    <button
                        type="button"
                        onClick={() => navigate('/morosos')}
                        className="inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium min-h-[34px] w-full sm:w-auto"
                        style={{ border: '0.5px solid var(--border-md)', color: 'var(--pb)' }}
                    >
                        Ver morosos
                        <ArrowRight size={13} />
                    </button>
                </div>
            }
        >
            <div className={`space-y-4 transition-opacity ${loading ? 'opacity-60' : 'opacity-100'}`}>
                {/* Progreso principal: "cuánto se ha recolectado de tanto" */}
                <div
                    className="rounded-xl p-3.5 sm:p-4"
                    style={{ background: 'var(--bg)', border: '0.5px solid var(--border)' }}
                >
                    <div className="flex flex-col gap-1 sm:flex-row sm:items-baseline sm:justify-between">
                        <p className="text-sm sm:text-base font-semibold tabular-nums" style={{ color: 'var(--jet)' }}>
                            <span style={{ color: '#16a34a' }}>${fmt(resumen.recolectado_usd, 2)}</span>
                            <span className="font-normal text-xs sm:text-sm mx-1.5" style={{ color: 'var(--ash)' }}>
                                recolectados de
                            </span>
                            <span>${fmt(resumen.total_esperado_usd, 2)}</span>
                            <span className="font-normal text-xs sm:text-sm ml-1" style={{ color: 'var(--ash)' }}>
                                esperados ({periodoEtiqueta})
                            </span>
                        </p>
                        <span
                            className="text-xs sm:text-sm font-bold tabular-nums"
                            style={{ color: barColor }}
                        >
                            {pct.toFixed(1)}% recaudado
                        </span>
                    </div>

                    <div
                        className="w-full h-2.5 rounded-full overflow-hidden mt-2.5"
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

                    <div className="flex flex-wrap items-center justify-between gap-2 mt-2 text-[11px]" style={{ color: 'var(--ash)' }}>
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

                {/* Tarjetas de métricas detalladas */}
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                    <MiniStat
                        icon={BadgeDollarSign}
                        label="Recolectado"
                        value={`$${fmt(resumen.recolectado_usd, 2)}`}
                        sub={`${resumen.alumnos_cobrados} alumno${resumen.alumnos_cobrados === 1 ? '' : 's'} · ${resumen.cantidad_cobrados} cobro${resumen.cantidad_cobrados === 1 ? '' : 's'}`}
                        color="#16a34a"
                        bg="#dcfce7"
                    />
                    <MiniStat
                        icon={Clock}
                        label="Pendiente por cobrar"
                        value={`$${fmt(resumen.pendiente_usd, 2)}`}
                        sub={`${resumen.alumnos_pendientes} alumno${resumen.alumnos_pendientes === 1 ? '' : 's'} · ${resumen.cantidad_pendientes} cuota${resumen.cantidad_pendientes === 1 ? '' : 's'}`}
                        color="#d97706"
                        bg="#fef3c7"
                    />
                    <MiniStat
                        icon={Target}
                        label="Total devengado"
                        value={`$${fmt(resumen.total_esperado_usd, 2)}`}
                        sub={`${pct.toFixed(1)}% de efectividad`}
                        color="#4f6ef7"
                        bg="var(--pb-light)"
                    />
                    <MiniStat
                        icon={CalendarCheck2}
                        label="Cobrado hoy"
                        value={`$${fmt(resumen.cobrado_hoy_usd, 2)}`}
                        sub={`${resumen.cantidad_cobrados_hoy} recargo${resumen.cantidad_cobrados_hoy === 1 ? '' : 's'} hoy`}
                        color="#7c3aed"
                        bg="#ede9fe"
                    />
                </div>
            </div>
        </Card>
    );
};

export default RecargosBlock;
