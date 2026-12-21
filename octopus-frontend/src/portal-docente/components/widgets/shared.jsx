import { Link } from 'react-router-dom';
import { AlertTriangle, ChevronRight, Clock, RefreshCw } from 'lucide-react';
import { formatSyncFecha } from '../../hooks/extraerCalculadoEn';

const iniciales = (nombre = '') =>
  nombre.trim().split(/\s+/).slice(0, 2).map(p => p[0]?.toUpperCase() || '').join('') || '?';

// Avatar — si hay `foto` (URL) se muestra la imagen real recortada en círculo;
// si no, iniciales sobre un degradé de marca con anillo de contraste.
export const Avatar = ({ nombre, foto, className = '' }) => {
  if (foto) {
    return (
      <img
        src={foto}
        alt={nombre || 'Avatar'}
        className={`w-10 h-10 rounded-full object-cover flex-shrink-0 ring-2 ring-[var(--docente-primary)]/30 ${className}`}
      />
    );
  }
  return (
    <div
      className={`w-10 h-10 rounded-full flex items-center justify-center text-xs font-bold flex-shrink-0 text-white ring-2 ring-[var(--docente-primary)]/30 ${className}`}
      style={{ background: 'linear-gradient(135deg, var(--docente-primary) 0%, var(--docente-primary-dark) 100%)' }}
    >
      {iniciales(nombre)}
    </div>
  );
};

export const WidgetStaleBanner = ({ message = 'Error al recargar. Mostrando últimos datos.', onReintentar }) => (
  <div
    role="status"
    className="flex flex-wrap items-center justify-between gap-2 bg-[var(--yellow-light)] px-4 py-2 text-xs text-[var(--jet-mid)] border-b border-[var(--yellow)]/30"
  >
    <span className="inline-flex items-center gap-1.5 min-w-0">
      <Clock size={13} className="shrink-0 text-[var(--yellow)]" aria-hidden="true" />
      <span>{message}</span>
    </span>
    {onReintentar && (
      <button
        type="button"
        onClick={onReintentar}
        className="inline-flex min-h-[44px] items-center gap-1 font-semibold text-[var(--docente-primary)] hover:underline px-2"
      >
        <RefreshCw size={12} aria-hidden="true" /> Reintentar
      </button>
    )}
  </div>
);

export const WidgetErrorCard = ({ title, message = 'No se pudo cargar esta sección.', onReintentar, className = '' }) => (
  <section
    role="alert"
    className={`bg-[var(--surface)] rounded-2xl border border-[var(--border)] p-4 h-full flex flex-col justify-center items-center text-center gap-2 ${className}`}
  >
    <div className="w-10 h-10 rounded-full bg-[var(--red-light)] flex items-center justify-center text-[var(--red)]">
      <AlertTriangle size={18} aria-hidden="true" />
    </div>
    {title && <h2 className="text-sm font-semibold text-[var(--jet)]">{title}</h2>}
    <p className="text-xs text-[var(--ash)] max-w-xs">{message}</p>
    {onReintentar && (
      <button
        type="button"
        onClick={onReintentar}
        className="mt-1 inline-flex min-h-[44px] items-center justify-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--surface-sunken)] px-4 text-xs font-semibold text-[var(--jet)] hover:border-[var(--docente-primary)]/40 transition-colors"
      >
        <RefreshCw size={13} aria-hidden="true" /> Reintentar
      </button>
    )}
  </section>
);

export const WidgetSyncFooter = ({ calculadoEn }) => {
  const texto = formatSyncFecha(calculadoEn);
  if (!texto) return null;
  return (
    <div className="px-4 py-2 border-t border-[var(--border)] text-[11px] text-[var(--ash)] flex items-center gap-1.5">
      <Clock size={11} className="shrink-0" aria-hidden="true" />
      <span>Sincronizado: {texto}</span>
    </div>
  );
};

export const SectionCard = ({ title, to, children, className = '', stale = false, onReintentar = null, calculadoEn = null }) => (
  <div className={`bg-[var(--surface)] rounded-2xl border border-[var(--border)] overflow-hidden h-full flex flex-col ${className}`}>
    <div className="flex items-center justify-between px-4 pt-4 pb-2">
      <h2 className="text-sm font-semibold text-[var(--jet)]">{title}</h2>
      {to && (
        <Link
          to={to}
          className="flex min-h-[44px] items-center gap-0.5 text-xs font-medium text-[var(--docente-primary)] hover:text-[var(--docente-primary-dark)] transition-colors"
        >
          Ver todas <ChevronRight size={14} />
        </Link>
      )}
    </div>
    {stale && <WidgetStaleBanner onReintentar={onReintentar} />}
    <div className="divide-y divide-[var(--border)] flex-1">{children}</div>
    <WidgetSyncFooter calculadoEn={calculadoEn} />
  </div>
);

// EmptyRow — estado vacío con más jerarquía: ícono contenido en un círculo suave,
// texto principal + texto secundario opcional más chico.
export const EmptyRow = ({ icon: Icon, text, subtext }) => (
  <div className="px-4 py-8 text-center">
    <div className="w-12 h-12 rounded-full bg-[var(--surface-sunken)] flex items-center justify-center mx-auto mb-3">
      <Icon size={22} className="text-[var(--ash)]" />
    </div>
    <p className="text-sm font-medium text-[var(--ash)]">{text}</p>
    {subtext && <p className="text-xs text-[var(--ash)] mt-1">{subtext}</p>}
  </div>
);
