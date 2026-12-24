import { Link } from 'react-router-dom';
import { CalendarClock, MapPin, ClipboardCheck } from 'lucide-react';
import { EmptyRow, WidgetStaleBanner, WidgetSyncFooter } from './shared';

const formatHora = (horaStr) => (horaStr ? horaStr.slice(0, 5) : '');

const WidgetProximasClases = ({ proximasClases, className = '', stale = false, onReintentar = null, calculadoEn = null }) => (
  <div className={`bg-[var(--surface)] rounded-2xl border border-[var(--border)] overflow-hidden h-full flex flex-col ${className}`}>
    <div className="px-4 pt-4 pb-2">
      <h2 className="text-sm font-semibold text-[var(--jet)]">Próximas clases</h2>
    </div>
    {stale && <WidgetStaleBanner onReintentar={onReintentar} />}

    {proximasClases.length === 0 ? (
      <div className="flex-1"><EmptyRow icon={CalendarClock} text="No tienes clases programadas en tu horario." /></div>
    ) : (
      <div className="divide-y divide-[var(--border)] flex-1">
        {proximasClases.map(h => (
          <div key={h.id} className="flex items-center gap-3 px-4 py-3">
            <div className="w-10 h-10 rounded-full flex items-center justify-center flex-shrink-0 bg-[var(--docente-primary)]/10 text-[var(--docente-primary)]">
              <CalendarClock size={16} />
            </div>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-[var(--jet)] truncate">{h.materia?.nombre}</p>
              <p className="text-xs text-[var(--ash)] truncate capitalize">
                {h.dia_semana_label} · {formatHora(h.hora_inicio)}–{formatHora(h.hora_fin)}
              </p>
            </div>
            {h.aula && (
              <span className="flex items-center gap-1 text-[10px] font-medium text-[var(--ash)] flex-shrink-0">
                <MapPin size={12} /> {h.aula}
              </span>
            )}
            {h.materia?.id && (
              <Link
                to={`/portal-docente/materias/${h.materia.id}?tab=asistencia`}
                aria-label="Marcar asistencia"
                title="Marcar asistencia"
                className="flex-shrink-0 w-11 h-11 -mr-2 rounded-full flex items-center justify-center text-[var(--docente-primary)] hover:bg-[var(--docente-primary)]/10 transition-colors"
              >
                <ClipboardCheck size={16} />
              </Link>
            )}
          </div>
        ))}
      </div>
    )}
    <WidgetSyncFooter calculadoEn={calculadoEn} />
  </div>
);

export default WidgetProximasClases;
