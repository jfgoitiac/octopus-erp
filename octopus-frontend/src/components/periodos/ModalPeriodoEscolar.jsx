import React from 'react';
import { Loader2 } from 'lucide-react';
import { Modal } from '../ui/Modal';

const PERIODO_VACIO = {
  nombre: '', fecha_inicio: '', fecha_fin: '', estado: 'planificado', sede: '',
};

export function ModalPeriodoEscolar({ open, periodo, sedeId, saving, onClose, onSave }) {
  if (!open) return null;
  const inicial = periodo ? {
    nombre: periodo.nombre,
    fecha_inicio: periodo.fecha_inicio,
    fecha_fin: periodo.fecha_fin,
    estado: periodo.estado,
    sede: periodo.sede,
  } : { ...PERIODO_VACIO, sede: sedeId };

  return <FormularioPeriodo key={periodo?.id || 'nuevo'} {...{
    inicial, periodo, saving, onClose, onSave,
  }} />;
}

function FormularioPeriodo({ inicial, periodo, saving, onClose, onSave }) {
  const [form, setForm] = React.useState(inicial);
  const set = campo => event => setForm(actual => ({ ...actual, [campo]: event.target.value }));
  const valido = form.nombre.trim() && form.fecha_inicio && form.fecha_fin && form.fecha_fin >= form.fecha_inicio;

  return (
    <Modal
      open
      onClose={onClose}
      titulo={periodo ? 'Editar período escolar' : 'Nuevo período escolar'}
      size="sm"
      footer={<>
        <button type="button" onClick={onClose} className="w-full sm:w-auto min-h-11 rounded-xl border border-[var(--border-md)] px-4 text-sm text-[var(--ash)]">Cancelar</button>
        <button type="button" onClick={() => onSave(form)} disabled={!valido || saving} className="w-full sm:w-auto min-h-11 rounded-xl bg-[var(--pb)] px-4 text-sm font-medium text-white disabled:opacity-50 flex items-center justify-center gap-2">
          {saving && <Loader2 size={16} className="animate-spin" />}
          {saving ? 'Guardando…' : 'Guardar período'}
        </button>
      </>}
    >
      <div className="space-y-4">
        <label className="block text-sm font-medium text-[var(--jet)]">
          Nombre
          <input autoFocus value={form.nombre} onChange={set('nombre')} placeholder="2026-2027" className="mt-1.5 min-h-11 w-full rounded-xl border border-[var(--border-md)] bg-white px-3 text-base outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40" />
          <span className="mt-1 block text-xs font-normal text-[var(--ash)]">Usa el formato año-año, por ejemplo 2026-2027.</span>
        </label>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="block text-sm font-medium text-[var(--jet)]">Fecha de inicio<input type="date" value={form.fecha_inicio} onChange={set('fecha_inicio')} className="mt-1.5 min-h-11 w-full rounded-xl border border-[var(--border-md)] bg-white px-3 text-base outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40" /></label>
          <label className="block text-sm font-medium text-[var(--jet)]">Fecha de fin<input type="date" value={form.fecha_fin} min={form.fecha_inicio} onChange={set('fecha_fin')} className="mt-1.5 min-h-11 w-full rounded-xl border border-[var(--border-md)] bg-white px-3 text-base outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40" /></label>
        </div>
        {form.fecha_inicio && form.fecha_fin && form.fecha_fin < form.fecha_inicio && <p role="alert" className="text-sm text-[var(--red)]">La fecha de fin debe ser posterior a la fecha de inicio.</p>}
        {!periodo && <div className="rounded-xl bg-[var(--ash-light)] p-3 text-sm text-[var(--ash)]">El período se creará como planificado. Podrás activarlo cuando esté listo.</div>}
      </div>
    </Modal>
  );
}
