import { CheckCircle, XCircle } from 'lucide-react';
import { TablaScroll } from '../../../components/ui/TablaScroll';
import { ResumenCalificaciones } from './ResumenCalificaciones';
import {
  esResultadoProvisional,
  etiquetaEstadoCalificacion,
  valorVisibleCalificacion,
} from '../../../utils/calificaciones';

const LETRAS = ['A', 'B', 'C'];

const SkeletonPlan = () => (
  <div className="p-4 space-y-3" aria-busy="true" aria-label="Cargando plan de calificaciones">
    {[...Array(6)].map((_, idx) => (
      <div key={idx} className="grid grid-cols-5 gap-3">
        {[...Array(5)].map((__, c) => (
          <div
            key={c}
            className="h-8 rounded-lg animate-pulse"
            style={{ background: 'var(--border-md)' }}
          />
        ))}
      </div>
    ))}
  </div>
);

/**
 * Grilla dinámica de captura para el motor por plan de evaluación.
 * Soporta materias numéricas y literales, muestra exclusivamente totales
 * canónicos del backend y mantiene la accesibilidad en móvil y escritorio.
 */
export function GrillaCalificacionesPlan({
  bloques = [],
  filas = [],
  tipoEvaluacion = 'numerica',
  loading = false,
  puedeEditar = false,
  lapsoActivo = true,
  celdasConError = new Set(),
  onChange,
}) {
  const esLiteral = tipoEvaluacion === 'literal';
  const itemsPlanos = bloques.flatMap((bloque) =>
    (bloque.items || []).map((item) => ({ ...item, bloqueNombre: bloque.nombre })),
  );

  // Materias externas que aportan puntos a esta grilla (ej. Educación Religiosa / EREC)
  const aportantesExternos = [];
  if (!esLiteral) {
    const vistos = new Set();
    for (const fila of filas) {
      const lista = fila.aportes_externos || fila.resultado?.aportes_externos || [];
      for (const ap of lista) {
        if (ap?.materia_id != null && !vistos.has(ap.materia_id)) {
          vistos.add(ap.materia_id);
          aportantesExternos.push({
            materia_id: ap.materia_id,
            materia_nombre: ap.materia_nombre || 'Aporte externo',
          });
        }
      }
    }
  }

  if (loading) {
    return (
      <div
        className="rounded-xl overflow-hidden"
        style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}
      >
        <SkeletonPlan />
      </div>
    );
  }

  if (!itemsPlanos.length) {
    return (
      <div
        className="rounded-xl px-6 py-12 text-center text-sm"
        style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)', color: 'var(--ash)' }}
      >
        Este plan de evaluación aún no tiene ítems configurados.
      </div>
    );
  }

  return (
    <div
      className="rounded-xl overflow-hidden"
      style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}
    >
      <ResumenCalificaciones filas={filas} lapsoActivo={lapsoActivo} />

      <TablaScroll>
        <table className="w-full text-left border-collapse min-w-[680px]">
          <thead>
            {/* Fila de bloques */}
            <tr>
              <th
                rowSpan={2}
                className="px-4 py-3 text-[11px] uppercase tracking-widest sm:sticky sm:left-0 z-10"
                style={{
                  color: 'var(--ash)',
                  background: 'var(--porcelain)',
                  borderBottom: '0.5px solid var(--border-md)',
                  borderRight: '0.5px solid var(--border)',
                }}
              >
                Alumno
              </th>
              {bloques.map((bloque) => (
                <th
                  key={bloque.id}
                  colSpan={(bloque.items || []).length || 1}
                  className="px-3 py-2 text-center text-[11px] font-semibold uppercase tracking-wider"
                  style={{
                    color: 'var(--jet)',
                    background: 'var(--porcelain)',
                    borderBottom: '0.5px solid var(--border)',
                    borderRight: '0.5px solid var(--border)',
                  }}
                >
                  <span>{bloque.nombre}</span>
                  {!esLiteral && bloque.total_puntos != null && (
                    <span className="ml-1.5 font-normal" style={{ color: 'var(--ash)' }}>
                      ({Number(bloque.total_puntos)} pts · {bloque.modo === 'promedio' ? 'Prom.' : 'Suma'})
                    </span>
                  )}
                </th>
              ))}
              {aportantesExternos.map((ap) => (
                <th
                  key={`aporte-head-${ap.materia_id}`}
                  rowSpan={2}
                  className="px-3 py-2 text-center text-[11px] font-semibold uppercase tracking-wider"
                  style={{
                    color: 'var(--pb)',
                    background: 'var(--porcelain)',
                    borderBottom: '0.5px solid var(--border-md)',
                    borderRight: '0.5px solid var(--border)',
                  }}
                >
                  <span className="block whitespace-nowrap">+ {ap.materia_nombre}</span>
                  <span className="block text-[10px] font-normal normal-case tracking-normal" style={{ color: 'var(--ash)' }}>
                    Aporte externo
                  </span>
                </th>
              ))}
              <th
                rowSpan={2}
                className="px-4 py-3 text-[11px] uppercase tracking-widest text-center"
                style={{
                  color: 'var(--ash)',
                  background: 'var(--porcelain)',
                  borderBottom: '0.5px solid var(--border-md)',
                }}
              >
                Resultado
              </th>
              <th
                rowSpan={2}
                className="px-4 py-3 text-[11px] uppercase tracking-widest"
                style={{
                  color: 'var(--ash)',
                  background: 'var(--porcelain)',
                  borderBottom: '0.5px solid var(--border-md)',
                }}
              >
                Estado
              </th>
            </tr>

            {/* Fila de ítems */}
            <tr>
              {itemsPlanos.map((item) => (
                <th
                  key={item.id}
                  className="px-3 py-2 text-center text-[11px] font-medium"
                  style={{
                    color: 'var(--ash)',
                    background: 'var(--porcelain)',
                    borderBottom: '0.5px solid var(--border-md)',
                    borderRight: '0.5px solid var(--border)',
                  }}
                >
                  <span className="block whitespace-nowrap">{item.nombre}</span>
                  {!esLiteral && item.valor_maximo != null && (
                    <span className="block text-[10px]" style={{ color: 'var(--ash)' }}>
                      Máx {Number(item.valor_maximo)}
                    </span>
                  )}
                </th>
              ))}
            </tr>
          </thead>

          <tbody>
            {filas.length === 0 ? (
              <tr>
                <td
                  colSpan={itemsPlanos.length + aportantesExternos.length + 3}
                  className="px-4 py-14 text-center text-sm"
                  style={{ color: 'var(--ash)' }}
                >
                  No hay alumnos inscritos en esta sección para el lapso seleccionado.
                </td>
              </tr>
            ) : (
              filas.map((fila) => {
                const valorVisible = valorVisibleCalificacion(fila);
                const provisional = esResultadoProvisional(fila);
                return (
                  <tr
                    key={fila.alumno_id}
                    style={{ borderBottom: '0.5px solid var(--border)', background: 'var(--porcelain)' }}
                  >
                    <td
                      className="px-4 py-2.5 sm:sticky sm:left-0 z-10"
                      style={{
                        background: 'var(--porcelain)',
                        borderRight: '0.5px solid var(--border)',
                      }}
                    >
                      <p className="text-sm font-medium whitespace-nowrap" style={{ color: 'var(--jet)' }}>
                        {fila.alumno_nombre}
                      </p>
                    </td>

                    {itemsPlanos.map((item) => {
                      const val = fila.valores?.[String(item.id)] ?? '';
                      const tieneError = celdasConError.has(`${fila.alumno_id}-${item.id}`);
                      const ariaLabel = `${item.nombre} (${item.bloqueNombre}) de ${fila.alumno_nombre}`;

                      return (
                        <td
                          key={item.id}
                          className="px-2 py-2 text-center"
                          style={{ borderRight: '0.5px solid var(--border)' }}
                        >
                          {esLiteral ? (
                            <select
                              aria-label={ariaLabel}
                              value={val}
                              disabled={!puedeEditar}
                              onChange={(e) => onChange(fila.alumno_id, item.id, e.target.value)}
                              className={`w-16 px-2 py-2 rounded-lg text-sm text-center outline-none border-[0.5px] transition-colors min-h-[40px] ${
                                tieneError
                                  ? 'border-[var(--red)] bg-red-50 text-[var(--jet)]'
                                  : puedeEditar
                                    ? 'border-[var(--border-md)] bg-white text-[var(--jet)] focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40'
                                    : 'border-[var(--border-md)] bg-[var(--ash-light)] text-[var(--ash)] cursor-not-allowed'
                              }`}
                            >
                              <option value="">—</option>
                              {LETRAS.map((l) => (
                                <option key={l} value={l}>{l}</option>
                              ))}
                            </select>
                          ) : (
                            <input
                              type="number"
                              min="0"
                              max={item.valor_maximo != null ? Number(item.valor_maximo) : 20}
                              step="0.01"
                              placeholder="—"
                              aria-label={ariaLabel}
                              value={val}
                              disabled={!puedeEditar}
                              onChange={(e) => onChange(fila.alumno_id, item.id, e.target.value)}
                              className={`w-18 px-2 py-2 rounded-lg text-sm text-center outline-none border-[0.5px] transition-colors min-h-[40px] ${
                                tieneError
                                  ? 'border-[var(--red)] bg-red-50 text-[var(--jet)]'
                                  : puedeEditar
                                    ? 'border-[var(--border-md)] bg-white text-[var(--jet)] hover:border-[var(--pb)] focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40 focus-visible:border-[var(--pb)]'
                                    : 'border-[var(--border-md)] bg-[var(--ash-light)] text-[var(--ash)] cursor-not-allowed'
                              }`}
                            />
                          )}
                        </td>
                      );
                    })}

                    {aportantesExternos.map((ap) => {
                      const aportesFila = (fila.aportes_externos || fila.resultado?.aportes_externos || [])
                        .filter((item) => item.materia_id === ap.materia_id && item.valor != null);
                      const suma = aportesFila.length
                        ? aportesFila.reduce((acc, item) => acc + Number(item.valor), 0)
                        : null;
                      return (
                        <td
                          key={`aporte-val-${fila.alumno_id}-${ap.materia_id}`}
                          className="px-3 py-2.5 text-center whitespace-nowrap"
                          style={{ borderRight: '0.5px solid var(--border)' }}
                        >
                          <span
                            className="text-xs font-semibold"
                            style={{ color: suma != null ? 'var(--pb)' : 'var(--ash)' }}
                          >
                            {suma != null ? `+${Number(suma.toFixed(2))}` : '—'}
                          </span>
                        </td>
                      );
                    })}

                    <td className="px-4 py-2.5 text-center">
                      <span
                        className="block text-sm font-bold"
                        style={{
                          color:
                            fila.aprobado === true
                              ? '#16a34a'
                              : fila.aprobado === false
                                ? 'var(--red)'
                                : 'var(--jet)',
                        }}
                      >
                        {valorVisible ?? '—'}
                      </span>
                      {(provisional || fila.pendiente_recalculo) && (
                        <span className="block text-[10px] font-medium" style={{ color: '#b45309' }}>
                          {fila.pendiente_recalculo ? 'Sin guardar' : 'Provisional'}
                        </span>
                      )}
                    </td>

                    <td className="px-4 py-2.5 whitespace-nowrap">
                      {fila.aprobado === true && (
                        <span className="inline-flex items-center gap-1 text-xs font-bold" style={{ color: '#16a34a' }}>
                          <CheckCircle size={15} aria-hidden="true" /> Aprobado
                        </span>
                      )}
                      {fila.aprobado === false && (
                        <span className="inline-flex items-center gap-1 text-xs font-bold" style={{ color: 'var(--red)' }}>
                          <XCircle size={15} aria-hidden="true" /> Reprobado
                        </span>
                      )}
                      {(fila.aprobado === null || fila.aprobado === undefined) && (
                        <span className="text-xs" style={{ color: 'var(--ash)' }}>
                          {etiquetaEstadoCalificacion(fila.estado)}
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </TablaScroll>
    </div>
  );
}
