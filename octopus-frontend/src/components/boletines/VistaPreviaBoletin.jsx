import { useEffect, useMemo, useState } from 'react';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import { AlertCircle, ChevronLeft, ChevronRight, Download, FileText, Loader2, RefreshCw } from 'lucide-react';
import { Card } from '../ui/Card';
import { TablaScroll } from '../ui/TablaScroll';
import { construirFilasBoletinMediaGeneral } from '../../utils/boletinPdf';
import { mostrarCedula } from '../../utils/cedulaEscolar';
import { INPUT_STYLE } from '../../constants/styles';

const formatearDecimal2 = (valor) => {
  if (valor === undefined || valor === null || valor === '') return '—';
  const num = Number(valor);
  return Number.isFinite(num) ? num.toFixed(2) : String(valor);
};

export function VistaPreviaBoletin({
  datosPdf,
  loading = false,
  error = null,
  onReintentar,
  onDescargarPdf,
  descargando = false,
}) {
  const estudiantes = useMemo(
    () => (Array.isArray(datosPdf?.estudiantes) ? datosPdf.estudiantes : []),
    [datosPdf],
  );
  const [indiceActual, setIndiceActual] = useState(0);

  useEffect(() => {
    setIndiceActual(0);
  }, [datosPdf?.lote?.id, estudiantes.length]);

  if (loading) {
    return (
      <Card>
        <div
          className="space-y-4 animate-pulse"
          aria-busy="true"
          aria-label="Cargando vista previa del boletín"
        >
          <div className="h-10 rounded-lg w-full" style={{ background: 'var(--border)' }} />
          <div className="h-24 rounded-xl w-full" style={{ background: 'var(--border)' }} />
          <div className="h-48 rounded-xl w-full" style={{ background: 'var(--border)' }} />
        </div>
      </Card>
    );
  }

  if (error && !datosPdf) {
    return (
      <Card>
        <div className="py-10 text-center space-y-3" role="alert">
          <AlertCircle size={36} className="mx-auto text-red-500 opacity-80" aria-hidden="true" />
          <div className="space-y-1">
            <p className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>
              No se pudo cargar la vista previa del boletín
            </p>
            <p className="text-xs max-w-md mx-auto" style={{ color: 'var(--ash)' }}>
              {typeof error === 'string' ? error : 'Ocurrió un error al obtener los datos del lote.'}
            </p>
          </div>
          {typeof onReintentar === 'function' && (
            <button
              type="button"
              onClick={onReintentar}
              className="min-h-[44px] inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white transition-all"
              style={{ background: 'var(--pb)' }}
            >
              <RefreshCw size={15} aria-hidden="true" />
              Reintentar
            </button>
          )}
        </div>
      </Card>
    );
  }

  if (!datosPdf) {
    return (
      <Card>
        <div className="py-10 text-center" style={{ color: 'var(--ash)' }}>
          <FileText size={36} className="mx-auto mb-2.5 opacity-40" aria-hidden="true" />
          <p className="text-sm">
            Genera la vista previa para revisar exactamente cómo saldrá cada boletín en el PDF.
          </p>
        </div>
      </Card>
    );
  }

  if (estudiantes.length === 0) {
    return (
      <Card>
        <div className="py-10 text-center" style={{ color: 'var(--ash)' }}>
          <FileText size={36} className="mx-auto mb-2.5 opacity-40" aria-hidden="true" />
          <p className="text-sm">
            No hay estudiantes incluidos en el lote para generar la vista previa.
          </p>
        </div>
      </Card>
    );
  }

  const indiceSeguro = Math.min(indiceActual, estudiantes.length - 1);
  const estudiante = estudiantes[indiceSeguro];
  const colegio = datosPdf.colegio || {};
  const configuracion = datosPdf.configuracion || {};
  const indicadores = configuracion.indicadores || {};
  const firmante = configuracion.firmante || {};
  const lote = datosPdf.lote || {};
  const lapsos = Array.isArray(datosPdf.lapsos) ? datosPdf.lapsos : [];
  const resumenSeccion = datosPdf.resumen_seccion || {};

  const tabla = construirFilasBoletinMediaGeneral(estudiante.materias || [], lapsos);
  const nombreFirmante = [firmante.nombres, firmante.apellidos].filter(Boolean).join(' ').trim();
  const cargoFirmante = firmante.cargo || 'Director(a)';
  const cedulaEstudiante =
    estudiante.cedula || mostrarCedula(estudiante.cedula_escolar, 'N/A');
  const subtituloEncabezado = (configuracion.subtitulo_encabezado ?? '').trim();
  const piePagina = (configuracion.pie_pagina || '').trim();
  const fechaGenerado = format(new Date(), "dd 'de' MMMM yyyy", { locale: es });

  const tarjetas = [
    {
      id: 'promedio-estudiante',
      label: 'Promedio estudiante',
      valor: formatearDecimal2(estudiante.promedio_estudiante),
    },
  ];
  if (indicadores.mostrar_promedio_seccion !== false) {
    tarjetas.push({
      id: 'promedio-seccion',
      label: 'Promedio sección',
      valor: formatearDecimal2(resumenSeccion.promedio_seccion),
    });
  }
  if (indicadores.mostrar_posicion_seccion !== false) {
    tarjetas.push({
      id: 'posicion',
      label: 'Posición',
      valor:
        estudiante.posicion != null && estudiante.posicion !== ''
          ? `${estudiante.posicion}°`
          : '—',
    });
  }
  if (indicadores.mostrar_inasistencias !== false) {
    tarjetas.push({
      id: 'inasistencias',
      label: 'Inasistencias',
      valor: estudiante.asistencia?.inasistencias ?? '—',
    });
  }
  if (indicadores.mostrar_retardos === true) {
    tarjetas.push({
      id: 'retardos',
      label: 'Retardos',
      valor: estudiante.asistencia?.retardos ?? '—',
    });
  }

  return (
    <div className="space-y-4">
      {/* Barra de navegación entre estudiantes + botón descarga PDF */}
      <Card>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div className="flex-1 min-w-0">
            <label
              htmlFor="preview-estudiante-select"
              className="block text-xs font-medium mb-1.5"
              style={{ color: 'var(--jet-mid)' }}
            >
              Estudiante en vista previa ({indiceSeguro + 1} de {estudiantes.length})
            </label>
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <select
                id="preview-estudiante-select"
                value={indiceSeguro}
                onChange={(e) => setIndiceActual(Number(e.target.value))}
                className="w-full sm:max-w-sm min-h-11 rounded-lg bg-white px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
                style={INPUT_STYLE}
              >
                {estudiantes.map((est, idx) => (
                  <option key={est.alumno_id ?? idx} value={idx}>
                    {idx + 1}. {est.nombre_completo}
                  </option>
                ))}
              </select>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setIndiceActual((i) => Math.max(0, i - 1))}
                  disabled={indiceSeguro === 0}
                  aria-label="Estudiante anterior"
                  className="min-h-[44px] min-w-[44px] inline-flex items-center justify-center rounded-lg transition-colors disabled:opacity-40"
                  style={{
                    background: 'var(--surface)',
                    border: '1px solid var(--border-md)',
                    color: 'var(--jet)',
                  }}
                >
                  <ChevronLeft size={18} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={() => setIndiceActual((i) => Math.min(estudiantes.length - 1, i + 1))}
                  disabled={indiceSeguro >= estudiantes.length - 1}
                  aria-label="Estudiante siguiente"
                  className="min-h-[44px] min-w-[44px] inline-flex items-center justify-center rounded-lg transition-colors disabled:opacity-40"
                  style={{
                    background: 'var(--surface)',
                    border: '1px solid var(--border-md)',
                    color: 'var(--jet)',
                  }}
                >
                  <ChevronRight size={18} aria-hidden="true" />
                </button>
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={() => onDescargarPdf?.(datosPdf)}
            disabled={descargando}
            className="w-full sm:w-auto min-h-[44px] inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white transition-all disabled:opacity-50"
            style={{ background: '#15803d' }}
          >
            {descargando ? (
              <Loader2 size={16} className="animate-spin" aria-hidden="true" />
            ) : (
              <Download size={16} aria-hidden="true" />
            )}
            Descargar PDF del lote
          </button>
        </div>
      </Card>

      {/* Hoja de vista previa en marco A4 realista fiel al PDF */}
      <div className="bg-slate-100/70 p-3 sm:p-6 rounded-2xl">
        <Card padding="none" className="overflow-hidden max-w-[820px] mx-auto shadow-md bg-white">
          {/* Membrete editorial institucional */}
          <div className="h-1.5 w-full" style={{ background: 'var(--pb)' }} aria-hidden="true" />
          <div
            className="px-4 py-4 sm:px-6 sm:py-5 text-center"
            style={{ background: '#f8fafc', borderBottom: '1px solid #cbd5e1' }}
          >
            <p className="font-bold text-base sm:text-lg" style={{ color: 'var(--pb)' }}>
              {colegio.nombre_colegio || 'Institución Educativa'}
            </p>
            {(colegio.rif || colegio.direccion_colegio || colegio.direccion) && (
              <p className="text-xs mt-0.5" style={{ color: '#64748b' }}>
                {[colegio.rif ? `RIF: ${colegio.rif}` : '', colegio.direccion_colegio || colegio.direccion || '']
                  .filter(Boolean)
                  .join(' · ')}
              </p>
            )}
            <p className="text-sm font-bold mt-2" style={{ color: '#0f172a' }}>
              {configuracion.titulo_encabezado || 'BOLETÍN INFORMATIVO DE RENDIMIENTO ACADÉMICO'}
            </p>
            {subtituloEncabezado && (
              <p className="text-xs mt-0.5" style={{ color: '#475569' }}>
                {subtituloEncabezado}
              </p>
            )}
          </div>

          {/* Datos del estudiante */}
          <div
            className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 px-4 py-4 sm:px-6"
            style={{ borderBottom: '0.5px solid var(--border-md)', background: 'var(--surface)' }}
          >
            <div>
              <p className="text-[10px] uppercase tracking-widest font-bold" style={{ color: 'var(--ash)' }}>
                Estudiante
              </p>
              <p className="text-sm font-semibold mt-0.5" style={{ color: 'var(--jet)' }}>
                {estudiante.nombre_completo}
              </p>
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-widest font-bold" style={{ color: 'var(--ash)' }}>
                Cédula
              </p>
              <p className="text-sm font-medium mt-0.5" style={{ color: 'var(--jet)' }}>
                {cedulaEstudiante}
              </p>
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-widest font-bold" style={{ color: 'var(--ash)' }}>
                Grado / Sección
              </p>
              <p className="text-sm font-medium mt-0.5" style={{ color: 'var(--jet)' }}>
                {estudiante.grado_nombre || lote.grado_nombre || 'N/A'}
              </p>
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-widest font-bold" style={{ color: 'var(--ash)' }}>
                Período Escolar
              </p>
              <p className="text-sm font-medium mt-0.5" style={{ color: 'var(--jet)' }}>
                {lote.periodo_nombre || 'N/A'}
              </p>
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-widest font-bold" style={{ color: 'var(--ash)' }}>
                Lapso Evaluado
              </p>
              <p className="text-sm font-medium mt-0.5" style={{ color: 'var(--jet)' }}>
                {lote.lapso_nombre || 'N/A'}
              </p>
            </div>
          </div>

          {/* Tabla de 3 lapsos + Definitiva */}
          <div className="p-4 sm:p-6">
            <TablaScroll>
              <table className="w-full min-w-[540px] border-collapse text-sm">
                <thead>
                  <tr style={{ background: 'var(--pb)', color: '#fff' }}>
                    {tabla.head.map((col, idx) => (
                      <th
                        key={col}
                        className={`px-3 py-2.5 text-xs font-semibold uppercase tracking-wide ${
                          idx === 0 ? 'text-left' : 'text-center'
                        }`}
                      >
                        {col}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {tabla.body.map((fila, rIdx) => (
                    <tr
                      key={`${fila[0]}-${rIdx}`}
                      style={{
                        borderBottom: '0.5px solid var(--border)',
                        background: rIdx % 2 === 1 ? 'var(--surface)' : '#fff',
                      }}
                    >
                      <td className="px-3 py-2.5 font-medium" style={{ color: 'var(--jet)' }}>
                        {fila[0]}
                      </td>
                      {fila.slice(1).map((celda, cIdx) => {
                        const esDef = cIdx === 3;
                        const esNE = celda === 'N/E';
                        const esGuion = celda === '—';
                        return (
                          <td
                            key={cIdx}
                            className={`px-3 py-2.5 text-center tabular-nums ${
                              esDef || esNE ? 'font-bold' : ''
                            }`}
                            style={{
                              background: esDef ? '#f0f5fa' : undefined,
                              color: esNE
                                ? '#b45309'
                                : esGuion
                                  ? '#94a3b8'
                                  : esDef
                                    ? 'var(--pb)'
                                    : 'var(--jet-mid)',
                            }}
                          >
                            {celda}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </TablaScroll>

            {/* Tarjetas de resumen condicionales */}
            <div
              className={`grid gap-3 mt-5 ${
                tarjetas.length >= 5
                  ? 'grid-cols-2 sm:grid-cols-3 lg:grid-cols-5'
                  : 'grid-cols-2 sm:grid-cols-2 lg:grid-cols-4'
              }`}
            >
              {tarjetas.map((t) => (
                <div
                  key={t.id}
                  className="rounded-xl p-3 text-center"
                  style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
                >
                  <p className="text-[11px] uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
                    {t.label}
                  </p>
                  <p className="text-lg font-bold mt-1 tabular-nums" style={{ color: 'var(--pb)' }}>
                    {t.valor}
                  </p>
                </div>
              ))}
            </div>

            {/* Observaciones del profesor guía */}
            {indicadores.mostrar_observaciones !== false && (
              <div
                className="mt-5 rounded-xl p-4"
                style={{ background: '#fff', border: '1px solid var(--border)' }}
              >
                <p className="text-[11px] uppercase tracking-wider font-bold mb-1.5" style={{ color: 'var(--pb)' }}>
                  Observaciones del profesor guía
                </p>
                <p className="text-sm whitespace-pre-line" style={{ color: 'var(--jet)' }}>
                  {(estudiante.observacion || '').trim() || 'Sin observaciones registradas.'}
                </p>
              </div>
            )}

            {/* Bloque de firmas */}
            <div
              className="mt-6 pt-6 grid grid-cols-1 sm:grid-cols-2 gap-6"
              style={{ borderTop: '0.5px solid var(--border-md)' }}
            >
              <div className="text-center">
                <div className="mx-auto w-48 border-t pt-2" style={{ borderColor: 'var(--ash)' }}>
                  <p className="text-xs font-medium" style={{ color: 'var(--jet-mid)' }}>
                    Firma del Representante
                  </p>
                </div>
              </div>
              <div className="text-center">
                <div className="mx-auto w-56 border-t pt-2" style={{ borderColor: 'var(--ash)' }}>
                  <p className="text-xs font-semibold" style={{ color: 'var(--jet)' }}>
                    {nombreFirmante || cargoFirmante}
                  </p>
                  <p className="text-xs" style={{ color: 'var(--ash)' }}>
                    {[nombreFirmante ? cargoFirmante : '', firmante.cedula ? `C.I.: ${firmante.cedula}` : '']
                      .filter(Boolean)
                      .join(' · ') || 'Firma y Sello del Plantel'}
                  </p>
                </div>
              </div>
            </div>

            {/* Pie de página con fecha de emisión */}
            <p className="mt-5 text-center text-xs" style={{ color: 'var(--ash)' }}>
              {piePagina
                ? `${piePagina} — Emitido el ${fechaGenerado}`
                : `Emitido el ${fechaGenerado} — Octopus ERP`}
            </p>
          </div>
        </Card>
      </div>
    </div>
  );
}
