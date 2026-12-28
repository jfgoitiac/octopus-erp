import { User, Loader2, CheckCircle2, DollarSign, ArrowRight } from 'lucide-react';
import DecimalInput from '../../components/DecimalInput';
import { fmt } from '../../utils/formato';
import { Bone } from '../../components/shared/Skeleton.jsx';
import { Card } from '../../components/ui/Card';
import { Link } from 'react-router-dom';
import { format, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';
import ReportesPendientesCobranza from '../../components/comprobantes/ReportesPendientesCobranza';

/** Alterna la selección de todos los ids de una lista contra un array `selected*`,
 * invocando el toggle existente solo para los ids que falten (o sobren). */
const toggleTodos = (ids, selected, toggle, alumnoId) => {
    const todosSeleccionados = ids.length > 0 && ids.every(id => selected.includes(id));
    if (todosSeleccionados) {
        ids.forEach(id => { if (selected.includes(id)) toggle(alumnoId, id); });
    } else {
        ids.forEach(id => { if (!selected.includes(id)) toggle(alumnoId, id); });
    }
};

/** Botón "Seleccionar todas" / "Deseleccionar todas" para la cabecera de un bloque. */
const BotonSeleccionarTodas = ({ ids, selected, onClick, color }) => {
    if (ids.length <= 1) return null;
    const todosSeleccionados = ids.every(id => selected.includes(id));
    return (
        <button
            type="button"
            onClick={onClick}
            className="text-[10px] font-semibold px-1.5 py-0.5 rounded"
            style={{ color }}
        >
            {todosSeleccionados ? 'Deseleccionar todas' : 'Seleccionar todas'}
        </button>
    );
};

const BloqueDeudaAlumno = ({
    alu,
    datos,
    sel,
    toggleCuota,
    toggleSolvencia,
    toggleMens,
    setMontoParcial,
    toggleFutura,
    tasa,
    adelantosRequierenUSD,
}) => {
    const mensualidades           = datos.mensualidades_pendientes || [];
    const mensualidadesFuturas    = datos.mensualidades_futuras || [];
    const cuotasInscripcion       = datos.cuotas_inscripcion_pendientes || [];
    const cuotasSolvencia         = datos.cuotas_solvencia_pendientes || [];
    const penalidades = datos.penalidades_convenio || [];
    const selectedMens            = sel?.selectedMens || [];
    const selectedCuotas          = sel?.selectedCuotas || [];
    const selectedSolvencias      = sel?.selectedSolvencias || [];
    const selectedFuturas         = sel?.selectedFuturas || [];
    const montosParciales         = sel?.montosParciales || {};

    return (
        <div className="rounded-xl p-4 space-y-4" style={{ border: '1px solid var(--pb)', background: 'var(--porcelain)' }}>
            <p className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--pb)' }}>
                {datos.nombre_completo || datos.nombre}
            </p>

            {/* Cuotas de inscripción pendientes */}
            {cuotasInscripcion.length > 0 && (
                <div className="rounded-xl p-3" style={{ border: '1.5px solid #f59e0b44', background: '#fffbeb' }}>
                    <div className="flex items-center justify-between mb-2">
                        <p className="text-[11px] uppercase tracking-widest font-bold" style={{ color: '#b45309' }}>
                            Cuota de Inscripción pendiente
                        </p>
                        <BotonSeleccionarTodas
                            ids={cuotasInscripcion.map(c => c.id)}
                            selected={selectedCuotas}
                            onClick={() => toggleTodos(cuotasInscripcion.map(c => c.id), selectedCuotas, toggleCuota, alu.id)}
                            color="#b45309"
                        />
                    </div>
                    <div className="space-y-2">
                        {cuotasInscripcion.map(c => {
                            const isSel   = selectedCuotas.includes(c.id);
                            const ov      = montosParciales[`cuota_${c.id}`];
                            // saldo: lo que falta hoy tras abonos previos (ver views.py)
                            const saldo   = c.saldo !== undefined ? c.saldo : c.monto_usd;
                            const abonada = parseFloat(saldo) < parseFloat(c.monto_usd) - 0.01;
                            const parcial = isSel && ov !== undefined && ov !== '' && parseFloat(ov) < parseFloat(saldo) - 0.01;
                            return (
                                <div key={c.id}>
                                    <label
                                        className="flex items-center justify-between p-3 cursor-pointer transition-all"
                                        style={{
                                            border: isSel ? '1.5px solid #f59e0b' : '0.5px solid #fde68a',
                                            background: isSel ? '#fef3c7' : '#fff',
                                            borderRadius: isSel ? '0.5rem 0.5rem 0 0' : '0.5rem',
                                        }}
                                    >
                                        <div className="flex items-center gap-3">
                                            <input
                                                type="checkbox"
                                                checked={isSel}
                                                onChange={() => toggleCuota(alu.id, c.id)}
                                                style={{ accentColor: '#f59e0b', width: 15, height: 15 }}
                                                aria-label={`Cuota de inscripción ${c.periodo_escolar}`}
                                            />
                                            <div>
                                                <span className="text-sm font-medium" style={{ color: 'var(--jet)' }}>
                                                    Inscripción {c.periodo_escolar}
                                                </span>
                                                {parcial && <span className="text-[10px] font-bold ml-1.5 px-1.5 py-0.5 rounded" style={{ background: '#f97316', color: '#fff' }}>PARCIAL</span>}
                                            </div>
                                        </div>
                                        <div className="text-right">
                                            {abonada && (
                                                <span className="text-[10px] line-through mr-1" style={{ color: 'var(--ash)' }}>${c.monto_usd}</span>
                                            )}
                                            <span className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>${saldo}</span>
                                            <p className="text-[10px]" style={{ color: 'var(--ash)' }}>Bs. {fmt(parseFloat(saldo) * tasa)}</p>
                                            {abonada && (
                                                <p className="text-[10px] font-semibold" style={{ color: '#b45309' }}>Ya abonado ${c.monto_pagado}</p>
                                            )}
                                        </div>
                                    </label>
                                    {isSel && (
                                        <div className="flex items-center gap-2 px-3 py-2 rounded-b-lg"
                                            style={{ background: '#fef3c7', borderLeft: '1.5px solid #f59e0b', borderRight: '1.5px solid #f59e0b', borderBottom: '1.5px solid #f59e0b' }}>
                                            <span className="text-[10px] font-medium flex-1" style={{ color: '#b45309' }}>Monto a abonar (USD):</span>
                                            <div className="relative">
                                                <span className="absolute left-2 top-1/2 -translate-y-1/2 text-xs font-bold" style={{ color: 'var(--ash)' }}>$</span>
                                                <DecimalInput
                                                    className="pl-6 pr-2 py-1 rounded-md text-sm font-semibold outline-none w-28"
                                                    style={{ border: '1px solid #f59e0b', background: '#fff', color: 'var(--jet)' }}
                                                    value={ov !== undefined ? ov : saldo}
                                                    onChange={v => setMontoParcial(alu.id, 'cuota', c.id, v)}
                                                    max={parseFloat(saldo)}
                                                    aria-label={`Monto a abonar para inscripción ${c.periodo_escolar}`}
                                                />
                                            </div>
                                            {parcial && (
                                                <button type="button"
                                                    onClick={() => setMontoParcial(alu.id, 'cuota', c.id, saldo)}
                                                    className="text-[10px] px-2 py-1 rounded-md"
                                                    style={{ background: '#f59e0b', color: '#fff' }}>
                                                    Completo
                                                </button>
                                            )}
                                        </div>
                                    )}
                                </div>
                            );
                        })}
                    </div>
                </div>
            )}

            {/* Solvencia pendiente */}
            {cuotasSolvencia.length > 0 && (
                <div className="rounded-xl p-3" style={{ border: '1.5px solid #dc262644', background: '#fef2f2' }}>
                    <div className="flex items-center justify-between mb-2">
                        <p className="text-[11px] uppercase tracking-widest font-bold" style={{ color: '#b91c1c' }}>
                            Solvencia pendiente
                        </p>
                        <BotonSeleccionarTodas
                            ids={cuotasSolvencia.map(c => c.id)}
                            selected={selectedSolvencias}
                            onClick={() => toggleTodos(cuotasSolvencia.map(c => c.id), selectedSolvencias, toggleSolvencia, alu.id)}
                            color="#b91c1c"
                        />
                    </div>
                    <div className="space-y-2">
                        {cuotasSolvencia.map(c => {
                            const isSel   = selectedSolvencias.includes(c.id);
                            const ov      = montosParciales[`solv_${c.id}`];
                            // saldo: lo que realmente falta pagar hoy, ya descontando
                            // abonos previos (ver views.py) — nunca el monto_usd bruto,
                            // que llevaría a permitir/mostrar un monto mayor al que el
                            // backend va a aceptar (abono rechazado por "excede el saldo").
                            const saldo   = c.saldo !== undefined ? c.saldo : c.monto_usd;
                            const abonada = parseFloat(saldo) < parseFloat(c.monto_usd) - 0.01;
                            const parcial = isSel && ov !== undefined && ov !== '' && parseFloat(ov) < parseFloat(saldo) - 0.01;
                            return (
                                <div key={c.id}>
                                    <label
                                        className="flex items-center justify-between p-3 cursor-pointer transition-all"
                                        style={{
                                            border: isSel ? '1.5px solid #dc2626' : '0.5px solid #fecaca',
                                            background: isSel ? '#fee2e2' : '#fff',
                                            borderRadius: isSel ? '0.5rem 0.5rem 0 0' : '0.5rem',
                                        }}
                                    >
                                        <div className="flex items-center gap-3">
                                            <input
                                                type="checkbox"
                                                checked={isSel}
                                                onChange={() => toggleSolvencia(alu.id, c.id)}
                                                style={{ accentColor: '#dc2626', width: 15, height: 15 }}
                                                aria-label={`Solvencia ${c.concepto || c.periodo_escolar}`}
                                            />
                                            <div>
                                                <span className="text-sm font-medium" style={{ color: 'var(--jet)' }}>
                                                    {c.concepto || `Solvencia ${c.periodo_escolar}`}
                                                </span>
                                                {parcial && <span className="text-[10px] font-bold ml-1.5 px-1.5 py-0.5 rounded" style={{ background: '#f97316', color: '#fff' }}>PARCIAL</span>}
                                                {c.concepto && (
                                                    <p className="text-[10px]" style={{ color: 'var(--ash)' }}>
                                                        Solvencia {c.periodo_escolar}
                                                    </p>
                                                )}
                                            </div>
                                        </div>
                                        <div className="text-right">
                                            {abonada && (
                                                <span className="text-[10px] line-through mr-1" style={{ color: 'var(--ash)' }}>${c.monto_usd}</span>
                                            )}
                                            <span className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>${saldo}</span>
                                            <p className="text-[10px]" style={{ color: 'var(--ash)' }}>Bs. {fmt(parseFloat(saldo) * tasa)}</p>
                                            {abonada && (
                                                <p className="text-[10px] font-semibold" style={{ color: '#b45309' }}>Ya abonado ${c.monto_pagado}</p>
                                            )}
                                        </div>
                                    </label>
                                    {isSel && (
                                        <div className="flex items-center gap-2 px-3 py-2 rounded-b-lg"
                                            style={{ background: '#fee2e2', borderLeft: '1.5px solid #dc2626', borderRight: '1.5px solid #dc2626', borderBottom: '1.5px solid #dc2626' }}>
                                            <span className="text-[10px] font-medium flex-1" style={{ color: '#b91c1c' }}>Monto a abonar (USD):</span>
                                            <div className="relative">
                                                <span className="absolute left-2 top-1/2 -translate-y-1/2 text-xs font-bold" style={{ color: 'var(--ash)' }}>$</span>
                                                <DecimalInput
                                                    className="pl-6 pr-2 py-1 rounded-md text-sm font-semibold outline-none w-28"
                                                    style={{ border: '1px solid #dc2626', background: '#fff', color: 'var(--jet)' }}
                                                    value={ov !== undefined ? ov : saldo}
                                                    onChange={v => setMontoParcial(alu.id, 'solv', c.id, v)}
                                                    max={parseFloat(saldo)}
                                                    aria-label={`Monto a abonar para solvencia ${c.concepto || c.periodo_escolar}`}
                                                />
                                            </div>
                                            {parcial && (
                                                <button type="button"
                                                    onClick={() => setMontoParcial(alu.id, 'solv', c.id, saldo)}
                                                    className="text-[10px] px-2 py-1 rounded-md"
                                                    style={{ background: '#dc2626', color: '#fff' }}>
                                                    Completo
                                                </button>
                                            )}
                                        </div>
                                    )}
                                </div>
                            );
                        })}
                    </div>
                </div>
            )}

            {penalidades.length > 0 && (
                <section aria-label="Penalidades de convenios" className="space-y-3 rounded-xl border border-[var(--border-md)] bg-white p-3">
                    <h3 className="text-sm font-semibold text-[var(--jet)]">Penalidades de convenios</h3>
                    <ul className="space-y-3">
                        {penalidades.map(p => (
                            <li key={p.id} className="flex min-w-0 flex-col gap-1 sm:flex-row sm:items-start sm:justify-between sm:gap-3">
                                <div className="min-w-0 break-words">
                                    <p className="text-sm text-[var(--jet)]">{p.descripcion}</p>
                                    <p className="text-xs text-[var(--jet-mid)]">{p.fecha_programada ? format(parseISO(p.fecha_programada), "d 'de' MMM yyyy", { locale: es }) : ''}</p>
                                </div>
                                <p className="shrink-0 text-sm font-semibold tabular-nums text-[var(--red)]">USD {fmt(p.monto_usd)}</p>
                            </li>
                        ))}
                    </ul>
                    <p className="text-xs text-[var(--jet-mid)]">Se cobran por separado de las mensualidades. Registra el pago con concepto Multa y aplica el recibo desde Convenios.</p>
                    <Link to="/cobranza/inteligente/gestion?tab=convenios" className="inline-flex min-h-11 items-center text-sm font-semibold text-[var(--pb)] underline underline-offset-4">Ir a Convenios</Link>
                </section>
            )}

            {/* Mensualidades */}
            <div className="rounded-xl p-3" style={{ border: '0.5px solid var(--border-md)', background: '#fff' }}>
                <div className="flex items-center justify-between mb-2">
                    <p className="text-[11px] uppercase tracking-widest" style={{ color: 'var(--ash)' }}>
                        Mensualidades pendientes
                    </p>
                    <BotonSeleccionarTodas
                        ids={mensualidades.map(m => m.id)}
                        selected={selectedMens}
                        onClick={() => toggleTodos(mensualidades.map(m => m.id), selectedMens, toggleMens, alu.id)}
                        color="var(--pb)"
                    />
                </div>
                {mensualidades.length === 0 ? (
                    <div className="flex items-center gap-2 text-sm py-2" style={{ color: 'var(--ash)' }}>
                        <CheckCircle2 size={15} style={{ color: '#16a34a' }} />
                        Sin mensualidades en mora
                    </div>
                ) : (
                    <div className="space-y-2">
                        {mensualidades.map(m => {
                            const isSel   = selectedMens.includes(m.id);
                            const ov      = montosParciales[`mens_${m.id}`];
                            const saldo   = m.saldo !== undefined ? m.saldo : m.monto_usd;
                            // saldo_a_pagar_hoy = saldo + recargo - descuento (mutuamente
                            // excluyentes), resuelto HOY por el backend (misma fuente de
                            // verdad que usa RegistrarPagoView al cobrar) — es el monto
                            // real a cobrar, no solo el saldo nominal.
                            const saldoHoy   = m.saldo_a_pagar_hoy !== undefined ? m.saldo_a_pagar_hoy : saldo;
                            const tieneRecargo   = parseFloat(m.monto_recargo || 0) > 0;
                            const tieneDescuento = parseFloat(m.monto_descuento || 0) > 0;
                            const abonada = parseFloat(saldo) < parseFloat(m.monto_usd) - 0.01;
                            const parcial = isSel && ov !== undefined && ov !== '' && parseFloat(ov) < parseFloat(saldoHoy) - 0.01;
                            return (
                                <div key={m.id}>
                                    <label
                                        className="flex items-center justify-between p-3 cursor-pointer transition-all"
                                        style={{
                                            border: isSel ? '1.5px solid var(--pb)' : '0.5px solid var(--border)',
                                            background: isSel ? 'var(--pb-light)' : 'var(--bg)',
                                            borderRadius: isSel ? '0.5rem 0.5rem 0 0' : '0.5rem',
                                        }}
                                    >
                                        <div className="flex items-center gap-3">
                                            <input
                                                type="checkbox"
                                                checked={isSel}
                                                onChange={() => toggleMens(alu.id, m.id)}
                                                style={{ accentColor: 'var(--pb)', width: 15, height: 15 }}
                                                aria-label={`Mensualidad ${m.mes} ${m.anio}`}
                                            />
                                            <div>
                                                <span className="text-sm font-medium" style={{ color: 'var(--jet)' }}>{m.mes} {m.anio}</span>
                                                {parcial && <span className="text-[10px] font-bold ml-1.5 px-1.5 py-0.5 rounded" style={{ background: '#f97316', color: '#fff' }}>PARCIAL</span>}
                                            </div>
                                        </div>
                                        <div className="text-right">
                                            {tieneRecargo ? (
                                                <>
                                                    <span className="text-[10px] line-through" style={{ color: 'var(--ash)' }}>${m.monto_usd}</span>{' '}
                                                    <span className="text-sm font-semibold" style={{ color: 'var(--red)' }}>${saldoHoy}</span>
                                                    <p className="text-[10px] font-semibold" style={{ color: 'var(--red)' }}>+ ${m.monto_recargo} {m.nombre_recargo}</p>
                                                </>
                                            ) : tieneDescuento ? (
                                                <>
                                                    <span className="text-[10px] line-through" style={{ color: 'var(--ash)' }}>${m.monto_usd}</span>{' '}
                                                    <span className="text-sm font-semibold" style={{ color: '#16a34a' }}>${saldoHoy}</span>
                                                    <p className="text-[10px] font-semibold" style={{ color: '#16a34a' }}>-${m.monto_descuento} {m.nombre_descuento}</p>
                                                </>
                                            ) : (
                                                <>
                                                    {abonada && (
                                                        <span className="text-[10px] line-through mr-1" style={{ color: 'var(--ash)' }}>${m.monto_usd}</span>
                                                    )}
                                                    <span className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>${saldoHoy}</span>
                                                </>
                                            )}
                                            <p className="text-[10px]" style={{ color: 'var(--ash)' }}>Bs. {fmt(parseFloat(saldoHoy) * tasa)}</p>
                                            {abonada && (
                                                <p className="text-[10px] font-semibold" style={{ color: '#b45309' }}>Saldo: ${saldo}</p>
                                            )}
                                        </div>
                                    </label>
                                    {isSel && (
                                        <div className="flex items-center gap-2 px-3 py-2 rounded-b-lg"
                                            style={{ background: 'var(--pb-light)', borderLeft: '1.5px solid var(--pb)', borderRight: '1.5px solid var(--pb)', borderBottom: '1.5px solid var(--pb)' }}>
                                            <span className="text-[10px] font-medium flex-1" style={{ color: 'var(--pb)' }}>Monto a abonar (USD):</span>
                                            <div className="relative">
                                                <span className="absolute left-2 top-1/2 -translate-y-1/2 text-xs font-bold" style={{ color: 'var(--ash)' }}>$</span>
                                                <DecimalInput
                                                    className="pl-6 pr-2 py-1 rounded-md text-sm font-semibold outline-none w-28"
                                                    style={{ border: '1px solid var(--pb)', background: '#fff', color: 'var(--jet)' }}
                                                    value={ov !== undefined ? ov : saldoHoy}
                                                    onChange={v => setMontoParcial(alu.id, 'mens', m.id, v)}
                                                    max={parseFloat(saldoHoy)}
                                                    aria-label={`Monto a abonar para mensualidad ${m.mes} ${m.anio}`}
                                                />
                                            </div>
                                            {parcial && (
                                                <button type="button"
                                                    onClick={() => setMontoParcial(alu.id, 'mens', m.id, saldoHoy)}
                                                    className="text-[10px] px-2 py-1 rounded-md"
                                                    style={{ background: 'var(--pb)', color: '#fff' }}>
                                                    Completo
                                                </button>
                                            )}
                                        </div>
                                    )}
                                </div>
                            );
                        })}
                    </div>
                )}

                {/* Mensualidades futuras (adelantos) */}
                {mensualidadesFuturas.length > 0 && (
                    <div className="mt-4 pt-4" style={{ borderTop: '0.5px solid var(--border)' }}>
                        <div className="flex items-center gap-2 mb-2">
                            <span className="text-[10px] font-bold px-2 py-0.5 rounded-full" style={{ background: adelantosRequierenUSD ? '#7c3aed' : 'var(--pb)', color: '#fff' }}>ADELANTO</span>
                            <p className="text-[11px] uppercase tracking-widest" style={{ color: adelantosRequierenUSD ? '#7c3aed' : 'var(--pb)' }}>Mensualidades futuras</p>
                        </div>
                        {adelantosRequierenUSD && (
                            <p className="text-[10px] mb-2 px-2 py-1.5 rounded-md flex items-center gap-1" style={{ background: '#ede9fe', color: '#7c3aed' }}>
                                <DollarSign size={10} /> Solo disponible pagando con Efectivo USD o Zelle
                            </p>
                        )}
                        <div className="space-y-2">
                            {mensualidadesFuturas.map(m => {
                                const isSel   = selectedFuturas.includes(m.id);
                                const ov      = montosParciales[`futura_${m.id}`];
                                const saldo   = m.saldo !== undefined ? m.saldo : m.monto_usd;
                                const abonada = parseFloat(saldo) < parseFloat(m.monto_usd) - 0.01;
                                const parcial = isSel && ov !== undefined && ov !== '' && parseFloat(ov) < parseFloat(saldo) - 0.01;
                                const acento    = adelantosRequierenUSD ? '#7c3aed' : 'var(--pb)';
                                const acentoBg  = adelantosRequierenUSD ? '#ede9fe' : 'var(--pb-light)';
                                const borderSuave = adelantosRequierenUSD ? '#d8b4fe' : 'var(--border)';
                                const bgSuave      = adelantosRequierenUSD ? '#faf5ff' : 'var(--bg)';
                                return (
                                    <div key={m.id}>
                                        <label
                                            className="flex items-center justify-between p-3 cursor-pointer transition-all"
                                            style={{
                                                border: isSel ? `1.5px solid ${acento}` : `0.5px solid ${borderSuave}`,
                                                background: isSel ? acentoBg : bgSuave,
                                                borderRadius: isSel ? '0.5rem 0.5rem 0 0' : '0.5rem',
                                            }}
                                        >
                                            <div className="flex items-center gap-3">
                                                <input
                                                    type="checkbox"
                                                    checked={isSel}
                                                    onChange={() => toggleFutura(alu.id, m.id)}
                                                    style={{ accentColor: acento, width: 15, height: 15 }}
                                                    aria-label={`Adelanto ${m.mes} ${m.anio}`}
                                                />
                                                <div>
                                                    <span className="text-sm font-medium" style={{ color: 'var(--jet)' }}>{m.mes} {m.anio}</span>
                                                    {parcial && <span className="text-[10px] font-bold ml-1.5 px-1.5 py-0.5 rounded" style={{ background: '#f97316', color: '#fff' }}>PARCIAL</span>}
                                                </div>
                                            </div>
                                            <div className="text-right">
                                                <span className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>${m.monto_usd}</span>
                                                <p className="text-[10px]" style={{ color: 'var(--ash)' }}>Bs. {fmt(parseFloat(m.monto_usd) * tasa)}</p>
                                                {abonada && (
                                                    <p className="text-[10px] font-semibold" style={{ color: acento }}>Saldo: ${saldo}</p>
                                                )}
                                            </div>
                                        </label>
                                        {isSel && (
                                            <div className="flex items-center gap-2 px-3 py-2 rounded-b-lg"
                                                style={{ background: acentoBg, borderLeft: `1.5px solid ${acento}`, borderRight: `1.5px solid ${acento}`, borderBottom: `1.5px solid ${acento}` }}>
                                                <span className="text-[10px] font-medium flex-1" style={{ color: acento }}>Monto a abonar (USD):</span>
                                                <div className="relative">
                                                    <span className="absolute left-2 top-1/2 -translate-y-1/2 text-xs font-bold" style={{ color: 'var(--ash)' }}>$</span>
                                                    <DecimalInput
                                                        className="pl-6 pr-2 py-1 rounded-md text-sm font-semibold outline-none w-28"
                                                        style={{ border: `1px solid ${acento}`, background: '#fff', color: 'var(--jet)' }}
                                                        value={ov !== undefined ? ov : saldo}
                                                        onChange={v => setMontoParcial(alu.id, 'futura', m.id, v)}
                                                        max={parseFloat(saldo)}
                                                        aria-label={`Monto adelanto para ${m.mes} ${m.anio}`}
                                                    />
                                                </div>
                                                {parcial && (
                                                    <button type="button"
                                                        onClick={() => setMontoParcial(alu.id, 'futura', m.id, saldo)}
                                                        className="text-[10px] px-2 py-1 rounded-md"
                                                        style={{ background: acento, color: '#fff' }}>
                                                        Completo
                                                    </button>
                                                )}
                                            </div>
                                        )}
                                    </div>
                                );
                            })}
                        </div>
                    </div>
                )}
            </div>
        </div>
    );
};

const CobranzaStep1 = ({
    cedula,
    buscarAlumno,
    loadingBusqueda,
    representanteNombre,
    alumnosRep,
    alumnosSeleccionados,
    toggleAlumno,
    datosAlumnos,
    seleccion,
    toggleCuota,
    toggleSolvencia,
    cuotasProyectoInversion,
    selectedProyectos,
    toggleProyecto,
    montosParcialesProyectos,
    setMontoParcialProyecto,
    toggleMens,
    setMontoParcial,
    toggleFutura,
    tasa,
    totalGenVES,
    totalGenUSD,
    setStep,
    haySeleccion,
    adelantosRequierenUSD,
    representanteCedula = '',
    comprobanteVinculadoId = null,
    ocultarReportesPendientes = false,
    onVincularComprobante,
    onDesvincularComprobante,
}) => {
    const hayDeudaEnAlgunAlumno = alumnosRep.some(a =>
        (a.mensualidades_pendientes?.length || 0) +
        (a.cuotas_inscripcion_pendientes?.length || 0) +
        (a.cuotas_solvencia_pendientes?.length || 0) > 0
    );

    return (
        <Card className="max-w-2xl mx-auto anim-fade-up">
            {/* Search box */}
            <div className="mb-5">
                <label className="block text-[11px] uppercase tracking-widest mb-2" style={{ color: 'var(--ash)' }}>
                    Cédula del representante
                </label>
                <div className="relative">
                    <User className="absolute left-3 top-1/2 -translate-y-1/2" style={{ color: 'var(--ash)' }} size={15} />
                    <input
                        type="tel"
                        inputMode="numeric"
                        className="w-full pl-9 pr-8 py-2 rounded-lg outline-none transition-colors"
                        style={{
                            border: loadingBusqueda ? '1.5px solid var(--pb)' : '0.5px solid var(--border-md)',
                            background: '#fff', color: 'var(--jet)', fontSize: '16px',
                        }}
                        placeholder="Ej: 12345678"
                        value={cedula}
                        onChange={e => buscarAlumno(e.target.value)}
                        autoFocus
                        aria-label="Cédula del representante"
                    />
                    {loadingBusqueda && (
                        <Loader2 className="animate-spin absolute right-3 top-1/2 -translate-y-1/2" size={14} style={{ color: 'var(--ash)' }} />
                    )}
                </div>

                {loadingBusqueda && !representanteNombre && (
                    <div className="mt-4 space-y-3 anim-fade-up">
                        <Bone className="h-3 w-40" />
                        <div className="rounded-xl p-3 space-y-2" style={{ border: '0.5px solid var(--border-md)', background: '#fff' }}>
                            <Bone className="h-3 w-1/2" />
                            <Bone className="h-2.5 w-1/3" />
                        </div>
                    </div>
                )}
            </div>

            {representanteNombre && (
                <div className="space-y-4 anim-fade-up">
                    {/* Representante */}
                    <div className="rounded-xl p-4" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                        <p className="text-[11px] uppercase tracking-widest mb-1" style={{ color: 'var(--ash)' }}>Representante</p>
                        <p className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>{representanteNombre}</p>
                    </div>

                    {!ocultarReportesPendientes && (
                        <ReportesPendientesCobranza
                            representanteCedula={representanteCedula || cedula}
                            comprobanteVinculadoId={comprobanteVinculadoId}
                            onVincular={onVincularComprobante}
                            onDesvincular={onDesvincularComprobante}
                        />
                    )}

                    {/* Alumnos: selección múltiple — se puede pagar la deuda de varios hijos a la vez */}
                    <div className="rounded-xl p-4" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                        <p className="text-[11px] uppercase tracking-widest mb-3" style={{ color: 'var(--ash)' }}>
                            Seleccionar alumno{alumnosRep.length > 1 ? '(es)' : ''}
                        </p>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                            {alumnosRep.map(alu => {
                                const isSel = alumnosSeleccionados.includes(alu.id);
                                return (
                                    <label
                                        key={alu.id}
                                        className="text-left p-3 rounded-lg transition-all cursor-pointer flex items-center gap-3"
                                        style={{
                                            border: isSel ? '1.5px solid var(--pb)' : '0.5px solid var(--border-md)',
                                            background: isSel ? 'var(--pb-light)' : '#fff',
                                        }}
                                    >
                                        <input
                                            type="checkbox"
                                            checked={isSel}
                                            onChange={() => toggleAlumno(alu)}
                                            style={{ accentColor: 'var(--pb)', width: 15, height: 15 }}
                                            aria-label={`Incluir a ${alu.nombre} en el pago`}
                                        />
                                        <div>
                                            <p className="text-sm font-medium" style={{ color: 'var(--jet)' }}>{alu.nombre}</p>
                                            <p className="text-[11px] mt-0.5" style={{ color: 'var(--ash)' }}>{alu.grado} · {alu.estatus}</p>
                                        </div>
                                    </label>
                                );
                            })}
                        </div>
                        {alumnosRep.length > 1 && (
                            <p className="text-[10px] mt-3" style={{ color: 'var(--ash)' }}>
                                Marca a todos los hijos cuya deuda se pagará en esta misma operación.
                            </p>
                        )}
                    </div>

                    {/* Cargos especiales pendientes (del representante, compartidos entre hermanos) */}
                    {alumnosSeleccionados.length > 0 && cuotasProyectoInversion.length > 0 && (
                        <div className="rounded-xl p-4" style={{ border: '1.5px solid #dc262644', background: '#fef2f2' }}>
                            <p className="text-[11px] uppercase tracking-widest mb-3 font-bold" style={{ color: '#b91c1c' }}>
                                Cargos especiales pendientes (representante)
                            </p>
                            <div className="space-y-2">
                                {cuotasProyectoInversion.map(c => {
                                    const isSel   = selectedProyectos.includes(c.id);
                                    const ov      = montosParcialesProyectos[c.id];
                                    const saldo   = c.saldo !== undefined ? c.saldo : c.monto_usd;
                                    const nombreConcepto = c.nombre_concepto || 'Proyecto de Inversión';
                                    const abonado = parseFloat(c.monto_pagado) > 0;
                                    const parcial = isSel && ov !== undefined && ov !== '' && parseFloat(ov) < parseFloat(saldo) - 0.01;
                                    return (
                                        <div key={c.id}>
                                            <label
                                                className="flex items-center justify-between p-3 cursor-pointer transition-all"
                                                style={{
                                                    border: isSel ? '1.5px solid #dc2626' : '0.5px solid #fecaca',
                                                    background: isSel ? '#fee2e2' : '#fff',
                                                    borderRadius: isSel ? '0.5rem 0.5rem 0 0' : '0.5rem',
                                                }}
                                            >
                                                <div className="flex items-center gap-3">
                                                    <input
                                                        type="checkbox"
                                                        checked={isSel}
                                                        onChange={() => toggleProyecto(c.id)}
                                                        style={{ accentColor: '#dc2626', width: 15, height: 15 }}
                                                        aria-label={`${nombreConcepto} ${c.periodo_escolar}`}
                                                    />
                                                    <div>
                                                        <span className="text-sm font-medium" style={{ color: 'var(--jet)' }}>
                                                            {nombreConcepto} {c.periodo_escolar}
                                                        </span>
                                                        {parcial && <span className="text-[10px] font-bold ml-1.5 px-1.5 py-0.5 rounded" style={{ background: '#f97316', color: '#fff' }}>PARCIAL</span>}
                                                        {!isSel && abonado && <span className="text-[10px] font-bold ml-1.5 px-1.5 py-0.5 rounded" style={{ background: '#f97316', color: '#fff' }}>ABONADO</span>}
                                                    </div>
                                                </div>
                                                <div className="text-right">
                                                    <span className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>${saldo}</span>
                                                    <p className="text-[10px]" style={{ color: 'var(--ash)' }}>Bs. {fmt(parseFloat(saldo) * tasa)}</p>
                                                    {abonado && (
                                                        <p className="text-[10px]" style={{ color: '#b91c1c' }}>
                                                            Ya abonado ${c.monto_pagado} de ${c.monto_usd}
                                                        </p>
                                                    )}
                                                </div>
                                            </label>
                                            {isSel && (
                                                <div className="flex items-center gap-2 px-3 py-2 rounded-b-lg"
                                                    style={{ background: '#fee2e2', borderLeft: '1.5px solid #dc2626', borderRight: '1.5px solid #dc2626', borderBottom: '1.5px solid #dc2626' }}>
                                                    <span className="text-[10px] font-medium flex-1" style={{ color: '#b91c1c' }}>Monto a abonar (USD):</span>
                                                    <div className="relative">
                                                        <span className="absolute left-2 top-1/2 -translate-y-1/2 text-xs font-bold" style={{ color: 'var(--ash)' }}>$</span>
                                                        <DecimalInput
                                                            className="pl-6 pr-2 py-1 rounded-md text-sm font-semibold outline-none w-28"
                                                            style={{ border: '1px solid #dc2626', background: '#fff', color: 'var(--jet)' }}
                                                            value={ov !== undefined ? ov : saldo}
                                                            onChange={v => setMontoParcialProyecto(c.id, v)}
                                                            max={parseFloat(saldo)}
                                                            aria-label={`Monto a abonar para proyecto de inversión ${c.periodo_escolar}`}
                                                        />
                                                    </div>
                                                    {parcial && (
                                                        <button type="button"
                                                            onClick={() => setMontoParcialProyecto(c.id, saldo)}
                                                            className="text-[10px] px-2 py-1 rounded-md"
                                                            style={{ background: '#dc2626', color: '#fff' }}>
                                                            Completo
                                                        </button>
                                                    )}
                                                </div>
                                            )}
                                        </div>
                                    );
                                })}
                            </div>
                        </div>
                    )}

                    {/* Deudas por cada alumno seleccionado */}
                    {alumnosSeleccionados.map(id => (
                        <BloqueDeudaAlumno
                            key={id}
                            alu={{ id }}
                            datos={datosAlumnos[id] || {}}
                            sel={seleccion[id]}
                            toggleCuota={toggleCuota}
                            toggleSolvencia={toggleSolvencia}
                            toggleMens={toggleMens}
                            setMontoParcial={setMontoParcial}
                            toggleFutura={toggleFutura}
                            tasa={tasa}
                            adelantosRequierenUSD={adelantosRequierenUSD}
                        />
                    ))}

                    {alumnosSeleccionados.length > 0 && (
                        <div className="rounded-xl p-4 flex items-center justify-between" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                            <div>
                                <p className="text-[10px] uppercase tracking-widest" style={{ color: 'var(--ash)' }}>Total seleccionado</p>
                                <p className="text-lg font-bold" style={{ color: 'var(--jet)' }}>Bs. {fmt(totalGenVES)}</p>
                                <p className="text-xs" style={{ color: 'var(--ash)' }}>${fmt(totalGenUSD)}</p>
                            </div>
                            <button
                                type="button"
                                onClick={() => setStep(2)}
                                disabled={hayDeudaEnAlgunAlumno && !haySeleccion}
                                className="flex items-center gap-1.5 px-4 py-2.5 rounded-lg text-sm font-medium text-white disabled:opacity-50 min-h-[44px]"
                                style={{ background: 'var(--pb)' }}
                                aria-label="Ir a registrar pago"
                            >
                                Registrar pago <ArrowRight size={15} />
                            </button>
                        </div>
                    )}
                </div>
            )}
        </Card>
    );
};

export default CobranzaStep1;
