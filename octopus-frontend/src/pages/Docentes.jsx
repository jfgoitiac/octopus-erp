import { useContext, useEffect, useMemo, useState } from 'react';
import { UserRound, Plus, Search, GraduationCap, BookOpen } from 'lucide-react';
import apiClient from '../api/apiClient';
import { AuthContext } from '../context/AuthContext';
import { ROLE_GROUPS } from '../constants/roles';
import { ModalDocente } from '../components/docentes/ModalDocente';
import { ModalAsignarMaterias } from '../components/docentes/ModalAsignarMaterias';
import { INPUT_STYLE } from '../constants/styles';
import { useDocentesAdmin } from '../hooks/useDocentesAdmin';
import { fmtFecha } from '../utils/format';
import { PageHeader } from '../components/ui/PageHeader';
import { Card } from '../components/ui/Card';
import { coincideBusqueda } from '../utils/busqueda';
import { GestionProfesoresGuia } from '../components/docentes/GestionProfesoresGuia';

const Docentes = () => {
  const { user } = useContext(AuthContext);
  const soloLectura = !ROLE_GROUPS.ACADEMICO_GESTION.includes((user?.rol || '').toLowerCase().trim());
  const { docentes, loading, saving, crear, actualizar, eliminar, asignarMaterias } = useDocentesAdmin();
  const [filtro, setFiltro] = useState('');
  const [modal, setModal] = useState(null);
  const [modalAsignar, setModalAsignar] = useState(null);
  const [usuariosDocentes, setUsuariosDocentes] = useState([]);

  useEffect(() => {
    // Solo hace falta para crear docentes; el rol de solo lectura no los crea.
    if (soloLectura) return undefined;
    const controller = new AbortController();
    apiClient.get('authentication/users/', { signal: controller.signal })
      .then(res => setUsuariosDocentes((res.data || []).filter(u => u.perfil?.rol === 'docente')))
      .catch(() => {});
    return () => controller.abort();
  }, [soloLectura]);

  const docentesConUsuarioLibre = useMemo(() => {
    const idsConDocente = new Set(docentes.map(d => d.user_id));
    return usuariosDocentes.filter(u => !idsConDocente.has(u.id));
  }, [usuariosDocentes, docentes]);

  const docentesFiltrados = useMemo(() => {
    return docentes.filter(docente => {
      return coincideBusqueda(`${docente.nombre_completo} ${docente.especialidad || ''}`, filtro);
    });
  }, [filtro, docentes]);

  const Contenido = soloLectura ? 'div' : 'button';

  const guardar = async (form) => {
    const ok = form.id ? await actualizar(form) : await crear(form);
    if (ok) setModal(null);
  };

  const borrar = async (id) => {
    const ok = await eliminar(id);
    if (ok) setModal(null);
  };

  const guardarAsignacion = async (id, materiaIds) => {
    const ok = await asignarMaterias(id, materiaIds);
    if (ok) setModalAsignar(null);
  };

  return (
    <div className="animate-fadeIn">
      <PageHeader
        titulo="Docentes"
        descripcion={soloLectura ? 'Consulta los docentes del colegio y sus materias asignadas.' : 'Gestiona los docentes del colegio y sus materias asignadas.'}
        acciones={soloLectura ? null : (
          <button
            type="button"
            onClick={() => setModal({ docente: null })}
            className="flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white w-full sm:w-auto"
            style={{ background: 'var(--pb)' }}
          >
            <Plus size={16} /> Nuevo docente
          </button>
        )}
      />

      <div className="mb-5">
        <label className="relative block max-w-sm">
          <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2" style={{ color: 'var(--ash)' }} />
          <input
            type="search"
            value={filtro}
            onChange={event => setFiltro(event.target.value)}
            placeholder="Buscar por nombre o especialidad"
            className="w-full pl-9 pr-3 py-2 rounded-lg text-sm outline-none"
            style={INPUT_STYLE}
          />
        </label>
      </div>

      <Card padding="none">
        {loading ? (
          <div className="p-5 space-y-3">
            {[1, 2, 3].map(item => <div key={item} className="h-14 rounded-lg animate-pulse" style={{ background: 'var(--border)' }} />)}
          </div>
        ) : docentesFiltrados.length === 0 ? (
          <div className="p-12 text-center" style={{ color: 'var(--ash)' }}>
            <UserRound size={36} className="mx-auto mb-3 opacity-30" />
            <p className="text-sm">{docentes.length ? 'No hay docentes que coincidan con el filtro.' : 'Todavía no hay docentes registrados.'}</p>
          </div>
        ) : (
          <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
            {docentesFiltrados.map(docente => (
              <div
                key={docente.id}
                className="w-full px-4 py-3 flex items-center justify-between gap-4"
              >
                <Contenido
                  {...(soloLectura ? {} : { type: 'button', onClick: () => setModal({ docente }) })}
                  className={`min-w-0 text-left flex-1 transition-opacity ${soloLectura ? '' : 'hover:opacity-80'}`}
                >
                  <p className="text-sm font-semibold truncate" style={{ color: 'var(--jet)' }}>
                    {docente.nombre_completo}
                    {!docente.activo && (
                      <span className="ml-2 text-[10px] px-1.5 py-0.5 rounded-full" style={{ background: 'var(--red-light)', color: 'var(--red)' }}>
                        Inactivo
                      </span>
                    )}
                  </p>
                  <p className="text-xs mt-1 flex items-center gap-1.5 flex-wrap" style={{ color: 'var(--ash)' }}>
                    {docente.especialidad || 'Sin especialidad'}
                    <span aria-hidden="true">·</span>
                    <BookOpen size={13} /> {docente.materias?.length || 0} materia(s)
                    {docente.fecha_ingreso && (
                      <>
                        <span aria-hidden="true">·</span>
                        Ingreso: {fmtFecha(docente.fecha_ingreso)}
                      </>
                    )}
                  </p>
                </Contenido>
                {!soloLectura && (
                  <button
                    type="button"
                    onClick={() => setModalAsignar({ docente })}
                    className="flex-shrink-0 flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium"
                    style={{ border: '0.5px solid var(--border-md)', color: 'var(--pb)' }}
                  >
                    <GraduationCap size={13} /> Asignar materias
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>

      {!soloLectura && <GestionProfesoresGuia docentes={docentes} />}

      {modal && !soloLectura && (
        <ModalDocente
          docente={modal.docente}
          docentesDisponibles={docentesConUsuarioLibre}
          saving={saving}
          onClose={() => setModal(null)}
          onSave={guardar}
          onDelete={borrar}
        />
      )}

      {modalAsignar && !soloLectura && (
        <ModalAsignarMaterias
          docente={modalAsignar.docente}
          saving={saving}
          onClose={() => setModalAsignar(null)}
          onSave={guardarAsignacion}
        />
      )}
    </div>
  );
};

export default Docentes;
