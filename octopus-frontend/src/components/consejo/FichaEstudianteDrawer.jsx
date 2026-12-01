import { useEffect, useState } from 'react';
import { AlertTriangle, BookOpen, Calculator, CalendarCheck, History, Loader2 } from 'lucide-react';
import { Modal } from '../ui/Modal';
import { TablaScroll } from '../ui/TablaScroll';
import {
  obtenerFichaEstudianteConsejo,
  simularAjustesEstudiante,
} from '../../services/consejoEvaluacionService';

export default function FichaEstudianteDrawer({ open, onClose, councilId, estudiante }) {
  const [ficha, setFicha] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [objetivo, setObjetivo] = useState('');
  const [simulando, setSimulando] = useState(false);
  const [simulacion, setSimulacion] = useState(null);

  useEffect(() => {
    if (!open || !councilId || !estudiante?.id) return;
    let cancelado = false;
    const cargar = async () => {
      setLoading(true);
      setError('');
      setSimulacion(null);
      setObjetivo('');
      try {
        const { data } = await obtenerFichaEstudianteConsejo(councilId, estudiante.id);
        if (!cancelado) setFicha(data);
      } catch (err) {
        if (!cancelado) {
          setError(err?.response?.data?.error || 'No se pudo cargar la ficha académica.');
        }
      } finally {
        if (!cancelado) setLoading(false);
      }
    };
    cargar();
    return () => {
      cancelado = true;
    };
  }, [open, councilId, estudiante?.id]);

  const handleSimular = async (e) => {
    e.preventDefault();
    if (!objetivo || !councilId || !estudiante?.id) return;
    setSimulando(true);
    try {
      const { data } = await simularAjustesEstudiante(councilId, estudiante.id, objetivo);
      setSimulacion(data);
    } catch (err) {
      setSimulacion({
        estado: 'error',
        mensaje: err?.response?.data?.error || 'No se pudo ejecutar la simulación.',
        alternativas: [],
      });
    } finally {
      setSimulando(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      titulo={estudiante ? `Ficha académica — ${estudiante.alumno_nombre}` : 'Ficha académica'}
      size="lg"
      footer={(
        <div className="flex justify-end w-full">
          <button
            type="button"
            onClick={onClose}
            className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium min-h-[44px]"
            style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
          >
            Cerrar ficha
          </button>
        </div>
      )}
    >
      {loading && (
        <div className="py-10 flex items-center justify-center gap-2 text-sm" style={{ color: 'var(--ash)' }}>
          <Loader2 size={18} className="animate-spin" />
          Cargando historial académico...
        </div>
      )}

      {error && (
        <div role="alert" className="p-3 rounded-lg text-sm flex items-center gap-2" style={{ background: 'var(--red-light)', color: 'var(--red)' }}>
          <AlertTriangle size={16} />
          {error}
        </div>
      )}

      {!loading && !error && ficha && (
        <div className="space-y-5">
          {/* Resumen KPI */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="p-3 rounded-xl" style={{ background: 'var(--bg)' }}>
              <p className="text-xs uppercase tracking-wider" style={{ color: 'var(--ash)' }}>Promedio original / ajustado</p>
              <p className="text-lg font-semibold mt-1 tabular-nums" style={{ color: 'var(--jet)' }}>
                {ficha.promedio_original ?? '—'} → {ficha.promedio_ajustado ?? '—'}
              </p>
            </div>
            <div className="p-3 rounded-xl" style={{ background: 'var(--bg)' }}>
              <p className="text-xs uppercase tracking-wider flex items-center gap-1" style={{ color: 'var(--ash)' }}>
                <CalendarCheck size={13} /> Asistencia lapso
              </p>
              <p className="text-lg font-semibold mt-1 tabular-nums" style={{ color: 'var(--jet)' }}>
                {ficha.asistencia_lapso_porcentaje != null ? `${ficha.asistencia_lapso_porcentaje}%` : 'Sin registro'}
              </p>
            </div>
            <div className="p-3 rounded-xl" style={{ background: 'var(--bg)' }}>
              <p className="text-xs uppercase tracking-wider flex items-center gap-1" style={{ color: 'var(--ash)' }}>
                <BookOpen size={13} /> Materias reprobadas
              </p>
              <p
                className="text-lg font-semibold mt-1 tabular-nums"
                style={{ color: ficha.materias_reprobadas.length > 0 ? 'var(--red)' : 'var(--green)' }}
              >
                {ficha.materias_reprobadas.length}
              </p>
            </div>
          </div>

          {/* Materias reprobadas */}
          {ficha.materias_reprobadas.length > 0 && (
            <div>
              <h4 className="text-sm font-semibold mb-2" style={{ color: 'var(--jet)' }}>
                Materias bajo el umbral aprobatorio
              </h4>
              <div className="flex flex-wrap gap-2">
                {ficha.materias_reprobadas.map((m) => (
                  <span
                    key={m.materia_id}
                    className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium tabular-nums"
                    style={{ background: 'var(--red-light)', color: 'var(--red)' }}
                  >
                    {m.materia_nombre}: {m.nota_original} → {m.nota_ajustada}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Evolución entre lapsos */}
          {ficha.historial_academico?.por_lapso?.length > 0 && (
            <div>
              <h4 className="text-sm font-semibold mb-2 flex items-center gap-1.5" style={{ color: 'var(--jet)' }}>
                <History size={15} /> Comparación entre lapsos
              </h4>
              <TablaScroll>
                <table className="w-full min-w-[420px] text-sm text-left border-collapse">
                  <thead>
                    <tr style={{ borderBottom: '0.5px solid var(--border-md)', color: 'var(--ash)' }}>
                      <th className="py-2 pr-4 font-medium">Lapso</th>
                      <th className="py-2 pr-4 font-medium text-right">Promedio general</th>
                      <th className="py-2 font-medium text-right">Materias evaluadas</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ficha.historial_academico.por_lapso.map((l) => (
                      <tr key={l.lapso_id} style={{ borderBottom: '0.5px solid var(--border)' }}>
                        <td className="py-2 pr-4 font-medium" style={{ color: 'var(--jet)' }}>{l.lapso}</td>
                        <td className="py-2 pr-4 text-right tabular-nums">
                          {l.promedio_general != null ? Number(l.promedio_general).toFixed(2) : '—'}
                        </td>
                        <td className="py-2 text-right tabular-nums">{l.por_materia?.length ?? 0}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </TablaScroll>
            </div>
          )}

          {/* Simulador determinista de ajustes (F4 — sin escritura en definitivas) */}
          <div className="p-4 rounded-xl space-y-3" style={{ background: 'var(--bg)', border: '0.5px solid var(--border-md)' }}>
            <h4 className="text-sm font-semibold flex items-center gap-1.5" style={{ color: 'var(--jet)' }}>
              <Calculator size={15} /> Simulador de objetivo académico (informativo)
            </h4>
            <form onSubmit={handleSimular} className="flex flex-col sm:flex-row gap-2">
              <input
                type="number"
                step="0.1"
                aria-label="Promedio objetivo a simular"
                placeholder="Promedio objetivo (ej. 10.00)"
                value={objetivo}
                onChange={(e) => setObjetivo(e.target.value)}
                className="flex-1 px-3 py-2 rounded-lg text-sm bg-white outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40 min-h-[42px]"
                style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
                required
              />
              <button
                type="submit"
                disabled={simulando || !objetivo}
                className="w-full sm:w-auto px-4 py-2 rounded-lg text-sm font-medium text-white min-h-[42px] disabled:opacity-50"
                style={{ background: 'var(--pb)' }}
              >
                {simulando ? 'Calculando...' : 'Simular alternativas'}
              </button>
            </form>

            {simulacion && (
              <div className="space-y-2 text-xs">
                <p
                  className="font-medium"
                  style={{
                    color: simulacion.estado === 'factible' || simulacion.estado === 'objetivo_ya_alcanzado'
                      ? 'var(--green)'
                      : 'var(--red)',
                  }}
                >
                  {simulacion.mensaje}
                </p>
                {simulacion.alternativas?.length > 0 && (
                  <div className="space-y-1.5">
                    {simulacion.alternativas.slice(0, 5).map((alt) => (
                      <div key={alt.ranking} className="p-2.5 rounded-lg bg-white" style={{ border: '0.5px solid var(--border)' }}>
                        <div className="flex flex-wrap items-center justify-between gap-1 font-semibold" style={{ color: 'var(--jet)' }}>
                          <span>Opción #{alt.ranking} · +{alt.total_puntos_ajustados} pts ({alt.cantidad_materias_modificadas} mat.)</span>
                          <span className="tabular-nums">Prom: {alt.promedio_original} → {alt.promedio_simulado}</span>
                        </div>
                        <div className="mt-1 flex flex-wrap gap-1.5">
                          {alt.ajustes.map((a) => (
                            <span
                              key={a.materia_id}
                              className="px-2 py-0.5 rounded-full tabular-nums"
                              style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)' }}
                            >
                              {a.materia_nombre}: {a.nota_original} → {a.nota_simulada} (+{a.ajuste})
                            </span>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
                {simulacion.aviso && (
                  <p className="italic" style={{ color: 'var(--ash)' }}>{simulacion.aviso}</p>
                )}
              </div>
            )}
          </div>

          {/* Propuestas del consejo */}
          <div>
            <h4 className="text-sm font-semibold mb-2" style={{ color: 'var(--jet)' }}>
              Modificaciones y propuestas en este consejo ({ficha.propuestas?.length || 0})
            </h4>
            {!ficha.propuestas?.length ? (
              <p className="text-xs" style={{ color: 'var(--ash)' }}>
                Sin propuestas registradas para este estudiante.
              </p>
            ) : (
              <div className="space-y-2">
                {ficha.propuestas.map((p) => (
                  <div
                    key={p.id}
                    className="p-3 rounded-lg text-xs flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2"
                    style={{ border: '0.5px solid var(--border-md)', background: '#fff' }}
                  >
                    <div>
                      <span className="font-semibold" style={{ color: 'var(--jet)' }}>{p.materia_nombre}</span>:{' '}
                      <span className="tabular-nums">{p.nota_original} → {p.nota_propuesta} ({p.diferencia})</span>
                      {p.fundamento_academico && (
                        <p className="mt-0.5" style={{ color: 'var(--jet-mid)' }}>{p.fundamento_academico}</p>
                      )}
                    </div>
                    <span className="px-2 py-0.5 rounded-full font-medium capitalize self-start sm:self-center" style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)' }}>
                      {p.estado}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </Modal>
  );
}
