import { Layers, Table2, AlertTriangle, Lock } from 'lucide-react';

/**
 * Insignia accesible que comunica el motor activo y el estado del lapso
 * sin depender únicamente del color.
 */
export function EstadoMotorCalificacion({ motorActivo, lapsoActivo, inconsistencias = [] }) {
  const tieneInconsistencia = inconsistencias.includes('coexistencia_legacy_plan')
    || (motorActivo === null && inconsistencias.length > 0);

  return (
    <div className="flex flex-wrap items-center gap-2">
      {motorActivo === 'plan' && (
        <span
          className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium"
          style={{ background: 'rgba(13, 148, 136, 0.10)', color: '#0f766e', border: '0.5px solid rgba(13, 148, 136, 0.28)' }}
        >
          <Layers size={13} aria-hidden="true" />
          Motor: Plan de evaluación
        </span>
      )}

      {motorActivo === 'legacy' && (
        <span
          className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium"
          style={{ background: 'rgba(100, 116, 139, 0.12)', color: 'var(--jet)', border: '0.5px solid var(--border-md)' }}
        >
          <Table2 size={13} aria-hidden="true" />
          Motor: Clásico (Eval 1–4)
        </span>
      )}

      {!motorActivo && (
        <span
          className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium"
          style={{ background: 'rgba(217, 119, 6, 0.12)', color: '#b45309', border: '0.5px solid rgba(217, 119, 6, 0.30)' }}
        >
          <AlertTriangle size={13} aria-hidden="true" />
          Fuente sin activar
        </span>
      )}

      {!lapsoActivo && (
        <span
          className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium"
          style={{ background: 'rgba(217, 119, 6, 0.12)', color: '#b45309', border: '0.5px solid rgba(217, 119, 6, 0.30)' }}
        >
          <Lock size={13} aria-hidden="true" />
          Lapso cerrado (solo lectura)
        </span>
      )}

      {tieneInconsistencia && (
        <span
          className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium"
          style={{ background: 'rgba(220, 38, 38, 0.10)', color: 'var(--red)', border: '0.5px solid rgba(220, 38, 38, 0.28)' }}
        >
          <AlertTriangle size={13} aria-hidden="true" />
          Requiere revisión de fuente
        </span>
      )}
    </div>
  );
}
