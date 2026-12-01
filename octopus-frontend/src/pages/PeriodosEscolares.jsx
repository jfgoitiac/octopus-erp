import { useContext, useMemo, useState } from 'react';
import { AlertTriangle, CalendarPlus, CalendarRange, Plus, RefreshCw } from 'lucide-react';
import { AuthContext } from '../context/AuthContext';
import { useSede } from '../context/SedeContext';
import { ROLE_GROUPS } from '../constants/roles';
import { PageHeader } from '../components/ui/PageHeader';
import { Modal } from '../components/ui/Modal';
import { PeriodoEscolarCard } from '../components/periodos/PeriodoEscolarCard';
import { ModalPeriodoEscolar } from '../components/periodos/ModalPeriodoEscolar';
import { ModalCerrarPeriodo } from '../components/periodos/ModalCerrarPeriodo';
import { usePeriodosEscolares } from '../hooks/usePeriodosEscolares';

function SkeletonPeriodo() {
  return <div className="h-64 animate-pulse rounded-2xl border border-[var(--border-md)] bg-white p-5"><div className="h-5 w-32 rounded bg-[var(--ash-light)]" /><div className="mt-3 h-4 w-24 rounded bg-[var(--ash-light)]" /><div className="mt-10 h-10 rounded bg-[var(--ash-light)]" /><div className="mt-8 h-11 rounded bg-[var(--ash-light)]" /></div>;
}

export default function PeriodosEscolares() {
  const { user } = useContext(AuthContext);
  const { sedeActiva } = useSede();
  const sedeId = sedeActiva?.id || '';
  const puedeGestionar = ROLE_GROUPS.ACADEMICO_GESTION.includes((user?.rol || '').toLowerCase());
  const api = usePeriodosEscolares(sedeId);
  const [modal, setModal] = useState(false);
  const [editando, setEditando] = useState(null);
  const [confirmarActivacion, setConfirmarActivacion] = useState(null);

  const ordenados = useMemo(() => [...api.periodos].sort((a, b) => {
    const prioridad = { activo: 0, planificado: 1, cerrado: 2 };
    return (prioridad[a.estado] - prioridad[b.estado]) || b.fecha_inicio.localeCompare(a.fecha_inicio);
  }), [api.periodos]);

  const abrirNuevo = () => { setEditando(null); setModal(true); };
  const abrirEditar = periodo => { setEditando(periodo); setModal(true); };
  const guardar = async form => {
    if (await api.guardar(form, editando?.id)) setModal(false);
  };

  return (
    <main className="animate-fadeIn pb-8">
      <PageHeader
        titulo="Períodos escolares"
        descripcion="Organiza cada año académico y controla cuándo entra en vigencia."
        acciones={puedeGestionar && sedeId ? <button onClick={abrirNuevo} className="hidden min-h-11 items-center gap-2 rounded-xl bg-[var(--pb)] px-4 text-sm font-medium text-white sm:flex"><Plus size={17} /> Nuevo período</button> : null}
      />

      <section className="mb-6 rounded-2xl border border-[var(--border-md)] bg-white p-4 sm:p-5" aria-label="Contexto de períodos escolares">
        <div className="flex items-start gap-3">
          <div className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-[var(--pb)]/10 text-[var(--pb)]"><CalendarRange size={21} /></div>
          <div>
            <h2 className="font-semibold text-[var(--jet)]">{sedeActiva?.nombre || 'Selecciona una sede'}</h2>
            <p className="mt-1 max-w-2xl text-sm leading-6 text-[var(--ash)]">Solo puede haber un período activo por sede. Los nuevos períodos se crean como planificados y se activan cuando el período anterior ya está cerrado.</p>
          </div>
        </div>
      </section>

      {!sedeId ? (
        <section className="rounded-2xl border border-dashed border-[var(--border-md)] bg-white px-4 py-14 text-center"><CalendarRange size={36} className="mx-auto text-[var(--ash)] opacity-40" /><h2 className="mt-4 font-semibold text-[var(--jet)]">Selecciona una sede</h2><p className="mt-1 text-sm text-[var(--ash)]">Usa el selector del menú lateral para administrar sus períodos.</p></section>
      ) : api.loading ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">{[0, 1].map(item => <SkeletonPeriodo key={item} />)}</div>
      ) : api.loadError ? (
        <section role="alert" className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-10 text-center sm:px-5">
          <AlertTriangle size={36} className="mx-auto text-amber-700" />
          <h2 className="mt-4 font-semibold text-[var(--jet)]">No pudimos cargar los períodos</h2>
          <p className="mx-auto mt-2 max-w-md text-sm leading-6 text-[var(--ash)]">Comprueba tu conexión e inténtalo nuevamente. No se realizó ningún cambio.</p>
          <button onClick={api.recargar} className="mt-5 inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-xl bg-[var(--pb)] px-4 text-sm font-medium text-white sm:w-auto"><RefreshCw size={16} /> Reintentar</button>
        </section>
      ) : ordenados.length ? (
        <section className="grid grid-cols-1 gap-4 lg:grid-cols-2" aria-label="Períodos registrados">
          {ordenados.map(periodo => <PeriodoEscolarCard key={periodo.id} periodo={periodo} busy={api.changingId === periodo.id} onEdit={() => abrirEditar(periodo)} onActivate={() => setConfirmarActivacion(periodo)} onClose={() => api.prepararCierre(periodo.id)} />)}
        </section>
      ) : (
        <section className="rounded-2xl border border-dashed border-[var(--border-md)] bg-white px-4 py-14 text-center"><CalendarPlus size={38} className="mx-auto text-[var(--pb)] opacity-60" /><h2 className="mt-4 text-lg font-semibold text-[var(--jet)]">Todavía no hay períodos escolares</h2><p className="mx-auto mt-2 max-w-md text-sm leading-6 text-[var(--ash)]">Crea el primer período para habilitar grados, materias, lapsos, notas y asistencia en esta sede.</p>{puedeGestionar && <button onClick={abrirNuevo} className="mt-5 min-h-11 w-full rounded-xl bg-[var(--pb)] px-4 text-sm font-medium text-white sm:w-auto"><Plus size={16} className="mr-2 inline" />Crear primer período</button>}</section>
      )}

      {puedeGestionar && sedeId && <button onClick={abrirNuevo} className="fixed bottom-5 right-4 z-30 flex min-h-12 items-center gap-2 rounded-full bg-[var(--pb)] px-5 text-sm font-medium text-white shadow-lg sm:hidden"><Plus size={18} /> Nuevo período</button>}

      <ModalPeriodoEscolar open={modal} periodo={editando} sedeId={sedeId} saving={api.saving} onClose={() => setModal(false)} onSave={guardar} />
      <ModalCerrarPeriodo resumen={api.resumenCierre} busy={Boolean(api.changingId)} onClose={() => api.setResumenCierre(null)} onConfirm={() => api.cerrar(api.resumenCierre.periodo.id)} />
      {confirmarActivacion && <Modal open onClose={() => setConfirmarActivacion(null)} titulo="Activar período escolar" size="sm" footer={<><button onClick={() => setConfirmarActivacion(null)} className="min-h-11 w-full rounded-xl border border-[var(--border-md)] px-4 text-sm sm:w-auto">Cancelar</button><button onClick={async () => { if (await api.activar(confirmarActivacion.id)) setConfirmarActivacion(null); }} disabled={Boolean(api.changingId)} className="min-h-11 w-full rounded-xl bg-[var(--pb)] px-4 text-sm font-medium text-white disabled:opacity-50 sm:w-auto">Activar período</button></>}><p className="text-sm leading-6 text-[var(--ash)]">Al activar <strong className="text-[var(--jet)]">{confirmarActivacion.nombre}</strong>, los módulos de Notas, Asistencia y Boletines lo seleccionarán automáticamente. Si existe otro período activo, primero deberás cerrarlo.</p></Modal>}
    </main>
  );
}
