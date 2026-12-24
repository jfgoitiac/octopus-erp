import { useState } from 'react';
import { ShieldCheck, Loader2 } from 'lucide-react';
import { Modal } from '../../../components/ui/Modal';

const MOTIVOS_RAPIDOS = [
  'Carga asistida solicitada por el docente',
  'Corrección de calificación reportada por coordinación',
  'Actualización de nota de evaluación recuperativa',
];

function MotivoAsistenciaContenido({ docenteNombre, saving, onConfirmar, onCerrar }) {
  const [motivo, setMotivo] = useState('');
  const [error, setError] = useState('');

  const handleSubmit = (e) => {
    e.preventDefault();
    const limpio = motivo.trim();
    if (!limpio) {
      setError('Debes indicar el motivo de esta asistencia.');
      return;
    }
    onConfirmar(limpio);
  };

  return (
    <Modal
      open
      onClose={saving ? () => {} : onCerrar}
      titulo={(
        <>
          <ShieldCheck size={18} aria-hidden="true" />
          Motivo de asistencia administrativa
        </>
      )}
      size="sm"
      footer={(
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2 w-full">
          <button
            type="button"
            onClick={onCerrar}
            disabled={saving}
            className="px-4 py-2 rounded-lg text-sm font-medium min-h-[44px] transition-colors disabled:opacity-50"
            style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)', background: '#fff' }}
          >
            Cancelar
          </button>
          <button
            type="submit"
            form="form-motivo-asistencia"
            disabled={saving || !motivo.trim()}
            className="inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white min-h-[44px] transition-all disabled:opacity-50"
            style={{ background: 'var(--pb)' }}
          >
            {saving && <Loader2 size={16} className="animate-spin" aria-hidden="true" />}
            {saving ? 'Guardando...' : 'Confirmar y guardar'}
          </button>
        </div>
      )}
    >
      <p className="text-xs mb-3" style={{ color: 'var(--ash)' }}>
        {docenteNombre
          ? `Se registrará tu usuario como actor en apoyo a ${docenteNombre}.`
          : 'Se registrará tu usuario como actor de esta operación.'}
      </p>
      <form id="form-motivo-asistencia" onSubmit={handleSubmit} className="space-y-3">
        <div>
          <label
            htmlFor="input-motivo-asistencia"
            className="block text-xs font-medium mb-1.5"
            style={{ color: 'var(--jet)' }}
          >
            Motivo del cambio
          </label>
          <textarea
            id="input-motivo-asistencia"
            rows={3}
            value={motivo}
            onChange={(e) => { setMotivo(e.target.value); setError(''); }}
            placeholder="Ej.: Carga asistida solicitada por el docente"
            className="w-full rounded-lg px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
            style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)', background: '#fff', fontSize: '16px' }}
            autoFocus
          />
          {error && (
            <p className="mt-1 text-xs font-medium" style={{ color: 'var(--red)' }}>
              {error}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <p className="text-[11px] uppercase tracking-wider" style={{ color: 'var(--ash)' }}>
            Sugerencias rápidas
          </p>
          <div className="flex flex-wrap gap-1.5">
            {MOTIVOS_RAPIDOS.map((sug) => (
              <button
                key={sug}
                type="button"
                onClick={() => { setMotivo(sug); setError(''); }}
                className="text-left text-xs px-2.5 py-1.5 rounded-lg transition-colors hover:bg-[var(--ash-light)]"
                style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)', background: 'var(--porcelain)' }}
              >
                {sug}
              </button>
            ))}
          </div>
        </div>
      </form>
    </Modal>
  );
}

/**
 * Modal que exige un motivo breve cuando un actor administrativo guarda o corrige
 * calificaciones en apoyo a un docente.
 */
export function MotivoAsistenciaModal({
  abierto,
  docenteNombre,
  saving = false,
  onConfirmar,
  onCerrar,
}) {
  if (!abierto) return null;
  return (
    <MotivoAsistenciaContenido
      docenteNombre={docenteNombre}
      saving={saving}
      onConfirmar={onConfirmar}
      onCerrar={onCerrar}
    />
  );
}
