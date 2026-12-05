import { useEffect, useMemo, useState } from 'react';
import { Loader2, Save, UserCheck, Users } from 'lucide-react';
import { Card } from '../ui/Card';
import { Modal } from '../ui/Modal';
import { INPUT_STYLE } from '../../constants/styles';

const nombreDocente = (docente) => {
  if (!docente) return '';
  if (docente.nombre_completo) return docente.nombre_completo;
  const unido = `${docente.nombre || ''} ${docente.apellido || ''}`.trim();
  return unido || docente.username || `Docente #${docente.id}`;
};

function SkeletonProfesoresGuia() {
  return (
    <Card>
      <div className="animate-pulse space-y-4" aria-busy="true" aria-label="Cargando profesores guía">
        <div className="h-5 w-48 rounded" style={{ background: 'var(--border-md)' }} />
        <div className="h-11 w-full rounded-lg" style={{ background: 'var(--border)' }} />
        <div className="h-5 w-44 rounded mt-4" style={{ background: 'var(--border-md)' }} />
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="h-14 rounded-xl" style={{ background: 'var(--border)' }} />
          ))}
        </div>
      </div>
    </Card>
  );
}

export function ProfesoresGuiaPanel({
  guias = [],
  docentes = [],
  gradoId,
  gradoNombre = '',
  loading,
  saving,
  onGuardar,
}) {
  const [principalId, setPrincipalId] = useState('');
  const [adicionalesIds, setAdicionalesIds] = useState([]);
  const [confirmOpen, setConfirmOpen] = useState(false);

  useEffect(() => {
    const principal = guias.find((g) => g.es_principal && g.activo !== false);
    const adicionales = guias
      .filter((g) => !g.es_principal && g.activo !== false)
      .map((g) => String(g.docente_id));

    setPrincipalId(principal ? String(principal.docente_id) : '');
    setAdicionalesIds(
      principal ? adicionales.filter((id) => id !== String(principal.docente_id)) : [],
    );
  }, [guias]);

  const docentesActivos = useMemo(
    () => docentes.filter((d) => d.activo !== false),
    [docentes],
  );

  const docentesDisponiblesAdicionales = useMemo(
    () => docentesActivos.filter((d) => String(d.id) !== String(principalId)),
    [docentesActivos, principalId],
  );

  if (loading) {
    return <SkeletonProfesoresGuia />;
  }

  if (!gradoId) {
    return (
      <Card>
        <div className="py-12 text-center" style={{ color: 'var(--ash)' }}>
          <Users size={36} className="mx-auto mb-3 opacity-35" />
          <p className="text-sm">Selecciona un período y un grado-sección para asignar profesores guía.</p>
        </div>
      </Card>
    );
  }

  const handleChangePrincipal = (nuevoId) => {
    setPrincipalId(nuevoId);
    if (!nuevoId) {
      setAdicionalesIds([]);
    } else {
      setAdicionalesIds((prev) => prev.filter((id) => id !== nuevoId));
    }
  };

  const toggleAdicional = (docenteIdStr) => {
    if (!principalId || docenteIdStr === principalId) return;
    setAdicionalesIds((prev) =>
      prev.includes(docenteIdStr)
        ? prev.filter((id) => id !== docenteIdStr)
        : [...prev, docenteIdStr],
    );
  };

  const principalSeleccionado = docentesActivos.find((d) => String(d.id) === String(principalId));
  const adicionalesSeleccionados = docentesActivos.filter((d) =>
    adicionalesIds.includes(String(d.id)),
  );

  const handleConfirmarGuardado = async () => {
    const payload = {
      principal_docente_id: principalId ? Number(principalId) : null,
      adicionales_docente_ids: principalId ? adicionalesIds.map((id) => Number(id)) : [],
    };
    const ok = await onGuardar(payload);
    setConfirmOpen(false);
    return ok;
  };

  return (
    <div className="space-y-4">
      <Card
        titulo={`Profesores guía${gradoNombre ? ` — ${gradoNombre}` : ''}`}
        subtitulo="Asigna un profesor guía principal y, opcionalmente, guías adicionales autorizados para redactar observaciones."
      >
        <div className="space-y-6">
          {/* Selector de Profesor Guía Principal */}
          <div>
            <label
              htmlFor="profesor-guia-principal"
              className="block text-xs font-medium mb-1.5"
              style={{ color: 'var(--jet-mid)' }}
            >
              Profesor guía principal
            </label>
            <select
              id="profesor-guia-principal"
              value={principalId}
              onChange={(e) => handleChangePrincipal(e.target.value)}
              disabled={saving}
              className="w-full min-h-11 px-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={INPUT_STYLE}
            >
              <option value="">Sin profesor guía asignado</option>
              {docentesActivos.map((docente) => (
                <option key={docente.id} value={docente.id}>
                  {nombreDocente(docente)}
                  {docente.especialidad ? ` — ${docente.especialidad}` : ''}
                </option>
              ))}
            </select>
          </div>

          {/* Lista de Guías Adicionales */}
          <div>
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-1 mb-2">
              <h4 className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--jet-mid)' }}>
                Profesores guía adicionales
              </h4>
              {!principalId && (
                <span className="text-xs" style={{ color: 'var(--ash)' }}>
                  Selecciona un guía principal para habilitar adicionales.
                </span>
              )}
            </div>

            {docentesDisponiblesAdicionales.length === 0 ? (
              <p className="text-xs py-3" style={{ color: 'var(--ash)' }}>
                No hay otros docentes activos disponibles para asignar como guía adicional.
              </p>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {docentesDisponiblesAdicionales.map((docente) => {
                  const idStr = String(docente.id);
                  const seleccionado = adicionalesIds.includes(idStr);
                  const deshabilitado = !principalId || saving;
                  return (
                    <label
                      key={docente.id}
                      className={`flex items-start gap-3 p-3 rounded-xl transition-colors ${
                        deshabilitado ? 'opacity-55 cursor-not-allowed' : 'cursor-pointer'
                      }`}
                      style={{
                        border: `1px solid ${seleccionado ? 'var(--pb)' : 'var(--border)'}`,
                        background: seleccionado ? 'var(--pb-light)' : 'var(--bg)',
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={seleccionado}
                        disabled={deshabilitado}
                        onChange={() => toggleAdicional(idStr)}
                        aria-label={`Guía adicional: ${nombreDocente(docente)}`}
                        className="mt-0.5 h-4 w-4 accent-[var(--pb)] shrink-0"
                      />
                      <span className="min-w-0">
                        <span className="block text-sm font-medium truncate" style={{ color: 'var(--jet)' }}>
                          {nombreDocente(docente)}
                        </span>
                        {docente.especialidad && (
                          <span className="block text-xs truncate" style={{ color: 'var(--ash)' }}>
                            {docente.especialidad}
                          </span>
                        )}
                      </span>
                    </label>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </Card>

      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-end">
        <button
          type="button"
          onClick={() => setConfirmOpen(true)}
          disabled={saving || !gradoId}
          className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-5 py-2.5 min-h-[44px] rounded-lg text-sm font-medium text-white transition-all disabled:opacity-50 outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
          style={{ background: 'var(--pb)' }}
        >
          {saving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
          {saving ? 'Guardando...' : 'Guardar profesores guía'}
        </button>
      </div>

      <Modal
        open={confirmOpen}
        onClose={() => !saving && setConfirmOpen(false)}
        titulo="Confirmar asignación de profesores guía"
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
              {saving ? <Loader2 size={16} className="animate-spin" /> : <UserCheck size={16} />}
              Confirmar y guardar
            </button>
          </>
        }
      >
        <div className="space-y-3 text-sm" style={{ color: 'var(--ash)' }}>
          <p>
            Se actualizarán los profesores guía de{' '}
            <strong style={{ color: 'var(--jet)' }}>{gradoNombre || 'la sección seleccionada'}</strong>:
          </p>
          <ul className="space-y-1.5 text-xs">
            <li>
              <strong style={{ color: 'var(--jet)' }}>Principal:</strong>{' '}
              {principalSeleccionado ? nombreDocente(principalSeleccionado) : 'Sin asignar'}
            </li>
            <li>
              <strong style={{ color: 'var(--jet)' }}>Adicionales:</strong>{' '}
              {adicionalesSeleccionados.length > 0
                ? adicionalesSeleccionados.map(nombreDocente).join(', ')
                : 'Ninguno'}
            </li>
          </ul>
        </div>
      </Modal>
    </div>
  );
}

export default ProfesoresGuiaPanel;
