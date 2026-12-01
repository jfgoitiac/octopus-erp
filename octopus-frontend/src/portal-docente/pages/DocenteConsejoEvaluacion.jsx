import { useCallback, useContext, useEffect, useState } from 'react';
import { ClipboardCheck, RefreshCw } from 'lucide-react';
import { toast } from 'react-toastify';
import { AuthContext } from '../../context/AuthContext';
import { PageHeader } from '../../components/ui/PageHeader';
import { Card } from '../../components/ui/Card';
import MatrizConsejo from '../../components/consejo/MatrizConsejo';
import { listarConsejos } from '../../services/consejoEvaluacionService';
import {
  guardarIndiceConsejosLocal,
  leerIndiceConsejosLocal,
} from '../../utils/consejoOfflineStore';

export default function DocenteConsejoEvaluacion() {
  const auth = useContext(AuthContext);
  const user = auth?.user;
  const userScopeId = user?.username || user?.id || 'anon';
  const [consejos, setConsejos] = useState([]);
  const [consejoActivo, setConsejoActivo] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshKey, setRefreshKey] = useState(0);

  const cargar = useCallback(async () => {
    setLoading(true);
    try {
      const { data } = await listarConsejos();
      const lista = Array.isArray(data) ? data : [];
      setConsejos(lista);
      setConsejoActivo((prev) => {
        const next = !prev ? (lista[0] || null) : (lista.find((c) => c.id === prev.id) || lista[0] || null);
        guardarIndiceConsejosLocal({ userId: userScopeId, consejos: lista, activoId: next?.id ?? null });
        return next;
      });
      setRefreshKey((k) => k + 1);
    } catch (err) {
      const cache = await leerIndiceConsejosLocal({ userId: userScopeId });
      if (cache?.consejos?.length) {
        setConsejos(cache.consejos);
        setConsejoActivo(cache.consejos.find((c) => c.id === cache.activoId) || cache.consejos[0]);
      } else {
        toast.error(err?.response?.data?.error || 'No se pudieron cargar tus consejos de evaluación.');
      }
    } finally {
      setLoading(false);
    }
  }, [userScopeId]);

  useEffect(() => {
    let cancelado = false;
    (async () => {
      if (!cancelado) await cargar();
    })();
    return () => {
      cancelado = true;
    };
  }, [cargar]);

  return (
    <div className="space-y-5 min-w-0 max-w-full overflow-x-hidden animate-fadeIn">
      <PageHeader
        titulo="Consejo de Evaluación (Docente)"
        descripcion="Consulta calificaciones, propón ajustes fundamentados y aprueba cambios en tus materias asignadas"
        acciones={(
          <button
            type="button"
            onClick={cargar}
            disabled={loading}
            className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-3.5 py-2.5 rounded-lg text-sm font-medium min-h-[44px] bg-white"
            style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
          >
            <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
            Actualizar
          </button>
        )}
      />

      {consejos.length > 0 && (
        <div className="max-w-md">
          <label
            htmlFor="docente-consejo-select"
            className="block text-[11px] uppercase tracking-widest mb-1.5"
            style={{ color: 'var(--ash)' }}
          >
            Sesión de consejo
          </label>
          <select
            id="docente-consejo-select"
            value={consejoActivo?.id || ''}
            onChange={(e) => {
              const found = consejos.find((c) => String(c.id) === e.target.value);
              setConsejoActivo(found || null);
            }}
            className="w-full px-3 py-2.5 rounded-lg text-sm bg-white min-h-[44px]"
            style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
          >
            {consejos.map((c) => (
              <option key={c.id} value={c.id}>
                {c.grado_nombre} — {c.lapso_nombre} ({c.estado})
              </option>
            ))}
          </select>
        </div>
      )}

      {!loading && !consejoActivo && (
        <Card>
          <div className="py-10 text-center space-y-2">
            <ClipboardCheck size={30} className="mx-auto" style={{ color: 'var(--ash)' }} />
            <p className="text-sm font-medium" style={{ color: 'var(--jet)' }}>
              No tienes sesiones de consejo activas en este momento.
            </p>
          </div>
        </Card>
      )}

      {consejoActivo && (
        <MatrizConsejo councilId={consejoActivo.id} esGestor={false} refreshKey={refreshKey} />
      )}
    </div>
  );
}
