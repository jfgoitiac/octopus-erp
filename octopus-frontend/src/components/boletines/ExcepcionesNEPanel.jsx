import { useMemo, useState } from 'react';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import {
  AlertCircle,
  CheckCircle2,
  Loader2,
  Plus,
  ShieldAlert,
  Trash2,
} from 'lucide-react';
import { Card } from '../ui/Card';
import { Modal } from '../ui/Modal';
import { TablaScroll } from '../ui/TablaScroll';
import { ModalExcepcionNE } from './ModalExcepcionNE';
import { INPUT_STYLE } from '../../constants/styles';
import { detalleCalificacionFaltante } from '../../utils/calificaciones';

const formatearFecha = (valor) => {
  if (!valor) return '';
  try {
    const fecha = new Date(valor);
    if (Number.isNaN(fecha.getTime())) return '';
    return format(fecha, "d 'de' MMM yyyy, h:mm a", { locale: es });
  } catch {
    return '';
  }
};

function SkeletonExcepcionesNE() {
  return (
    <div className="space-y-4 animate-pulse" aria-busy="true" aria-label="Cargando excepciones N/E y checklist">
      <Card>
        <div className="grid grid-cols-2 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="h-20 rounded-xl" style={{ background: 'var(--border)' }} />
          ))}
        </div>
      </Card>
      <Card>
        <div className="h-5 w-48 rounded mb-3" style={{ background: 'var(--border-md)' }} />
        <div className="h-28 w-full rounded-xl" style={{ background: 'var(--border)' }} />
      </Card>
    </div>
  );
}

export function ExcepcionesNEPanel({
  periodoId,
  gradoId,
  gradoNombre = '',
  lapsoId,
  lapsoNombre = '',
  checklist = null,
  excepciones = [],
  materias = [],
  loading = false,
  saving = false,
  onCrearExcepcion,
  onRevocarExcepcion,
}) {
  const [modalNuevaOpen, setModalNuevaOpen] = useState(false);
  const [prefill, setPrefill] = useState(null);

  const [revocarTarget, setRevocarTarget] = useState(null);
  const [motivoRevocacion, setMotivoRevocacion] = useState('');

  const notasFaltantes = useMemo(
    () => checklist?.notas?.faltantes || [],
    [checklist],
  );

  const excepcionesActivas = useMemo(
    () => (excepciones || []).filter((e) => e.activa !== false),
    [excepciones],
  );

  // Construir catálogo combinado de materias y alumnos disponibles para el modal
  const materiasCatalogo = useMemo(() => {
    const mapa = new Map();
    (materias || []).forEach((m) => {
      const id = m.materia_id ?? m.id;
      if (id != null) mapa.set(String(id), { id, nombre: m.nombre || m.materia_nombre });
    });
    notasFaltantes.forEach((f) => {
      if (f.materia_id != null && !mapa.has(String(f.materia_id))) {
        mapa.set(String(f.materia_id), { id: f.materia_id, nombre: f.materia_nombre });
      }
    });
    return Array.from(mapa.values());
  }, [materias, notasFaltantes]);

  const alumnosCatalogo = useMemo(() => {
    const mapa = new Map();
    notasFaltantes.forEach((f) => {
      if (f.alumno_id != null && !mapa.has(String(f.alumno_id))) {
        mapa.set(String(f.alumno_id), { id: f.alumno_id, nombre: f.alumno_nombre });
      }
    });
    (checklist?.observaciones?.faltantes || []).forEach((f) => {
      if (f.alumno_id != null && !mapa.has(String(f.alumno_id))) {
        mapa.set(String(f.alumno_id), { id: f.alumno_id, nombre: f.alumno_nombre });
      }
    });
    excepcionesActivas.forEach((e) => {
      if (e.alumno_id != null && !mapa.has(String(e.alumno_id))) {
        mapa.set(String(e.alumno_id), { id: e.alumno_id, nombre: e.alumno_nombre });
      }
    });
    return Array.from(mapa.values());
  }, [notasFaltantes, checklist, excepcionesActivas]);

  if (loading) {
    return <SkeletonExcepcionesNE />;
  }

  if (!gradoId || !lapsoId) {
    return (
      <Card>
        <div className="py-12 text-center" style={{ color: 'var(--ash)' }}>
          <ShieldAlert size={36} className="mx-auto mb-3 opacity-35" aria-hidden="true" />
          <p className="text-sm">
            Selecciona un período, un grado-sección y un lapso para gestionar las excepciones N/E y revisar el checklist.
          </p>
        </div>
      </Card>
    );
  }

  const notas = checklist?.notas || {
    total_requeridas: 0,
    completas: 0,
    con_excepcion_ne: 0,
    faltantes_count: 0,
  };
  const obs = checklist?.observaciones || {
    total_estudiantes: 0,
    listas: 0,
    en_borrador: 0,
    faltantes_count: 0,
  };
  const listoParaBoletin = Boolean(checklist?.listo_para_boletin);

  const abrirModalNuevo = () => {
    setPrefill(null);
    setModalNuevaOpen(true);
  };

  const abrirModalDesdeFaltante = (faltante) => {
    setPrefill({
      materia_id: faltante.materia_id,
      materia_nombre: faltante.materia_nombre,
      alumno_id: faltante.alumno_id,
      alumno_nombre: faltante.alumno_nombre,
    });
    setModalNuevaOpen(true);
  };

  const handleConfirmarRevocacion = async () => {
    if (!revocarTarget) return;
    const ok = await onRevocarExcepcion(revocarTarget.id, motivoRevocacion.trim());
    if (ok) {
      setRevocarTarget(null);
      setMotivoRevocacion('');
    }
  };

  return (
    <div className="space-y-5">
      {/* Resumen del checklist */}
      <Card
        titulo={`Checklist y Excepciones N/E${gradoNombre ? ` — ${gradoNombre}` : ''}`}
        subtitulo={lapsoNombre ? `Lapso seleccionado: ${lapsoNombre}` : undefined}
      >
        <div className="space-y-4">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <span
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold self-start ${
                listoParaBoletin
                  ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                  : 'bg-amber-50 text-amber-800 border border-amber-200'
              }`}
            >
              {listoParaBoletin ? (
                <CheckCircle2 size={14} aria-hidden="true" />
              ) : (
                <AlertCircle size={14} aria-hidden="true" />
              )}
              {listoParaBoletin ? 'Listo para boletín' : 'Con pendientes por completar'}
            </span>

            <button
              type="button"
              onClick={abrirModalNuevo}
              disabled={saving}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2.5 min-h-[44px] rounded-lg text-sm font-semibold text-white disabled:opacity-60"
              style={{ background: 'var(--pb)' }}
            >
              <Plus size={16} aria-hidden="true" />
              Nueva excepción N/E
            </button>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="p-3.5 rounded-xl border" style={{ borderColor: 'var(--border)', background: 'var(--surface)' }}>
              <p className="text-xs" style={{ color: 'var(--ash)' }}>Notas completas</p>
              <p className="text-lg font-bold mt-0.5" style={{ color: 'var(--jet)' }}>
                {notas.completas} / {notas.total_requeridas}
              </p>
            </div>
            <div className="p-3.5 rounded-xl border border-amber-200 bg-amber-50/50">
              <p className="text-xs text-amber-800">Faltantes de notas</p>
              <p className="text-lg font-bold mt-0.5 text-amber-700">{notas.faltantes_count}</p>
            </div>
            <div className="p-3.5 rounded-xl border border-sky-200 bg-sky-50/50">
              <p className="text-xs text-sky-800">Excepciones N/E activas</p>
              <p className="text-lg font-bold mt-0.5 text-sky-700">
                {checklist?.excepciones_ne_activas ?? checklist?.excepciones_activas_count ?? excepcionesActivas.length}
              </p>
            </div>
            <div className="p-3.5 rounded-xl border border-emerald-200 bg-emerald-50/50">
              <p className="text-xs text-emerald-800">Observaciones listas</p>
              <p className="text-lg font-bold mt-0.5 text-emerald-700">
                {obs.listas} / {obs.total_estudiantes}
              </p>
              <p className="text-[11px] text-emerald-800/80 mt-0.5">
                {obs.en_borrador} borrador · {obs.faltantes_count} faltantes
              </p>
            </div>
          </div>
        </div>
      </Card>

      {/* Lista de notas faltantes */}
      <Card
        titulo="Notas faltantes en la sección"
        subtitulo="Puedes autorizar una excepción N/E directamente sobre cualquier calificación faltante justificada."
      >
        {notasFaltantes.length === 0 ? (
          <div className="py-8 text-center space-y-2">
            <CheckCircle2 size={28} className="mx-auto text-emerald-600" aria-hidden="true" />
            <p className="text-sm font-medium" style={{ color: 'var(--jet)' }}>
              No hay notas faltantes para esta sección y lapso.
            </p>
          </div>
        ) : (
          <TablaScroll>
            <table className="w-full min-w-[600px] text-left border-collapse text-sm">
              <thead>
                <tr className="border-b text-xs uppercase tracking-wider" style={{ borderColor: 'var(--border)', color: 'var(--ash)' }}>
                  <th className="py-2.5 pr-3 font-semibold">Estudiante</th>
                  <th className="py-2.5 px-3 font-semibold">Materia</th>
                  <th className="py-2.5 px-3 font-semibold">Estado</th>
                  <th className="py-2.5 pl-3 text-right font-semibold">Acción</th>
                </tr>
              </thead>
              <tbody className="divide-y" style={{ borderColor: 'var(--border)' }}>
                {notasFaltantes.map((item) => (
                  <tr key={`${item.alumno_id}-${item.materia_id}`}>
                    <td className="py-3 pr-3 font-medium" style={{ color: 'var(--jet)' }}>
                      {item.alumno_nombre}
                    </td>
                    <td className="py-3 px-3" style={{ color: 'var(--jet-mid)' }}>
                      {item.materia_nombre}
                    </td>
                    <td className="py-3 px-3">
                      <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-amber-50 text-amber-800 border border-amber-200">
                        {detalleCalificacionFaltante(item)}
                      </span>
                    </td>
                    <td className="py-3 pl-3 text-right">
                      <button
                        type="button"
                        onClick={() => abrirModalDesdeFaltante(item)}
                        disabled={saving}
                        className="inline-flex items-center justify-center gap-1.5 px-3 py-2 min-h-[40px] rounded-lg text-xs font-semibold text-white transition-colors disabled:opacity-60"
                        style={{ background: 'var(--pb)' }}
                      >
                        Autorizar N/E
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TablaScroll>
        )}
      </Card>

      {/* Lista de excepciones N/E activas */}
      <Card
        titulo="Excepciones N/E activas"
        subtitulo="Autorizaciones vigentes que excluyen la materia del cálculo del promedio sin asignar cero."
      >
        {excepcionesActivas.length === 0 ? (
          <div className="py-8 text-center text-sm" style={{ color: 'var(--ash)' }}>
            No hay excepciones N/E activas para esta sección y lapso.
          </div>
        ) : (
          <div className="space-y-3">
            {excepcionesActivas.map((exc) => {
              const esSeccion = exc.alcance === 'seccion' || !exc.alumno_id;
              const fechaAuth = formatearFecha(exc.autorizado_en);
              return (
                <div
                  key={exc.id}
                  className="p-4 rounded-xl border flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between"
                  style={{ borderColor: 'var(--border)', background: 'var(--surface)' }}
                >
                  <div className="space-y-1.5 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-sky-50 text-sky-700 border border-sky-200">
                        {esSeccion ? 'Toda la sección' : 'Estudiante'}
                      </span>
                      <span className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>
                        {exc.materia_nombre}
                      </span>
                      <span className="text-xs" style={{ color: 'var(--ash)' }}>
                        · {esSeccion ? 'Aplicada a toda la sección' : exc.alumno_nombre}
                      </span>
                    </div>
                    <p className="text-xs sm:text-sm" style={{ color: 'var(--jet-mid)' }}>
                      <strong>Motivo:</strong> {exc.motivo}
                    </p>
                    <p className="text-xs" style={{ color: 'var(--ash)' }}>
                      Autorizado por <strong>{exc.autorizado_por_nombre || 'Staff'}</strong>
                      {fechaAuth ? ` · ${fechaAuth}` : ''}
                    </p>
                  </div>

                  <button
                    type="button"
                    onClick={() => {
                      setRevocarTarget(exc);
                      setMotivoRevocacion('');
                    }}
                    disabled={saving}
                    className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3.5 py-2 min-h-[44px] rounded-lg text-xs sm:text-sm font-medium text-red-700 bg-red-50 border border-red-200 hover:bg-red-100 transition-colors shrink-0 disabled:opacity-60"
                  >
                    <Trash2 size={15} aria-hidden="true" />
                    Revocar
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </Card>

      {/* Modal para crear excepción N/E */}
      <ModalExcepcionNE
        open={modalNuevaOpen}
        onClose={() => setModalNuevaOpen(false)}
        onConfirmar={onCrearExcepcion}
        saving={saving}
        periodoId={periodoId}
        gradoId={gradoId}
        lapsoId={lapsoId}
        gradoNombre={gradoNombre}
        lapsoNombre={lapsoNombre}
        materias={materiasCatalogo}
        alumnos={alumnosCatalogo}
        prefill={prefill}
      />

      {/* Modal de confirmación para revocar */}
      <Modal
        open={Boolean(revocarTarget)}
        onClose={() => !saving && setRevocarTarget(null)}
        titulo="Confirmar revocación de excepción N/E"
        size="sm"
        footer={
          <>
            <button
              type="button"
              onClick={() => setRevocarTarget(null)}
              disabled={saving}
              className="w-full sm:w-auto px-4 py-2.5 min-h-[44px] rounded-lg text-sm font-medium"
              style={{ background: 'var(--surface)', border: '1px solid var(--border-md)', color: 'var(--jet)' }}
            >
              Cancelar
            </button>
            <button
              type="button"
              onClick={handleConfirmarRevocacion}
              disabled={saving}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2.5 min-h-[44px] rounded-lg text-sm font-semibold text-white bg-red-600 hover:bg-red-700 disabled:opacity-60"
            >
              {saving && <Loader2 size={16} className="animate-spin" aria-hidden="true" />}
              Confirmar revocación
            </button>
          </>
        }
      >
        {revocarTarget && (
          <div className="space-y-4">
            <p className="text-sm" style={{ color: 'var(--jet-mid)' }}>
              ¿Deseas revocar la excepción <strong>N/E</strong> de{' '}
              <strong style={{ color: 'var(--jet)' }}>{revocarTarget.materia_nombre}</strong> para{' '}
              <strong style={{ color: 'var(--jet)' }}>
                {revocarTarget.alumno_id ? revocarTarget.alumno_nombre : 'toda la sección'}
              </strong>
              ?
            </p>
            <div>
              <label
                htmlFor="motivo-revocacion-ne"
                className="mb-1.5 block text-xs font-medium"
                style={{ color: 'var(--jet-mid)' }}
              >
                Motivo de revocación (opcional)
              </label>
              <textarea
                id="motivo-revocacion-ne"
                rows={2}
                value={motivoRevocacion}
                onChange={(e) => setMotivoRevocacion(e.target.value)}
                disabled={saving}
                placeholder="Ej.: El docente ya cargó la calificación definitiva."
                className="w-full rounded-lg px-3 py-2 text-sm outline-none resize-y focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
                style={INPUT_STYLE}
              />
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
