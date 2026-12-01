import { AlertTriangle, Loader2 } from 'lucide-react';
import { Modal } from '../ui/Modal';

export function ModalCerrarPeriodo({ resumen, busy, onClose, onConfirm }) {
  if (!resumen) return null;
  const datos = resumen.resumen;
  return (
    <Modal open onClose={onClose} titulo="Revisar cierre del período" size="sm" footer={<>
      <button onClick={onClose} className="min-h-11 w-full rounded-xl border border-[var(--border-md)] px-4 text-sm sm:w-auto">Cancelar</button>
      <button onClick={onConfirm} disabled={!resumen.puede_cerrar || busy} className="min-h-11 w-full rounded-xl bg-[var(--red)] px-4 text-sm font-medium text-white disabled:opacity-50 sm:w-auto flex items-center justify-center gap-2">{busy && <Loader2 size={16} className="animate-spin" />} Cerrar período</button>
    </>}>
      <p className="text-sm text-[var(--ash)]">Cerrar <strong className="text-[var(--jet)]">{resumen.periodo.nombre}</strong> impedirá nuevas operaciones académicas, pero conservará todos sus datos.</p>
      <dl className="mt-4 grid grid-cols-2 gap-3">
        {[['Grados', datos.grados], ['Materias', datos.materias], ['Lapsos', datos.lapsos], ['Notas', datos.notas]].map(([label, value]) => <div key={label} className="rounded-xl bg-[var(--ash-light)] p-3"><dt className="text-xs text-[var(--ash)]">{label}</dt><dd className="mt-1 text-xl font-semibold tabular-nums text-[var(--jet)]">{value}</dd></div>)}
      </dl>
      {!resumen.puede_cerrar && <div role="alert" className="mt-4 flex gap-2 rounded-xl bg-amber-50 p-3 text-sm text-amber-800"><AlertTriangle size={18} className="shrink-0" /><p>Hay {datos.lapsos_abiertos} lapso(s) abierto(s). Ciérralos desde Registro de Notas antes de continuar.</p></div>}
    </Modal>
  );
}
