import { useEffect, useState } from 'react';
import { AlertTriangle, Loader2, UserMinus } from 'lucide-react';
import { Modal } from '../ui/Modal';
import { INPUT_STYLE } from '../../constants/styles';

const MIN_MOTIVO = 5;

export function ModalExclusionEstudiante({
  open,
  onClose,
  estudiante,
  loading = false,
  onConfirmar,
}) {
  const [motivo, setMotivo] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    if (open) {
      setMotivo('');
      setError('');
    }
  }, [open, estudiante?.alumno_id]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    const limpio = motivo.trim();
    if (limpio.length < MIN_MOTIVO) {
      setError(`Debes indicar un motivo de al menos ${MIN_MOTIVO} caracteres.`);
      return;
    }
    setError('');
    const ok = await onConfirmar?.(limpio);
    if (ok) {
      onClose?.();
    }
  };

  return (
    <Modal
      open={open}
      onClose={loading ? () => {} : onClose}
      size="md"
      titulo={
        <>
          <UserMinus size={18} aria-hidden="true" />
          Excluir estudiante del lote
        </>
      }
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={loading}
            className="w-full sm:w-auto min-h-[44px] px-4 py-2 rounded-lg text-sm font-medium transition-colors disabled:opacity-50"
            style={{
              background: 'var(--surface)',
              border: '1px solid var(--border-md)',
              color: 'var(--jet)',
            }}
          >
            Cancelar
          </button>
          <button
            type="submit"
            form="form-exclusion-estudiante"
            disabled={loading || motivo.trim().length < MIN_MOTIVO}
            className="w-full sm:w-auto min-h-[44px] inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white transition-all disabled:opacity-50"
            style={{ background: 'var(--red, #dc2626)' }}
          >
            {loading ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <UserMinus size={16} aria-hidden="true" />}
            {loading ? 'Excluyendo...' : 'Confirmar exclusión'}
          </button>
        </>
      }
    >
      <form id="form-exclusion-estudiante" onSubmit={handleSubmit} className="space-y-4">
        <div
          className="rounded-xl p-3.5 text-sm"
          style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
        >
          <p className="text-[11px] uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
            Estudiante seleccionado
          </p>
          <p className="font-semibold mt-0.5" style={{ color: 'var(--jet)' }}>
            {estudiante?.alumno_nombre || 'Estudiante'}
          </p>
          {(estudiante?.cedula || estudiante?.cedula_escolar) && (
            <p className="text-xs mt-0.5" style={{ color: 'var(--ash)' }}>
              Cédula: {estudiante.cedula || estudiante.cedula_escolar}
            </p>
          )}
        </div>

        <div
          className="rounded-xl p-3.5 flex items-start gap-2.5 text-xs sm:text-sm"
          style={{
            background: '#fffbeb',
            border: '1px solid #fde68a',
            color: '#92400e',
          }}
        >
          <AlertTriangle size={18} className="shrink-0 mt-0.5" aria-hidden="true" />
          <p>
            Esta acción solo excluye al estudiante de la emisión de este lote de boletines.{' '}
            <strong>No afecta su matrícula, inscripciones ni estado de cobranza.</strong>
          </p>
        </div>

        <div>
          <label
            htmlFor="motivo-exclusion-boletin"
            className="block text-xs font-semibold mb-1.5"
            style={{ color: 'var(--jet-mid)' }}
          >
            Motivo de exclusión <span style={{ color: 'var(--red)' }}>*</span>
          </label>
          <textarea
            id="motivo-exclusion-boletin"
            rows={3}
            value={motivo}
            onChange={(e) => {
              setMotivo(e.target.value);
              if (error && e.target.value.trim().length >= MIN_MOTIVO) {
                setError('');
              }
            }}
            placeholder="Ej. Estudiante retirado antes del cierre del lapso o pendiente de revisión administrativa..."
            className="w-full rounded-lg px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
            style={INPUT_STYLE}
            disabled={loading}
          />
          <div className="mt-1 flex items-center justify-between gap-2 text-xs">
            <span style={{ color: error ? 'var(--red)' : 'var(--ash)' }} role={error ? 'alert' : undefined}>
              {error || `Mínimo ${MIN_MOTIVO} caracteres.`}
            </span>
            <span className="tabular-nums" style={{ color: 'var(--ash)' }}>
              {motivo.trim().length}/{MIN_MOTIVO}+
            </span>
          </div>
        </div>
      </form>
    </Modal>
  );
}
