import { Building2, AlertTriangle, ArrowRight } from 'lucide-react';
import { fmt } from '../../utils/format';

// Umbrales configurables: >15% morosos = peligro, >8% = advertencia
const UMBRAL_PELIGRO     = 15;
const UMBRAL_ADVERTENCIA = 8;

const formatearVariacion = (valor) => {
  if (valor === null || valor === undefined || Number.isNaN(Number(valor))) {
    return { texto: '—', color: 'var(--ash)' };
  }
  const n = Number(valor);
  const signo = n > 0 ? '+' : '';
  const color = n > 0 ? '#16a34a' : n < 0 ? 'var(--red)' : 'var(--ash)';
  return { texto: `${signo}${fmt(n, 1)}%`, color };
};

const ProgressBar = ({ porcentaje }) => {
  const pct = Math.min(100, Math.max(0, Number(porcentaje || 0)));
  const color =
    pct > UMBRAL_PELIGRO     ? 'var(--red)' :
    pct > UMBRAL_ADVERTENCIA ? '#d97706'    :
    'var(--pb)';

  return (
    <div
      className="w-full rounded-full overflow-hidden mt-3"
      style={{ height: 4, background: 'var(--border-md)' }}
      role="progressbar"
      aria-valuenow={Math.round(pct)}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-label="Porcentaje de morosidad sobre alumnos cobrables"
    >
      <div
        style={{
          width: `${pct}%`,
          height: '100%',
          background: color,
          borderRadius: 999,
          transition: 'width 0.6s ease',
        }}
      />
    </div>
  );
};

const SedeCard = ({ sede, onVerDetalle }) => {
  const cobrables = sede.alumnos_cobrables ?? sede.alumnos_activos ?? 0;
  const becados = sede.alumnos_becados ?? null;
  const porcentajeMorosidad =
    sede.porcentaje_morosidad !== null && sede.porcentaje_morosidad !== undefined
      ? Number(sede.porcentaje_morosidad)
      : (cobrables > 0 ? (Number(sede.morosos || 0) / Number(cobrables)) * 100 : 0);
  const alertaMorosos = porcentajeMorosidad > UMBRAL_PELIGRO;
  const variacion = formatearVariacion(sede.variacion_pagos_pct);

  return (
    <article
      className="rounded-[var(--radius-card)] p-4 card-lift flex flex-col justify-between"
      style={{
        background: 'var(--porcelain)',
        border:     '0.5px solid var(--border-md)',
        borderLeft: `3px solid ${sede.activa ? 'var(--pb)' : 'var(--ash)'}`,
      }}
    >
      <div>
        {/* Encabezado */}
        <div className="flex items-start justify-between mb-3 gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <Building2 size={15} style={{ color: 'var(--pb)', flexShrink: 0 }} aria-hidden="true" />
            <span className="text-sm font-semibold truncate" style={{ color: 'var(--jet)' }}>
              {sede.nombre}
            </span>
          </div>
          <span
            className="text-[10px] px-2 py-0.5 rounded-full flex-shrink-0 font-medium"
            style={{
              background: sede.activa ? 'var(--pb-light)' : 'var(--ash-light)',
              color:      sede.activa ? 'var(--pb-mid)'   : 'var(--ash)',
            }}
          >
            {sede.activa ? 'Activa' : 'Inactiva'}
          </span>
        </div>

        {/* Métricas */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <p className="text-[10px] uppercase tracking-wide mb-0.5" style={{ color: 'var(--ash)' }}>
              Matrícula
            </p>
            <p className="text-base font-bold" style={{ color: 'var(--jet)' }}>
              {fmt(sede.alumnos_activos)}
            </p>
            {sede.alumnos_cobrables !== undefined && (
              <p className="text-[11px]" style={{ color: 'var(--ash)' }}>
                {fmt(sede.alumnos_cobrables)} cobrables
                {becados !== null && becados > 0 ? ` · ${fmt(becados)} becados` : ''}
              </p>
            )}
          </div>

          <div>
            <p className="text-[10px] uppercase tracking-wide mb-0.5" style={{ color: 'var(--ash)' }}>
              Morosidad{' '}
              {alertaMorosos && (
                <AlertTriangle size={10} className="inline" style={{ color: 'var(--red)' }} aria-hidden="true" />
              )}
            </p>
            <p className="text-base font-bold" style={{ color: alertaMorosos ? 'var(--red)' : 'var(--jet)' }}>
              {fmt(porcentajeMorosidad, 1)}%
              <span className="text-[11px] ml-1 font-normal" style={{ color: 'var(--ash)' }}>
                ({fmt(sede.morosos)}/{fmt(cobrables)})
              </span>
            </p>
            <p className="text-[10px]" style={{ color: 'var(--ash)' }}>
              sobre alumnos cobrables
            </p>
          </div>

          <div>
            <p className="text-[10px] uppercase tracking-wide mb-0.5" style={{ color: 'var(--ash)' }}>
              Recaud. / alumno
            </p>
            <p className="text-base font-bold" style={{ color: 'var(--pb-mid)' }}>
              ${fmt(sede.recaudacion_por_alumno_usd, 2)}
            </p>
          </div>

          <div>
            <p className="text-[10px] uppercase tracking-wide mb-0.5" style={{ color: 'var(--ash)' }}>
              Pagos mes
            </p>
            <p className="text-base font-bold" style={{ color: '#16a34a' }}>
              ${fmt(sede.pagos_mes_actual, 2)}
            </p>
            <p className="text-[11px] font-medium" style={{ color: variacion.color }}>
              vs mes ant.: {variacion.texto}
            </p>
          </div>

          <div className="sm:col-span-2 pt-1 border-t" style={{ borderColor: 'var(--border-md)' }}>
            <div className="flex items-center justify-between text-xs">
              <span className="uppercase tracking-wide text-[10px]" style={{ color: 'var(--ash)' }}>
                Deuda total USD
              </span>
              <span className="font-bold text-sm" style={{ color: 'var(--red)' }}>
                ${fmt(sede.deuda_total_usd, 2)}
              </span>
            </div>
          </div>
        </div>

        <ProgressBar porcentaje={porcentajeMorosidad} />
      </div>

      <button
        type="button"
        onClick={() => onVerDetalle(sede.id)}
        aria-label={`Ver detalle de ${sede.nombre}`}
        className="mt-3 w-full min-h-[44px] flex items-center justify-center gap-1.5 py-2 rounded-lg
                   text-xs font-medium cursor-pointer transition-colors duration-150
                   bg-[var(--pb-light)] text-[var(--pb-mid)]
                   hover:bg-[var(--pb)] hover:text-white"
      >
        Ver detalle
        <ArrowRight size={12} aria-hidden="true" />
      </button>
    </article>
  );
};

export default SedeCard;
