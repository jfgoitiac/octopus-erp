import { useEffect, useMemo, useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  BookOpen,
  Eye,
  EyeOff,
  GripVertical,
  Loader2,
  RotateCcw,
  Save,
} from 'lucide-react';
import { Card } from '../ui/Card';

const separarMaterias = (materias = []) => {
  const ordenadas = [...materias].sort(
    (a, b) => (a.orden ?? 0) - (b.orden ?? 0) || (a.nombre || '').localeCompare(b.nombre || ''),
  );
  return {
    visibles: ordenadas.filter((m) => m.visible !== false),
    ocultas: ordenadas.filter((m) => m.visible === false),
  };
};

function SkeletonOrdenMaterias() {
  return (
    <div
      className="grid grid-cols-1 lg:grid-cols-2 gap-4"
      aria-busy="true"
      aria-label="Cargando orden de materias"
    >
      {[0, 1].map((panel) => (
        <Card key={panel}>
          <div className="animate-pulse space-y-3">
            <div className="h-5 w-40 rounded" style={{ background: 'var(--border-md)' }} />
            {[0, 1, 2, 3].map((fila) => (
              <div key={fila} className="h-16 rounded-xl" style={{ background: 'var(--border)' }} />
            ))}
          </div>
        </Card>
      ))}
    </div>
  );
}

export function OrdenadorMateriasPanel({
  materias = [],
  gradoNombre = '',
  gradoId,
  loading,
  saving,
  onGuardar,
}) {
  const [visibles, setVisibles] = useState([]);
  const [ocultas, setOcultas] = useState([]);
  const [dragInfo, setDragInfo] = useState(null);
  const [dropTarget, setDropTarget] = useState(null);

  useEffect(() => {
    const { visibles: vis, ocultas: ocu } = separarMaterias(materias);
    setVisibles(vis);
    setOcultas(ocu);
  }, [materias]);

  const hayCambios = useMemo(() => {
    const inicial = separarMaterias(materias);
    if (inicial.visibles.length !== visibles.length || inicial.ocultas.length !== ocultas.length) {
      return true;
    }
    const cambioVis = inicial.visibles.some((m, i) => m.materia_id !== visibles[i]?.materia_id);
    const cambioOcu = inicial.ocultas.some((m, i) => m.materia_id !== ocultas[i]?.materia_id);
    return cambioVis || cambioOcu;
  }, [materias, visibles, ocultas]);

  const handleRestablecer = () => {
    const { visibles: vis, ocultas: ocu } = separarMaterias(materias);
    setVisibles(vis);
    setOcultas(ocu);
  };

  if (loading) {
    return <SkeletonOrdenMaterias />;
  }

  if (!gradoId) {
    return (
      <Card>
        <div className="py-12 text-center" style={{ color: 'var(--ash)' }}>
          <BookOpen size={36} className="mx-auto mb-3 opacity-35" />
          <p className="text-sm">Selecciona un período y un grado-sección para ordenar sus materias.</p>
        </div>
      </Card>
    );
  }

  if (visibles.length === 0 && ocultas.length === 0) {
    return (
      <Card>
        <div className="py-12 text-center" style={{ color: 'var(--ash)' }}>
          <BookOpen size={36} className="mx-auto mb-3 opacity-35" />
          <p className="text-sm">No hay materias activas registradas para {gradoNombre || 'esta sección'}.</p>
        </div>
      </Card>
    );
  }

  const moverEnVisibles = (indice, delta) => {
    const destino = indice + delta;
    if (destino < 0 || destino >= visibles.length) return;
    setVisibles((prev) => {
      const copia = [...prev];
      const [movida] = copia.splice(indice, 1);
      copia.splice(destino, 0, movida);
      return copia;
    });
  };

  const ocultarMateria = (materiaId) => {
    const objetivo = visibles.find((m) => m.materia_id === materiaId);
    if (!objetivo) return;
    setVisibles((prev) => prev.filter((m) => m.materia_id !== materiaId));
    setOcultas((prev) => [...prev, { ...objetivo, visible: false }]);
  };

  const mostrarMateria = (materiaId) => {
    const objetivo = ocultas.find((m) => m.materia_id === materiaId);
    if (!objetivo) return;
    setOcultas((prev) => prev.filter((m) => m.materia_id !== materiaId));
    setVisibles((prev) => [...prev, { ...objetivo, visible: true }]);
  };

  const handleDragStart = (e, lista, indice, materiaId) => {
    setDragInfo({ lista, indice, materiaId });
    e.dataTransfer.effectAllowed = 'move';
    try {
      e.dataTransfer.setData('text/plain', String(materiaId));
    } catch {
      // Algunos entornos de test no implementan setData
    }
  };

  const handleDragOverItem = (e, lista, indice) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
    setDropTarget({ lista, indice });
  };

  const handleDragOverLista = (e, lista) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
    setDropTarget({ lista, indice: null });
  };

  const aplicarDrop = (destinoLista, destinoIndice) => {
    if (!dragInfo) return;
    const { lista: origenLista, indice: origenIndice } = dragInfo;
    setDragInfo(null);
    setDropTarget(null);

    if (origenLista === destinoLista) {
      if (destinoIndice === null || origenIndice === destinoIndice) return;
      const actualizar = destinoLista === 'visibles' ? setVisibles : setOcultas;
      actualizar((prev) => {
        const copia = [...prev];
        const [movida] = copia.splice(origenIndice, 1);
        copia.splice(destinoIndice, 0, movida);
        return copia;
      });
      return;
    }

    if (origenLista === 'visibles' && destinoLista === 'ocultas') {
      const movida = visibles[origenIndice];
      if (!movida) return;
      setVisibles((prev) => prev.filter((_, i) => i !== origenIndice));
      setOcultas((prev) => {
        const copia = [...prev];
        const insertAt = destinoIndice === null ? copia.length : destinoIndice;
        copia.splice(insertAt, 0, { ...movida, visible: false });
        return copia;
      });
      return;
    }

    if (origenLista === 'ocultas' && destinoLista === 'visibles') {
      const movida = ocultas[origenIndice];
      if (!movida) return;
      setOcultas((prev) => prev.filter((_, i) => i !== origenIndice));
      setVisibles((prev) => {
        const copia = [...prev];
        const insertAt = destinoIndice === null ? copia.length : destinoIndice;
        copia.splice(insertAt, 0, { ...movida, visible: true });
        return copia;
      });
    }
  };

  const handleKeyDownVisible = (e, indice) => {
    if (e.key === 'ArrowUp') {
      e.preventDefault();
      moverEnVisibles(indice, -1);
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      moverEnVisibles(indice, 1);
    }
  };

  const handleGuardarOrden = () => {
    const payload = [
      ...visibles.map((m, idx) => ({
        materia_id: m.materia_id,
        orden: idx + 1,
        visible: true,
      })),
      ...ocultas.map((m, idx) => ({
        materia_id: m.materia_id,
        orden: visibles.length + idx + 1,
        visible: false,
      })),
    ];
    onGuardar(payload);
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Panel Visibles */}
        <Card
          titulo={`Visibles en el boletín (${visibles.length})`}
          subtitulo="Arrastra o usa Subir / Bajar (o teclas ↑ / ↓) para definir el orden de impresión."
        >
          <ul
            aria-label="Materias visibles en el boletín"
            onDragOver={(e) => handleDragOverLista(e, 'visibles')}
            onDrop={(e) => {
              e.preventDefault();
              aplicarDrop('visibles', null);
            }}
            className={`space-y-2 min-h-[120px] rounded-xl transition-all ${
              dropTarget?.lista === 'visibles' ? 'ring-2 ring-[var(--pb)]/50 p-1.5 bg-[var(--pb-light)]/30' : ''
            }`}
          >
            {visibles.length === 0 ? (
              <li
                className="p-6 rounded-xl text-center text-xs border border-dashed"
                style={{ borderColor: 'var(--border-md)', color: 'var(--ash)' }}
              >
                No hay materias visibles. Arrastra o muestra una materia desde el panel de ocultas.
              </li>
            ) : (
              visibles.map((m, idx) => {
                const esDestino = dropTarget?.lista === 'visibles' && dropTarget?.indice === idx;
                const esArrastrado = dragInfo?.lista === 'visibles' && dragInfo?.materiaId === m.materia_id;
                return (
                  <li
                    key={m.materia_id}
                    draggable
                    tabIndex={0}
                    aria-label={`${idx + 1}. ${m.nombre}. Usa las flechas arriba o abajo para reordenar.`}
                    onKeyDown={(e) => handleKeyDownVisible(e, idx)}
                    onDragStart={(e) => handleDragStart(e, 'visibles', idx, m.materia_id)}
                    onDragOver={(e) => handleDragOverItem(e, 'visibles', idx)}
                    onDrop={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      aplicarDrop('visibles', idx);
                    }}
                    onDragEnd={() => {
                      setDragInfo(null);
                      setDropTarget(null);
                    }}
                    className={`flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 p-3 rounded-xl transition-all outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/50 ${
                      esArrastrado ? 'opacity-50' : ''
                    }`}
                    style={{
                      background: esDestino ? 'var(--pb-light)' : 'var(--bg)',
                      border: `1px solid ${esDestino ? 'var(--pb)' : 'var(--border)'}`,
                    }}
                  >
                    <div className="flex items-start gap-2.5 min-w-0 flex-1">
                      <span
                        className="mt-0.5 cursor-grab shrink-0"
                        style={{ color: 'var(--ash)' }}
                        aria-hidden="true"
                      >
                        <GripVertical size={16} />
                      </span>
                      <span
                        className="inline-flex items-center justify-center w-6 h-6 rounded-full text-xs font-semibold shrink-0"
                        style={{ background: 'var(--pb-light)', color: 'var(--pb)' }}
                      >
                        {idx + 1}
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-medium truncate" style={{ color: 'var(--jet)' }}>
                          {m.nombre}
                        </p>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5">
                          <span
                            className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium"
                            style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--jet-mid)' }}
                          >
                            {m.tipo_evaluacion === 'literal' ? 'Literal' : 'Numérica'}
                          </span>
                          <span
                            className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium"
                            title="Definido en la configuración de la materia (solo lectura)"
                            style={{
                              background: m.cuenta_para_promedio ? '#dcfce7' : 'var(--ash-light)',
                              color: m.cuenta_para_promedio ? '#166534' : 'var(--ash)',
                            }}
                          >
                            {m.cuenta_para_promedio ? 'Cuenta para promedio' : 'No promedia'}
                          </span>
                          {m.docente_nombre && (
                            <span className="text-[11px] truncate" style={{ color: 'var(--ash)' }}>
                              {m.docente_nombre}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0 self-end sm:self-center">
                      <button
                        type="button"
                        onClick={() => moverEnVisibles(idx, -1)}
                        disabled={idx === 0 || saving}
                        aria-label={`Subir ${m.nombre}`}
                        title="Subir"
                        className="inline-flex items-center justify-center min-w-[40px] min-h-[40px] rounded-lg transition-colors disabled:opacity-35 hover:enabled:bg-[var(--ash-light)] focus-visible:outline focus-visible:outline-2"
                        style={{ border: '1px solid var(--border)', color: 'var(--jet)' }}
                      >
                        <ArrowUp size={15} />
                      </button>
                      <button
                        type="button"
                        onClick={() => moverEnVisibles(idx, 1)}
                        disabled={idx === visibles.length - 1 || saving}
                        aria-label={`Bajar ${m.nombre}`}
                        title="Bajar"
                        className="inline-flex items-center justify-center min-w-[40px] min-h-[40px] rounded-lg transition-colors disabled:opacity-35 hover:enabled:bg-[var(--ash-light)] focus-visible:outline focus-visible:outline-2"
                        style={{ border: '1px solid var(--border)', color: 'var(--jet)' }}
                      >
                        <ArrowDown size={15} />
                      </button>
                      <button
                        type="button"
                        onClick={() => ocultarMateria(m.materia_id)}
                        disabled={saving}
                        aria-label={`Ocultar ${m.nombre} del boletín`}
                        title="Ocultar del boletín"
                        className="inline-flex items-center justify-center min-w-[40px] min-h-[40px] rounded-lg transition-colors disabled:opacity-35 hover:enabled:bg-[var(--red-light)] focus-visible:outline focus-visible:outline-2"
                        style={{ border: '1px solid var(--border)', color: 'var(--ash)' }}
                      >
                        <EyeOff size={15} />
                      </button>
                    </div>
                  </li>
                );
              })
            )}
          </ul>
        </Card>

        {/* Panel Ocultas */}
        <Card
          titulo={`Ocultas del boletín (${ocultas.length})`}
          subtitulo="No aparecerán en la tabla impresa del boletín de esta sección."
        >
          <ul
            aria-label="Materias ocultas del boletín"
            onDragOver={(e) => handleDragOverLista(e, 'ocultas')}
            onDrop={(e) => {
              e.preventDefault();
              aplicarDrop('ocultas', null);
            }}
            className={`space-y-2 min-h-[120px] rounded-xl transition-all ${
              dropTarget?.lista === 'ocultas' ? 'ring-2 ring-[var(--pb)]/50 p-1.5 bg-[var(--pb-light)]/30' : ''
            }`}
          >
            {ocultas.length === 0 ? (
              <li
                className="p-6 rounded-xl text-center text-xs border border-dashed"
                style={{ borderColor: 'var(--border-md)', color: 'var(--ash)' }}
              >
                Todas las materias están visibles en el boletín.
              </li>
            ) : (
              ocultas.map((m, idx) => {
                const esDestino = dropTarget?.lista === 'ocultas' && dropTarget?.indice === idx;
                const esArrastrado = dragInfo?.lista === 'ocultas' && dragInfo?.materiaId === m.materia_id;
                return (
                  <li
                    key={m.materia_id}
                    draggable
                    tabIndex={0}
                    aria-label={`${m.nombre} (oculta del boletín).`}
                    onDragStart={(e) => handleDragStart(e, 'ocultas', idx, m.materia_id)}
                    onDragOver={(e) => handleDragOverItem(e, 'ocultas', idx)}
                    onDrop={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      aplicarDrop('ocultas', idx);
                    }}
                    onDragEnd={() => {
                      setDragInfo(null);
                      setDropTarget(null);
                    }}
                    className={`flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 p-3 rounded-xl transition-all outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/50 ${
                      esArrastrado ? 'opacity-50' : ''
                    }`}
                    style={{
                      background: esDestino ? 'var(--pb-light)' : 'var(--bg)',
                      border: `1px solid ${esDestino ? 'var(--pb)' : 'var(--border)'}`,
                      opacity: esArrastrado ? undefined : 0.9,
                    }}
                  >
                    <div className="flex items-start gap-2.5 min-w-0 flex-1">
                      <span
                        className="mt-0.5 cursor-grab shrink-0"
                        style={{ color: 'var(--ash)' }}
                        aria-hidden="true"
                      >
                        <GripVertical size={16} />
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-medium truncate" style={{ color: 'var(--jet-mid)' }}>
                          {m.nombre}
                        </p>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5">
                          <span
                            className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium"
                            style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--ash)' }}
                          >
                            {m.tipo_evaluacion === 'literal' ? 'Literal' : 'Numérica'}
                          </span>
                          <span
                            className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium"
                            style={{
                              background: m.cuenta_para_promedio ? '#dcfce7' : 'var(--ash-light)',
                              color: m.cuenta_para_promedio ? '#166534' : 'var(--ash)',
                            }}
                          >
                            {m.cuenta_para_promedio ? 'Cuenta para promedio' : 'No promedia'}
                          </span>
                        </div>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => mostrarMateria(m.materia_id)}
                      disabled={saving}
                      aria-label={`Mostrar ${m.nombre} en el boletín`}
                      className="inline-flex items-center justify-center gap-1.5 px-3 min-w-[40px] min-h-[40px] rounded-lg text-xs font-medium shrink-0 self-end sm:self-center transition-colors disabled:opacity-40 hover:enabled:bg-[var(--pb-light)]"
                      style={{ border: '1px solid var(--border-md)', color: 'var(--pb)' }}
                    >
                      <Eye size={14} />
                      Mostrar
                    </button>
                  </li>
                );
              })
            )}
          </ul>
        </Card>
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap items-center gap-2">
          {hayCambios && (
            <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-50 text-amber-800 border border-amber-200">
              Cambios sin guardar
            </span>
          )}
          <p className="text-xs" style={{ color: 'var(--ash)' }}>
            El indicador de promedio se lee desde la configuración de cada materia y no se modifica aquí.
          </p>
        </div>
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
          {hayCambios && (
            <button
              type="button"
              onClick={handleRestablecer}
              disabled={saving}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-4 py-2.5 min-h-[44px] rounded-lg text-sm font-medium transition-colors disabled:opacity-50"
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--border-md)',
                color: 'var(--jet)',
              }}
            >
              <RotateCcw size={15} aria-hidden="true" />
              Restablecer
            </button>
          )}
          <button
            type="button"
            onClick={handleGuardarOrden}
            disabled={saving || !gradoId || materias.length === 0}
            className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-5 py-2.5 min-h-[44px] rounded-lg text-sm font-medium text-white transition-all disabled:opacity-50 outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
            style={{ background: 'var(--pb)' }}
          >
            {saving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
            {saving ? 'Guardando...' : 'Guardar orden'}
          </button>
        </div>
      </div>
    </div>
  );
}

export default OrdenadorMateriasPanel;
