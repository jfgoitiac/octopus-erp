import { useRef, useMemo, useEffect, useState, useCallback, memo } from 'react';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import { useNavigate } from 'react-router-dom';
import { toast } from 'react-toastify';
import {
    Users, AlertTriangle, TrendingUp, BookOpen,
    DollarSign, Wallet, CheckCircle, UserMinus, Award, RefreshCw, Sparkles,
    Download, Flag, Check, UserRoundCheck, Filter,
} from 'lucide-react';
import { useDashboardStats } from '../hooks/useDashboardStats';
import { registrarFeedbackDashboard } from '../api/dashboardService';
import { formatearFechaCalculo, formatearFechaCorta } from '../utils/dashboardMetrics';
import KpiCard from '../components/dashboard/KpiCard';
import DonutChart from '../components/dashboard/DonutChart';
import DashboardSkeleton from '../components/dashboard/DashboardSkeleton';
import DashboardStatePanel from '../components/dashboard/DashboardStatePanel';
import DashboardMetaBar from '../components/dashboard/DashboardMetaBar';
import InscripcionesBlock from '../components/dashboard/InscripcionesBlock';
import SolvenciaGradoBlock from '../components/dashboard/SolvenciaGradoBlock';
import RecargosBlock from '../components/dashboard/RecargosBlock';
import MorosidadChartBlock from '../components/dashboard/MorosidadChartBlock';
import { fmt } from '../utils/format';
import { PageHeader } from '../components/ui/PageHeader';
import { Card } from '../components/ui/Card';

const FEEDBACK_MESSAGES = {
    confirmacion: 'Observación confirmada',
    reporte: 'Observación reportada para revisión',
    revision: 'Solicitud de revisión humana registrada',
};

// ─── pequeños helpers de UI locales ──────────────────────────────────────────

const Legend = memo(({ items }) => (
    <div className="flex flex-wrap gap-x-4 gap-y-1.5 mt-3 justify-center">
        {items.map(item => (
            // Stable key on label — avoids DOM destruction when value updates
            <div key={item.label} className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full flex-shrink-0" style={{ background: item.color }} />
                <span className="text-[11px]" style={{ color: 'var(--ash)' }}>{item.label}</span>
                <span className="text-[11px] font-medium" style={{ color: 'var(--jet)' }}>{item.value}</span>
            </div>
        ))}
    </div>
));
Legend.displayName = 'Legend';

const Provenance = ({ calculadoTexto, fuentes = [], compact = false }) => (
    <details className={compact ? 'text-[10px]' : 'text-xs'}>
        <summary className="cursor-pointer list-none underline underline-offset-2" style={{ color: 'var(--ash)' }}>
            Origen y método
        </summary>
        <div className="mt-2 rounded-lg p-2.5 leading-relaxed" style={{ background: 'var(--bg)', color: 'var(--ash)', border: '0.5px solid var(--border)' }}>
            Fuente: <strong style={{ color: 'var(--jet)' }}>{fuentes.length > 0 ? fuentes.join(', ') : 'Cobranza y registro académico'}</strong><br />
            Calculado: <strong style={{ color: 'var(--jet)' }}>{calculadoTexto || 'Sin fecha de cálculo'}</strong><br />
            Método: <strong style={{ color: 'var(--jet)' }}>reglas analíticas v1.0</strong> (sin IA generativa).
        </div>
    </details>
);

const ChartHeader = ({ calculadoTexto, fuentes, action }) => (
    <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
        <span className="text-[10px]" style={{ color: 'var(--ash)' }}>
            {calculadoTexto ? `Calculado ${calculadoTexto}` : 'Sin fecha de cálculo'}
        </span>
        <div className="flex items-center gap-2">
            {action}
            <Provenance calculadoTexto={calculadoTexto} fuentes={fuentes} compact />
        </div>
    </div>
);

// Hover handled via direct DOM mutation — avoids a React re-render per mouse event.
const CobranzaFila = memo(({ icon: Icon, label, value, color, bg }) => {
    const rowRef    = useRef(null);
    const timerRef  = useRef(null);

    useEffect(() => () => clearTimeout(timerRef.current), []);

    const activate   = () => { if (rowRef.current) rowRef.current.style.boxShadow = `0 4px 16px ${color}20`; };
    const deactivate = () => { if (rowRef.current) rowRef.current.style.boxShadow = ''; };
    const onTouchStart = () => { clearTimeout(timerRef.current); activate(); };
    const onTouchEnd   = () => { timerRef.current = setTimeout(deactivate, 200); };

    return (
        <div
            ref={rowRef}
            className="flex items-center gap-3 rounded-lg px-3 py-3"
            style={{
                background: 'var(--bg)',
                border: '0.5px solid var(--border)',
                transition: 'box-shadow 0.2s ease',
            }}
            onMouseEnter={activate}
            onMouseLeave={deactivate}
            onTouchStart={onTouchStart}
            onTouchEnd={onTouchEnd}
        >
            <div className="p-2 rounded-lg flex-shrink-0" style={{ background: bg, color }}>
                <Icon size={15} />
            </div>
            <div>
                <p className="text-[10px]" style={{ color: 'var(--ash)' }}>{label}</p>
                <p className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>{value}</p>
            </div>
        </div>
    );
});
CobranzaFila.displayName = 'CobranzaFila';

// ─── componente principal ─────────────────────────────────────────────────────

const Dashboard = () => {
    const {
        raw: s,
        hasData,
        loading,
        refreshing,
        error,
        stale,
        staleMessage,
        retry,
        meta,
        calculadoEn,
        tasaBcvFecha,
        financialData,
        genderData,
        totalGender,
        kpi,
    } = useDashboardStats();
    const navigate = useNavigate();
    const [submittingTipo, setSubmittingTipo] = useState(null);
    const [feedbackRegistro, setFeedbackRegistro] = useState(null);

    // date-fns format with locale is non-trivial; compute once per mount, not every render
    const today = useMemo(
        () => format(new Date(), "d 'de' MMMM 'de' yyyy", { locale: es }),
        []
    );

    const calculadoTexto = useMemo(
        () => formatearFechaCalculo(calculadoEn),
        [calculadoEn]
    );

    const tasaBcvFechaTexto = useMemo(
        () => formatearFechaCorta(tasaBcvFecha),
        [tasaBcvFecha]
    );

    const sedeId = meta?.sedeId ?? null;

    const enviarFeedback = useCallback(async (tipo, contextoExtra = {}) => {
        if (submittingTipo) return;
        setSubmittingTipo(tipo);
        try {
            const contexto = {
                pantalla: 'dashboard_principal',
                calculado_en: calculadoEn,
                ...contextoExtra,
            };
            const res = await registrarFeedbackDashboard({
                dashboard: 'admin',
                tipo,
                contexto,
                sede: sedeId,
            });
            if (!res || res.id === undefined || res.id === null) {
                throw new Error('Respuesta incompleta del servidor');
            }
            const etiqueta = FEEDBACK_MESSAGES[tipo] || 'Registro guardado';
            setFeedbackRegistro({
                id: res.id,
                tipo,
                etiqueta,
                creadoEn: res.creado_en ?? null,
            });
            toast.success(`${etiqueta} (registro #${res.id}).`);
        } catch {
            toast.error('No se pudo registrar la acción en el servidor. Intenta nuevamente.');
        } finally {
            setSubmittingTipo(null);
        }
    }, [submittingTipo, calculadoEn, sedeId]);

    const exportSummary = () => {
        if (!kpi) return;
        const rows = [
            ['Métrica', 'Valor'],
            ['Alumnos activos', kpi.totalActivos],
            ['Cobrables', kpi.totalCobrables],
            ['Solventes', kpi.solventes],
            ['En mora', kpi.morosos],
            ['Becados', kpi.totalBecados],
            ['Cobrado hoy USD', kpi.cobradoHoyUsd],
            ['Cobrado hoy VES', kpi.cobradoHoyVes],
            ['Calculado en', calculadoTexto || 'Sin fecha de cálculo'],
        ];
        const blob = new Blob([rows.map(row => row.join(',')).join('\n')], { type: 'text/csv;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url; link.download = 'resumen-dashboard.csv'; link.click();
        URL.revokeObjectURL(url);
    };

    if (loading && !hasData) {
        return <DashboardStatePanel estado="loading" skeleton={<DashboardSkeleton />} />;
    }

    if (error || !hasData || !s || !kpi) {
        return (
            <div className="flex flex-col gap-4">
                <DashboardStatePanel
                    estado="error"
                    titulo="No se pudieron cargar los datos del panel"
                    mensaje="No fue posible obtener los indicadores del servidor. No se muestran cifras en cero ni sugerencias para evitar conclusiones poco confiables."
                    onRetry={retry}
                    textoReintentar="Reintentar"
                    cargando={loading}
                    acciones={
                        <button
                            type="button"
                            onClick={() => enviarFeedback('revision', { origen: 'error_carga_inicial', error: error || 'sin_datos' })}
                            disabled={Boolean(submittingTipo)}
                            className="inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium min-h-[44px] disabled:opacity-50"
                            style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
                        >
                            <UserRoundCheck size={14} />
                            {submittingTipo === 'revision' ? 'Enviando…' : 'Solicitar revisión humana'}
                        </button>
                    }
                />
                {feedbackRegistro && feedbackRegistro.tipo === 'revision' && (
                    <p className="text-xs text-center" style={{ color: '#166534' }}>
                        {feedbackRegistro.etiqueta} (registro #{feedbackRegistro.id}).
                    </p>
                )}
            </div>
        );
    }

    const universoResumen = [
        { label: 'activos', value: kpi.totalActivos },
        { label: 'cobrables', value: kpi.totalCobrables },
        { label: 'becados', value: kpi.totalBecados },
    ];

    return (
        <div>
            <PageHeader
                titulo="Panel de control"
                descripcion={today}
                acciones={
                    <div className="flex gap-2 w-full sm:w-auto">
                        <button
                            type="button"
                            onClick={exportSummary}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium min-h-[44px] justify-center"
                            style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)', color: 'var(--ash)' }}
                        >
                            <Download size={12} />Exportar
                        </button>
                        <button
                            type="button"
                            onClick={retry}
                            disabled={refreshing}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-opacity hover:opacity-80 min-h-[44px] justify-center disabled:opacity-50"
                            style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)', color: 'var(--ash)' }}
                        >
                            <RefreshCw size={12} className={refreshing ? 'animate-spin' : ''} />
                            {refreshing ? 'Actualizando…' : 'Actualizar'}
                        </button>
                    </div>
                }
            />

            <div className="flex flex-col gap-5">
                {stale && (
                    <DashboardStatePanel
                        estado="stale"
                        calculadoEn={calculadoEn}
                        mensaje={staleMessage}
                        onRetry={retry}
                        textoReintentar="Reintentar"
                        cargando={refreshing}
                    />
                )}

                <DashboardMetaBar
                    meta={meta}
                    calculadoEn={calculadoEn}
                    universoResumen={universoResumen}
                    stale={stale}
                />

                <Card className="anim-scale-in dashboard-insight-new" padding="normal">
                    <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
                        <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2 mb-1">
                                <Sparkles size={15} style={{ color: 'var(--pb)' }} />
                                <span className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>Lectura asistida</span>
                            </div>
                            <p className="text-sm" style={{ color: 'var(--ash)' }}>
                                {s.morosos > 0
                                    ? `Los datos disponibles sugieren revisar ${kpi.morosos} cuentas en mora antes de priorizar la cobranza de hoy.`
                                    : 'Los datos disponibles no muestran cuentas en mora para priorizar hoy.'}
                            </p>
                            <div className="mt-2">
                                <Provenance calculadoTexto={calculadoTexto} fuentes={meta.fuentes} />
                            </div>
                        </div>
                        <div className="flex flex-wrap gap-2 shrink-0">
                            <button
                                type="button"
                                onClick={() => navigate('/morosos')}
                                className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-3 text-xs font-semibold"
                                style={{ background: 'var(--pb)', color: '#fff' }}
                            >
                                <Filter size={13} />Filtrar mora
                            </button>
                            <button
                                type="button"
                                onClick={() => navigate('/cobranza/dashboard')}
                                className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-3 text-xs font-semibold"
                                style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
                            >
                                Profundizar
                            </button>
                            <button
                                type="button"
                                onClick={() => enviarFeedback('confirmacion', { origen: 'lectura_asistida', morosos: s.morosos })}
                                disabled={Boolean(submittingTipo)}
                                aria-label="Confirmar observación"
                                className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-lg px-2.5 disabled:opacity-50"
                                style={{ border: '0.5px solid var(--border-md)', color: 'var(--ash)' }}
                                title="Confirmar observación"
                            >
                                <Check size={14} />
                            </button>
                            <button
                                type="button"
                                onClick={() => enviarFeedback('reporte', { origen: 'lectura_asistida', morosos: s.morosos })}
                                disabled={Boolean(submittingTipo)}
                                aria-label="Reportar para revisión"
                                className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-lg px-2.5 disabled:opacity-50"
                                style={{ border: '0.5px solid var(--border-md)', color: 'var(--ash)' }}
                                title="Reportar para revisión"
                            >
                                <Flag size={14} />
                            </button>
                        </div>
                    </div>
                    {feedbackRegistro && (feedbackRegistro.tipo === 'confirmacion' || feedbackRegistro.tipo === 'reporte') && (
                        <p className="mt-3 text-xs" style={{ color: '#166534' }}>
                            {feedbackRegistro.etiqueta} (registro #{feedbackRegistro.id}).
                        </p>
                    )}
                </Card>

                {/* ── Row 1: KPI cards ── */}
                <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
                    <KpiCard icon={Users}         label="Alumnos activos" value={kpi.totalActivos}
                        sub={`${kpi.inactivos} retirados`}
                        accent="#4f6ef7" iconBg="var(--pb-light)" iconColor="#4f6ef7" delay={0} />
                    <KpiCard icon={CheckCircle}   label="Solventes"       value={kpi.solventes}
                        accent="#16a34a" iconBg="#dcfce7" iconColor="#16a34a" delay={60} />
                    <KpiCard icon={AlertTriangle} label="En mora"         value={kpi.morosos}
                        accent="#dc2626" iconBg="var(--red-light)" iconColor="#dc2626" delay={120} />
                    <KpiCard icon={Award}         label="Becados"         value={kpi.becados}
                        accent="#7c3aed" iconBg="#ede9fe" iconColor="#7c3aed" delay={180} />
                    <KpiCard icon={UserMinus}     label="Retirados"       value={kpi.inactivos}
                        accent="#6b7280" iconBg="var(--ash-light)" iconColor="#6b7280" delay={240} />
                    <KpiCard icon={TrendingUp}    label="Tasa BCV"        value={kpi.tasaBcv}
                        sub={tasaBcvFechaTexto || 'Sin fecha de referencia'}
                        accent="#4f6ef7" iconBg="var(--pb-light)" iconColor="#4f6ef7" delay={300} />
                </div>

                {/* ── Row 2: inscripciones (independiente del resto de este dashboard) ── */}
                <InscripcionesBlock />

                {/* ── Solvencia por grado: inmediatamente debajo de "Ocupación por
                     grado" (Card colapsable dentro de InscripcionesBlock, no una
                     Row propia de este archivo — ver NOTAS_TECNICAS.md). Bloque
                     autoabastecido, visible solo para
                     director/administrador/cobranza/sistemas. ── */}
                <SolvenciaGradoBlock />

                {/* ── Cobro de recargos (solo visible si hay regla de recargo activa) ── */}
                <RecargosBlock />

                {/* ── Evolución e índice de morosidad (por día, semana o mes) ── */}
                <MorosidadChartBlock />

                {/* ── Row 3: gráficas + cobranza ── */}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">

                    {/* Estado financiero */}
                    <Card titulo="Estado financiero" className="flex flex-col anim-scale-in card-lift">
                        <ChartHeader
                            calculadoTexto={calculadoTexto}
                            fuentes={meta.fuentes}
                            action={
                                <button
                                    type="button"
                                    onClick={() => navigate('/morosos')}
                                    className="text-[10px] font-semibold underline underline-offset-2"
                                    style={{ color: 'var(--pb)' }}
                                >
                                    Ver detalle
                                </button>
                            }
                        />
                        <div className="flex justify-center flex-1 items-center">
                            <DonutChart data={financialData} size={180} thickness={30} />
                        </div>
                        <Legend items={financialData} />
                    </Card>

                    {/* Distribución por género */}
                    <Card titulo="Distribución por género" className="flex flex-col anim-scale-in card-lift">
                        <ChartHeader
                            calculadoTexto={calculadoTexto}
                            fuentes={meta.fuentes}
                            action={
                                <button
                                    type="button"
                                    onClick={() => navigate('/alumnos')}
                                    className="text-[10px] font-semibold underline underline-offset-2"
                                    style={{ color: 'var(--pb)' }}
                                >
                                    Explorar
                                </button>
                            }
                        />
                        <div className="flex justify-center my-4">
                            <DonutChart data={genderData} size={180} thickness={30} label="estudiantes" />
                        </div>
                        <div className="flex justify-center gap-6">
                            {genderData.map(g => {
                                const pct = totalGender > 0 ? Math.round((g.value / totalGender) * 100) : 0;
                                return (
                                    <div key={g.label} className="text-center">
                                        <p className="text-2xl font-semibold" style={{ color: g.color }}>{fmt(g.value)}</p>
                                        <p className="text-[10px]" style={{ color: 'var(--ash)' }}>{g.label}</p>
                                        <p className="text-[10px] font-medium" style={{ color: g.color }}>{pct}%</p>
                                    </div>
                                );
                            })}
                        </div>
                    </Card>

                    {/* Cobranza hoy */}
                    <Card titulo="Cobranza hoy" className="flex flex-col gap-3 anim-scale-in card-lift">
                        <ChartHeader
                            calculadoTexto={calculadoTexto}
                            fuentes={meta.fuentes}
                            action={
                                <button
                                    type="button"
                                    onClick={() => navigate('/cobranza/dashboard')}
                                    className="text-[10px] font-semibold underline underline-offset-2"
                                    style={{ color: 'var(--pb)' }}
                                >
                                    Profundizar
                                </button>
                            }
                        />
                        <CobranzaFila icon={DollarSign} label="Total USD cobrado" value={kpi.cobradoHoyUsd} color="#16a34a" bg="#dcfce7" />
                        <CobranzaFila icon={Wallet}     label="Total VES cobrado" value={kpi.cobradoHoyVes} color="#4f6ef7" bg="var(--pb-light)" />
                        <CobranzaFila icon={BookOpen}   label="Pagos procesados"  value={kpi.pagosHoyCount} color="#7c3aed" bg="#ede9fe" />
                        {(s.pagos_hoy_count ?? 0) === 0 && (
                            <div className="rounded-lg p-3 text-center" style={{ background: '#fffbeb', border: '0.5px solid #fde68a' }}>
                                <p className="text-[11px] font-medium" style={{ color: '#92400e' }}>
                                    Aún no hay pagos registrados hoy para generar sugerencias de cobranza.
                                </p>
                                <div className="mt-2 flex flex-wrap justify-center gap-2">
                                    <button
                                        type="button"
                                        onClick={retry}
                                        disabled={refreshing}
                                        className="inline-flex items-center justify-center min-h-[44px] px-2.5 text-[11px] font-medium underline disabled:opacity-50"
                                        style={{ color: '#92400e' }}
                                    >
                                        Reintentar
                                    </button>
                                    <button
                                        type="button"
                                        onClick={() => enviarFeedback('revision', { origen: 'cobranza_hoy_sin_pagos', pagos_hoy_count: 0 })}
                                        disabled={Boolean(submittingTipo)}
                                        className="inline-flex items-center justify-center min-h-[44px] px-2.5 text-[11px] font-medium underline disabled:opacity-50"
                                        style={{ color: '#92400e' }}
                                    >
                                        {submittingTipo === 'revision' ? 'Enviando…' : 'Solicitar revisión humana'}
                                    </button>
                                </div>
                            </div>
                        )}
                        {feedbackRegistro && feedbackRegistro.tipo === 'revision' && (
                            <div className="rounded-lg p-2 text-[11px]" style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)' }}>
                                <UserRoundCheck size={13} className="inline mr-1" />
                                {feedbackRegistro.etiqueta} (registro #{feedbackRegistro.id}).
                            </div>
                        )}
                    </Card>
                </div>
            </div>
        </div>
    );
};

export default Dashboard;
