import { Building2, AlertTriangle, ArrowRight } from 'lucide-react';
import { fmt } from '../../utils/format';
import { calcularMetricasSede } from '../../api/multisede.service';

// Umbrales: >15% morosidad = alerta crítica, >8% = advertencia
const UMBRAL_PELIGRO = 15;
const UMBRAL_ADVERTENCIA = 8;

const ProgressBar = ({ pct }) => {
  const valor = Math.max(0, Math.min(100, Number(pct || 0)));
  const color =
    valor > UMBRAL_PELIGRO
      ? 'var(--red)'
      : valor > UMBRAL_ADVERTENCIA
        ? 'var(--yellow)'
        : 'var(--pb)';

  return (
    <div
      className="w-full rounded-full overflow-hidden mt-3"
      style={{ height: 4, background: 'var(--border-md)' }}
      role="progressbar"
      aria-valuenow={Math.round(valor)}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-label="Tasa de morosidad"
    >
      <div
        style={{
          width: `${valor}%`,
          height: '100%',
          background: color,
          borderRadius: 999,
          transition: 'width 0.4s ease',
        }}
      />
    </div>
  );
};

const SedeCard = ({ sede, onVerDetalle }) => {
  const m = calcularMetricasSede(sede);
  const alertaMorosos = m.tasaMorosidad > UMBRAL_PELIGRO;

  return (
    <article
      className="rounded-[var(--radius-card)] p-4 flex flex-col justify-between"
      style={{
        background: 'var(--porcelain)',
        border: '1px solid var(--border-md)',
      }}
    >
      <div>
        {/* Encabezado */}
        <div className="flex items-start justify-between mb-3 gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <Building2 size={15} style={{ color: 'var(--pb)', flexShrink: 0 }} aria-hidden="true" />
            <div className="min-w-0">
              <h3 className="text-sm font-semibold truncate" style={{ color: 'var(--jet)' }}>
                {sede.nombre}
              </h3>
              <p className="text-[11px] tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                {fmt(m.alumnos)} alumnos · {fmt(m.morosos)} en mora
              </p>
            </div>
          </div>
          <span
            className="text-[11px] px-2 py-0.5 rounded-full flex-shrink-0 font-medium"
            style={{
              background: sede.activa ? 'var(--pb-light)' : 'var(--ash-light)',
              color: sede.activa ? 'var(--pb-mid)' : 'var(--jet-mid)',
            }}
          >
            {sede.activa ? 'Activa' : 'Inactiva'}
          </span>
        </div>

        {/* Métricas normalizadas 2×2 compactas desde 360px */}
        <div className="grid grid-cols-2 gap-3">
          <div>
            <p className="text-[11px] font-medium mb-0.5 flex items-center gap-1" style={{ color: 'var(--jet-mid)' }}>
              % Morosidad
              {alertaMorosos && (
                <AlertTriangle size={11} style={{ color: 'var(--red)' }} aria-hidden="true" />
              )}
            </p>
            <p
              className="text-base font-bold tabular-nums"
              style={{ color: alertaMorosos ? 'var(--red)' : 'var(--jet)' }}
            >
              {fmt(m.tasaMorosidad, 1)}%
            </p>
          </div>

          <div>
            <p className="text-[11px] font-medium mb-0.5" style={{ color: 'var(--jet-mid)' }}>
              Deuda / alumno
            </p>
            <p className="text-base font-bold tabular-nums" style={{ color: 'var(--red)' }}>
              ${fmt(m.deudaPorAlumno, 2)}
            </p>
          </div>

          <div>
            <p className="text-[11px] font-medium mb-0.5" style={{ color: 'var(--jet-mid)' }}>
              Recaud. / alumno
            </p>
            <p className="text-base font-bold tabular-nums" style={{ color: 'var(--green)' }}>
              ${fmt(m.recaudPorAlumno, 2)}
            </p>
          </div>

          <div>
            <p className="text-[11px] font-medium mb-0.5" style={{ color: 'var(--jet-mid)' }}>
              Cumplimiento
            </p>
            <p className="text-base font-bold tabular-nums" style={{ color: 'var(--jet)' }}>
              {m.cumplimiento != null ? `${fmt(m.cumplimiento, 1)}%` : '—'}
            </p>
          </div>
        </div>

        <ProgressBar pct={m.tasaMorosidad} />
      </div>

      <button
        type="button"
        onClick={() => onVerDetalle(sede.id)}
        aria-label={`Ver detalle de ${sede.nombre}`}
        className="mt-3 w-full flex items-center justify-center gap-1.5 py-2 min-h-[44px] rounded-lg
                   text-xs font-semibold cursor-pointer transition-colors duration-150
                   bg-[var(--pb-light)] text-[var(--pb-mid)]
                   hover:bg-[var(--pb)] hover:text-white"
      >
        Ver detalle
        <ArrowRight size={13} aria-hidden="true" />
      </button>
    </article>
  );
};

export default SedeCard;
