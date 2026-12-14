import { TablaNotas } from '../../../components/notas/TablaNotas';

/**
 * Grilla de captura para el motor legacy (Evaluaciones 1–4).
 * Reutiliza TablaNotas detrás de una interfaz uniforme para el workspace.
 */
export function GrillaCalificacionesLegacy({
  filas = [],
  loading = false,
  puedeEditar = false,
  onChange,
}) {
  return (
    <TablaNotas
      notas={filas}
      loading={loading}
      lapsoActivo={puedeEditar}
      onNotaChange={onChange}
    />
  );
}
