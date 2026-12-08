/**
 * Resumen compacto de avance de la sección basado exclusivamente en el contrato
 * canónico del backend (sin recalcular definitivas localmente).
 */
export function ResumenCalificaciones({ filas = [], lapsoActivo = true }) {
  if (!filas.length) return null;

  const total = filas.length;
  const aprobados = filas.filter((f) => f.aprobado === true).length;
  const reprobados = filas.filter((f) => f.aprobado === false).length;
  const enProgreso = filas.filter((f) => f.aprobado == null && f.estado === 'en_progreso').length;
  const completos = filas.filter((f) => f.aprobado == null && f.estado === 'completo').length;

  return (
    <div
      className="px-4 py-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs"
      style={{ borderBottom: '0.5px solid var(--border)', color: 'var(--ash)' }}
    >
      <span className="font-medium" style={{ color: 'var(--jet)' }}>{total} alumnos</span>
      {aprobados > 0 && (
        <span className="font-medium" style={{ color: '#16a34a' }}>
          {aprobados} aprobados
        </span>
      )}
      {reprobados > 0 && (
        <span className="font-medium" style={{ color: 'var(--red)' }}>
          {reprobados} reprobados
        </span>
      )}
      {completos > 0 && (
        <span className="font-medium" style={{ color: '#0f766e' }}>
          {completos} completos (provisional)
        </span>
      )}
      {enProgreso > 0 && (
        <span className="font-medium" style={{ color: '#b45309' }}>
          {enProgreso} en progreso
        </span>
      )}
      {!lapsoActivo && (
        <span className="font-medium" style={{ color: '#b45309' }}>
          Lapso cerrado — solo lectura
        </span>
      )}
    </div>
  );
}
