import { useEffect, useMemo, useState } from 'react';
import { BookUser, Save } from 'lucide-react';
import { toast } from 'react-toastify';
import { getGradosSecciones, updateGradoSeccion } from '../../api/academico.service';
import { Card } from '../ui/Card';
import { INPUT_STYLE } from '../../constants/styles';

const mensajeError = error => (
  error.response?.data?.docente_guia_id?.[0]
  || error.response?.data?.error
  || 'No se pudo actualizar el profesor guía.'
);

export function GestionProfesoresGuia({ docentes }) {
  const [secciones, setSecciones] = useState([]);
  const [loading, setLoading] = useState(true);
  const [guardandoId, setGuardandoId] = useState(null);
  const [selecciones, setSelecciones] = useState({});

  useEffect(() => {
    const controller = new AbortController();
    getGradosSecciones({ activo: true }, controller.signal)
      .then(({ data }) => {
        const filas = data || [];
        setSecciones(filas);
        setSelecciones(Object.fromEntries(filas.map(seccion => [
          seccion.id,
          seccion.docente_guia_id == null ? '' : String(seccion.docente_guia_id),
        ])));
      })
      .catch(error => {
        if (error.code !== 'ERR_CANCELED') toast.error('No se pudieron cargar las secciones.');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, []);

  const docentesActivos = useMemo(
    () => docentes.filter(docente => docente.activo).sort((a, b) => a.nombre_completo.localeCompare(b.nombre_completo, 'es')),
    [docentes],
  );

  const guardar = async (seccion) => {
    const valor = selecciones[seccion.id];
    setGuardandoId(seccion.id);
    try {
      const { data } = await updateGradoSeccion(seccion.id, {
        docente_guia_id: valor === '' ? null : Number(valor),
      });
      setSecciones(actuales => actuales.map(item => (item.id === seccion.id ? data : item)));
      toast.success(valor === '' ? 'Profesor guía retirado.' : 'Profesor guía asignado.');
    } catch (error) {
      setSelecciones(actuales => ({
        ...actuales,
        [seccion.id]: seccion.docente_guia_id == null ? '' : String(seccion.docente_guia_id),
      }));
      toast.error(mensajeError(error));
    } finally {
      setGuardandoId(null);
    }
  };

  return (
    <section className="mt-6" aria-labelledby="profesores-guia-titulo">
      <div className="mb-3">
        <h2 id="profesores-guia-titulo" className="flex items-center gap-2 text-base font-bold" style={{ color: 'var(--jet)' }}>
          <BookUser size={18} aria-hidden="true" /> Profesores guía
        </h2>
        <p className="mt-1 text-sm" style={{ color: 'var(--ash)' }}>
          Define quién redacta las observaciones del boletín de cada sección activa.
        </p>
      </div>

      <Card padding="none">
        {loading ? (
          <div className="space-y-3 p-4 sm:p-5">
            {[1, 2].map(item => <div key={item} className="h-20 animate-pulse rounded-lg" style={{ background: 'var(--border)' }} />)}
          </div>
        ) : secciones.length === 0 ? (
          <p className="p-5 text-sm" style={{ color: 'var(--ash)' }}>No hay secciones activas para configurar.</p>
        ) : (
          <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
            {secciones.map(seccion => {
              const valorInicial = seccion.docente_guia_id == null ? '' : String(seccion.docente_guia_id);
              const cambioPendiente = (selecciones[seccion.id] ?? '') !== valorInicial;
              return (
                <div key={seccion.id} className="p-3 sm:p-4">
                  <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:gap-3">
                    <div className="min-w-0 sm:w-56">
                      <p className="truncate text-sm font-semibold" style={{ color: 'var(--jet)' }}>{seccion.nombre}</p>
                      <p className="truncate text-xs" style={{ color: 'var(--ash)' }}>{seccion.periodo_nombre}</p>
                    </div>
                    <label className="min-w-0 flex-1 text-xs font-medium" style={{ color: 'var(--ash)' }}>
                      Profesor guía
                      <select
                        value={selecciones[seccion.id] ?? ''}
                        onChange={event => setSelecciones(actuales => ({ ...actuales, [seccion.id]: event.target.value }))}
                        className="mt-1 w-full rounded-lg px-3 py-2 text-sm outline-none"
                        style={INPUT_STYLE}
                        disabled={guardandoId === seccion.id}
                      >
                        <option value="">Sin profesor guía</option>
                        {docentesActivos.map(docente => (
                          <option key={docente.user_id} value={docente.user_id}>{docente.nombre_completo}</option>
                        ))}
                      </select>
                    </label>
                    <button
                      type="button"
                      onClick={() => guardar(seccion)}
                      disabled={!cambioPendiente || guardandoId !== null}
                      className="flex w-full items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-40 sm:w-auto"
                      style={{ background: 'var(--pb)' }}
                    >
                      <Save size={15} aria-hidden="true" />
                      {guardandoId === seccion.id ? 'Guardando…' : 'Guardar'}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>
    </section>
  );
}
