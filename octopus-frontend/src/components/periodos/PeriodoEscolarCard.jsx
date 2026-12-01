import { CalendarRange, CheckCircle2, Loader2, Pencil, Play, XCircle } from 'lucide-react';
import { format, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';

const ESTADOS = {
  activo: { texto: 'Activo', clase: 'bg-emerald-50 text-emerald-700' },
  planificado: { texto: 'Planificado', clase: 'bg-amber-50 text-amber-700' },
  cerrado: { texto: 'Cerrado', clase: 'bg-slate-100 text-slate-600' },
};

const fecha = valor => format(parseISO(valor), "d 'de' MMMM 'de' yyyy", { locale: es });

export function PeriodoEscolarCard({ periodo, busy, onEdit, onActivate, onClose }) {
  const estado = ESTADOS[periodo.estado] || ESTADOS.planificado;
  return (
    <article className="rounded-2xl border border-[var(--border-md)] bg-white p-4 sm:p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold text-[var(--jet)]">{periodo.nombre}</h2>
          <p className="mt-1 text-sm text-[var(--ash)]">{periodo.sede_nombre}</p>
        </div>
        <span className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-medium ${estado.clase}`}>{estado.texto}</span>
      </div>
      <div className="mt-5 flex items-start gap-3 text-sm text-[var(--jet-mid)]">
        <CalendarRange size={18} className="mt-0.5 shrink-0 text-[var(--pb)]" />
        <p><span className="block">{fecha(periodo.fecha_inicio)}</span><span className="block text-[var(--ash)]">hasta {fecha(periodo.fecha_fin)}</span></p>
      </div>
      <div className="mt-5 flex flex-col gap-2 sm:flex-row sm:flex-wrap">
        {periodo.estado !== 'cerrado' && <button onClick={onEdit} disabled={busy} className="min-h-11 w-full rounded-xl border border-[var(--border-md)] px-3 text-sm font-medium text-[var(--jet)] sm:w-auto flex items-center justify-center gap-2 disabled:opacity-50"><Pencil size={15} /> Editar</button>}
        {periodo.estado === 'planificado' && <button onClick={onActivate} disabled={busy} className="min-h-11 w-full rounded-xl bg-[var(--pb)] px-3 text-sm font-medium text-white sm:w-auto flex items-center justify-center gap-2 disabled:opacity-50">{busy ? <Loader2 size={15} className="animate-spin" /> : <Play size={15} />} Activar</button>}
        {periodo.estado === 'activo' && <button onClick={onClose} disabled={busy} className="min-h-11 w-full rounded-xl border border-red-200 px-3 text-sm font-medium text-[var(--red)] sm:w-auto flex items-center justify-center gap-2 disabled:opacity-50">{busy ? <Loader2 size={15} className="animate-spin" /> : <XCircle size={15} />} Revisar cierre</button>}
        {periodo.estado === 'cerrado' && <p className="flex min-h-11 items-center gap-2 text-sm text-[var(--ash)]"><CheckCircle2 size={16} /> Información académica conservada</p>}
      </div>
    </article>
  );
}
