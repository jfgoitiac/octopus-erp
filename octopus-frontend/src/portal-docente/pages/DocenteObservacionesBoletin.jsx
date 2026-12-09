import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertTriangle, Check, CheckCircle2, FileText, Loader2, Save, Search } from 'lucide-react';
import { toast } from 'react-toastify';
import { getLapsos, getMisMaterias } from '../api/academico.service';
import {
  getObservacionesBoletin,
  guardarObservacionesBoletin,
  marcarObservacionesListas,
} from '../api/observacionesBoletin.service';
import SkeletonCard from '../../portal/components/SkeletonCard';
import { Modal } from '../../components/ui/Modal';

const PLANTILLAS = [
  'Demuestra buena disposición para aprender y participa activamente en las actividades.',
  'Ha mostrado avances durante el lapso. Conviene reforzar sus hábitos de estudio en casa.',
  'Mantiene un desempeño constante y una actitud respetuosa con sus compañeros.',
  'Requiere acompañamiento para completar sus actividades y consolidar los aprendizajes esperados.',
];

const DocenteObservacionesBoletin = () => {
  const navigate = useNavigate();
  const [materias, setMaterias] = useState([]);
  const [lapsos, setLapsos] = useState([]);
  const [grado, setGrado] = useState('');
  const [lapsoId, setLapsoId] = useState('');
  const [filas, setFilas] = useState([]);
  const [filtro, setFiltro] = useState('todas');
  const [busqueda, setBusqueda] = useState('');
  const [loading, setLoading] = useState(true);
  const [loadingFilas, setLoadingFilas] = useState(false);
  const [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [destinoPendiente, setDestinoPendiente] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([getMisMaterias(controller.signal), getLapsos(undefined, controller.signal)])
      .then(([materiasRes, lapsosRes]) => {
        const listaMaterias = materiasRes.data || [];
        const listaLapsos = lapsosRes.data || [];
        setMaterias(listaMaterias);
        setLapsos(listaLapsos);
        const primerGrado = listaMaterias[0]?.grado_seccion || '';
        const lapsoActivo = listaLapsos.find(lapso => lapso.activo) || listaLapsos[0];
        setGrado(primerGrado);
        setLapsoId(lapsoActivo ? String(lapsoActivo.id) : '');
      })
      .catch(error => {
        if (error.code !== 'ERR_CANCELED') toast.error('No se pudo preparar la carga de observaciones.');
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!grado || !lapsoId) return undefined;
    const controller = new AbortController();
    queueMicrotask(() => {
      if (!controller.signal.aborted) {
        setLoadingFilas(true);
        setDirty(false);
        setFilas([]);
      }
    });
    getObservacionesBoletin(grado, lapsoId, controller.signal)
      .then(({ data }) => setFilas(data.observaciones || []))
      .catch(error => {
        if (error.code !== 'ERR_CANCELED') {
          toast.error(error.response?.data?.error || 'No se pudieron cargar las observaciones.');
        }
      })
      .finally(() => setLoadingFilas(false));
    return () => controller.abort();
  }, [grado, lapsoId]);

  useEffect(() => {
    if (!dirty) return undefined;
    const beforeUnload = event => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', beforeUnload);
    return () => window.removeEventListener('beforeunload', beforeUnload);
  }, [dirty]);

  useEffect(() => {
    const interceptar = event => {
      if (!dirty) return;
      event.preventDefault();
      setDestinoPendiente(event.detail || null);
    };
    window.addEventListener('octopus:docente-navigate', interceptar);
    return () => window.removeEventListener('octopus:docente-navigate', interceptar);
  }, [dirty]);

  const grados = useMemo(
    () => [...new Set(materias.map(materia => materia.grado_seccion).filter(Boolean))],
    [materias],
  );
  const listas = filas.filter(fila => fila.estado === 'lista').length;
  const completas = filas.filter(fila => fila.texto.trim()).length;
  const progreso = filas.length ? Math.round((completas / filas.length) * 100) : 0;
  const visibles = filas.filter(fila => {
    if (busqueda && !fila.alumno_nombre.toLowerCase().includes(busqueda.toLowerCase())) return false;
    if (filtro === 'pendientes') return !fila.texto.trim();
    if (filtro === 'borrador') return fila.texto.trim() && fila.estado !== 'lista';
    if (filtro === 'listas') return fila.estado === 'lista';
    return true;
  });

  const cambiarTexto = (alumnoId, texto) => {
    setFilas(actuales => actuales.map(fila => (
      fila.alumno_id === alumnoId ? { ...fila, texto, estado: 'borrador' } : fila
    )));
    setDirty(true);
  };

  const guardar = async () => {
    setSaving(true);
    try {
      const { data } = await guardarObservacionesBoletin(
        grado,
        lapsoId,
        filas.map(({ alumno_id, texto, revision }) => ({ alumno_id, texto, revision })),
      );
      setFilas(data.observaciones || filas);
      setDirty(false);
      toast.success('Borradores guardados.');
    } catch (error) {
      toast.error(error.response?.data?.error || 'No se pudieron guardar las observaciones.');
    } finally {
      setSaving(false);
    }
  };

  const marcarListas = async () => {
    if (dirty) {
      toast.info('Guarda los cambios antes de marcar la sección como lista.');
      return;
    }
    try {
      const { data } = await marcarObservacionesListas(grado, lapsoId);
      setFilas(data.observaciones || filas);
      toast.success('Las observaciones quedaron listas para el boletín.');
    } catch (error) {
      toast.error(error.response?.data?.error || 'No se pudieron marcar las observaciones como listas.');
    }
  };

  const continuarNavegacion = () => {
    const destino = destinoPendiente;
    setDestinoPendiente(null);
    setDirty(false);
    if (destino?.type === 'back') navigate(-1);
    else if (destino?.to) navigate(destino.to);
  };

  if (loading) return <div className="space-y-4"><SkeletonCard lines={2} /><SkeletonCard lines={4} /></div>;

  return (
    <div className="space-y-6 pb-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-bold tracking-[-0.025em] text-[var(--jet)] sm:text-3xl">Observaciones del boletín</h1>
        <p className="max-w-2xl text-sm text-[var(--ash)] sm:text-base">Redacta una observación integral por estudiante y déjala lista para revisión.</p>
      </header>

      <section className="space-y-4 rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="space-y-1.5 text-sm font-medium text-[var(--jet-mid)]">
            Sección
            <select value={grado} onChange={event => setGrado(event.target.value)} className="min-h-11 w-full rounded-xl border border-[var(--border-md)] bg-white px-3 text-sm">
              {grados.map(nombre => <option key={nombre} value={nombre}>{nombre}</option>)}
            </select>
          </label>
          <label className="space-y-1.5 text-sm font-medium text-[var(--jet-mid)]">
            Lapso
            <select value={lapsoId} onChange={event => setLapsoId(event.target.value)} className="min-h-11 w-full rounded-xl border border-[var(--border-md)] bg-white px-3 text-sm">
              {lapsos.map(lapso => <option key={lapso.id} value={lapso.id}>{lapso.nombre} — {lapso.periodo_escolar}</option>)}
            </select>
          </label>
        </div>

        <div className="space-y-2" aria-label={`${completas} de ${filas.length} observaciones completas`}>
          <div className="flex items-center justify-between gap-3 text-sm">
            <span className="font-medium text-[var(--jet-mid)]">{completas} de {filas.length} completas</span>
            <span className="font-semibold tabular-nums text-[var(--docente-primary)]">{progreso}%</span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-[var(--surface-sunken)]">
            <div className="h-full rounded-full bg-[var(--docente-primary)] transition-[width] duration-200" style={{ width: `${progreso}%` }} />
          </div>
          <p className="text-xs text-[var(--ash)]">{listas} marcadas como listas para el boletín.</p>
        </div>
      </section>

      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-3">
        <label className="relative min-w-0 flex-1">
          <Search aria-hidden="true" size={17} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--ash)]" />
          <span className="sr-only">Buscar estudiante</span>
          <input value={busqueda} onChange={event => setBusqueda(event.target.value)} placeholder="Buscar estudiante" className="min-h-11 w-full rounded-xl border border-[var(--border-md)] bg-white pl-10 pr-3 text-sm" />
        </label>
        <select value={filtro} onChange={event => setFiltro(event.target.value)} aria-label="Filtrar observaciones" className="min-h-11 w-full rounded-xl border border-[var(--border-md)] bg-white px-3 text-sm sm:w-auto">
          <option value="todas">Todas</option>
          <option value="pendientes">Sin observación</option>
          <option value="borrador">Borradores</option>
          <option value="listas">Listas</option>
        </select>
      </div>

      {loadingFilas ? (
        <div className="space-y-3"><SkeletonCard lines={4} /><SkeletonCard lines={4} /></div>
      ) : visibles.length ? (
        <div className="space-y-3">
          {visibles.map(fila => (
            <article key={fila.alumno_id} className="space-y-3 rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5">
              <div className="flex items-start justify-between gap-3">
                <div className="flex min-w-0 items-center gap-3">
                  <span className="flex size-11 shrink-0 items-center justify-center rounded-full bg-[var(--docente-primary)]/10 text-sm font-bold text-[var(--docente-primary)]">
                    {fila.alumno_nombre.split(' ').slice(0, 2).map(parte => parte[0]).join('').toUpperCase()}
                  </span>
                  <h2 className="truncate text-base font-semibold text-[var(--jet)]">{fila.alumno_nombre}</h2>
                </div>
                <span className={`inline-flex min-h-7 items-center gap-1 rounded-full px-2.5 text-xs font-semibold ${fila.estado === 'lista' ? 'bg-green-100 text-green-800' : 'bg-amber-100 text-amber-800'}`}>
                  {fila.estado === 'lista' ? <Check size={13} aria-hidden="true" /> : null}
                  {fila.estado === 'lista' ? 'Lista' : 'Borrador'}
                </span>
              </div>
              <label className="block space-y-1.5">
                <span className="text-sm font-medium text-[var(--jet-mid)]">Observación</span>
                <textarea value={fila.texto} maxLength={500} rows={4} onChange={event => cambiarTexto(fila.alumno_id, event.target.value)} className="w-full resize-y rounded-xl border border-[var(--border-md)] bg-white p-3 text-sm leading-6 text-[var(--jet)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--docente-primary)]/30" placeholder="Describe avances, fortalezas y aspectos que conviene reforzar." />
              </label>
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                <select aria-label={`Aplicar plantilla a ${fila.alumno_nombre}`} defaultValue="" onChange={event => { if (event.target.value) cambiarTexto(fila.alumno_id, event.target.value); event.target.value = ''; }} className="min-h-11 w-full rounded-xl border border-[var(--border-md)] bg-white px-3 text-sm sm:w-auto">
                  <option value="">Usar plantilla…</option>
                  {PLANTILLAS.map(plantilla => <option key={plantilla} value={plantilla}>{plantilla}</option>)}
                </select>
                <span className="text-right text-xs tabular-nums text-[var(--ash)] sm:ml-auto">{fila.texto.length}/500</span>
              </div>
            </article>
          ))}
        </div>
      ) : (
        <div className="rounded-2xl border border-dashed border-[var(--border-md)] p-10 text-center text-[var(--ash)]">
          <FileText size={30} className="mx-auto mb-3 opacity-40" aria-hidden="true" />
          <p className="text-sm">No hay estudiantes que coincidan con este filtro.</p>
        </div>
      )}

      <div className="sticky bottom-[72px] z-[5] flex flex-col gap-2 rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-3 shadow-[var(--shadow-sm)] sm:flex-row md:bottom-4">
        <button type="button" onClick={guardar} disabled={!dirty || saving || !filas.length} className="flex min-h-11 w-full items-center justify-center gap-2 rounded-xl bg-[var(--docente-primary)] px-4 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-50 sm:w-auto">
          {saving ? <Loader2 size={17} className="animate-spin" aria-hidden="true" /> : <Save size={17} aria-hidden="true" />}
          {saving ? 'Guardando…' : dirty ? 'Guardar borradores' : 'Todo guardado'}
        </button>
        <button type="button" onClick={marcarListas} disabled={!filas.length || completas !== filas.length || dirty} className="flex min-h-11 w-full items-center justify-center gap-2 rounded-xl border border-[var(--docente-primary)] px-4 text-sm font-semibold text-[var(--docente-primary)] disabled:cursor-not-allowed disabled:opacity-50 sm:ml-auto sm:w-auto">
          <CheckCircle2 size={17} aria-hidden="true" /> Marcar todas como listas
        </button>
      </div>

      <Modal
        open={destinoPendiente !== null}
        onClose={() => setDestinoPendiente(null)}
        size="sm"
        titulo={<><AlertTriangle size={18} aria-hidden="true" /> Cambios sin guardar</>}
        footer={(
          <>
            <button type="button" onClick={() => setDestinoPendiente(null)} className="min-h-11 w-full rounded-xl px-4 text-sm font-medium text-[var(--jet-mid)] sm:w-auto">Seguir editando</button>
            <button type="button" onClick={continuarNavegacion} className="min-h-11 w-full rounded-xl px-4 text-sm font-semibold text-[var(--red)] sm:w-auto">Descartar y salir</button>
          </>
        )}
      >
        <p className="text-sm leading-6 text-[var(--jet)]">Hay observaciones modificadas que todavía no se guardaron.</p>
      </Modal>
    </div>
  );
};

export default DocenteObservacionesBoletin;
