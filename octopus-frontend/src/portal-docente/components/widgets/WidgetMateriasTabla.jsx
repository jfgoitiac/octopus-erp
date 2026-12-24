import { Link } from 'react-router-dom';
import { BookOpen, ChevronRight, GraduationCap } from 'lucide-react';
import { EmptyRow, WidgetStaleBanner, WidgetSyncFooter } from './shared';

function claseBadgeAprobados(pct) {
  if (pct >= 70) return 'bg-[var(--green-light)] text-[var(--green)]';
  if (pct >= 40) return 'bg-[var(--yellow-light)] text-[var(--yellow)]';
  return 'bg-[var(--red-light)] text-[var(--red)]';
}

const WidgetMateriasTabla = ({ materias, className = '', stale = false, onReintentar = null, calculadoEn = null }) => (
  <div className={`bg-[var(--surface)] rounded-2xl border border-[var(--border)] overflow-hidden h-full flex flex-col ${className}`}>
    <div className="flex items-center justify-between px-4 pt-4 pb-2">
      <h2 className="text-sm font-semibold text-[var(--jet)]">Mis materias</h2>
      <Link to="/portal-docente/materias" className="flex min-h-[44px] items-center gap-0.5 text-xs font-medium text-[var(--docente-primary)] hover:text-[var(--docente-primary-dark)] transition-colors">
        Ver todas <ChevronRight size={14} />
      </Link>
    </div>
    {stale && <WidgetStaleBanner onReintentar={onReintentar} />}

    {materias.length === 0 ? (
      <div className="flex-1"><EmptyRow icon={GraduationCap} text="Todavía no tienes materias asignadas." /></div>
    ) : (
      <div className="divide-y divide-[var(--border)] flex-1">
        {/* Encabezado de tabla — solo visible desde md */}
        <div className="hidden md:grid grid-cols-[1fr_auto_auto_auto] gap-4 px-4 py-2 text-[10px] font-semibold uppercase tracking-wide text-[var(--ash)]">
          <span>Materia</span>
          <span>Sección</span>
          <span>Alumnos</span>
          <span aria-hidden="true"></span>
        </div>
        {materias.map(m => (
          <Link
            key={m.id}
            to={`/portal-docente/materias/${m.id}`}
            className="flex items-center gap-3 px-4 py-3 hover:bg-[var(--surface-sunken)] transition-colors md:grid md:grid-cols-[1fr_auto_auto_auto] md:gap-4 md:items-center"
          >
            <div className="flex items-center gap-3 min-w-0 flex-1 md:contents">
              <div className="w-10 h-10 rounded-full flex items-center justify-center flex-shrink-0 bg-[var(--docente-primary)]/10 text-[var(--docente-primary)]">
                <BookOpen size={16} />
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-1.5 min-w-0">
                  <p className="text-sm font-semibold text-[var(--jet)] truncate">{m.nombre}</p>
                  {m.porcentaje_aprobados != null && (
                    <span className={`rounded-full px-1.5 py-0.5 text-[10px] font-medium flex-shrink-0 ${claseBadgeAprobados(m.porcentaje_aprobados)}`}>
                      {m.porcentaje_aprobados}%
                    </span>
                  )}
                </div>
                <p className="text-xs text-[var(--ash)] truncate md:hidden">
                  {m.grado_seccion}{m.codigo ? ` · ${m.codigo}` : ''}
                </p>
              </div>
              <span className="hidden md:block text-sm text-[var(--ash)]">{m.grado_seccion}</span>
              <span className="hidden md:block text-sm text-[var(--ash)]">{m.cantidad_alumnos ?? '—'}</span>
            </div>
            <ChevronRight size={16} className="text-[var(--ash)] flex-shrink-0" />
          </Link>
        ))}
      </div>
    )}
    <WidgetSyncFooter calculadoEn={calculadoEn} />
  </div>
);

export default WidgetMateriasTabla;
