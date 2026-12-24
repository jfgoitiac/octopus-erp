import { Building2, Calendar, Clock, Database, ShieldAlert, ShieldCheck, Users } from 'lucide-react';
import { extraerMetaDashboard, formatearFechaCalculo } from '../../utils/dashboardMetrics';

/**
 * Barra compacta de metadatos reutilizable para dashboards.
 * Muestra sede, período, universo, fuentes, calidad y fecha real de cálculo del backend.
 */
const DashboardMetaBar = ({
    meta,
    calculadoEn = null,
    universoResumen = [],
    stale = false,
    className = '',
}) => {
    const normalized = meta?.calculadoEnFormateado !== undefined
        ? meta
        : extraerMetaDashboard({ meta, calculado_en: calculadoEn });

    const fechaTexto = formatearFechaCalculo(calculadoEn ?? normalized.calculadoEn);
    const advertencias = normalized.calidad?.advertencias ?? [];
    const estadoCalidad = normalized.calidad?.estado;
    const tieneAdvertencia = advertencias.length > 0 || (estadoCalidad && estadoCalidad !== 'ok');
    const fuentes = normalized.fuentes ?? [];

    const tieneDetalle = Boolean(normalized.universo) || fuentes.length > 0 || advertencias.length > 0;

    return (
        <div
            className={`rounded-xl px-3.5 py-2.5 text-xs ${className}`}
            style={{ background: 'var(--surface)', border: '0.5px solid var(--border-md)' }}
            aria-label="Metadatos del panel"
        >
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 min-w-0">
                    {normalized.sedeNombre && (
                        <span className="inline-flex items-center gap-1.5" style={{ color: 'var(--jet)' }}>
                            <Building2 size={13} style={{ color: 'var(--ash)' }} className="shrink-0" />
                            <span className="font-medium">{normalized.sedeNombre}</span>
                        </span>
                    )}

                    {normalized.periodoEtiqueta && (
                        <span className="inline-flex items-center gap-1.5" style={{ color: 'var(--ash)' }}>
                            <Calendar size={13} className="shrink-0" />
                            <span>Período: <strong style={{ color: 'var(--jet)' }}>{normalized.periodoEtiqueta}</strong></span>
                        </span>
                    )}

                    {universoResumen.length > 0 && (
                        <span className="inline-flex flex-wrap items-center gap-1.5" style={{ color: 'var(--ash)' }}>
                            <Users size={13} className="shrink-0" />
                            <span>
                                Universo:{' '}
                                {universoResumen.map((item, idx) => (
                                    <span key={item.label}>
                                        {idx > 0 && ' · '}
                                        <strong style={{ color: 'var(--jet)' }}>{item.value}</strong>{' '}
                                        {item.label}
                                    </span>
                                ))}
                            </span>
                        </span>
                    )}
                </div>

                <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
                    <span
                        className="inline-flex items-center gap-1.5"
                        style={{ color: stale ? '#92400e' : 'var(--ash)' }}
                    >
                        <Clock size={13} className="shrink-0" />
                        <span>
                            {fechaTexto ? (
                                <>Calculado: <strong style={{ color: stale ? '#92400e' : 'var(--jet)' }}>{fechaTexto}</strong></>
                            ) : (
                                'Sin fecha de cálculo'
                            )}
                        </span>
                    </span>

                    {estadoCalidad && (
                        <span
                            className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium"
                            style={
                                tieneAdvertencia
                                    ? { background: '#fffbeb', color: '#92400e', border: '0.5px solid #fde68a' }
                                    : { background: '#f0fdf4', color: '#166534', border: '0.5px solid #bbf7d0' }
                            }
                        >
                            {tieneAdvertencia ? <ShieldAlert size={11} /> : <ShieldCheck size={11} />}
                            {tieneAdvertencia ? 'Revisar calidad' : 'Calidad verificada'}
                        </span>
                    )}

                    {tieneDetalle && (
                        <details className="inline-block">
                            <summary
                                className="cursor-pointer list-none inline-flex items-center gap-1 underline underline-offset-2 text-[11px]"
                                style={{ color: 'var(--ash)' }}
                            >
                                <Database size={11} />
                                Fuente y alcance
                            </summary>
                            <div
                                className="mt-2 rounded-lg p-2.5 text-[11px] leading-relaxed space-y-1"
                                style={{
                                    background: 'var(--bg)',
                                    border: '0.5px solid var(--border)',
                                    color: 'var(--ash)',
                                }}
                            >
                                {normalized.universo && (
                                    <p>
                                        <strong style={{ color: 'var(--jet)' }}>Universo:</strong> {normalized.universo}
                                    </p>
                                )}
                                {fuentes.length > 0 && (
                                    <p>
                                        <strong style={{ color: 'var(--jet)' }}>Fuentes:</strong> {fuentes.join(', ')}
                                    </p>
                                )}
                                {normalized.timezone && (
                                    <p>
                                        <strong style={{ color: 'var(--jet)' }}>Zona horaria:</strong> {normalized.timezone}
                                    </p>
                                )}
                                {advertencias.length > 0 && (
                                    <ul className="list-disc pl-4 space-y-0.5" style={{ color: '#92400e' }}>
                                        {advertencias.map((adv, idx) => (
                                            <li key={idx}>{adv}</li>
                                        ))}
                                    </ul>
                                )}
                            </div>
                        </details>
                    )}
                </div>
            </div>
        </div>
    );
};

export default DashboardMetaBar;
