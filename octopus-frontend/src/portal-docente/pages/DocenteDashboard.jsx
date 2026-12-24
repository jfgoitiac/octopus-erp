import { useContext, useMemo } from 'react';
import { Link } from 'react-router-dom';
import { BookOpen, MessageCircle, AlertTriangle, RefreshCw } from 'lucide-react';

import { AuthContext } from '../../context/AuthContext';
import { useDocenteMisMaterias } from '../hooks/useDocenteMisMaterias';
import { useDocenteConversaciones } from '../hooks/useDocenteConversaciones';
import { useDocenteIncidentes } from '../hooks/useDocenteIncidentes';
import { useDocenteHorarioSemana } from '../hooks/useDocenteHorarioSemana';
import { useDocenteProgresoNotas } from '../hooks/useDocenteProgresoNotas';
import { useDocenteAlertasRiesgo } from '../hooks/useDocenteAlertasRiesgo';
import { useDocenteRadarCierreLapso } from '../hooks/useDocenteRadarCierreLapso';
import SkeletonCard from '../../portal/components/SkeletonCard';

import { WidgetErrorCard } from '../components/widgets/shared';
import WidgetHero from '../components/widgets/WidgetHero';
import WidgetPerfilDocente from '../components/widgets/WidgetPerfilDocente';
import WidgetAccionesRapidas from '../components/widgets/WidgetAccionesRapidas';
import WidgetActividadSemana from '../components/widgets/WidgetActividadSemana';
import WidgetCalendario from '../components/widgets/WidgetCalendario';
import WidgetMensajes from '../components/widgets/WidgetMensajes';
import WidgetMateriasTabla from '../components/widgets/WidgetMateriasTabla';
import WidgetProximasClases from '../components/widgets/WidgetProximasClases';
import WidgetProgresoNotas from '../components/widgets/WidgetProgresoNotas';
import WidgetIncidentes from '../components/widgets/WidgetIncidentes';
import WidgetPendientesHoy from '../components/widgets/WidgetPendientesHoy';

const KpiResumenCard = ({ icon: Icon, label, value, to, loading, error, stale, onReintentar }) => {
  if (loading) {
    return <SkeletonCard lines={1} />;
  }
  if (error && !stale) {
    return (
      <div
        role="alert"
        className="bg-[var(--surface)] rounded-2xl border border-[var(--red)]/30 p-3 flex flex-col items-center justify-center gap-1.5 text-center min-h-[44px]"
      >
        <p className="text-xs font-medium text-[var(--red)]">{label}</p>
        <button
          type="button"
          onClick={onReintentar}
          className="inline-flex min-h-[44px] items-center gap-1 text-xs font-semibold text-[var(--docente-primary)] hover:underline px-2"
        >
          <RefreshCw size={12} aria-hidden="true" /> Reintentar
        </button>
      </div>
    );
  }
  return (
    <Link
      to={to}
      className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] p-3 flex flex-col items-center gap-1.5 text-center hover:border-[var(--docente-primary)]/40 transition-colors min-h-[44px]"
    >
      <div className="w-8 h-8 rounded-lg flex items-center justify-center bg-[var(--docente-primary)]/10 text-[var(--docente-primary)]">
        <Icon size={16} aria-hidden="true" />
      </div>
      <p className="text-2xl font-bold text-[var(--jet)] leading-none">{value}</p>
      <p className="text-xs text-[var(--ash)] mt-0.5">
        {label}{stale ? ' · desact.' : ''}
      </p>
    </Link>
  );
};

const DocenteDashboard = () => {
  const { user } = useContext(AuthContext);
  const {
    materias, loading: loadingMaterias, error: errorMaterias, stale: staleMaterias,
    calculadoEn: calcMaterias, refetch: refetchMaterias,
  } = useDocenteMisMaterias();
  const {
    conversaciones, mensajes, loading: loadingConversaciones, error: errorConversaciones,
    stale: staleConversaciones, calculadoEn: calcConversaciones, refetch: refetchConversaciones,
  } = useDocenteConversaciones();
  const {
    incidentes, loading: loadingIncidentes, error: errorIncidentes, stale: staleIncidentes,
    calculadoEn: calcIncidentes, refetch: refetchIncidentes,
  } = useDocenteIncidentes();
  const {
    proximasClases, loading: loadingHorario, error: errorHorario, stale: staleHorario,
    calculadoEn: calcHorario, refetch: refetchHorario,
  } = useDocenteHorarioSemana(4);
  const {
    progreso, lapsoActivo, loading: loadingNotas, error: errorNotas, stale: staleNotas,
    calculadoEn: calcNotas, refetch: refetchNotas,
  } = useDocenteProgresoNotas(materias);
  const {
    alertasRiesgo, loading: loadingAlertas, error: errorAlertas, stale: staleAlertas,
    calculadoEn: calcAlertas, refetch: refetchAlertas,
  } = useDocenteAlertasRiesgo();
  const {
    radar, loading: loadingRadar, error: errorRadar, stale: staleRadar,
    calculadoEn: calcRadar, refetch: refetchRadar,
  } = useDocenteRadarCierreLapso();

  const mensajesNoLeidos = conversaciones.reduce((acc, c) => acc + (c.noLeidos || 0), 0);
  const cantidadAlumnos = materias.reduce((acc, m) => acc + (m.cantidad_alumnos || 0), 0);

  const ultimaSincronizacion = useMemo(() => {
    const timestamps = [
      calcMaterias, calcConversaciones, calcIncidentes,
      calcHorario, calcNotas, calcAlertas, calcRadar,
    ].filter(Boolean);
    if (timestamps.length === 0) return null;
    return timestamps.sort().at(-1);
  }, [calcMaterias, calcConversaciones, calcIncidentes, calcHorario, calcNotas, calcAlertas, calcRadar]);

  const pendientes = useMemo(() => {
    const items = [];
    (radar?.items_vencidos || []).forEach((item) => items.push({
      id: `vencido-${item.id || item.materia_id}`, level: 'urgente', title: 'Hay notas vencidas por cargar',
      detail: `${item.materia_nombre || 'Materia'} · abre el plan de evaluación`,
      to: `/portal-docente/materias/${item.materia_id}?tab=plan-evaluacion${radar?.lapso?.id ? `&lapso=${radar.lapso.id}` : ''}`,
    }));
    (radar?.materias_sin_plan || []).forEach((item) => items.push({
      id: `plan-${item.materia_id}`, level: 'urgente', title: 'Falta un plan de evaluación',
      detail: `${item.materia_nombre} · ${item.grado_seccion || 'sección asignada'}`,
      to: `/portal-docente/materias/${item.materia_id}?tab=plan-evaluacion`,
    }));
    (alertasRiesgo || []).slice(0, 2).forEach((alerta) => items.push({
      id: `riesgo-${alerta.id}`, level: 'pronto', title: `${alerta.alumno_nombre} requiere seguimiento`,
      detail: `${alerta.materia_nombre} · promedio actual ${alerta.promedio_actual}`,
      to: `/portal-docente/materias/${alerta.materia_id}?tab=notas${alerta.lapso_id ? `&lapso=${alerta.lapso_id}` : ''}`,
    }));
    if (mensajesNoLeidos > 0) items.push({ id: 'mensajes', level: 'normal', title: `${mensajesNoLeidos} mensaje${mensajesNoLeidos === 1 ? '' : 's'} sin leer`, detail: 'Responde a representantes o revisa la conversación.', to: '/portal-docente/mensajes' });
    return items;
  }, [radar, alertasRiesgo, mensajesNoLeidos]);

  const cargandoTodosPendientes = loadingAlertas && loadingRadar && loadingConversaciones;
  const fallaronTodosPendientes =
    !loadingAlertas && !loadingRadar && !loadingConversaciones &&
    Boolean(errorAlertas && !staleAlertas) &&
    Boolean(errorRadar && !staleRadar) &&
    Boolean(errorConversaciones && !staleConversaciones);
  const avisoParcialPendientes = (() => {
    const fallidos = [];
    if (errorRadar) fallidos.push('radar de lapso');
    if (errorAlertas) fallidos.push('alertas de riesgo');
    if (errorConversaciones) fallidos.push('mensajes');
    if (fallidos.length === 0 || fallaronTodosPendientes) return null;
    return `Algunas fuentes no actualizaron (${fallidos.join(', ')}).`;
  })();
  const reintentarPendientes = () => {
    if (errorRadar) refetchRadar();
    if (errorAlertas) refetchAlertas();
    if (errorConversaciones) refetchConversaciones();
  };

  const cargandoActividad = loadingConversaciones && loadingIncidentes;
  const falloTotalActividad =
    !loadingConversaciones && !loadingIncidentes &&
    Boolean(errorConversaciones && !staleConversaciones) &&
    Boolean(errorIncidentes && !staleIncidentes);
  const avisoParcialActividad =
    !falloTotalActividad && (errorConversaciones || errorIncidentes)
      ? 'Mostrando actividad parcial; una fuente falló.'
      : null;
  const reintentarActividad = () => {
    if (errorConversaciones) refetchConversaciones();
    if (errorIncidentes) refetchIncidentes();
  };

  const calcPendientes = [calcRadar, calcAlertas, calcConversaciones].filter(Boolean).sort().at(-1) || null;

  return (
    <div className="space-y-4 md:space-y-0 md:grid md:grid-cols-12 md:gap-4 md:items-stretch">
      <div className="md:col-span-12">
        <WidgetHero
          nombre={user?.nombre}
          proximaClase={proximasClases[0]}
          radar={radar}
          pendientes={pendientes.length}
          loadingPendientes={cargandoTodosPendientes}
          errorPendientes={fallaronTodosPendientes}
          ultimaSincronizacion={ultimaSincronizacion}
        />
      </div>

      <div className="md:col-span-12">
        {cargandoTodosPendientes ? (
          <SkeletonCard lines={4} />
        ) : fallaronTodosPendientes ? (
          <WidgetErrorCard
            title="Pendientes de hoy"
            message="No se pudieron consultar tus pendientes académicos ni mensajes."
            onReintentar={reintentarPendientes}
          />
        ) : (
          <WidgetPendientesHoy
            items={pendientes}
            avisoParcial={avisoParcialPendientes}
            onReintentar={reintentarPendientes}
            calculadoEn={calcPendientes}
          />
        )}
      </div>

      <div className="md:col-span-12">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 sm:gap-3">
          <KpiResumenCard
            icon={BookOpen}
            label="Materias"
            value={materias.length}
            to="/portal-docente/materias"
            loading={loadingMaterias}
            error={errorMaterias}
            stale={staleMaterias}
            onReintentar={refetchMaterias}
          />
          <KpiResumenCard
            icon={MessageCircle}
            label="Sin leer"
            value={mensajesNoLeidos}
            to="/portal-docente/mensajes"
            loading={loadingConversaciones}
            error={errorConversaciones}
            stale={staleConversaciones}
            onReintentar={refetchConversaciones}
          />
          <KpiResumenCard
            icon={AlertTriangle}
            label="Incidentes"
            value={incidentes.length}
            to="/portal-docente/incidentes"
            loading={loadingIncidentes}
            error={errorIncidentes}
            stale={staleIncidentes}
            onReintentar={refetchIncidentes}
          />
        </div>
      </div>

      {/* Acciones rápidas */}
      <div className="md:col-span-12">
        <h2 className="text-xs font-semibold text-[var(--ash)] uppercase tracking-wide mb-2 px-0.5">Acciones frecuentes</h2>
        <WidgetAccionesRapidas />
      </div>

      <div className="md:col-span-5 h-full">
        {loadingHorario ? (
          <SkeletonCard lines={3} />
        ) : errorHorario && !staleHorario ? (
          <WidgetErrorCard title="Próximas clases" message={errorHorario} onReintentar={refetchHorario} />
        ) : (
          <WidgetProximasClases
            proximasClases={proximasClases}
            stale={staleHorario}
            onReintentar={refetchHorario}
            calculadoEn={calcHorario}
          />
        )}
      </div>

      <div className="md:col-span-7 h-full">
        <WidgetCalendario />
      </div>

      <div className="md:col-span-12">
        <h2 className="text-xs font-semibold text-[var(--ash)] uppercase tracking-wide mb-2 px-0.5">Seguimiento académico</h2>
        {loadingNotas || loadingMaterias ? (
          <SkeletonCard lines={3} />
        ) : errorMaterias && !staleMaterias ? (
          <WidgetErrorCard title="Progreso de notas" message="No se pudieron cargar las materias para consultar el progreso." onReintentar={refetchMaterias} />
        ) : errorNotas && !staleNotas ? (
          <WidgetErrorCard title="Progreso de notas" message={errorNotas} onReintentar={refetchNotas} />
        ) : (
          <WidgetProgresoNotas
            progreso={progreso}
            lapsoActivo={lapsoActivo}
            stale={staleNotas}
            onReintentar={refetchNotas}
            calculadoEn={calcNotas}
          />
        )}
      </div>

      <div className="md:col-span-7 h-full">
        {loadingMaterias ? (
          <SkeletonCard lines={3} />
        ) : errorMaterias && !staleMaterias ? (
          <WidgetErrorCard title="Mis materias" message={errorMaterias} onReintentar={refetchMaterias} />
        ) : (
          <WidgetMateriasTabla
            materias={materias.slice(0, 5)}
            stale={staleMaterias}
            onReintentar={refetchMaterias}
            calculadoEn={calcMaterias}
          />
        )}
      </div>

      <div className="md:col-span-5 h-full">
        {loadingConversaciones ? (
          <SkeletonCard lines={3} />
        ) : errorConversaciones && !staleConversaciones ? (
          <WidgetErrorCard title="Mensajes recientes" message={errorConversaciones} onReintentar={refetchConversaciones} />
        ) : (
          <WidgetMensajes
            conversaciones={conversaciones}
            stale={staleConversaciones}
            onReintentar={refetchConversaciones}
            calculadoEn={calcConversaciones}
            className="h-full"
          />
        )}
      </div>

      <div className="md:col-span-6 h-full">
        {loadingIncidentes ? (
          <SkeletonCard lines={3} />
        ) : errorIncidentes && !staleIncidentes ? (
          <WidgetErrorCard title="Incidentes recientes" message={errorIncidentes} onReintentar={refetchIncidentes} />
        ) : (
          <WidgetIncidentes
            incidentes={incidentes}
            stale={staleIncidentes}
            onReintentar={refetchIncidentes}
            calculadoEn={calcIncidentes}
          />
        )}
      </div>

      <div className="md:col-span-3 h-full">
        {cargandoActividad ? (
          <SkeletonCard lines={3} />
        ) : falloTotalActividad ? (
          <WidgetErrorCard
            title="Actividad de la semana"
            message="No se pudo cargar la actividad reciente."
            onReintentar={reintentarActividad}
          />
        ) : (
          <WidgetActividadSemana
            mensajes={mensajes}
            incidentes={incidentes}
            avisoParcial={avisoParcialActividad}
            onReintentar={reintentarActividad}
          />
        )}
      </div>

      <div className="md:col-span-3 h-full">
        {loadingMaterias ? (
          <SkeletonCard lines={2} />
        ) : errorMaterias && !staleMaterias ? (
          <WidgetErrorCard title="Mi perfil" message="No se pudo cargar el resumen de carga docente." onReintentar={refetchMaterias} />
        ) : (
          <WidgetPerfilDocente nombre={user?.nombre} cantidadMaterias={materias.length} cantidadAlumnos={cantidadAlumnos} />
        )}
      </div>
    </div>
  );
};

export default DocenteDashboard;
