import { AlertTriangle, CheckCircle2, ClipboardList, Loader2, Table2 } from 'lucide-react';

function describirInconsistenciasPlan(inconsistencias = []) {
  if (!inconsistencias.length) return [];
  const mensajes = [];
  if (inconsistencias.some(c => c.endsWith('_maximos_requeridos'))) {
    mensajes.push('Se completará automáticamente la nota máxima en 20 pts en bloques de promedio.');
  }
  if (inconsistencias.includes('presupuesto_supera_20')) {
    mensajes.push('La suma de bloques supera 20 pts; podrás activarlo y luego ajustar los puntos en el plan.');
  }
  if (inconsistencias.some(c => c.endsWith('_maximos_no_coinciden'))) {
    mensajes.push('La suma de los ítems no coincide con el peso del bloque; podrás ajustarlo en el plan.');
  }
  if (inconsistencias.includes('plan_vacio')) {
    mensajes.push('El plan aún no tiene evaluaciones creadas.');
  }
  return mensajes;
}

export function ReconciliarFuenteCard({
  fuente,
  puedeReconciliar = false,
  reconciliando = null,
  onReconciliar,
  mostrarTituloMateria = false,
}) {
  if (!fuente) return null;

  const plan = fuente.plan || {};
  const legacy = fuente.legacy || {};
  const ocupado = Boolean(reconciliando);
  const avisosPlan = describirInconsistenciasPlan(plan.inconsistencias);

  return (
    <div
      className="rounded-2xl p-5 space-y-4"
      style={{
        background: 'var(--porcelain, var(--surface, #fff))',
        border: '1px solid #f59e0b55',
      }}
    >
      <div className="flex items-start gap-3">
        <div
          className="flex-shrink-0 w-9 h-9 rounded-xl flex items-center justify-center"
          style={{ background: '#fef3c7', color: '#b45309' }}
        >
          <AlertTriangle size={18} />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>
              {mostrarTituloMateria
                ? `${fuente.materia_nombre} (${fuente.grado_seccion}) — ${fuente.lapso_nombre}`
                : 'Confirmar formato de calificaciones'}
            </h3>
            <span
              className="text-[11px] font-medium px-2 py-0.5 rounded-full"
              style={{ background: '#fef3c7', color: '#92400e' }}
            >
              Pendiente de confirmación
            </span>
          </div>
          <p className="text-xs mt-1 leading-relaxed" style={{ color: 'var(--ash)' }}>
            {puedeReconciliar
              ? 'Esta materia tiene notas en el formato anterior y también un Plan de Evaluación para este lapso. Elige cuál se usará como fuente oficial; los datos del otro formato se conservan como respaldo.'
              : 'Esta materia tiene notas en el formato anterior y también un Plan de Evaluación para este lapso. Control de Estudios o Dirección debe confirmar cuál formato se usará para habilitar la carga.'}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {/* Opción Plan de Evaluación */}
        <div
          className="rounded-xl p-4 flex flex-col justify-between gap-3"
          style={{ background: '#fff', border: '0.5px solid var(--border-md)' }}
        >
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-sm font-semibold" style={{ color: 'var(--jet)' }}>
              <ClipboardList size={15} style={{ color: 'var(--pb, #2563eb)' }} />
              Plan de Evaluación
            </div>
            <p className="text-xs" style={{ color: 'var(--ash)' }}>
              {plan.bloques ?? 0} bloque(s) · {plan.items ?? 0} evaluación(es) · {plan.notas_cargadas ?? 0} nota(s) cargada(s)
            </p>
            {avisosPlan.length > 0 && (
              <ul className="space-y-0.5 text-[11px]" style={{ color: '#92400e' }}>
                {avisosPlan.map((msg) => (
                  <li key={msg}>• {msg}</li>
                ))}
              </ul>
            )}
          </div>

          {puedeReconciliar && (
            <button
              type="button"
              onClick={() => onReconciliar?.(fuente, 'plan')}
              disabled={ocupado || !plan.puede_activar}
              className="w-full flex items-center justify-center gap-2 px-3 py-2.5 rounded-lg text-xs font-semibold text-white transition-all disabled:opacity-50 min-h-[40px]"
              style={{ background: 'var(--pb, #2563eb)' }}
            >
              {reconciliando === 'plan'
                ? <Loader2 size={14} className="animate-spin" />
                : <CheckCircle2 size={14} />}
              {reconciliando === 'plan' ? 'Activando...' : 'Usar Plan de Evaluación'}
            </button>
          )}
        </div>

        {/* Opción Notas Clásicas */}
        <div
          className="rounded-xl p-4 flex flex-col justify-between gap-3"
          style={{ background: '#fff', border: '0.5px solid var(--border-md)' }}
        >
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-sm font-semibold" style={{ color: 'var(--jet)' }}>
              <Table2 size={15} style={{ color: 'var(--ash)' }} />
              Notas Clásicas (Evaluaciones 1–4)
            </div>
            <p className="text-xs" style={{ color: 'var(--ash)' }}>
              {legacy.alumnos_con_notas ?? 0} alumno(s) con calificaciones ({legacy.registros_totales ?? 0} registro(s))
            </p>
          </div>

          {puedeReconciliar && (
            <button
              type="button"
              onClick={() => onReconciliar?.(fuente, 'legacy')}
              disabled={ocupado || !legacy.puede_activar}
              className="w-full flex items-center justify-center gap-2 px-3 py-2.5 rounded-lg text-xs font-semibold transition-all disabled:opacity-50 min-h-[40px] hover:bg-[var(--ash-light)]"
              style={{
                border: '0.5px solid var(--border-md)',
                color: 'var(--jet)',
                background: '#fff',
              }}
            >
              {reconciliando === 'legacy'
                ? <Loader2 size={14} className="animate-spin" />
                : <CheckCircle2 size={14} />}
              {reconciliando === 'legacy' ? 'Activando...' : 'Usar Notas Clásicas'}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
