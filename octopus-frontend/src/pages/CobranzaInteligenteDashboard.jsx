import { useContext, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { toast } from 'react-toastify';
import {
    Wallet, CheckCircle2, AlertCircle, Users, Plus, Sparkles, MessageCircle, Mail, Clock, AlertTriangle,
    ArrowRight, TrendingUp, TrendingDown, Inbox, HandCoins, Target, RefreshCw,
} from 'lucide-react';
import { Card } from '../components/ui/Card';
import { DonutEstadoPagos, BarrasPendientes } from '../components/cobranzaInteligente/Graficos';
import TablaEstudiantes from '../components/cobranzaInteligente/TablaEstudiantes';
import CasosCriticos from '../components/cobranzaInteligente/CasosCriticos';
import MensualidadesPorMonto from '../components/cobranzaInteligente/MensualidadesPorMonto';
import { AuthContext } from '../context/AuthContext';
import { useSede } from '../context/SedeContext';
import { ROLES } from '../constants/roles';
import { useCargaInteligente, mensajeErrorInteligente } from '../hooks/useCargaInteligente';
import { useResumenPorConcepto } from '../hooks/useResumenPorConcepto';
import { useEstadoPorConcepto } from '../hooks/useEstadoPorConcepto';
import { getDashboardInteligente, guardarLineaBaseInteligente } from '../api/cobranza.service';
import { fmt } from '../utils/format';
import { format, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';

/* El dashboard de Cobranza Inteligente solo lo sirve el backend a estos roles. */
const ROLES_RESULTADOS = [ROLES.DIRECTOR, ROLES.ADMINISTRADOR, ROLES.SISTEMAS];
const sinResultados = () => Promise.resolve({ data: null });
const RESUMEN_VACIO = { total_filas: 0, pagados: 0, parciales: 0, pendientes: 0, monto_cobrado_usd: 0, monto_pendiente_usd: 0 };
const DASHBOARD_VACIO = {
    efectividad: { cobrado_al_vencimiento_pct: null, mora_15_pct: null, base_meses: 0 },
    comparacion_linea_base: null,
    distribucion_por_etapa: {},
    ventana_preventiva_dias: 30,
    bandeja: { casos_abiertos: 0, casos_mas_de_15_dias: 0 },
    pagos_por_conciliar: 0,
    envios_7_dias: {},
    recuperado: { atribuido_usd: 0, total_recuperado_usd: 0, casos_atribuidos: 0, casos_totales: 0 },
};

const normalizarDashboard = (datos) => datos ? {
    ...DASHBOARD_VACIO,
    ...datos,
    efectividad: { ...DASHBOARD_VACIO.efectividad, ...(datos.efectividad ?? {}) },
    distribucion_por_etapa: datos.distribucion_por_etapa ?? {},
    bandeja: { ...DASHBOARD_VACIO.bandeja, ...(datos.bandeja ?? {}) },
    envios_7_dias: datos.envios_7_dias ?? {},
    recuperado: { ...DASHBOARD_VACIO.recuperado, ...(datos.recuperado ?? {}) },
} : null;

/* Mismas claves que CicloCobranza.estado en el backend (no las etapas de las reglas de envío). */
const ETAPAS = [
    { clave: 'preventiva', label: 'Por vencer', color: 'var(--teal)' },
    { clave: 'vencida', label: 'Vencida', color: 'var(--yellow)' },
    { clave: 'seguimiento', label: 'Seguimiento', color: 'var(--amber-ink)' },
    { clave: 'prioritaria', label: 'Prioritaria', color: 'var(--orange)' },
    { clave: 'critica', label: 'Crítica', color: 'var(--red)' },
    { clave: 'pausada', label: 'Pausada', color: 'var(--ash)' },
];

const pctDe = (parte, total) => (total ? Math.round((parte / total) * 100) : 0);
const panel = { background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-sm)' };

const formatearCalculadoEn = (valor) => {
    if (!valor) return null;
    try {
        const fecha = typeof valor === 'string' ? parseISO(valor) : new Date(valor);
        if (Number.isNaN(fecha.getTime())) return null;
        return format(fecha, "d 'de' MMM yyyy, h:mm a", { locale: es });
    } catch {
        return null;
    }
};

const textoMetaPeriodo = (periodo) => {
    if (!periodo) return null;
    if (typeof periodo !== 'object') return String(periodo);
    if (periodo.etiqueta) return String(periodo.etiqueta);
    if (periodo.desde && periodo.hasta) return `${periodo.desde} – ${periodo.hasta}`;
    return null;
};

const textoMetaSede = (sede) => {
    if (!sede) return null;
    if (typeof sede !== 'object') return String(sede);
    if (sede.nombre) return String(sede.nombre);
    if (sede.alcance === 'consolidado' || Number(sede.sedes_incluidas) > 1) return 'Todas las sedes';
    return null;
};

/* Mes del año escolar a mostrar por defecto: el actual, o el último ya transcurrido. */
const mesPorDefecto = (lineas) => {
    const hoy = new Date();
    const clave = hoy.getFullYear() * 12 + hoy.getMonth() + 1;
    const pasadas = lineas.filter(l => l.anio * 12 + l.mes <= clave);
    return (pasadas.at(-1) ?? lineas[0])?.etiqueta ?? '';
};

/**
 * Distingue explícitamente "0% real" (denominador > 0 con 0 pagos/casos) de
 * "Sin base suficiente" (denominador == 0 o `denominadorDisponible === false`).
 */
const formatearPorcentajeConBase = (valorPct, denominadorDisponible) => {
    if (denominadorDisponible === false) return 'Sin base suficiente';
    if (valorPct === null || valorPct === undefined) {
        return denominadorDisponible === true ? '0%' : 'Sin base suficiente';
    }
    return `${valorPct}%`;
};

function Kpi({ icono: Icono, color, fondo, titulo, valor, detalle, progreso }) {
    return (
        <div className="rounded-[var(--radius-card)] p-3 sm:p-5 flex flex-col gap-3" style={panel}>
            <div className="flex items-start justify-between gap-2">
                <p className="text-xs sm:text-sm font-medium" style={{ color: 'var(--ash)' }}>{titulo}</p>
                <span className="w-9 h-9 sm:w-10 sm:h-10 rounded-full flex items-center justify-center shrink-0"
                    style={{ background: fondo, color }}>
                    <Icono size={18} />
                </span>
            </div>
            <p className="text-lg sm:text-2xl font-bold tabular-nums tracking-tight truncate" style={{ color: 'var(--jet)' }}>{valor}</p>
            {progreso !== undefined && (
                <div className="h-1.5 rounded-full overflow-hidden" style={{ background: 'var(--ash-light)' }}>
                    <div className="h-full rounded-full transition-[width] duration-500" style={{ width: `${progreso}%`, background: color }} />
                </div>
            )}
            <div className="text-[11px] sm:text-xs" style={{ color: 'var(--ash)' }}>{detalle}</div>
        </div>
    );
}

function Panel({ titulo, accion, children, className = '' }) {
    return (
        <section className={`rounded-[var(--radius-card)] p-4 sm:p-5 ${className}`} style={panel}>
            <div className="flex items-center justify-between gap-2 mb-4">
                <h2 className="text-sm sm:text-base font-semibold" style={{ color: 'var(--jet)' }}>{titulo}</h2>
                {accion}
            </div>
            {children}
        </section>
    );
}

const LinkVer = ({ to, children = 'Ver todos' }) => (
    <Link to={to} className="inline-flex items-center gap-1 text-xs font-medium whitespace-nowrap hover:underline" style={{ color: 'var(--pb-mid)' }}>
        {children}<ArrowRight size={14} />
    </Link>
);

function Recordatorios({ envios }) {
    const filas = [
        { icono: MessageCircle, label: 'Mensajes enviados', valor: envios.enviado ?? 0, color: 'var(--green)', fondo: 'var(--green-light)' },
        { icono: Mail, label: 'Simulados (modo sombra)', valor: envios.simulado ?? 0, color: 'var(--violet)', fondo: 'var(--violet-light)' },
        { icono: Clock, label: 'Programados', valor: envios.pendiente ?? 0, color: 'var(--pb-mid)', fondo: 'var(--pb-light)' },
        { icono: AlertTriangle, label: 'Fallidos', valor: envios.fallido ?? 0, color: 'var(--red)', fondo: 'var(--red-light)' },
    ];
    return (
        <ul className="space-y-3">
            {filas.map(({ icono: Icono, ...f }) => (
                <li key={f.label} className="flex items-center gap-3">
                    <span className="w-9 h-9 rounded-full flex items-center justify-center shrink-0" style={{ background: f.fondo, color: f.color }}>
                        <Icono size={16} />
                    </span>
                    <span className="flex-1 min-w-0 text-sm truncate" style={{ color: 'var(--jet-mid)' }}>{f.label}</span>
                    <span className="text-base font-semibold tabular-nums" style={{ color: 'var(--jet)' }}>{f.valor}</span>
                </li>
            ))}
            <li className="text-[11px] pt-1" style={{ color: 'var(--ash)' }}>Últimos 7 días</li>
        </ul>
    );
}

function Delta({ valor, mejoraSiBaja = false }) {
    if (valor === null || valor === undefined) return <span>Sin línea base</span>;
    const mejora = mejoraSiBaja ? valor < 0 : valor > 0;
    const Icono = valor >= 0 ? TrendingUp : TrendingDown;
    return (
        <span className="inline-flex items-center gap-1 font-medium" style={{ color: mejora ? 'var(--green)' : 'var(--red)' }}>
            <Icono size={13} />{valor > 0 ? '+' : ''}{valor} pp vs. base
        </span>
    );
}

function Indicador({ icono: Icono, titulo, valor, base, detalle, pie }) {
    const esTexto = typeof valor === 'string' && valor.toLowerCase().includes('sin base');
    return (
        <div className="rounded-xl p-3 sm:p-4 flex flex-col gap-1.5" style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}>
            <p className="flex items-center gap-1.5 text-xs font-medium" style={{ color: 'var(--ash)' }}>
                <Icono size={14} style={{ color: 'var(--pb)' }} />{titulo}
            </p>
            <p className={`${esTexto ? 'text-sm sm:text-base font-semibold' : 'text-xl font-bold'} tabular-nums`} style={{ color: esTexto ? 'var(--ash)' : 'var(--jet)' }}>
                {valor}
            </p>
            {base && <p className="text-[11px]" style={{ color: 'var(--ash)' }}>{base}</p>}
            <div className="text-xs" style={{ color: 'var(--ash)' }}>{detalle}</div>
            {pie && <div className="mt-auto pt-1">{pie}</div>}
        </div>
    );
}

function CarteraPorEtapa({ distribucion, ventanaDias = 30 }) {
    const total = ETAPAS.reduce((s, e) => s + (distribucion[e.clave]?.casos ?? 0), 0);
    const porVencer = distribucion.preventiva?.casos ?? 0;
    return (
        <div className="rounded-xl p-3 sm:p-4" style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}>
            <p className="text-xs font-medium mb-3" style={{ color: 'var(--ash)' }}>
                Cartera por etapa · {total - porVencer} en mora · {porVencer} por vencer en {ventanaDias} días
            </p>
            <div className="flex h-2.5 rounded-full overflow-hidden gap-0.5" style={{ background: 'var(--ash-light)' }}>
                {ETAPAS.map(e => {
                    const casos = distribucion[e.clave]?.casos ?? 0;
                    return casos ? <div key={e.clave} title={`${e.label}: ${casos}`} style={{ width: `${pctDe(casos, total)}%`, background: e.color }} /> : null;
                })}
            </div>
            <ul className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2 mt-3">
                {ETAPAS.map(e => (
                    <li key={e.clave} className="flex items-center gap-2 text-xs">
                        <span className="w-2 h-2 rounded-full shrink-0" style={{ background: e.color }} />
                        <span style={{ color: 'var(--jet-mid)' }}>{e.label}</span>
                        <span className="ml-auto lg:ml-0 tabular-nums" style={{ color: 'var(--ash)' }}>
                            {distribucion[e.clave]?.casos ?? 0} · ${fmt(distribucion[e.clave]?.saldo_usd, 0)}
                        </span>
                    </li>
                ))}
            </ul>
        </div>
    );
}

/* Sin Celery Beat no se crea ni sale ningún recordatorio: se avisa en vez de mostrar ceros. */
function MotorDetenido({ motor }) {
    const fechaUltima = motor.ultima_ejecucion ? new Date(motor.ultima_ejecucion) : null;
    const ultima = fechaUltima && !Number.isNaN(fechaUltima.getTime())
        ? `Última ejecución: ${format(fechaUltima, "d 'de' MMMM, h:mm a", { locale: es })}.`
        : 'No se ha ejecutado nunca en este servidor.';
    return (
        <div role="alert" className="flex gap-3 rounded-[var(--radius-card)] p-3 sm:p-4 text-sm"
            style={{ background: 'var(--red-light)', border: '1px solid var(--red)', color: 'var(--jet)' }}>
            <AlertTriangle size={20} className="shrink-0 mt-0.5" style={{ color: 'var(--red)' }} />
            <div className="min-w-0">
                <p className="font-semibold">Los recordatorios automáticos no están saliendo</p>
                <p className="mt-0.5" style={{ color: 'var(--jet-mid)' }}>
                    El servicio programado (Celery Beat y worker) no está corriendo. {ultima} Las cifras de esta
                    pantalla sí están al día; los avisos automáticos se reanudan al encender el servicio.
                </p>
            </div>
        </div>
    );
}

function GestionInteligente({ d }) {
    const comp = d.comparacion_linea_base;
    const ef = d.efectividad || {};
    const baseMeses = ef.base_meses ?? 3;
    const denomVencimiento = ef.denominadores_disponibles?.vencimiento ?? ef.denominador_disponible;
    const denomMora15 = ef.denominadores_disponibles?.mora_15 ?? ef.denominador_disponible;

    const valorVencimiento = formatearPorcentajeConBase(ef.cobrado_al_vencimiento_pct, denomVencimiento);
    const baseVencimiento = denomVencimiento === false
        ? `Sin facturación elegible en últimos ${baseMeses} meses`
        : ef.facturado_elegible_vencimiento_usd !== null && ef.facturado_elegible_vencimiento_usd !== undefined
            ? `Sobre $${fmt(ef.facturado_elegible_vencimiento_usd, 0)} facturados en últimos ${baseMeses} meses`
            : `Últimos ${baseMeses} meses`;

    const valorMora15 = formatearPorcentajeConBase(ef.mora_15_pct, denomMora15);
    const baseMora15 = denomMora15 === false
        ? `Sin vencimientos elegibles en últimos ${baseMeses} meses`
        : `Sobre cartera elegible · últimos ${baseMeses} meses`;

    const rec = d.recuperado || { casos_totales: 0, casos_atribuidos: 0, atribuido_usd: 0, total_recuperado_usd: 0 };
    const hayBaseRecuperado = Number(rec.casos_totales ?? 0) > 0;
    const valorRecuperado = hayBaseRecuperado ? `$${fmt(rec.atribuido_usd, 0)}` : 'Sin base suficiente';
    const detalleRecuperado = hayBaseRecuperado
        ? `${rec.casos_atribuidos} de ${rec.casos_totales} casos · total $${fmt(rec.total_recuperado_usd, 0)}`
        : `0 casos cerrados en últimos ${baseMeses} meses`;

    const esParcial =
        d.meta?.calidad === 'parcial'
        || denomVencimiento === false
        || denomMora15 === false
        || d.cartera_mes?.denominador_disponible === false;

    return (
        <section className="rounded-[var(--radius-card)] p-4 sm:p-5 space-y-3"
            style={{ ...panel, background: 'linear-gradient(135deg, var(--pb-light), var(--surface) 55%)' }}>
            <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
                <h2 className="flex items-center gap-2 text-sm sm:text-base font-semibold" style={{ color: 'var(--jet)' }}>
                    <Sparkles size={18} style={{ color: 'var(--pb)' }} />Gestión inteligente
                </h2>
                <p className="text-xs" style={{ color: 'var(--ash)' }}>Efectividad de los últimos {baseMeses} meses</p>
            </div>
            {esParcial && (
                <p className="text-xs rounded-lg px-3 py-2" style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--ash)' }}>
                    Cobertura parcial: algunos indicadores no cuentan aún con denominador elegible en este período.
                </p>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2 sm:gap-3">
                <Indicador icono={Target} titulo="Cobrado al vencimiento" valor={valorVencimiento}
                    base={baseVencimiento}
                    detalle={denomVencimiento === false ? <span>No comparable sin base</span> : <Delta valor={comp?.delta_cobrado_al_vencimiento_pp} />} />
                <Indicador icono={AlertCircle} titulo="Mora a 15 días" valor={valorMora15}
                    base={baseMora15}
                    detalle={denomMora15 === false ? <span>No comparable sin base</span> : <Delta valor={comp?.delta_mora_15_pp} mejoraSiBaja />} />
                <Indicador icono={HandCoins} titulo="Recuperado por la gestión" valor={valorRecuperado}
                    detalle={detalleRecuperado} />
                <Indicador icono={Inbox} titulo="Casos por atender" valor={d.bandeja.casos_abiertos}
                    detalle={`${d.bandeja.casos_mas_de_15_dias} con más de 15 días · ${d.pagos_por_conciliar} pagos por conciliar`}
                    pie={<LinkVer to="/cobranza/inteligente/gestion">Abrir bandeja</LinkVer>} />
            </div>
            <CarteraPorEtapa distribucion={d.distribucion_por_etapa} ventanaDias={d.ventana_preventiva_dias} />
        </section>
    );
}

function LineaBase({ sedeId, onGuardada }) {
    const [valores, setValores] = useState({ cobrado_al_vencimiento_pct: '', mora_7_pct: '', mora_15_pct: '', mora_30_pct: '' });
    const [guardando, setGuardando] = useState(false);
    const guardar = async () => {
        setGuardando(true);
        try {
            await guardarLineaBaseInteligente(sedeId, valores);
            toast.success('Línea base guardada');
            onGuardada();
        } catch (err) {
            toast.error(mensajeErrorInteligente(err));
        } finally {
            setGuardando(false);
        }
    };
    return (
        <Card titulo="Línea base" subtitulo="Mide los últimos 3 meses antes de encender el módulo y cárgala una vez para comparar.">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
                {[['cobrado_al_vencimiento_pct', '% cobrado al vencimiento'], ['mora_7_pct', '% en mora a 7 días'],
                    ['mora_15_pct', '% en mora a 15 días'], ['mora_30_pct', '% en mora a 30 días']].map(([k, label]) => (
                    <label key={k} className="text-xs" style={{ color: 'var(--ash)' }}>
                        {label}
                        <input type="number" min="0" max="100" step="0.01" value={valores[k]}
                            onChange={e => setValores(v => ({ ...v, [k]: e.target.value }))}
                            className="input mt-1 w-full" />
                    </label>
                ))}
            </div>
            <button type="button" onClick={guardar} disabled={guardando || valores.cobrado_al_vencimiento_pct === ''}
                className="btn btn-primary w-full sm:w-auto !min-h-[44px] mt-3">
                Guardar línea base
            </button>
        </Card>
    );
}

const Bloque = ({ className }) => <div className={`skeleton ${className}`} aria-hidden="true" />;

const CobranzaInteligenteDashboard = () => {
    const navigate = useNavigate();
    const { user } = useContext(AuthContext);
    const sedeCtx = useSede();
    const rol = (user?.rol || '').toLowerCase().trim();
    const veResultados = ROLES_RESULTADOS.includes(rol);
    const configuraModulo = [ROLES.DIRECTOR, ROLES.SISTEMAS].includes(rol);
    const inteligente = useCargaInteligente(veResultados ? getDashboardInteligente : sinResultados);
    const { sedeId } = inteligente;
    const d = useMemo(() => normalizarDashboard(inteligente.data), [inteligente.data]);

    // autoRefresh: KPIs, barras y tabla se ponen al día solos cuando alguien paga.
    const { lineas, totales, loading, error, retry } = useResumenPorConcepto({ concepto: 'mensualidad', sede: sedeId, autoRefresh: true });
    const cargandoMeses = loading || (!totales && !error);
    const [mesElegido, setMesElegido] = useState('');
    const etiquetaMes = mesElegido || mesPorDefecto(lineas);
    const mes = lineas.find(l => l.etiqueta === etiquetaMes);

    const [filtros, setFiltros] = useState({ buscar: '', grado: '', estado: 'todos' });
    const periodo = { concepto: 'mensualidad', mes: mes?.mes, anio: mes?.anio, sede: sedeId, enabled: Boolean(mes), autoRefresh: true };
    const { resumen } = useEstadoPorConcepto(periodo);
    const r = resumen ?? RESUMEN_VACIO;
    const listado = useEstadoPorConcepto({ ...periodo, estado: filtros.estado, gradoSeccion: filtros.grado, buscar: filtros.buscar });

    const barras = useMemo(() => {
        const i = lineas.findIndex(l => l.etiqueta === etiquetaMes);
        return lineas.slice(Math.max(0, i - 5), i + 1);
    }, [lineas, etiquetaMes]);

    const cobrado = Number(r.monto_cobrado_usd);
    const pendiente = Number(r.monto_pendiente_usd);
    const facturado = cobrado + pendiente;
    const cargandoKpis = cargandoMeses || (Boolean(mes) && !resumen);
    const sinMensualidades = !cargandoMeses && !error && lineas.length === 0;
    const hayBaseFacturada = facturado > 0 && d?.cartera_mes?.denominador_disponible !== false;

    const calculadoEn = formatearCalculadoEn(d?.calculado_en || d?.meta?.calculado_en);
    const metaSede = textoMetaSede(d?.meta?.sede)
        || sedeCtx?.sedeActiva?.nombre
        || (sedeCtx?.sedes?.length > 1 ? 'Todas las sedes' : null);
    const metaPeriodo = textoMetaPeriodo(d?.meta?.periodo) || etiquetaMes || null;
    const metaUniverso = d?.meta?.universo || null;

    return (
        <div className="w-full max-w-7xl mx-auto space-y-4 sm:space-y-5 pb-20">
            {/* Encabezado propio: las acciones solo caben junto al título desde xl. */}
            <header className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
                <div className="min-w-0">
                    <h1 className="text-xl sm:text-2xl font-semibold tracking-tight" style={{ color: 'var(--jet)' }}>Cobranza</h1>
                    <p className="text-sm mt-1" style={{ color: 'var(--ash)' }}>
                        Estado de las mensualidades y resultados de la gestión inteligente.
                    </p>
                </div>
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:flex-wrap">
                    <select value={etiquetaMes} onChange={e => setMesElegido(e.target.value)} aria-label="Mes"
                        className="input w-full sm:w-44 !min-h-[44px]" disabled={!lineas.length}>
                        {lineas.map(l => <option key={l.etiqueta} value={l.etiqueta}>{l.etiqueta}</option>)}
                    </select>
                    {veResultados && (
                        <button type="button" className="btn btn-secondary w-full sm:w-auto !min-h-[44px] whitespace-nowrap"
                            disabled={inteligente.loading || inteligente.refreshing}
                            onClick={inteligente.recargar}>
                            <RefreshCw size={15} className={inteligente.refreshing ? 'animate-spin' : ''} aria-hidden="true" />
                            Actualizar
                        </button>
                    )}
                    <button type="button" className="btn btn-secondary w-full sm:w-auto !min-h-[44px] whitespace-nowrap" onClick={() => navigate('/cobranza/inteligente/gestion')}>
                        <Sparkles size={16} />Bandeja de gestión
                    </button>
                    <button type="button" className="btn btn-primary w-full sm:w-auto !min-h-[44px] whitespace-nowrap" style={{ boxShadow: 'var(--glow-pb)' }}
                        onClick={() => navigate('/cobranza')}>
                        <Plus size={16} />Registrar pago
                    </button>
                </div>
            </header>

            {(calculadoEn || metaPeriodo || metaSede || metaUniverso) && (
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-xl px-3.5 py-2 text-xs"
                    style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--ash)' }}>
                    {calculadoEn && <span>Actualizado: <strong style={{ color: 'var(--jet)' }}>{calculadoEn}</strong></span>}
                    {metaPeriodo && <span>Período: <strong style={{ color: 'var(--jet)' }}>{metaPeriodo}</strong></span>}
                    {metaSede && <span>Sede: <strong style={{ color: 'var(--jet)' }}>{metaSede}</strong></span>}
                    {metaUniverso && <span>Universo: <strong style={{ color: 'var(--jet)' }}>{metaUniverso}</strong></span>}
                </div>
            )}

            {veResultados && inteligente.stale && d && (
                <div role="status" className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between rounded-[var(--radius-card)] p-3 sm:p-4 text-sm"
                    style={{ background: 'var(--yellow-light, #fef9c3)', border: '1px solid var(--yellow, #eab308)', color: 'var(--jet)' }}>
                    <div className="flex items-start gap-2.5 min-w-0">
                        <AlertTriangle size={18} className="shrink-0 mt-0.5" style={{ color: 'var(--amber-ink, #92400e)' }} aria-hidden="true" />
                        <p className="min-w-0">
                            Datos de gestión inteligente posiblemente desactualizados. Mostrando la última información válida.
                        </p>
                    </div>
                    <button type="button" onClick={inteligente.recargar} disabled={inteligente.refreshing}
                        className="btn btn-secondary w-full sm:w-auto !min-h-[44px] shrink-0">
                        <RefreshCw size={15} className={inteligente.refreshing ? 'animate-spin' : ''} aria-hidden="true" />
                        Reintentar
                    </button>
                </div>
            )}

            {d?.motor && !d.motor.activo && <MotorDetenido motor={d.motor} />}

            {error && !lineas.length ? (
                <div role="alert" className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between rounded-[var(--radius-card)] p-4 sm:p-5 text-sm"
                    style={{ background: 'var(--red-light)', border: '1px solid var(--red)', color: 'var(--jet)' }}>
                    <div className="flex items-start gap-2.5 min-w-0">
                        <AlertCircle size={20} className="shrink-0 mt-0.5" style={{ color: 'var(--red)' }} aria-hidden="true" />
                        <div className="min-w-0">
                            <p className="font-semibold">No se pudo cargar el resumen de mensualidades</p>
                            <p className="text-xs mt-0.5" style={{ color: 'var(--jet-mid)' }}>
                                Verifica tu conexión e intenta nuevamente para consultar los montos del período.
                            </p>
                        </div>
                    </div>
                    <button type="button" onClick={retry} className="btn btn-primary w-full sm:w-auto !min-h-[44px] shrink-0">
                        <RefreshCw size={15} aria-hidden="true" />Reintentar
                    </button>
                </div>
            ) : sinMensualidades ? (
                <div role="status" className="rounded-[var(--radius-card)] p-6 text-center text-sm" style={{ ...panel, color: 'var(--ash)' }}>
                    No hay mensualidades registradas para el período actual.
                </div>
            ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
                    {cargandoKpis ? [1, 2, 3, 4].map(i => <Bloque key={i} className="h-32 sm:h-40 !rounded-[var(--radius-card)]" />) : (
                        <>
                            <Kpi icono={Wallet} color="var(--pb-mid)" fondo="var(--pb-light)" titulo="Total por cobrar"
                                valor={`$${fmt(facturado, 2)}`}
                                detalle={`Mensualidades de ${etiquetaMes} · ${r.total_filas} alumnos cobrables`} />
                            <Kpi icono={CheckCircle2} color="var(--green)" fondo="var(--green-light)" titulo="Pagado"
                                valor={`$${fmt(cobrado, 2)}`}
                                progreso={hayBaseFacturada ? pctDe(cobrado, facturado) : 0}
                                detalle={hayBaseFacturada ? (
                                    <>
                                        <span>{pctDe(cobrado, facturado)}% del total</span>
                                        <span className="block">Sobre ${fmt(facturado, 2)} facturados · {etiquetaMes}</span>
                                    </>
                                ) : 'Sin base suficiente'} />
                            <Kpi icono={AlertCircle} color="var(--red)" fondo="var(--red-light)" titulo="Pendiente"
                                valor={`$${fmt(pendiente, 2)}`}
                                progreso={hayBaseFacturada ? pctDe(pendiente, facturado) : 0}
                                detalle={hayBaseFacturada ? (
                                    <>
                                        <span>{pctDe(pendiente, facturado)}% del total</span>
                                        <span className="block">Sobre ${fmt(facturado, 2)} facturados · {etiquetaMes}</span>
                                    </>
                                ) : 'Sin base suficiente'} />
                            <Kpi icono={Users} color="var(--violet)" fondo="var(--violet-light)" titulo="Total estudiantes"
                                valor={r.total_filas}
                                detalle={r.total_filas > 0
                                    ? `${r.pendientes + r.parciales} de ${r.total_filas} con saldo pendiente`
                                    : 'Sin estudiantes cobrables en este mes'} />
                        </>
                    )}
                </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 sm:gap-4">
                <Panel titulo="Estado de pagos">
                    {error && !lineas.length ? (
                        <p className="text-sm py-6 text-center" style={{ color: 'var(--ash)' }}>Sin datos disponibles por error de carga.</p>
                    ) : cargandoKpis ? <Bloque className="h-40" /> : <DonutEstadoPagos resumen={r} />}
                </Panel>
                <Panel titulo="Mensualidades pendientes">
                    {error && !lineas.length ? (
                        <p className="text-sm py-6 text-center" style={{ color: 'var(--ash)' }}>Sin datos disponibles por error de carga.</p>
                    ) : cargandoMeses ? <Bloque className="h-48" /> : <BarrasPendientes lineas={barras} seleccionada={etiquetaMes} />}
                </Panel>
                {veResultados && (
                    <Panel titulo="Recordatorios" className="md:col-span-2 lg:col-span-1"
                        accion={<LinkVer to="/cobranza/historial-whatsapp" />}>
                        {inteligente.loading && <Bloque className="h-40" />}
                        {d && <Recordatorios envios={d.envios_7_dias} />}
                        {!inteligente.loading && inteligente.error && !d && (
                            <div role="alert" className="py-4 text-center space-y-3">
                                <p className="text-sm" style={{ color: 'var(--red)' }}>{inteligente.error}</p>
                                <button type="button" onClick={inteligente.recargar} className="btn btn-secondary btn-sm !min-h-[44px]">
                                    <RefreshCw size={14} aria-hidden="true" />Reintentar
                                </button>
                            </div>
                        )}
                        {inteligente.apagada && (
                            <p className="text-sm py-6 text-center" style={{ color: 'var(--ash)' }}>
                                Los recordatorios automáticos están apagados en esta sede.{' '}
                                {configuraModulo && (
                                    <Link to="/configuracion#cobranza-inteligente" className="font-medium underline" style={{ color: 'var(--pb-mid)' }}>
                                        Configurar
                                    </Link>
                                )}
                            </p>
                        )}
                    </Panel>
                )}
            </div>

            <CasosCriticos />

            <MensualidadesPorMonto mes={mes} sede={sedeId} />

            {veResultados && inteligente.loading && <Bloque className="h-56 !rounded-[var(--radius-card)]" />}
            {veResultados && !inteligente.loading && inteligente.error && !d && (
                <section role="alert" className="rounded-[var(--radius-card)] p-4 sm:p-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"
                    style={{ background: 'var(--red-light)', border: '1px solid var(--red)', color: 'var(--jet)' }}>
                    <div className="flex items-start gap-2.5 min-w-0">
                        <AlertCircle size={20} className="shrink-0 mt-0.5" style={{ color: 'var(--red)' }} aria-hidden="true" />
                        <div className="min-w-0">
                            <p className="text-sm font-semibold">No se pudieron cargar los resultados de gestión inteligente</p>
                            <p className="text-xs mt-0.5" style={{ color: 'var(--jet-mid)' }}>{inteligente.error}</p>
                        </div>
                    </div>
                    <button type="button" onClick={inteligente.recargar} disabled={inteligente.refreshing}
                        className="btn btn-primary w-full sm:w-auto !min-h-[44px] shrink-0">
                        <RefreshCw size={15} className={inteligente.refreshing ? 'animate-spin' : ''} aria-hidden="true" />
                        Reintentar
                    </button>
                </section>
            )}
            {d && <GestionInteligente d={d} />}

            <TablaEstudiantes filtros={filtros} setFiltros={setFiltros} listado={listado} />

            {d && !d.comparacion_linea_base && <LineaBase sedeId={sedeId} onGuardada={inteligente.recargar} />}
        </div>
    );
};

export default CobranzaInteligenteDashboard;
