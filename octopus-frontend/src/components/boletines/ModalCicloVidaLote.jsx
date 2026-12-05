import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Globe,
  Loader2,
  Lock,
  RotateCcw,
  ShieldCheck,
} from 'lucide-react';
import { Modal } from '../ui/Modal';
import { INPUT_STYLE } from '../../constants/styles';

const MIN_MOTIVO = 5;

const CONFIG_ACCION = {
  aprobar: {
    titulo: 'Aprobar lote de boletines',
    Icono: ShieldCheck,
    botonTexto: 'Confirmar aprobación',
    botonCargando: 'Aprobando...',
    botonBg: 'var(--pb)',
    alertaBg: '#eff6ff',
    alertaBorder: '#bfdbfe',
    alertaColor: '#1e40af',
    AlertaIcono: Lock,
  },
  publicar: {
    titulo: 'Publicar para representantes',
    Icono: Globe,
    botonTexto: 'Confirmar publicación',
    botonCargando: 'Publicando...',
    botonBg: '#15803d',
    alertaBg: '#f0fdf4',
    alertaBorder: '#86efac',
    alertaColor: '#166534',
    AlertaIcono: Globe,
  },
  reabrir: {
    titulo: 'Reabrir lote de boletines',
    Icono: RotateCcw,
    botonTexto: 'Confirmar reapertura',
    botonCargando: 'Reabriendo...',
    botonBg: 'var(--red, #dc2626)',
    alertaBg: '#fef2f2',
    alertaBorder: '#fecaca',
    alertaColor: '#991b1b',
    AlertaIcono: AlertTriangle,
  },
};

export function ModalCicloVidaLote({
  open,
  onClose,
  accion,
  lote,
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
  }, [open, accion, lote?.id]);

  const cfg = CONFIG_ACCION[accion] || CONFIG_ACCION.aprobar;
  const IconoTitulo = cfg.Icono;
  const AlertaIcono = cfg.AlertaIcono;
  const esReabrir = accion === 'reabrir';
  const versionActual = Number(lote?.version_actual || 0);
  const proximaVersion = versionActual + 1;

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (esReabrir) {
      const limpio = motivo.trim();
      if (limpio.length < MIN_MOTIVO) {
        setError(`Debes indicar un motivo de reapertura de al menos ${MIN_MOTIVO} caracteres.`);
        return;
      }
      setError('');
      const ok = await onConfirmar?.(accion, limpio);
      if (ok) onClose?.();
      return;
    }

    const ok = await onConfirmar?.(accion);
    if (ok) onClose?.();
  };

  return (
    <Modal
      open={open}
      onClose={loading ? () => {} : onClose}
      size="md"
      titulo={
        <>
          <IconoTitulo size={18} aria-hidden="true" />
          {cfg.titulo}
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
            form="form-ciclo-vida-lote"
            disabled={loading || (esReabrir && motivo.trim().length < MIN_MOTIVO)}
            className="w-full sm:w-auto min-h-[44px] inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white transition-all disabled:opacity-50"
            style={{ background: cfg.botonBg }}
          >
            {loading ? (
              <Loader2 size={16} className="animate-spin" aria-hidden="true" />
            ) : (
              <IconoTitulo size={16} aria-hidden="true" />
            )}
            {loading ? cfg.botonCargando : cfg.botonTexto}
          </button>
        </>
      }
    >
      <form id="form-ciclo-vida-lote" onSubmit={handleSubmit} className="space-y-4">
        <div
          className="rounded-xl p-3.5 text-sm"
          style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
        >
          <p className="text-[11px] uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
            Lote seleccionado
          </p>
          <p className="font-semibold mt-0.5" style={{ color: 'var(--jet)' }}>
            {lote?.grado_nombre || 'Sección'} — {lote?.lapso_nombre || 'Lapso'}
          </p>
          <p className="text-xs mt-0.5" style={{ color: 'var(--ash)' }}>
            Período {lote?.periodo_nombre || '—'} · {lote?.incluidos_count ?? 0} de{' '}
            {lote?.total_estudiantes ?? 0} estudiante(s) incluidos
            {versionActual > 0 ? ` · Versión vigente v${versionActual}` : ''}
          </p>
        </div>

        <div
          className="rounded-xl p-3.5 flex items-start gap-2.5 text-xs sm:text-sm"
          style={{
            background: cfg.alertaBg,
            border: `1px solid ${cfg.alertaBorder}`,
            color: cfg.alertaColor,
          }}
        >
          <AlertaIcono size={18} className="shrink-0 mt-0.5" aria-hidden="true" />
          <div className="space-y-1">
            {accion === 'aprobar' && (
              <>
                <p className="font-semibold">
                  Se congelará un snapshot inmutable (versión v{proximaVersion}).
                </p>
                <p>
                  Las calificaciones, observaciones y configuración actuales quedarán archivadas en la{' '}
                  <strong>versión v{proximaVersion}</strong> y se <strong>bloqueará la edición</strong> del
                  lote hasta que Dirección lo reabra.
                </p>
              </>
            )}

            {accion === 'publicar' && (
              <>
                <p className="font-semibold">
                  Publicación inmediata en el portal de representantes (v{versionActual || 1}).
                </p>
                <p>
                  Al confirmar, los <strong>representantes vinculados podrán ver y descargar el boletín inmediatamente</strong>{' '}
                  desde su portal para todos los estudiantes incluidos en este lote.
                </p>
              </>
            )}

            {accion === 'reabrir' && (
              <>
                <p className="font-semibold">
                  Esta acción suspenderá de inmediato el acceso y descarga de los representantes.
                </p>
                <p>
                  El lote volverá a estado <strong>Reabierto</strong> para permitir correcciones y no volverá
                  a estar disponible en el portal hasta que Dirección realice una <strong>nueva aprobación y publicación</strong>.
                </p>
              </>
            )}
          </div>
        </div>

        {esReabrir && (
          <div>
            <label
              htmlFor="motivo-reapertura-lote"
              className="block text-xs font-semibold mb-1.5"
              style={{ color: 'var(--jet-mid)' }}
            >
              Motivo de reapertura <span style={{ color: 'var(--red, #dc2626)' }}>*</span>
            </label>
            <textarea
              id="motivo-reapertura-lote"
              rows={3}
              value={motivo}
              onChange={(e) => {
                setMotivo(e.target.value);
                if (error && e.target.value.trim().length >= MIN_MOTIVO) {
                  setError('');
                }
              }}
              placeholder="Ej. Corrección de calificación en Matemática y actualización de observación del docente guía..."
              className="w-full rounded-lg px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={INPUT_STYLE}
              disabled={loading}
            />
            <div className="mt-1 flex items-center justify-between gap-2 text-xs">
              <span
                style={{ color: error ? 'var(--red, #dc2626)' : 'var(--ash)' }}
                role={error ? 'alert' : undefined}
              >
                {error || `Mínimo ${MIN_MOTIVO} caracteres. Quedará registrado en la auditoría.`}
              </span>
              <span className="tabular-nums" style={{ color: 'var(--ash)' }}>
                {motivo.trim().length}/{MIN_MOTIVO}+
              </span>
            </div>
          </div>
        )}
      </form>
    </Modal>
  );
}
