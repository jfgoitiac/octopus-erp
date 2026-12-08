import { useRef, useState } from 'react';
import { Save, Loader2, Trash2, AlertTriangle, BookOpen } from 'lucide-react';
import { toast } from 'react-toastify';
import { INPUT_STYLE } from '../../constants/styles';
import GradoSelect from '../GradoSelect';
import { useFocusTrap } from '../../hooks/useFocusTrap';
import { useDocentes } from '../../hooks/useDocentes';
import { Modal } from '../ui/Modal';

const buildForm = (materia) => ({
  id:                        materia?.id    ?? null,
  nombre:                    materia?.nombre ?? '',
  grado_seccion:             materia?.grado_seccion ?? '',
  horas_academicas:          materia?.horas_academicas ?? 4,
  tipo_evaluacion:           materia?.tipo_evaluacion ?? 'numerica',
  cuenta_para_promedio:      materia?.cuenta_para_promedio ?? true,
  aporta_a_todas_las_materias: materia?.aporta_a_todas_las_materias ?? false,
  puntos_aporte_externo:     materia?.puntos_aporte_externo ?? '',
  docente_id:                materia?.docente_id ?? materia?.docente?.id ?? null,
});

export const ModalMateria = ({ materia, mostrarGrado = false, saving, onClose, onSave, onDelete }) => {
  const [form, setForm]                 = useState(() => buildForm(materia));
  const [confirmDelete, setConfirmDelete] = useState(false);
  const containerRef                    = useRef(null);
  const { docentes, loadingDocentes }   = useDocentes();

  useFocusTrap(containerRef);

  const set = (field) => (e) => setForm(prev => ({ ...prev, [field]: e.target.value }));

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!form.nombre.trim()) { toast.warning('Ingresa el nombre de la materia.'); return; }
    if (mostrarGrado && !form.grado_seccion) { toast.warning('Selecciona el grado / año.'); return; }
    const horas = parseInt(form.horas_academicas, 10);
    if (!horas || horas < 1 || horas > 30) {
      toast.warning('Las horas académicas deben estar entre 1 y 30.');
      return;
    }
    const esNumerica = form.tipo_evaluacion === 'numerica';
    const aporta = esNumerica && form.aporta_a_todas_las_materias;
    let puntosAporte = null;
    if (aporta && form.puntos_aporte_externo !== '' && form.puntos_aporte_externo !== null) {
      const parsed = Number(form.puntos_aporte_externo);
      if (Number.isNaN(parsed) || parsed <= 0 || parsed > 20) {
        toast.warning('Los puntos de aporte externo deben ser mayores que 0 y hasta 20.');
        return;
      }
      puntosAporte = parsed;
    }
    onSave({
      ...form,
      horas_academicas: horas,
      aporta_a_todas_las_materias: aporta,
      puntos_aporte_externo: puntosAporte,
    });
  };

  const setCheckbox = (field) => (e) => setForm(prev => ({ ...prev, [field]: e.target.checked }));

  const setDocente = (e) => {
    const value = e.target.value;
    setForm(prev => ({ ...prev, docente_id: value ? Number(value) : null }));
  };

  const footer = (
    <>
      {form.id && !confirmDelete && (
        <button
          type="button"
          onClick={() => setConfirmDelete(true)}
          className="w-full sm:w-auto px-4 py-2 rounded-xl text-sm font-medium flex items-center justify-center gap-2"
          style={{ color: 'var(--red)', border: '0.5px solid var(--red)', background: 'transparent' }}
        >
          <Trash2 size={14} />
          Eliminar materia
        </button>
      )}

      {confirmDelete && (
        <div className="w-full rounded-xl p-4" style={{ background: '#fef2f2', border: '0.5px solid #fca5a5' }}>
          <p className="text-sm font-medium mb-3 flex items-center gap-2" style={{ color: '#991b1b' }}>
            <AlertTriangle size={15} />
            ¿Eliminar esta materia? Se desactivará y no aparecerá en el horario.
          </p>
          <div className="flex gap-2">
            <button type="button" onClick={() => setConfirmDelete(false)}
              className="flex-1 py-2 rounded-lg text-sm"
              style={{ border: '0.5px solid var(--border-md)', color: 'var(--ash)' }}>
              Cancelar
            </button>
            <button type="button" onClick={() => onDelete(form.id)} disabled={saving}
              className="flex-1 py-2 rounded-lg text-sm font-medium text-white disabled:opacity-50 flex items-center justify-center gap-2"
              style={{ background: 'var(--red)' }}>
              {saving ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
              Eliminar
            </button>
          </div>
        </div>
      )}

      <button type="button" onClick={onClose}
        className="w-full sm:w-auto px-4 py-2.5 rounded-xl font-bold text-sm"
        style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)', color: 'var(--ash)' }}>
        Cancelar
      </button>
      <button type="submit" form="form-materia" disabled={saving}
        className="w-full sm:w-auto px-4 py-2.5 rounded-xl font-bold text-sm flex items-center justify-center gap-2 text-white disabled:opacity-50"
        style={{ background: 'var(--pb)' }}>
        {saving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
        {form.id ? 'Actualizar' : 'Agregar'}
      </button>
    </>
  );

  return (
    <Modal
      ref={containerRef}
      open
      onClose={onClose}
      titulo={(
        <>
          <BookOpen size={17} />
          {form.id ? 'Editar Materia' : 'Nueva Materia'}
        </>
      )}
      footer={footer}
      size="sm"
    >
      <form id="form-materia" onSubmit={handleSubmit} className="space-y-4">

          {mostrarGrado && (
            <div>
              <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>
                Grado / Año
              </label>
              <GradoSelect
                value={form.grado_seccion}
                onChange={set('grado_seccion')}
                incluirVacio
                className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                style={INPUT_STYLE}
                required
              />
            </div>
          )}

          {/* Nombre */}
          <div>
            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>
              Nombre
            </label>
            <input
              type="text"
              placeholder="Ej: Matemáticas, Lengua, Ciencias..."
              className="w-full px-3 py-2 rounded-lg text-sm outline-none"
              style={INPUT_STYLE}
              value={form.nombre}
              onChange={set('nombre')}
              autoFocus
              required
            />
          </div>

          {/* Horas académicas */}
          <div>
            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>
              Horas académicas por semana
            </label>
            <input
              type="number"
              min={1}
              max={30}
              className="w-full px-3 py-2 rounded-lg text-sm outline-none"
              style={INPUT_STYLE}
              value={form.horas_academicas}
              onChange={set('horas_academicas')}
              required
            />
            <p className="text-[11px] mt-1.5" style={{ color: 'var(--ash)' }}>
              1 hora académica = 45 min · El generador asignará{' '}
              <span className="font-semibold" style={{ color: 'var(--jet)' }}>
                {parseInt(form.horas_academicas, 10) || 0} bloque{parseInt(form.horas_academicas, 10) !== 1 ? 's' : ''}
              </span>{' '}
              por semana para esta materia.
            </p>
          </div>

          {/* Tipo de evaluación */}
          <div>
            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>
              Tipo de evaluación
            </label>
            <select
              className="w-full px-3 py-2 rounded-lg text-sm outline-none"
              style={INPUT_STYLE}
              value={form.tipo_evaluacion}
              onChange={set('tipo_evaluacion')}
            >
              <option value="numerica">Numérica (puntos)</option>
              <option value="literal">Literal (A/B/C)</option>
            </select>
          </div>

          {/* Docente asignado */}
          <div>
            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>
              Docente
            </label>
            <select
              className="w-full px-3 py-2 rounded-lg text-sm outline-none"
              style={INPUT_STYLE}
              value={form.docente_id ?? ''}
              onChange={setDocente}
              disabled={loadingDocentes}
            >
              <option value="">
                {loadingDocentes ? 'Cargando docentes...' : 'Sin asignar'}
              </option>
              {docentes.map((d) => (
                <option key={d.id} value={d.user_id}>
                  {d.nombre_completo || d.username}
                </option>
              ))}
            </select>
          </div>

          {/* Cuenta para el promedio */}
          <div className="flex items-center gap-2">
            <input
              type="checkbox"
              id="materia-cuenta-promedio"
              checked={form.cuenta_para_promedio}
              onChange={setCheckbox('cuenta_para_promedio')}
              className="w-4 h-4 rounded"
            />
            <label htmlFor="materia-cuenta-promedio" className="text-sm" style={{ color: 'var(--jet)' }}>
              Cuenta para el promedio del estudiante
            </label>
          </div>

          {/* Aporta a todas las materias */}
          <div>
            <div className="flex items-center gap-2">
              <input
                type="checkbox"
                id="materia-aporta-todas"
                checked={form.tipo_evaluacion === 'numerica' && form.aporta_a_todas_las_materias}
                disabled={form.tipo_evaluacion !== 'numerica'}
                onChange={setCheckbox('aporta_a_todas_las_materias')}
                className="w-4 h-4 rounded disabled:opacity-50"
              />
              <label
                htmlFor="materia-aporta-todas"
                className="text-sm"
                style={{ color: form.tipo_evaluacion === 'numerica' ? 'var(--jet)' : 'var(--ash)' }}
              >
                Aporta puntos a todas las materias del grado (ej. EREC/Religión)
              </label>
            </div>
            <p className="text-[11px] mt-1.5 pl-6" style={{ color: 'var(--ash)' }}>
              {form.tipo_evaluacion === 'numerica'
                ? 'Suma automáticamente los puntos del Plan de Evaluación de esta materia a todas las demás materias numéricas activas del mismo grado y lapso (dentro del tope de 20 pts).'
                : 'Solo disponible para materias con evaluación numérica.'}
            </p>
            {form.tipo_evaluacion === 'numerica' && form.aporta_a_todas_las_materias && (
              <div className="mt-3 pl-6">
                <label
                  htmlFor="materia-puntos-aporte"
                  className="block text-[11px] uppercase tracking-widest mb-1"
                  style={{ color: 'var(--ash)' }}
                >
                  Puntos máximos que aporta (opcional)
                </label>
                <input
                  id="materia-puntos-aporte"
                  type="number"
                  min="0.5"
                  max="20"
                  step="0.5"
                  placeholder="Ej: 2 (vacío = suma sus bloques)"
                  className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                  style={INPUT_STYLE}
                  value={form.puntos_aporte_externo}
                  onChange={set('puntos_aporte_externo')}
                />
                <p className="text-[11px] mt-1" style={{ color: 'var(--ash)' }}>
                  Úsalo si esta materia lleva su propia nota sobre 20 pts en el boletín y solo aporta una parte proporcional (ej. 2 pts) a las demás materias.
                </p>
              </div>
            )}
          </div>

      </form>
    </Modal>
  );
};
