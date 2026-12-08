import { useEffect, useMemo, useState } from 'react';
import { Edit3, ListChecks, Loader2, Search } from 'lucide-react';
import { toast } from 'react-toastify';
import GradoSelect from '../components/GradoSelect';
import { PeriodoEscolarSelect } from '../components/academico/PeriodoEscolarSelect';
import { Card } from '../components/ui/Card';
import { Modal } from '../components/ui/Modal';
import { PageHeader } from '../components/ui/PageHeader';
import { TablaScroll } from '../components/ui/TablaScroll';
import { useContextoAcademico } from '../hooks/useContextoAcademico';
import {
  getConsejoEvaluacion,
  getLapsos,
  getMaterias,
  saveAjusteConsejo,
} from '../api/academico.service';

const inputClass = 'w-full min-h-[44px] rounded-lg border border-slate-200 bg-white px-3 text-base sm:text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40';

function SkeletonFilas() {
  return <div className="space-y-3 p-4">{[1, 2, 3, 4, 5].map(i => <div key={i} className="h-12 animate-pulse rounded-lg bg-slate-100" />)}</div>;
}

export default function ConsejoEvaluacion() {
  const contexto = useContextoAcademico();
  const [grado, setGrado] = useState('');
  const [materias, setMaterias] = useState([]);
  const [materiaId, setMateriaId] = useState('');
  const [lapsos, setLapsos] = useState([]);
  const [lapsoId, setLapsoId] = useState('');
  const [filas, setFilas] = useState([]);
  const [loadingCombos, setLoadingCombos] = useState(false);
  const [loading, setLoading] = useState(false);
  const [busqueda, setBusqueda] = useState('');
  const [editando, setEditando] = useState(null);
  const [form, setForm] = useState({ acumulada: 0, ajuste: 0, observacion: '' });
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setGrado(''); setMateriaId(''); setLapsoId(''); setFilas([]);
    if (!contexto.periodoId) { setLapsos([]); return; }
    const controller = new AbortController();
    setLoadingCombos(true);
    getLapsos({ periodo_id: contexto.periodoId }, controller.signal)
      .then(r => setLapsos(r.data?.results || r.data || []))
      .catch(e => { if (e.code !== 'ERR_CANCELED') toast.error('No se pudieron cargar los lapsos.'); })
      .finally(() => setLoadingCombos(false));
    return () => controller.abort();
  }, [contexto.periodoId]);

  useEffect(() => {
    setMateriaId(''); setFilas([]);
    if (!grado) { setMaterias([]); return; }
    const controller = new AbortController();
    setLoadingCombos(true);
    getMaterias({ periodo_id: contexto.periodoId, grado_seccion: grado, sede: contexto.sedeId }, controller.signal)
      .then(r => setMaterias(r.data?.results || r.data || []))
      .catch(e => { if (e.code !== 'ERR_CANCELED') toast.error('No se pudieron cargar las materias.'); })
      .finally(() => setLoadingCombos(false));
    return () => controller.abort();
  }, [grado, contexto.periodoId, contexto.sedeId]);

  const cargar = async (signal) => {
    if (!materiaId || !lapsoId) { setFilas([]); return; }
    setLoading(true);
    try {
      const respuesta = await getConsejoEvaluacion(materiaId, lapsoId, signal);
      setFilas(respuesta.data?.resultados || []);
    } catch (error) {
      if (error.code !== 'ERR_CANCELED') toast.error(error.response?.data?.error || 'No se pudo cargar el Consejo de Evaluación.');
    } finally { setLoading(false); }
  };

  useEffect(() => {
    const controller = new AbortController();
    cargar(controller.signal);
    return () => controller.abort();
  }, [materiaId, lapsoId]); // eslint-disable-line react-hooks/exhaustive-deps

  const visibles = useMemo(() => {
    const q = busqueda.trim().toLocaleLowerCase('es');
    return q ? filas.filter(f => f.alumno_nombre.toLocaleLowerCase('es').includes(q)) : filas;
  }, [filas, busqueda]);

  const abrir = fila => {
    if (fila.acumulada == null) return toast.info('Este estudiante todavía no tiene una nota acumulada calculable.');
    setEditando(fila);
    setForm({ acumulada: fila.acumulada_ajustada ?? fila.acumulada, ajuste: fila.ajuste ?? 0, observacion: fila.observacion || '' });
  };

  const definitiva = Number(form.acumulada || 0) + Number(form.ajuste || 0);
  const cambio = editando && (Number(form.acumulada) !== Number(editando.acumulada) || Number(form.ajuste) !== 0);

  const guardar = async () => {
    if (!Number.isInteger(Number(form.acumulada)) || !Number.isInteger(Number(form.ajuste))) return toast.error('La acumulada y el ajuste deben ser enteros.');
    if (cambio && !form.observacion.trim()) return toast.error('Escribe la observación o justificación del ajuste.');
    setSaving(true);
    try {
      await saveAjusteConsejo({
        materia_id: materiaId, lapso_id: lapsoId, alumno_id: editando.alumno_id,
        acumulada: Number(form.acumulada), ajuste: Number(form.ajuste), observacion: form.observacion.trim(),
      });
      toast.success('Ajuste guardado correctamente.');
      setEditando(null);
      await cargar();
    } catch (error) { toast.error(error.response?.data?.error || 'No se pudo guardar el ajuste.'); }
    finally { setSaving(false); }
  };

  return <div className="animate-fadeIn pb-8">
    <PageHeader titulo="Consejo de Evaluación" descripcion="Revisa y ajusta las calificaciones definitivas por materia" />

    <div className="mb-6 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <PeriodoEscolarSelect id="consejo-periodo" periodos={contexto.periodos} value={contexto.periodoId} onChange={contexto.setPeriodoId} loading={contexto.loadingPeriodos} />
      <div><label className="mb-1.5 block text-xs text-slate-500">Grado / sección</label><GradoSelect value={grado} onChange={e => setGrado(e.target.value)} normalizado filtros={contexto.filtrosGrado} incluirVacio className={inputClass} /></div>
      <div><label className="mb-1.5 block text-xs text-slate-500">Materia</label><select className={inputClass} value={materiaId} onChange={e => setMateriaId(e.target.value)} disabled={!grado || loadingCombos}><option value="">Seleccionar...</option>{materias.map(m => <option key={m.id} value={m.id}>{m.nombre}</option>)}</select></div>
      <div><label className="mb-1.5 block text-xs text-slate-500">Lapso</label><select className={inputClass} value={lapsoId} onChange={e => setLapsoId(e.target.value)} disabled={!contexto.periodoId || loadingCombos}><option value="">Seleccionar...</option>{lapsos.map(l => <option key={l.id} value={l.id}>{l.nombre}{!l.activo ? ' (cerrado)' : ''}</option>)}</select></div>
    </div>

    <Card className="overflow-hidden">
      <div className="flex flex-col gap-3 border-b border-slate-100 p-3 sm:flex-row sm:items-center sm:justify-between sm:p-5">
        <div className="flex items-center gap-2 font-semibold"><ListChecks size={19} className="text-[var(--pb)]" /> Estudiantes de la sección ({filas.length})</div>
        <label className="relative w-full sm:max-w-xs"><Search size={17} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" /><span className="sr-only">Buscar estudiante</span><input className={`${inputClass} pl-9`} value={busqueda} onChange={e => setBusqueda(e.target.value)} placeholder="Buscar estudiante..." /></label>
      </div>
      {loading ? <SkeletonFilas /> : !materiaId || !lapsoId ? <div className="p-8 text-center text-sm text-slate-500">Selecciona grado, materia y lapso para comenzar.</div> : <>
        <div className="hidden md:block"><TablaScroll><table className="min-w-[760px] w-full text-sm"><thead className="bg-slate-50 text-left text-slate-500"><tr><th className="p-3 sm:p-4">Nombre y apellido</th><th className="p-3 text-center">Nota acumulada</th><th className="p-3 text-center">Ajuste</th><th className="p-3 text-center">Definitiva</th><th className="p-3 text-right">Acción</th></tr></thead><tbody>{visibles.map(f => <tr key={f.alumno_id} className="border-t border-slate-100"><td className="p-3 sm:p-4 font-medium">{f.alumno_nombre}{f.tiene_ajuste && <span className="ml-2 rounded-full bg-amber-100 px-2 py-0.5 text-xs text-amber-800">Ajustada</span>}</td><td className="p-3 text-center tabular-nums">{f.acumulada_ajustada ?? '—'}</td><td className="p-3 text-center tabular-nums">{f.acumulada == null ? '—' : `${f.ajuste > 0 ? '+' : ''}${f.ajuste}`}</td><td className="p-3 text-center font-bold tabular-nums">{f.definitiva ?? '—'}</td><td className="p-3 text-right"><button onClick={() => abrir(f)} className="min-h-[44px] rounded-lg border border-[var(--pb)] px-3 font-medium text-[var(--pb)]"><Edit3 size={16} className="mr-1 inline" />Ajustar</button></td></tr>)}</tbody></table></TablaScroll></div>
        <div className="space-y-3 p-3 md:hidden">{visibles.map(f => <article key={f.alumno_id} className="rounded-xl border border-slate-200 p-3"><div className="mb-3 flex items-start justify-between gap-2"><h3 className="font-semibold">{f.alumno_nombre}</h3>{f.tiene_ajuste && <span className="rounded-full bg-amber-100 px-2 py-1 text-xs text-amber-800">Ajustada</span>}</div><dl className="grid grid-cols-3 gap-2 text-center"><div><dt className="text-xs text-slate-500">Acumulada</dt><dd className="text-lg font-semibold">{f.acumulada_ajustada ?? '—'}</dd></div><div><dt className="text-xs text-slate-500">Ajuste</dt><dd className="text-lg font-semibold">{f.acumulada == null ? '—' : `${f.ajuste > 0 ? '+' : ''}${f.ajuste}`}</dd></div><div><dt className="text-xs text-slate-500">Definitiva</dt><dd className="text-lg font-bold">{f.definitiva ?? '—'}</dd></div></dl><button onClick={() => abrir(f)} className="mt-3 min-h-[44px] w-full rounded-lg bg-[var(--pb)] px-4 font-medium text-white">Ajustar calificación</button></article>)}</div>
      </>}
    </Card>

    <Modal open={Boolean(editando)} onClose={() => !saving && setEditando(null)} titulo={editando ? `Ajustar — ${editando.alumno_nombre}` : ''} size="sm" bodyClassName="p-3 sm:p-5" footer={<><button onClick={() => setEditando(null)} disabled={saving} className="min-h-[44px] rounded-lg border border-slate-300 px-4">Cancelar</button><button onClick={guardar} disabled={saving} className="min-h-[44px] rounded-lg bg-[var(--pb)] px-4 font-medium text-white disabled:opacity-50">{saving ? <><Loader2 size={16} className="mr-2 inline animate-spin" />Guardando...</> : 'Guardar ajuste'}</button></>}>
      {editando && <div className="space-y-4"><div className="rounded-xl bg-slate-50 p-3 text-sm"><div className="flex justify-between"><span>Acumulada calculada y redondeada</span><strong>{editando.acumulada}</strong></div>{editando.acumulada_decimal != null && <div className="mt-1 flex justify-between text-xs text-slate-500"><span>Valor decimal original</span><span>{String(editando.acumulada_decimal).replace('.', ',')}</span></div>}</div><div className="grid grid-cols-1 gap-3 sm:grid-cols-2"><label className="text-sm">Nota acumulada<input type="number" min="0" max="20" step="1" className={`${inputClass} mt-1`} value={form.acumulada} onChange={e => setForm(v => ({ ...v, acumulada: e.target.value }))} /></label><label className="text-sm">Ajuste entero<input type="number" min="-20" max="20" step="1" className={`${inputClass} mt-1`} value={form.ajuste} onChange={e => setForm(v => ({ ...v, ajuste: e.target.value }))} /></label></div><div className="flex items-center justify-between rounded-xl border border-emerald-200 bg-emerald-50 p-3"><span className="text-sm text-emerald-800">Definitiva</span><strong className="text-2xl text-emerald-900">{definitiva}</strong></div><label className="block text-sm">Observación o justificación {cambio && <span className="text-red-600">*</span>}<textarea rows="4" className={`${inputClass} mt-1 py-3`} value={form.observacion} onChange={e => setForm(v => ({ ...v, observacion: e.target.value }))} placeholder="Explica el motivo del cambio..." /></label></div>}
    </Modal>
  </div>;
}
