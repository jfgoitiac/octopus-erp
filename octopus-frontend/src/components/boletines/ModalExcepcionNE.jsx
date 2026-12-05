import { useEffect, useMemo, useState } from 'react';
import { Info, Loader2, ShieldAlert } from 'lucide-react';
import { Modal } from '../ui/Modal';
import { INPUT_STYLE } from '../../constants/styles';

const toId = (valor) => {
  if (valor === null || valor === undefined || valor === '') return null;
  const num = Number(valor);
  return Number.isNaN(num) ? valor : num;
};

export function ModalExcepcionNE({
  open,
  onClose,
  onConfirmar,
  saving = false,
  periodoId,
  gradoId,
  lapsoId,
  gradoNombre = '',
  lapsoNombre = '',
  materias = [],
  alumnos = [],
  prefill = null,
}) {
  const [alcance, setAlcance] = useState('estudiante');
  const [materiaId, setMateriaId] = useState('');
  const [alumnoId, setAlumnoId] = useState('');
  const [motivo, setMotivo] = useState('');
  const [errorForm, setErrorForm] = useState('');

  useEffect(() => {
    if (!open) return;
    setErrorForm('');
    setMotivo('');
    if (prefill?.alumno_id) {
      setAlcance('estudiante');
      setAlumnoId(String(prefill.alumno_id));
    } else {
      setAlcance('estudiante');
      setAlumnoId('');
    }
    setMateriaId(prefill?.materia_id ? String(prefill.materia_id) : '');
  }, [open, prefill]);

  const listaMaterias = useMemo(() => {
    const mapa = new Map();
    materias.forEach((m) => {
      const id = m.materia_id ?? m.id;
      if (id !== undefined && id !== null) {
        mapa.set(String(id), { id: String(id), nombre: m.nombre || m.materia_nombre || `Materia #${id}` });
      }
    });
    if (prefill?.materia_id && !mapa.has(String(prefill.materia_id))) {
      mapa.set(String(prefill.materia_id), {
        id: String(prefill.materia_id),
        nombre: prefill.materia_nombre || `Materia #${prefill.materia_id}`,
      });
    }
    return Array.from(mapa.values());
  }, [materias, prefill]);

  const listaAlumnos = useMemo(() => {
    const mapa = new Map();
    alumnos.forEach((a) => {
      const id = a.alumno_id ?? a.id;
      if (id !== undefined && id !== null) {
        mapa.set(String(id), { id: String(id), nombre: a.alumno_nombre || a.nombre || `Estudiante #${id}` });
      }
    });
    if (prefill?.alumno_id && !mapa.has(String(prefill.alumno_id))) {
      mapa.set(String(prefill.alumno_id), {
        id: String(prefill.alumno_id),
        nombre: prefill.alumno_nombre || `Estudiante #${prefill.alumno_id}`,
      });
    }
    return Array.from(mapa.values());
  }, [alumnos, prefill]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!materiaId) {
      setErrorForm('Debes seleccionar una materia.');
      return;
    }
    if (alcance === 'estudiante' && !alumnoId) {
      setErrorForm('Debes seleccionar un estudiante o cambiar el alcance a toda la sección.');
      return;
    }
    const motivoLimpio = motivo.trim();
    if (motivoLimpio.length < 5) {
      setErrorForm('El motivo es obligatorio y debe tener al menos 5 caracteres.');
      return;
    }

    setErrorForm('');
    const ok = await onConfirmar({
      periodo_id: toId(periodoId),
      grado_id: toId(gradoId),
      lapso_id: toId(lapsoId),
      materia_id: toId(materiaId),
      alumno_id: alcance === 'estudiante' ? toId(alumnoId) : null,
      motivo: motivoLimpio,
    });
    if (ok) {
      onClose();
    }
  };

  return (
    <Modal
      open={open}
      onClose={() => !saving && onClose()}
      titulo={
        <>
          <ShieldAlert size={18} aria-hidden="true" />
          Autorizar excepción N/E (No Evaluado)
        </>
      }
      size="md"
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={saving}
            className="w-full sm:w-auto px-4 py-2.5 min-h-[44px] rounded-lg text-sm font-medium"
            style={{ background: 'var(--surface)', border: '1px solid var(--border-md)', color: 'var(--jet)' }}
          >
            Cancelar
          </button>
          <button
            type="submit"
            form="form-excepcion-ne"
            disabled={saving}
            className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2.5 min-h-[44px] rounded-lg text-sm font-semibold text-white disabled:opacity-60"
            style={{ background: 'var(--pb)' }}
          >
            {saving && <Loader2 size={16} className="animate-spin" aria-hidden="true" />}
            Autorizar N/E
          </button>
        </>
      }
    >
      <form id="form-excepcion-ne" onSubmit={handleSubmit} className="space-y-4">
        {/* Aviso normativo */}
        <div className="p-3.5 rounded-xl bg-sky-50 border border-sky-200 flex items-start gap-2.5 text-xs sm:text-sm text-sky-900">
          <Info size={18} className="shrink-0 mt-0.5 text-sky-700" aria-hidden="true" />
          <div className="space-y-1">
            <p className="font-semibold">Efecto académico de N/E</p>
            <p className="text-xs text-sky-800">
              Una excepción <strong>N/E (No Evaluado)</strong> se muestra explícitamente en el boletín,{' '}
              <strong>no se convierte en cero (0)</strong> y <strong>no entra en el promedio</strong> del estudiante.
            </p>
          </div>
        </div>

        {(gradoNombre || lapsoNombre) && (
          <p className="text-xs" style={{ color: 'var(--ash)' }}>
            Contexto:{' '}
            <strong style={{ color: 'var(--jet)' }}>
              {[gradoNombre, lapsoNombre].filter(Boolean).join(' · ')}
            </strong>
          </p>
        )}

        {/* Alcance */}
        <fieldset className="space-y-2">
          <legend className="text-xs font-medium mb-1" style={{ color: 'var(--jet-mid)' }}>
            Alcance de la excepción
          </legend>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <label
              className={`flex items-center gap-2.5 p-3 rounded-lg border cursor-pointer min-h-[44px] text-sm transition-colors ${
                alcance === 'estudiante' ? 'border-[var(--pb)] bg-blue-50/40 font-medium' : 'bg-white'
              }`}
              style={alcance === 'estudiante' ? undefined : { borderColor: 'var(--border-md)' }}
            >
              <input
                type="radio"
                name="alcance-ne"
                value="estudiante"
                checked={alcance === 'estudiante'}
                onChange={() => setAlcance('estudiante')}
              />
              <span>Estudiante específico</span>
            </label>
            <label
              className={`flex items-center gap-2.5 p-3 rounded-lg border cursor-pointer min-h-[44px] text-sm transition-colors ${
                alcance === 'seccion' ? 'border-[var(--pb)] bg-blue-50/40 font-medium' : 'bg-white'
              }`}
              style={alcance === 'seccion' ? undefined : { borderColor: 'var(--border-md)' }}
            >
              <input
                type="radio"
                name="alcance-ne"
                value="seccion"
                checked={alcance === 'seccion'}
                onChange={() => setAlcance('seccion')}
              />
              <span>Toda la sección</span>
            </label>
          </div>
        </fieldset>

        {/* Materia */}
        <div>
          <label
            htmlFor="excepcion-ne-materia"
            className="mb-1.5 block text-xs font-medium"
            style={{ color: 'var(--jet-mid)' }}
          >
            Materia
          </label>
          <select
            id="excepcion-ne-materia"
            value={materiaId}
            onChange={(e) => setMateriaId(e.target.value)}
            disabled={saving}
            className="w-full min-h-[44px] rounded-lg px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
            style={INPUT_STYLE}
          >
            <option value="">Seleccionar materia...</option>
            {listaMaterias.map((m) => (
              <option key={m.id} value={m.id}>
                {m.nombre}
              </option>
            ))}
          </select>
        </div>

        {/* Estudiante (solo si alcance es estudiante) */}
        {alcance === 'estudiante' && (
          <div>
            <label
              htmlFor="excepcion-ne-alumno"
              className="mb-1.5 block text-xs font-medium"
              style={{ color: 'var(--jet-mid)' }}
            >
              Estudiante
            </label>
            <select
              id="excepcion-ne-alumno"
              value={alumnoId}
              onChange={(e) => setAlumnoId(e.target.value)}
              disabled={saving}
              className="w-full min-h-[44px] rounded-lg px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={INPUT_STYLE}
            >
              <option value="">Seleccionar estudiante...</option>
              {listaAlumnos.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.nombre}
                </option>
              ))}
            </select>
          </div>
        )}

        {/* Motivo */}
        <div>
          <label
            htmlFor="excepcion-ne-motivo"
            className="mb-1.5 block text-xs font-medium"
            style={{ color: 'var(--jet-mid)' }}
          >
            Motivo de la autorización (mín. 5 caracteres)
          </label>
          <textarea
            id="excepcion-ne-motivo"
            rows={3}
            value={motivo}
            onChange={(e) => setMotivo(e.target.value)}
            disabled={saving}
            placeholder="Ej.: Estudiante incorporado a mitad de lapso con reposo médico certificado."
            className="w-full rounded-lg px-3 py-2.5 text-sm outline-none resize-y focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
            style={INPUT_STYLE}
          />
        </div>

        {errorForm && (
          <p role="alert" className="text-xs font-medium text-red-600">
            {errorForm}
          </p>
        )}
      </form>
    </Modal>
  );
}
