import { useContext } from 'react';
import { useNavigate } from 'react-router-dom';
import {
    FileCheck2, Clock, AlertCircle, ChevronRight, CheckCircle2, Info,
} from 'lucide-react';
import { AuthContext } from '../../context/AuthContext';
import { ROLES, ROLE_GROUPS } from '../../constants/roles';
import { fmt } from '../../utils/format';
import { Card } from '../ui/Card';

const PendienteRow = ({
    icon: Icon,
    iconBg,
    iconColor,
    title,
    detail,
    badge,
    canNavigate,
    onClick,
}) => {
    const content = (
        <>
            <div
                className="p-2 rounded-lg shrink-0"
                style={{ background: iconBg, color: iconColor }}
                aria-hidden="true"
            >
                <Icon size={16} />
            </div>
            <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-2">
                    <p className="text-sm font-medium truncate" style={{ color: 'var(--jet)' }}>
                        {title}
                    </p>
                    {badge}
                </div>
                <p className="text-xs mt-0.5 tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                    {detail}
                </p>
            </div>
            {canNavigate && (
                <ChevronRight
                    size={16}
                    className="shrink-0"
                    style={{ color: 'var(--jet-mid)' }}
                    aria-hidden="true"
                />
            )}
        </>
    );

    if (canNavigate) {
        return (
            <button
                type="button"
                onClick={onClick}
                className="w-full text-left flex items-center gap-3 rounded-xl px-3 py-2.5 min-h-[44px] transition-colors hover:bg-[var(--bg)]"
                style={{ border: '1px solid var(--border)' }}
            >
                {content}
            </button>
        );
    }

    return (
        <div
            className="w-full flex items-center gap-3 rounded-xl px-3 py-2.5 min-h-[44px]"
            style={{ border: '1px solid var(--border)' }}
        >
            {content}
        </div>
    );
};

const PendientesOperativosBlock = ({
    pendientesOperativos,
    cartera,
    topGradosMora,
    morososLegacy = 0,
}) => {
    const { user } = useContext(AuthContext) || {};
    const rol = (user?.rol || '').toLowerCase().trim();
    const navigate = useNavigate();

    const canRevisarComprobantes = [
        ROLES.DIRECTOR,
        ROLES.SISTEMAS,
        ROLES.ADMINISTRADOR,
        ROLES.COBRANZA,
    ].includes(rol);
    const canCobranzaDashboard = [...ROLE_GROUPS.FINANZAS, ROLES.DIRECTIVO_RED].includes(rol);
    const canMorosos = ROLE_GROUPS.MORA.includes(rol);
    const canReportes = ROLE_GROUPS.FINANZAS.includes(rol);

    const hasModernData = Boolean(pendientesOperativos || cartera || topGradosMora);

    if (!hasModernData) {
        return (
            <Card
                titulo="Pendientes operativos"
                subtitulo="Seguimiento diario de cobranza"
                className="h-full flex flex-col"
            >
                <div
                    className="rounded-xl p-4 flex items-start gap-3"
                    style={{ background: 'var(--bg)', border: '1px solid var(--border)' }}
                >
                    <Info size={16} className="shrink-0 mt-0.5" style={{ color: 'var(--jet-mid)' }} aria-hidden="true" />
                    <div className="min-w-0 space-y-2">
                        <p className="text-xs leading-relaxed" style={{ color: 'var(--jet-mid)' }}>
                            El desglose de comprobantes y vencimientos cercanos no está disponible en esta versión del servidor.
                        </p>
                        {morososLegacy > 0 && canMorosos && (
                            <button
                                type="button"
                                onClick={() => navigate('/morosos')}
                                className="inline-flex items-center gap-1 text-xs font-semibold underline underline-offset-2 min-h-[36px]"
                                style={{ color: 'var(--pb-mid)' }}
                            >
                                Revisar {fmt(morososLegacy)} alumnos en mora
                                <ChevronRight size={14} />
                            </button>
                        )}
                    </div>
                </div>
            </Card>
        );
    }

    const comprobantesCount = pendientesOperativos?.comprobantesPorRevisar;
    const comprobantesMonto = pendientesOperativos?.comprobantesMontoUsd;
    const comprobantesDias = pendientesOperativos?.comprobantesMasAntiguoDias;
    const pagosRevision = pendientesOperativos?.pagosEnRevision;

    const porVencerAlumnos = cartera?.porVencer5dAlumnos;
    const porVencerUsd = cartera?.porVencer5dUsd;

    const mora30Alumnos = cartera?.moraMayor30dAlumnos;
    const mora30Usd = cartera?.moraMayor30dUsd;

    const allZeroReal =
        (comprobantesCount === 0 || comprobantesCount === null || comprobantesCount === undefined) &&
        (pagosRevision === 0 || pagosRevision === null || pagosRevision === undefined) &&
        (porVencerAlumnos === 0 || porVencerAlumnos === null || porVencerAlumnos === undefined) &&
        (mora30Alumnos === 0 || mora30Alumnos === null || mora30Alumnos === undefined) &&
        (
            comprobantesCount === 0 ||
            porVencerAlumnos === 0 ||
            mora30Alumnos === 0
        );

    const gradosConMora = Array.isArray(topGradosMora)
        ? topGradosMora.filter((g) => Number(g?.morosos ?? 0) > 0 || Number(g?.monto_vencido_usd ?? 0) > 0).slice(0, 4)
        : [];

    const formatComprobantesDetail = () => {
        if (comprobantesCount === null || comprobantesCount === undefined) return 'Dato no disponible';
        if (comprobantesCount === 0) {
            if (pagosRevision && pagosRevision > 0) {
                return `${fmt(pagosRevision)} pago${pagosRevision === 1 ? '' : 's'} en revisión`;
            }
            return 'Al día · 0 por revisar';
        }
        const parts = [];
        if (comprobantesMonto !== null && comprobantesMonto !== undefined) {
            parts.push(`$${fmt(comprobantesMonto, 2)}`);
        }
        if (comprobantesDias !== null && comprobantesDias !== undefined && comprobantesDias > 0) {
            parts.push(`más antiguo: ${fmt(comprobantesDias)} d`);
        }
        if (pagosRevision && pagosRevision > 0) {
            parts.push(`${fmt(pagosRevision)} en revisión`);
        }
        return parts.length > 0 ? parts.join(' · ') : 'Pendientes de validación';
    };

    const formatVencimientosDetail = () => {
        if (porVencerAlumnos === null || porVencerAlumnos === undefined) return 'Dato no disponible';
        if (porVencerAlumnos === 0) return 'Sin vencimientos en los próximos 5 días';
        const montoTxt = porVencerUsd !== null && porVencerUsd !== undefined ? ` · $${fmt(porVencerUsd, 2)}` : '';
        return `${fmt(porVencerAlumnos)} alumno${porVencerAlumnos === 1 ? '' : 's'}${montoTxt}`;
    };

    const formatMora30Detail = () => {
        if (mora30Alumnos === null || mora30Alumnos === undefined) return 'Dato no disponible';
        if (mora30Alumnos === 0) return 'Sin cuentas con más de 30 días de atraso';
        const montoTxt = mora30Usd !== null && mora30Usd !== undefined ? ` · $${fmt(mora30Usd, 2)}` : '';
        return `${fmt(mora30Alumnos)} alumno${mora30Alumnos === 1 ? '' : 's'}${montoTxt}`;
    };

    return (
        <Card
            titulo="Pendientes operativos"
            subtitulo="Acciones prioritarias de cobranza"
            className="h-full flex flex-col"
        >
            <div className="flex flex-col gap-3 flex-1">
                {allZeroReal ? (
                    <div
                        className="rounded-xl p-4 flex items-center gap-3"
                        style={{ background: 'var(--green-light)', border: '1px solid rgba(22, 163, 74, 0.25)' }}
                    >
                        <CheckCircle2 size={20} className="shrink-0" style={{ color: '#15803d' }} aria-hidden="true" />
                        <div className="min-w-0">
                            <p className="text-sm font-semibold" style={{ color: '#14532d' }}>
                                Sin pendientes hoy
                            </p>
                            <p className="text-xs mt-0.5" style={{ color: '#166534' }}>
                                No hay comprobantes por revisar, vencimientos próximos ni mora mayor a 30 días.
                            </p>
                        </div>
                    </div>
                ) : (
                    <div className="flex flex-col gap-2">
                        <PendienteRow
                            icon={FileCheck2}
                            iconBg={(comprobantesCount ?? 0) > 0 ? 'var(--yellow-light)' : 'var(--bg)'}
                            iconColor={(comprobantesCount ?? 0) > 0 ? '#b45309' : 'var(--jet-mid)'}
                            title="Comprobantes por revisar"
                            detail={formatComprobantesDetail()}
                            badge={
                                comprobantesCount !== null && comprobantesCount !== undefined ? (
                                    <span
                                        className="text-xs font-semibold px-2 py-0.5 rounded-full tabular-nums shrink-0"
                                        style={{
                                            background: comprobantesCount > 0 ? 'var(--yellow-light)' : 'var(--bg)',
                                            color: comprobantesCount > 0 ? '#92400e' : 'var(--jet-mid)',
                                        }}
                                    >
                                        {fmt(comprobantesCount)}
                                    </span>
                                ) : null
                            }
                            canNavigate={canRevisarComprobantes}
                            onClick={() => navigate('/comprobantes/revision')}
                        />

                        <PendienteRow
                            icon={Clock}
                            iconBg={(porVencerAlumnos ?? 0) > 0 ? 'var(--pb-light)' : 'var(--bg)'}
                            iconColor={(porVencerAlumnos ?? 0) > 0 ? 'var(--pb-mid)' : 'var(--jet-mid)'}
                            title="Vencimientos ≤ 5 días"
                            detail={formatVencimientosDetail()}
                            badge={
                                porVencerAlumnos !== null && porVencerAlumnos !== undefined ? (
                                    <span
                                        className="text-xs font-semibold px-2 py-0.5 rounded-full tabular-nums shrink-0"
                                        style={{
                                            background: porVencerAlumnos > 0 ? 'var(--pb-light)' : 'var(--bg)',
                                            color: porVencerAlumnos > 0 ? 'var(--pb-mid)' : 'var(--jet-mid)',
                                        }}
                                    >
                                        {fmt(porVencerAlumnos)}
                                    </span>
                                ) : null
                            }
                            canNavigate={canCobranzaDashboard}
                            onClick={() => navigate('/cobranza/dashboard?vista=por_vencer')}
                        />

                        <PendienteRow
                            icon={AlertCircle}
                            iconBg={(mora30Alumnos ?? 0) > 0 ? 'var(--red-light)' : 'var(--bg)'}
                            iconColor={(mora30Alumnos ?? 0) > 0 ? 'var(--red)' : 'var(--jet-mid)'}
                            title="Mora mayor a 30 días"
                            detail={formatMora30Detail()}
                            badge={
                                mora30Alumnos !== null && mora30Alumnos !== undefined ? (
                                    <span
                                        className="text-xs font-semibold px-2 py-0.5 rounded-full tabular-nums shrink-0"
                                        style={{
                                            background: mora30Alumnos > 0 ? 'var(--red-light)' : 'var(--bg)',
                                            color: mora30Alumnos > 0 ? 'var(--red)' : 'var(--jet-mid)',
                                        }}
                                    >
                                        {fmt(mora30Alumnos)}
                                    </span>
                                ) : null
                            }
                            canNavigate={canMorosos}
                            onClick={() => navigate('/morosos')}
                        />
                    </div>
                )}

                {gradosConMora.length > 0 && (
                    <div className="pt-2" style={{ borderTop: '1px solid var(--border)' }}>
                        <p
                            className="text-[11px] font-semibold uppercase tracking-wider mb-2"
                            style={{ color: 'var(--jet-mid)' }}
                        >
                            Grados con mayor deuda
                        </p>
                        <div className="flex flex-col gap-1.5">
                            {gradosConMora.map((g) => {
                                const gradoNombre = g.grado || 'Sin grado';
                                const rowInner = (
                                    <>
                                        <div className="min-w-0 flex-1">
                                            <p className="text-xs font-medium truncate" style={{ color: 'var(--jet)' }}>
                                                {gradoNombre}
                                            </p>
                                            <p className="text-[11px] tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                                                {fmt(g.morosos)} de {fmt(g.total_alumnos)} en mora · {Number(g.solvencia_pct ?? 0).toFixed(0)}% solvencia
                                            </p>
                                        </div>
                                        <div className="flex items-center gap-1.5 shrink-0">
                                            <span className="text-xs font-semibold tabular-nums" style={{ color: 'var(--red)' }}>
                                                ${fmt(g.monto_vencido_usd, 2)}
                                            </span>
                                            {canReportes && (
                                                <ChevronRight size={14} style={{ color: 'var(--jet-mid)' }} aria-hidden="true" />
                                            )}
                                        </div>
                                    </>
                                );

                                if (canReportes) {
                                    return (
                                        <button
                                            key={gradoNombre}
                                            type="button"
                                            onClick={() => navigate(`/reportes?tab=concepto&grado=${encodeURIComponent(gradoNombre)}`)}
                                            className="w-full text-left flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 min-h-[40px] transition-colors hover:bg-[var(--bg)]"
                                        >
                                            {rowInner}
                                        </button>
                                    );
                                }

                                return (
                                    <div
                                        key={gradoNombre}
                                        className="w-full flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 min-h-[40px]"
                                    >
                                        {rowInner}
                                    </div>
                                );
                            })}
                        </div>
                    </div>
                )}
            </div>
        </Card>
    );
};

export default PendientesOperativosBlock;
