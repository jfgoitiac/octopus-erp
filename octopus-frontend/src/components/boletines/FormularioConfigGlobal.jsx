import { useState } from 'react';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import { FileText, Loader2, Save, ShieldCheck, SlidersHorizontal, UserCheck } from 'lucide-react';
import { Card } from '../ui/Card';
import { Modal } from '../ui/Modal';
import { INPUT_STYLE } from '../../constants/styles';

const CONFIG_VACIA = {
  titulo_encabezado: 'BOLETÍN INFORMATIVO DE RENDIMIENTO ACADÉMICO',
  subtitulo_encabezado: 'Educación Media General',
  pie_pagina: '',
  firmante: {
    cargo: 'Director(a)',
    nombres: '',
    apellidos: '',
    cedula: '',
  },
  indicadores: {
    mostrar_inasistencias: true,
    mostrar_retardos: false,
    mostrar_observaciones: true,
    mostrar_posicion_seccion: true,
    mostrar_promedio_seccion: true,
  },
};

const INDICADORES_OPCIONES = [
  {
    key: 'mostrar_inasistencias',
    label: 'Mostrar inasistencias',
    descripcion: 'Incluye el resumen de inasistencias del estudiante en el boletín.',
  },
  {
    key: 'mostrar_retardos',
    label: 'Mostrar retardos',
    descripcion: 'Muestra el conteo de retardos registrados durante el lapso.',
  },
  {
    key: 'mostrar_observaciones',
    label: 'Mostrar observaciones',
    descripcion: 'Incluye el bloque de observaciones redactadas por el profesor guía.',
  },
  {
    key: 'mostrar_posicion_seccion',
    label: 'Mostrar posición en la sección',
    descripcion: 'Indica el puesto relativo del estudiante dentro de su sección.',
  },
  {
    key: 'mostrar_promedio_seccion',
    label: 'Mostrar promedio de la sección',
    descripcion: 'Muestra el promedio general de la sección como referencia.',
  },
];

const normalizarFormulario = (config) => ({
  titulo_encabezado: config?.titulo_encabezado ?? CONFIG_VACIA.titulo_encabezado,
  subtitulo_encabezado: config?.subtitulo_encabezado ?? CONFIG_VACIA.subtitulo_encabezado,
  pie_pagina: config?.pie_pagina ?? CONFIG_VACIA.pie_pagina,
  firmante: {
    cargo: config?.firmante?.cargo ?? CONFIG_VACIA.firmante.cargo,
    nombres: config?.firmante?.nombres ?? '',
    apellidos: config?.firmante?.apellidos ?? '',
    cedula: config?.firmante?.cedula ?? '',
  },
  indicadores: {
    mostrar_inasistencias: config?.indicadores?.mostrar_inasistencias ?? true,
    mostrar_retardos: config?.indicadores?.mostrar_retardos ?? false,
    mostrar_observaciones: config?.indicadores?.mostrar_observaciones ?? true,
    mostrar_posicion_seccion: config?.indicadores?.mostrar_posicion_seccion ?? true,
    mostrar_promedio_seccion: config?.indicadores?.mostrar_promedio_seccion ?? true,
  },
});

const formatearActualizacion = (fechaIso) => {
  if (!fechaIso) return null;
  try {
    const fecha = new Date(fechaIso);
    if (Number.isNaN(fecha.getTime())) return null;
    return format(fecha, "d 'de' MMMM 'de' yyyy, h:mm a", { locale: es });
  } catch {
    return null;
  }
};

function SkeletonConfigGlobal() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Cargando configuración global">
      {[0, 1, 2].map((bloque) => (
        <Card key={bloque}>
          <div className="animate-pulse space-y-4">
            <div className="h-5 w-48 rounded" style={{ background: 'var(--border-md)' }} />
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="h-11 rounded-lg" style={{ background: 'var(--border)' }} />
              <div className="h-11 rounded-lg" style={{ background: 'var(--border)' }} />
            </div>
            <div className="h-16 rounded-lg" style={{ background: 'var(--border)' }} />
          </div>
        </Card>
      ))}
    </div>
  );
}

export function FormularioConfigGlobal({ config, loading, saving, sedeId, onGuardar }) {
  const [ultimoConfig, setUltimoConfig] = useState(config);
  const [form, setForm] = useState(() => normalizarFormulario(config));
  const [errorValidacion, setErrorValidacion] = useState('');
  const [confirmOpen, setConfirmOpen] = useState(false);

  if (config && config !== ultimoConfig) {
    setUltimoConfig(config);
    setForm(normalizarFormulario(config));
    setErrorValidacion('');
  }

  if (loading) {
    return <SkeletonConfigGlobal />;
  }

  const actualizarCampo = (campo, valor) => {
    setForm((prev) => ({ ...prev, [campo]: valor }));
  };

  const actualizarFirmante = (campo, valor) => {
    setErrorValidacion('');
    setForm((prev) => ({
      ...prev,
      firmante: { ...prev.firmante, [campo]: valor },
    }));
  };

  const toggleIndicador = (clave) => {
    setForm((prev) => ({
      ...prev,
      indicadores: {
        ...prev.indicadores,
        [clave]: !prev.indicadores[clave],
      },
    }));
  };

  const handleSolicitarGuardado = (e) => {
    e.preventDefault();
    const tieneNombreFirmante = Boolean(
      form.firmante.nombres.trim() || form.firmante.apellidos.trim(),
    );
    if (tieneNombreFirmante && !form.firmante.cargo.trim()) {
      setErrorValidacion('El cargo del firmante es obligatorio si indicas nombres o apellidos.');
      return;
    }
    setErrorValidacion('');
    setConfirmOpen(true);
  };

  const handleConfirmarGuardado = async () => {
    const payload = {
      ...(sedeId ? { sede_id: Number(sedeId) || sedeId } : {}),
      nivel: 'media_general',
      titulo_encabezado: form.titulo_encabezado.trim(),
      subtitulo_encabezado: form.subtitulo_encabezado.trim(),
      pie_pagina: form.pie_pagina.trim(),
      firmante: {
        cargo: form.firmante.cargo.trim(),
        nombres: form.firmante.nombres.trim(),
        apellidos: form.firmante.apellidos.trim(),
        cedula: form.firmante.cedula.trim(),
      },
      indicadores: { ...form.indicadores },
      ...(config?.actualizado_en ? { actualizado_en_esperado: config.actualizado_en } : {}),
    };

    const ok = await onGuardar(payload);
    setConfirmOpen(false);
    return ok;
  };

  const fechaActualizacion = formatearActualizacion(config?.actualizado_en);

  return (
    <form onSubmit={handleSolicitarGuardado} className="space-y-4">
      <Card
        titulo="Encabezado y pie de página"
        subtitulo="Textos institucionales que se imprimen en todos los boletines de Media General."
      >
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label
              htmlFor="boletin-titulo-encabezado"
              className="block text-xs font-medium mb-1.5"
              style={{ color: 'var(--jet-mid)' }}
            >
              Título del encabezado
            </label>
            <input
              id="boletin-titulo-encabezado"
              type="text"
              maxLength={200}
              value={form.titulo_encabezado}
              onChange={(e) => actualizarCampo('titulo_encabezado', e.target.value)}
              className="w-full min-h-11 px-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={INPUT_STYLE}
              placeholder="Ej. BOLETÍN INFORMATIVO DE RENDIMIENTO ACADÉMICO"
            />
          </div>

          <div>
            <label
              htmlFor="boletin-subtitulo-encabezado"
              className="block text-xs font-medium mb-1.5"
              style={{ color: 'var(--jet-mid)' }}
            >
              Subtítulo del encabezado
            </label>
            <input
              id="boletin-subtitulo-encabezado"
              type="text"
              maxLength={255}
              value={form.subtitulo_encabezado}
              onChange={(e) => actualizarCampo('subtitulo_encabezado', e.target.value)}
              className="w-full min-h-11 px-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={INPUT_STYLE}
              placeholder="Ej. Educación Media General"
            />
          </div>
        </div>

        <div className="mt-4">
          <div className="flex items-center justify-between gap-2 mb-1.5">
            <label
              htmlFor="boletin-pie-pagina"
              className="block text-xs font-medium"
              style={{ color: 'var(--jet-mid)' }}
            >
              Pie de página
            </label>
            <span className="text-[11px] tabular-nums" style={{ color: 'var(--ash)' }}>
              {form.pie_pagina.length} / 180
            </span>
          </div>
          <textarea
            id="boletin-pie-pagina"
            rows={3}
            maxLength={180}
            value={form.pie_pagina}
            onChange={(e) => actualizarCampo('pie_pagina', e.target.value)}
            className="w-full px-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
            style={INPUT_STYLE}
            placeholder="Nota legal o mensaje institucional al pie del boletín..."
          />
        </div>
      </Card>

      <Card
        titulo="Datos del firmante (Director)"
        subtitulo="Autoridad institucional que firma los boletines aprobados."
      >
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label
              htmlFor="firmante-cargo"
              className="block text-xs font-medium mb-1.5"
              style={{ color: 'var(--jet-mid)' }}
            >
              Cargo del firmante
            </label>
            <input
              id="firmante-cargo"
              type="text"
              maxLength={120}
              value={form.firmante.cargo}
              onChange={(e) => actualizarFirmante('cargo', e.target.value)}
              className="w-full min-h-11 px-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={INPUT_STYLE}
              placeholder="Ej. Director(a)"
            />
          </div>

          <div>
            <label
              htmlFor="firmante-cedula"
              className="block text-xs font-medium mb-1.5"
              style={{ color: 'var(--jet-mid)' }}
            >
              Cédula del firmante
            </label>
            <input
              id="firmante-cedula"
              type="text"
              maxLength={30}
              value={form.firmante.cedula}
              onChange={(e) => actualizarFirmante('cedula', e.target.value)}
              className="w-full min-h-11 px-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={INPUT_STYLE}
              placeholder="Ej. V-12.345.678"
            />
          </div>

          <div>
            <label
              htmlFor="firmante-nombres"
              className="block text-xs font-medium mb-1.5"
              style={{ color: 'var(--jet-mid)' }}
            >
              Nombres del firmante
            </label>
            <input
              id="firmante-nombres"
              type="text"
              maxLength={120}
              value={form.firmante.nombres}
              onChange={(e) => actualizarFirmante('nombres', e.target.value)}
              className="w-full min-h-11 px-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={INPUT_STYLE}
              placeholder="Ej. María Elena"
            />
          </div>

          <div>
            <label
              htmlFor="firmante-apellidos"
              className="block text-xs font-medium mb-1.5"
              style={{ color: 'var(--jet-mid)' }}
            >
              Apellidos del firmante
            </label>
            <input
              id="firmante-apellidos"
              type="text"
              maxLength={120}
              value={form.firmante.apellidos}
              onChange={(e) => actualizarFirmante('apellidos', e.target.value)}
              className="w-full min-h-11 px-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={INPUT_STYLE}
              placeholder="Ej. Pérez Gómez"
            />
          </div>
        </div>

        {errorValidacion && (
          <p role="alert" className="mt-3 text-xs font-medium" style={{ color: 'var(--red)' }}>
            {errorValidacion}
          </p>
        )}
      </Card>

      <Card
        titulo="Indicadores visibles en el boletín"
        subtitulo="Activa o desactiva los bloques complementarios incluidos al generar el documento."
      >
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {INDICADORES_OPCIONES.map((item) => {
            const activo = Boolean(form.indicadores[item.key]);
            return (
              <label
                key={item.key}
                className="flex items-start gap-3 p-3 rounded-xl cursor-pointer transition-colors"
                style={{
                  border: `1px solid ${activo ? 'var(--pb)' : 'var(--border)'}`,
                  background: activo ? 'var(--pb-light)' : 'var(--bg)',
                }}
              >
                <input
                  type="checkbox"
                  checked={activo}
                  onChange={() => toggleIndicador(item.key)}
                  className="mt-0.5 h-4 w-4 accent-[var(--pb)] shrink-0"
                />
                <span className="min-w-0">
                  <span className="block text-sm font-medium" style={{ color: 'var(--jet)' }}>
                    {item.label}
                  </span>
                  <span className="block text-xs mt-0.5" style={{ color: 'var(--ash)' }}>
                    {item.descripcion}
                  </span>
                </span>
              </label>
            );
          })}
        </div>
      </Card>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="text-xs flex items-center gap-2" style={{ color: 'var(--ash)' }}>
          {fechaActualizacion ? (
            <>
              <ShieldCheck size={14} className="shrink-0" style={{ color: 'var(--pb)' }} />
              <span>
                Última actualización: {fechaActualizacion}
                {config?.actualizado_por_nombre ? ` · ${config.actualizado_por_nombre}` : ''}
              </span>
            </>
          ) : (
            <>
              <SlidersHorizontal size={14} className="shrink-0" />
              <span>Usando valores iniciales de Media General (aún sin guardar).</span>
            </>
          )}
        </div>

        <button
          type="submit"
          disabled={saving}
          className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-5 py-2.5 min-h-[44px] rounded-lg text-sm font-medium text-white transition-all disabled:opacity-50 outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
          style={{ background: 'var(--pb)' }}
        >
          {saving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
          {saving ? 'Guardando...' : 'Guardar configuración'}
        </button>
      </div>

      <Modal
        open={confirmOpen}
        onClose={() => !saving && setConfirmOpen(false)}
        titulo="Confirmar cambios de configuración"
        size="sm"
        footer={
          <>
            <button
              type="button"
              onClick={() => setConfirmOpen(false)}
              disabled={saving}
              className="min-h-11 w-full sm:w-auto px-4 rounded-lg text-sm font-medium"
              style={{ border: '1px solid var(--border-md)', color: 'var(--jet)' }}
            >
              Cancelar
            </button>
            <button
              type="button"
              onClick={handleConfirmarGuardado}
              disabled={saving}
              className="min-h-11 w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 rounded-lg text-sm font-medium text-white disabled:opacity-50"
              style={{ background: 'var(--pb)' }}
            >
              {saving ? <Loader2 size={16} className="animate-spin" /> : <FileText size={16} />}
              Confirmar y guardar
            </button>
          </>
        }
      >
        <div className="space-y-3 text-sm" style={{ color: 'var(--ash)' }}>
          <p>
            Estos cambios aplicarán al encabezado, firmante e indicadores de los próximos boletines de{' '}
            <strong style={{ color: 'var(--jet)' }}>Media General</strong> en esta sede.
          </p>
          {(form.firmante.nombres.trim() || form.firmante.apellidos.trim()) && (
            <div
              className="p-3 rounded-lg flex items-start gap-2.5 text-xs"
              style={{ background: 'var(--bg)', border: '1px solid var(--border)' }}
            >
              <UserCheck size={16} className="shrink-0 mt-0.5" style={{ color: 'var(--pb)' }} />
              <div>
                <p className="font-semibold" style={{ color: 'var(--jet)' }}>
                  {form.firmante.cargo.trim() || 'Director(a)'}
                </p>
                <p>
                  {[form.firmante.nombres.trim(), form.firmante.apellidos.trim()].filter(Boolean).join(' ')}
                  {form.firmante.cedula.trim() ? ` · ${form.firmante.cedula.trim()}` : ''}
                </p>
              </div>
            </div>
          )}
        </div>
      </Modal>
    </form>
  );
}

export default FormularioConfigGlobal;
