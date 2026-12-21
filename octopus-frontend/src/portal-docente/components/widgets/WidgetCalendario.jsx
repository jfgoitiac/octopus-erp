import { useState, useMemo } from 'react';
import {
  format, startOfMonth, endOfMonth, startOfWeek, endOfWeek, eachDayOfInterval,
  isSameMonth, isSameDay, addMonths, subMonths,
} from 'date-fns';
import { es } from 'date-fns/locale';
import { ChevronLeft, ChevronRight, Plus, Trash2, GraduationCap } from 'lucide-react';

import { useDocenteEventosCalendario } from '../../hooks/useDocenteEventosCalendario';
import ModalNuevoEvento from '../ModalNuevoEvento';

const DIAS_SEMANA = ['D', 'L', 'M', 'M', 'J', 'V', 'S'];
const toISODate = (d) => format(d, 'yyyy-MM-dd');

const WidgetCalendario = ({ className = '' }) => {
  const hoy = new Date();
  const [mesActual, setMesActual] = useState(startOfMonth(hoy));
  const [diaSeleccionado, setDiaSeleccionado] = useState(toISODate(hoy));
  const [modalAbierto, setModalAbierto] = useState(false);

  const { eventos, loading, creando, crearEvento, eliminarEvento } = useDocenteEventosCalendario(
    mesActual.getMonth() + 1,
    mesActual.getFullYear(),
  );

  const inicio = startOfWeek(startOfMonth(mesActual), { weekStartsOn: 0 });
  const fin = endOfWeek(endOfMonth(mesActual), { weekStartsOn: 0 });
  const dias = eachDayOfInterval({ start: inicio, end: fin });

  const eventosPorDia = useMemo(() => {
    const mapa = new Map();
    eventos.forEach(ev => {
      if (!mapa.has(ev.fecha)) mapa.set(ev.fecha, []);
      mapa.get(ev.fecha).push(ev);
    });
    return mapa;
  }, [eventos]);

  const eventosDelDia = eventosPorDia.get(diaSeleccionado) || [];

  return (
    <div className={`bg-[var(--surface)] rounded-2xl border border-[var(--border)] p-4 h-full flex flex-col ${className}`}>
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setMesActual(m => subMonths(m, 1))}
            aria-label="Mes anterior"
            className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-xl text-[var(--ash)] hover:text-[var(--jet-mid)] hover:bg-[var(--surface-sunken)] transition-colors"
          >
            <ChevronLeft size={16} />
          </button>
          <p className="text-sm font-semibold text-[var(--jet)] capitalize min-w-28 text-center">
            {format(mesActual, 'MMMM yyyy', { locale: es })}
          </p>
          <button
            type="button"
            onClick={() => setMesActual(m => addMonths(m, 1))}
            aria-label="Mes siguiente"
            className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-xl text-[var(--ash)] hover:text-[var(--jet-mid)] hover:bg-[var(--surface-sunken)] transition-colors"
          >
            <ChevronRight size={16} />
          </button>
        </div>
        <button
          type="button"
          onClick={() => setModalAbierto(true)}
          aria-label="Agregar evento"
          className="w-11 h-11 min-h-[44px] min-w-[44px] rounded-xl bg-[var(--docente-primary)]/10 text-[var(--docente-primary)] flex items-center justify-center hover:bg-[var(--docente-primary)]/20 transition-colors"
        >
          <Plus size={18} />
        </button>
      </div>

      <div className="grid grid-cols-7 gap-y-1.5 text-center">
        {DIAS_SEMANA.map((d, i) => (
          <span key={i} className="text-[10px] font-medium text-[var(--ash)]">{d}</span>
        ))}
        {dias.map((dia) => {
          const iso = toISODate(dia);
          const esHoy = isSameDay(dia, hoy);
          const esSeleccionado = iso === diaSeleccionado;
          const delMes = isSameMonth(dia, mesActual);
          const eventosDia = eventosPorDia.get(iso);
          const tieneEventos = !!eventosDia;
          const tieneEvaluacion = eventosDia?.some(ev => ev.solo_lectura);
          return (
            <button
              key={iso}
              type="button"
              onClick={() => setDiaSeleccionado(iso)}
              aria-label={format(dia, "d 'de' MMMM", { locale: es }) + (tieneEventos ? ', con eventos' : '')}
              aria-pressed={esSeleccionado}
              className="relative flex flex-col items-center justify-center min-h-[44px]"
            >
              <span
                className={`text-xs h-8 w-8 flex items-center justify-center rounded-full transition-colors ${
                  esSeleccionado
                    ? 'bg-[var(--docente-primary)] text-white font-bold'
                    : esHoy
                    ? 'border border-[var(--docente-primary)] text-[var(--docente-primary)] font-bold'
                    : delMes
                    ? 'text-[var(--jet-mid)] hover:bg-[var(--surface-sunken)]'
                    : 'text-[var(--ash)]/70'
                }`}
              >
                {format(dia, 'd')}
              </span>
              {tieneEventos && (
                <span
                  className={`w-1.5 h-1.5 rounded-full mt-0.5 ${
                    tieneEvaluacion
                      ? 'bg-[var(--yellow)]'
                      : 'bg-[var(--docente-primary)]'
                  }`}
                />
              )}
            </button>
          );
        })}
      </div>

      <div className="mt-3 flex items-center gap-3 text-xs text-[var(--ash)]"><span className="flex items-center gap-1"><i className="w-1.5 h-1.5 rounded-full bg-[var(--docente-primary)] inline-block" />Evento</span><span className="flex items-center gap-1"><i className="w-1.5 h-1.5 rounded-full bg-[var(--yellow)] inline-block" />Evaluación</span></div>
      <div className="mt-3 pt-3 border-t border-[var(--border)] flex-1">
        <p className="text-xs font-semibold text-[var(--ash)] capitalize mb-2">
          {format(new Date(diaSeleccionado + 'T00:00:00'), "EEEE d 'de' MMMM", { locale: es })}
        </p>
        {loading ? (
          <p className="text-xs text-[var(--ash)]" role="status">Cargando eventos…</p>
        ) : eventosDelDia.length === 0 ? (
          <p className="text-xs text-[var(--ash)]">Sin eventos este día.</p>
        ) : (
          <div className="space-y-1.5">
            {[...eventosDelDia].sort((a, b) => (a.hora || '99:99').localeCompare(b.hora || '99:99')).map(ev => (
              <div
                key={ev.id}
                className={`flex items-center gap-2 rounded-lg px-2.5 py-1.5 ${ev.solo_lectura ? 'bg-[var(--yellow-light)]' : 'bg-[var(--docente-primary)]/10'}`}
              >
                <div className="min-w-0 flex-1">
                  <p className={`text-xs font-semibold truncate ${ev.solo_lectura ? 'text-[var(--jet)]' : 'text-[var(--docente-primary-dark)]'}`}>{ev.titulo}</p>
                  <p className={`text-xs ${ev.solo_lectura ? 'text-[var(--yellow)]' : 'text-[var(--docente-primary)]'}`}>
                    {ev.tipo_label}{ev.hora ? ` · ${ev.hora.slice(0, 5)}` : ''}
                  </p>
                </div>
                {ev.solo_lectura ? (
                  <GraduationCap size={13} className="text-[var(--yellow)] flex-shrink-0" aria-label="Evaluación del plan" />
                ) : (
                  <button
                    type="button"
                    onClick={() => eliminarEvento(ev.id)}
                    aria-label="Eliminar evento"
                    className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-lg text-[var(--ash)] hover:text-[var(--red)] flex-shrink-0 -mr-2"
                  >
                    <Trash2 size={15} />
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {modalAbierto && (
        <ModalNuevoEvento
          fechaInicial={diaSeleccionado}
          onClose={() => setModalAbierto(false)}
          onSubmit={crearEvento}
          creando={creando}
        />
      )}
    </div>
  );
};

export default WidgetCalendario;
