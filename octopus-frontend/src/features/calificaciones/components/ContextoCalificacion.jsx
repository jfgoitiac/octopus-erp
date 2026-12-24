import { format, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';
import { UserCheck, History, ShieldAlert, Clock } from 'lucide-react';
import { EstadoMotorCalificacion } from './EstadoMotorCalificacion';

function formatearFecha(iso) {
  if (!iso) return '';
  try {
    return format(parseISO(iso), "d 'de' MMM yyyy, h:mm a", { locale: es });
  } catch {
    return iso;
  }
}

/**
 * Encabezado de contexto canónico: muestra docente responsable, motor activo,
 * estado del lapso, modo de asistencia y última actualización auditable.
 */
export function ContextoCalificacion({ contexto, onVerHistorial }) {
  if (!contexto) return null;

  const docente = contexto.materia?.docente;
  const ultima = contexto.ultima_intervencion;
  const esAsistencia = Boolean(contexto.requiere_motivo_asistencia);

  return (
    <div
      className="rounded-xl p-4 mb-4 space-y-3"
      style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
    >
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>
              {contexto.materia?.nombre}
            </h2>
            <span className="text-xs" style={{ color: 'var(--ash)' }}>
              {contexto.materia?.seccion?.nombre || contexto.materia?.grado_seccion} · {contexto.lapso?.nombre}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs" style={{ color: 'var(--ash)' }}>
            <span className="inline-flex items-center gap-1.5">
              <UserCheck size={14} aria-hidden="true" />
              Docente responsable:{' '}
              <strong style={{ color: 'var(--jet)' }}>
                {docente?.nombre || 'Sin docente asignado'}
              </strong>
            </span>
            <span>
              Evaluación:{' '}
              <strong style={{ color: 'var(--jet)' }}>
                {contexto.materia?.tipo_evaluacion === 'literal' ? 'Literal (A/B/C)' : 'Numérica (0–20)'}
              </strong>
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <EstadoMotorCalificacion
            motorActivo={contexto.motor_activo}
            lapsoActivo={contexto.lapso?.activo}
            inconsistencias={contexto.inconsistencias}
          />
          {onVerHistorial && (
            <button
              type="button"
              onClick={onVerHistorial}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium min-h-[36px] transition-colors outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={{
                border: '0.5px solid var(--border-md)',
                background: '#fff',
                color: 'var(--jet)',
              }}
            >
              <History size={14} aria-hidden="true" />
              Historial
            </button>
          )}
        </div>
      </div>

      {esAsistencia && contexto.puede_editar && (
        <div
          className="flex items-start gap-2 rounded-lg px-3 py-2 text-xs"
          style={{
            background: 'rgba(37, 99, 235, 0.06)',
            border: '0.5px solid rgba(37, 99, 235, 0.20)',
            color: 'var(--jet)',
          }}
        >
          <ShieldAlert size={15} className="mt-0.5 shrink-0" style={{ color: 'var(--pb)' }} aria-hidden="true" />
          <span>
            <strong>Modo de carga asistida:</strong> al guardar se registrará tu usuario como actor y se conservará a{' '}
            <strong>{docente?.nombre || 'el docente asignado'}</strong> como responsable académico. Se solicitará un motivo breve.
          </span>
        </div>
      )}

      {ultima && (
        <div
          className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-2 text-xs"
          style={{ borderTop: '0.5px solid var(--border)', color: 'var(--ash)' }}
        >
          <span className="inline-flex items-center gap-1.5">
            <Clock size={13} aria-hidden="true" />
            <span>{ultima.descripcion_asistencia}</span>
          </span>
          {ultima.creado_en && <span>· {formatearFecha(ultima.creado_en)}</span>}
          {ultima.motivo && (
            <span className="italic" style={{ color: 'var(--jet)' }}>
              “{ultima.motivo}”
            </span>
          )}
        </div>
      )}
    </div>
  );
}
