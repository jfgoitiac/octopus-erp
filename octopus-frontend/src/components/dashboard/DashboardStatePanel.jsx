import { AlertTriangle, Clock, Inbox, RefreshCw } from 'lucide-react';
import { formatearFechaCalculo } from '../../utils/dashboardMetrics';

/**
 * Panel reutilizable de estados para dashboards:
 * - loading: muestra skeleton personalizado o uno por defecto.
 * - error: estado de error real con botón "Reintentar" (nunca ceros falsos).
 * - empty: estado sin registros reales.
 * - stale: aviso compacto cuando se muestran datos previos desactualizados.
 */
const DashboardStatePanel = ({
    estado = 'empty',
    titulo,
    mensaje,
    onRetry,
    textoReintentar = 'Reintentar',
    cargando = false,
    calculadoEn = null,
    skeleton = null,
    acciones = null,
    className = '',
}) => {
    if (estado === 'loading') {
        if (skeleton) return skeleton;
        return (
            <div
                className={`flex flex-col gap-4 ${className}`}
                role="status"
                aria-busy="true"
                aria-label="Cargando datos del panel"
            >
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                    {Array.from({ length: 4 }).map((_, i) => (
                        <div
                            key={i}
                            className="rounded-xl p-4 flex flex-col gap-3"
                            style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
                        >
                            <div className="h-3 w-24 animate-pulse rounded" style={{ background: 'var(--border-md)' }} />
                            <div className="h-7 w-16 animate-pulse rounded" style={{ background: 'var(--border-md)' }} />
                        </div>
                    ))}
                </div>
            </div>
        );
    }

    if (estado === 'stale') {
        const fechaCalculo = formatearFechaCalculo(calculadoEn);
        return (
            <div
                role="status"
                className={`flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between rounded-xl px-3.5 py-2.5 text-xs ${className}`}
                style={{
                    background: '#fffbeb',
                    border: '0.5px solid #fde68a',
                    color: '#92400e',
                }}
            >
                <div className="flex items-start sm:items-center gap-2 min-w-0">
                    <Clock size={15} className="shrink-0 mt-0.5 sm:mt-0" />
                    <p className="leading-snug">
                        <strong>{titulo || 'Datos desactualizados.'}</strong>{' '}
                        {mensaje || 'Se muestran los últimos datos válidos disponibles.'}
                        {fechaCalculo && (
                            <span> Último cálculo: <strong>{fechaCalculo}</strong>.</span>
                        )}
                    </p>
                </div>
                {onRetry && (
                    <button
                        type="button"
                        onClick={onRetry}
                        disabled={cargando}
                        className="inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold min-h-[44px] shrink-0 transition-opacity hover:opacity-85 disabled:opacity-50"
                        style={{
                            background: '#fef3c7',
                            border: '0.5px solid #f59e0b',
                            color: '#78350f',
                        }}
                    >
                        <RefreshCw size={13} className={cargando ? 'animate-spin' : ''} />
                        {cargando ? 'Actualizando…' : textoReintentar}
                    </button>
                )}
            </div>
        );
    }

    if (estado === 'error') {
        return (
            <div
                role="alert"
                className={`flex flex-col items-center justify-center text-center gap-4 rounded-xl px-5 py-12 sm:py-16 ${className}`}
                style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
            >
                <div
                    className="p-3 rounded-full"
                    style={{ background: 'var(--red-light)', color: '#dc2626' }}
                >
                    <AlertTriangle size={28} />
                </div>
                <div className="max-w-md space-y-1">
                    <h2 className="text-sm sm:text-base font-semibold" style={{ color: 'var(--jet)' }}>
                        {titulo || 'No se pudieron cargar los datos'}
                    </h2>
                    <p className="text-xs sm:text-sm" style={{ color: 'var(--ash)' }}>
                        {mensaje || 'Ocurrió un error al consultar el servidor. No se muestran cifras en cero para evitar interpretaciones erróneas.'}
                    </p>
                </div>
                <div className="flex flex-wrap items-center justify-center gap-2">
                    {onRetry && (
                        <button
                            type="button"
                            onClick={onRetry}
                            disabled={cargando}
                            className="inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium min-h-[44px] transition-opacity hover:opacity-90 disabled:opacity-50"
                            style={{ background: 'var(--pb)', color: '#fff' }}
                        >
                            <RefreshCw size={14} className={cargando ? 'animate-spin' : ''} />
                            {cargando ? 'Reintentando…' : textoReintentar}
                        </button>
                    )}
                    {acciones}
                </div>
            </div>
        );
    }

    // estado === 'empty'
    return (
        <div
            role="status"
            className={`flex flex-col items-center justify-center text-center gap-3 rounded-xl px-5 py-10 sm:py-14 ${className}`}
            style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
        >
            <div
                className="p-3 rounded-full"
                style={{ background: 'var(--bg)', color: 'var(--ash)' }}
            >
                <Inbox size={24} />
            </div>
            <div className="max-w-md space-y-1">
                <h2 className="text-sm sm:text-base font-semibold" style={{ color: 'var(--jet)' }}>
                    {titulo || 'Sin datos para el período seleccionado'}
                </h2>
                <p className="text-xs sm:text-sm" style={{ color: 'var(--ash)' }}>
                    {mensaje || 'No se encontraron registros para mostrar en este momento.'}
                </p>
            </div>
            {(onRetry || acciones) && (
                <div className="flex flex-wrap items-center justify-center gap-2 mt-1">
                    {onRetry && (
                        <button
                            type="button"
                            onClick={onRetry}
                            disabled={cargando}
                            className="inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-xs font-medium min-h-[44px]"
                            style={{
                                background: 'var(--porcelain)',
                                border: '0.5px solid var(--border-md)',
                                color: 'var(--jet)',
                            }}
                        >
                            <RefreshCw size={13} className={cargando ? 'animate-spin' : ''} />
                            {textoReintentar}
                        </button>
                    )}
                    {acciones}
                </div>
            )}
        </div>
    );
};

export default DashboardStatePanel;
