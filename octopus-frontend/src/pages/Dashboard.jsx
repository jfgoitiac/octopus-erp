import { useContext, useMemo } from 'react';
import { format, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';
import { useNavigate } from 'react-router-dom';
import {
    Users, AlertTriangle, CheckCircle2, Wallet, RefreshCw, Plus,
    ArrowRight, TrendingUp, TrendingDown, FileCheck2, AlertCircle,
} from 'lucide-react';
import { AuthContext } from '../context/AuthContext';
import { ROLES, ROLE_GROUPS } from '../constants/roles';
import { useDashboardStats } from '../hooks/useDashboardStats';
import KpiCard from '../components/dashboard/KpiCard';
import DashboardSkeleton from '../components/dashboard/DashboardSkeleton';
import PendientesOperativosBlock from '../components/dashboard/PendientesOperativosBlock';
import TendenciaDashboardBlock from '../components/dashboard/TendenciaDashboardBlock';
import InscripcionesBlock from '../components/dashboard/InscripcionesBlock';
import SolvenciaGradoBlock from '../components/dashboard/SolvenciaGradoBlock';
import RecargosBlock from '../components/dashboard/RecargosBlock';
import { fmt } from '../utils/format';
import { PageHeader } from '../components/ui/PageHeader';

const formatBcvFecha = (rawFecha) => {
    if (!rawFecha) return 'Fecha sin confirmar';
    try {
        return format(parseISO(String(rawFecha)), 'd MMM yyyy', { locale: es });
    } catch {
        return 'Fecha sin confirmar';
    }
};

const colorSolvencia = (pct) => {
    if (pct >= 80) return '#15803d';
    if (pct >= 50) return '#b45309';
    return 'var(--red)';
};

const Dashboard = () => {
    const { user } = useContext(AuthContext) || {};
    const rol = (user?.rol || '').toLowerCase().trim();
    const navigate = useNavigate();

    const {
        hasData,
        loading,
        refreshing,
        error,
        refreshError,
        consultadoEn,
        retry,
        sedeActiva,
        periodoEscolar,
        tasaBcvFecha,
        tasaBcvFuente,
        recaudacionMes,
        cartera,
        pendientesOperativos,
        topGradosMora,
        nums,
        kpi,
    } = useDashboardStats();

    const canRegistrarPago = ROLE_GROUPS.CAJA.includes(rol);
    const canMorosos = ROLE_GROUPS.MORA.includes(rol);
    const canRevisarComprobantes = [
        ROLES.DIRECTOR,
        ROLES.SISTEMAS,
        ROLES.ADMINISTRADOR,
        ROLES.COBRANZA,
    ].includes(rol);

    const consultadoTxt = useMemo(() => {
        if (!consultadoEn) return null;
        try {
            return `Consultado ${format(consultadoEn, 'HH:mm', { locale: es })}`;
        } catch {
            return null;
        }
    }, [consultadoEn]);

    const subtituloHeader = useMemo(() => {
        const parts = [];
        if (periodoEscolar) parts.push(`Período ${periodoEscolar}`);
        parts.push(sedeActiva?.nombre || 'Todas las sedes');
        if (consultadoTxt) parts.push(consultadoTxt);
        return parts.join(' · ');
    }, [periodoEscolar, sedeActiva?.nombre, consultadoTxt]);

    const bcvFechaLabel = useMemo(() => formatBcvFecha(tasaBcvFecha), [tasaBcvFecha]);

    if (loading && !hasData) return <DashboardSkeleton />;

    if (error && !hasData) {
        return (
            <div className="flex flex-col items-center justify-center gap-4 py-16 px-4 text-center">
                <AlertTriangle size={36} style={{ color: 'var(--red)' }} aria-hidden="true" />
                <div className="max-w-md space-y-1">
                    <p className="text-base font-semibold" style={{ color: 'var(--jet)' }}>
                        No se pudo cargar el panel de control
                    </p>
                    <p className="text-sm" style={{ color: 'var(--jet-mid)' }}>
                        Verifica tu conexión e intenta nuevamente.
                    </p>
                </div>
                <button
                    type="button"
                    onClick={retry}
                    className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg text-sm font-medium min-h-[44px]"
                    style={{ background: 'var(--pb)', color: '#fff' }}
                >
                    <RefreshCw size={15} />
                    Reintentar
                </button>
            </div>
        );
    }

    const solvenciaColor = colorSolvencia(nums.porcentajeSolvencia);

    const comprobantesUrgentes = pendientesOperativos?.comprobantesPorRevisar ?? 0;
    const mora30Urgente = cartera?.moraMayor30dAlumnos ?? 0;

    const accionPrioritaria = comprobantesUrgentes > 0
        ? {
            icon: FileCheck2,
            bg: 'var(--yellow-light)',
            border: 'rgba(180, 83, 9, 0.25)',
            color: '#92400e',
            text: `${fmt(comprobantesUrgentes)} comprobante${comprobantesUrgentes === 1 ? '' : 's'} por revisar${
                pendientesOperativos?.comprobantesMontoUsd != null
                    ? ` ($${fmt(pendientesOperativos.comprobantesMontoUsd, 2)})`
                    : ''
            }`,
            ctaLabel: 'Revisar',
            canClick: canRevisarComprobantes,
            to: '/comprobantes/revision',
        }
        : mora30Urgente > 0
            ? {
                icon: AlertCircle,
                bg: 'var(--red-light)',
                border: 'rgba(158, 43, 37, 0.25)',
                color: 'var(--red)',
                text: `${fmt(mora30Urgente)} alumno${mora30Urgente === 1 ? '' : 's'} con mora mayor a 30 días${
                    cartera?.moraMayor30dUsd != null
                        ? ` ($${fmt(cartera.moraMayor30dUsd, 2)})`
                        : ''
                }`,
                ctaLabel: 'Ver morosos',
                canClick: canMorosos,
                to: '/morosos',
            }
            : null;

    const variacionCaja = recaudacionMes?.variacionCajaPct;
    const recaudacionValue = recaudacionMes?.cobradoDevengoUsd != null
        ? `$${fmt(recaudacionMes.cobradoDevengoUsd, 2)}`
        : kpi.cobradoHoyUsd;
    const recaudacionSub = recaudacionMes?.exigibleUsd != null
        ? `de $${fmt(recaudacionMes.exigibleUsd, 2)} exigibles`
        : 'Recaudación registrada hoy';

    const carteraValue = cartera?.vencidaUsd != null
        ? `$${fmt(cartera.vencidaUsd, 2)}`
        : `${kpi.morosos} alumnos`;
    const carteraSub = cartera?.vencidaAlumnos != null
        ? `${fmt(cartera.vencidaAlumnos)} alumno${cartera.vencidaAlumnos === 1 ? '' : 's'}${
            cartera.vencidaCuotas != null ? ` · ${fmt(cartera.vencidaCuotas)} cuotas` : ''
        }`
        : 'Alumnos en mora';

    return (
        <div>
            <PageHeader
                titulo="Panel de control"
                descripcion={subtituloHeader}
                acciones={
                    <div className="flex flex-wrap sm:flex-nowrap items-center gap-2 w-full sm:w-auto">
                        <button
                            type="button"
                            onClick={retry}
                            disabled={refreshing}
                            aria-label="Actualizar datos del panel"
                            className="flex-1 sm:flex-initial inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium min-h-[40px] transition-opacity hover:opacity-85 disabled:opacity-60"
                            style={{
                                background: 'var(--surface)',
                                border: '1px solid var(--border-md)',
                                color: 'var(--jet)',
                            }}
                        >
                            <RefreshCw size={14} className={refreshing ? 'animate-spin' : ''} aria-hidden="true" />
                            {refreshing ? 'Actualizando...' : 'Actualizar'}
                        </button>
                        {canRegistrarPago && (
                            <button
                                type="button"
                                onClick={() => navigate('/cobranza')}
                                className="flex-1 sm:flex-initial inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold min-h-[40px] transition-opacity hover:opacity-90"
                                style={{ background: 'var(--pb)', color: '#fff' }}
                            >
                                <Plus size={15} aria-hidden="true" />
                                Registrar pago
                            </button>
                        )}
                    </div>
                }
            />

            <div className="flex flex-col gap-4 sm:gap-5">
                {/* Banner discreto cuando falla un refresco pero conservamos datos válidos */}
                {refreshError && (
                    <div
                        role="status"
                        className="flex flex-wrap items-center justify-between gap-2 rounded-xl px-3.5 py-2.5 text-xs"
                        style={{
                            background: 'var(--yellow-light)',
                            border: '1px solid rgba(180, 83, 9, 0.25)',
                            color: '#92400e',
                        }}
                    >
                        <span className="inline-flex items-center gap-2 font-medium">
                            <AlertTriangle size={14} aria-hidden="true" />
                            No se pudo actualizar. Mostrando los últimos datos disponibles.
                        </span>
                        <button
                            type="button"
                            onClick={retry}
                            className="font-semibold underline underline-offset-2 min-h-[32px] px-1"
                        >
                            Reintentar
                        </button>
                    </div>
                )}

                {/* Strip compacto de acción urgente para primer viewport (especialmente 360×640) */}
                {accionPrioritaria && (
                    <div
                        className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl px-3.5 py-2.5"
                        style={{
                            background: accionPrioritaria.bg,
                            border: `1px solid ${accionPrioritaria.border}`,
                            color: accionPrioritaria.color,
                        }}
                    >
                        <div className="flex items-center gap-2 min-w-0">
                            <accionPrioritaria.icon size={16} className="shrink-0" aria-hidden="true" />
                            <p className="text-xs sm:text-sm font-medium tabular-nums">
                                {accionPrioritaria.text}
                            </p>
                        </div>
                        {accionPrioritaria.canClick && (
                            <button
                                type="button"
                                onClick={() => navigate(accionPrioritaria.to)}
                                className="inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-1.5 rounded-lg min-h-[34px] shrink-0"
                                style={{ background: 'rgba(255,255,255,0.75)', color: accionPrioritaria.color }}
                            >
                                {accionPrioritaria.ctaLabel}
                                <ArrowRight size={13} aria-hidden="true" />
                            </button>
                        )}
                    </div>
                )}

                {/* ── Banda 1: 4 KPIs prioritarios ── */}
                <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
                    <KpiCard
                        icon={Wallet}
                        label="Recaudación del mes"
                        value={recaudacionValue}
                        sub={recaudacionSub}
                        iconBg="var(--pb-light)"
                        iconColor="var(--pb-mid)"
                        delay={0}
                        badge={
                            <div className="flex flex-wrap items-center gap-1">
                                {recaudacionMes?.cumplimientoPct != null && (
                                    <span
                                        className="text-[11px] font-semibold px-1.5 py-0.5 rounded-full tabular-nums"
                                        style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)' }}
                                    >
                                        {recaudacionMes.cumplimientoPct.toFixed(0)}%
                                    </span>
                                )}
                                {variacionCaja != null && variacionCaja !== 0 && (
                                    <span
                                        className="inline-flex items-center gap-0.5 text-[11px] font-semibold px-1.5 py-0.5 rounded-full tabular-nums"
                                        style={{
                                            background: variacionCaja > 0 ? 'var(--green-light)' : 'var(--red-light)',
                                            color: variacionCaja > 0 ? '#166534' : 'var(--red)',
                                        }}
                                        title="Variación de caja vs. mes anterior"
                                    >
                                        {variacionCaja > 0 ? <TrendingUp size={10} /> : <TrendingDown size={10} />}
                                        {variacionCaja > 0 ? '+' : ''}{variacionCaja.toFixed(1)}%
                                    </span>
                                )}
                            </div>
                        }
                        footer={
                            <span className="text-[11px] font-medium tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                                {nums.pagosHoyCount > 0
                                    ? `Hoy: ${kpi.cobradoHoyUsd} (${kpi.pagosHoyCount} ${nums.pagosHoyCount === 1 ? 'pago' : 'pagos'})`
                                    : 'Sin pagos hoy'}
                            </span>
                        }
                    />

                    <KpiCard
                        icon={AlertTriangle}
                        label="Cartera vencida"
                        value={carteraValue}
                        sub={carteraSub}
                        iconBg="var(--red-light)"
                        iconColor="var(--red)"
                        delay={40}
                        footer={
                            canMorosos ? (
                                <button
                                    type="button"
                                    onClick={() => navigate('/morosos')}
                                    className="inline-flex items-center gap-1 text-[11px] font-semibold underline underline-offset-2"
                                    style={{ color: 'var(--pb-mid)' }}
                                >
                                    Ver morosos
                                    <ArrowRight size={12} aria-hidden="true" />
                                </button>
                            ) : (
                                <span className="text-[11px]" style={{ color: 'var(--jet-mid)' }}>
                                    Saldo vencido
                                </span>
                            )
                        }
                    />

                    <KpiCard
                        icon={CheckCircle2}
                        label="Solvencia"
                        value={kpi.porcentajeSolvencia}
                        sub={`${kpi.solventes} de ${kpi.baseCobrable} cobrables (excl. becados)`}
                        iconBg="var(--green-light)"
                        iconColor="#15803d"
                        delay={80}
                        progress={{
                            value: nums.porcentajeSolvencia,
                            color: solvenciaColor,
                            label: 'Porcentaje de solvencia',
                        }}
                    />

                    <KpiCard
                        icon={Users}
                        label="Matrícula activa"
                        value={kpi.totalActivos}
                        sub={`${kpi.becados} becados · ${kpi.inactivos} retirados`}
                        iconBg="var(--violet-light)"
                        iconColor="var(--violet)"
                        delay={120}
                    />
                </div>

                {/* Nota contextual discreta de tasa BCV (sin KPI card duplicada) */}
                <div
                    className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 rounded-xl px-3.5 py-2 text-xs tabular-nums"
                    style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--jet-mid)' }}
                >
                    <span>
                        Referencia BCV:{' '}
                        <strong style={{ color: 'var(--jet)' }}>{kpi.tasaBcv}</strong>
                        {' · '}
                        {bcvFechaLabel}
                        {tasaBcvFuente ? ` (${tasaBcvFuente})` : ''}
                    </span>
                    {nums.pagosHoyCount > 0 && (
                        <span>
                            Caja hoy en bolívares:{' '}
                            <strong style={{ color: 'var(--jet)' }}>{kpi.cobradoHoyVes}</strong>
                        </span>
                    )}
                </div>

                {/* ── Banda 2: Pendientes operativos (5 cols) + Tendencia financiera (7 cols) ── */}
                <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
                    <div className="lg:col-span-5">
                        <PendientesOperativosBlock
                            pendientesOperativos={pendientesOperativos}
                            cartera={cartera}
                            topGradosMora={topGradosMora}
                            morososLegacy={nums.morosos}
                        />
                    </div>
                    <div className="lg:col-span-7">
                        <TendenciaDashboardBlock />
                    </div>
                </div>

                {/* ── Banda 3: Resumen secundario (Solvencia por grado + Inscripciones compactas) ── */}
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
                    <SolvenciaGradoBlock />
                    <InscripcionesBlock />
                </div>

                {/* ── Banda 4: Recargos compacto (solo visible cuando hay regla activa) ── */}
                <RecargosBlock />
            </div>
        </div>
    );
};

export default Dashboard;
