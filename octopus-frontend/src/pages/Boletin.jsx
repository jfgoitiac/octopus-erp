import { useRef, useEffect, useMemo } from 'react';
import { Link } from 'react-router-dom';
import { toast } from 'react-toastify';
import { Download, Eye, Search, User, Loader2, GraduationCap, Settings, FileStack } from 'lucide-react';
import { useBoletin } from '../hooks/useBoletin';
import { useInstitucionPDF } from '../hooks/useInstitucionPDF';
import { generarBoletinPDF } from '../utils/boletinPdf';
import { normalizarInstitucionDocumento } from '../utils/institucionDocumento';
import { formatearCedula } from '../utils/cedulaEscolar';
import { PageHeader } from '../components/ui/PageHeader';
import { Card } from '../components/ui/Card';
import { Tabla } from '../components/ui/Tabla';
import {
  EncabezadoInstitucionalPreview,
  PieInstitucionalPreview,
} from '../components/documentos/EncabezadoInstitucionalPreview';
import { esResultadoProvisional, etiquetaEstadoCalificacion, normalizarCalificacion, resumenProgresoCalificacion, usaEvaluacionesLegacy, valorVisibleCalificacion } from '../utils/calificaciones';
import { PeriodoEscolarSelect } from '../components/academico/PeriodoEscolarSelect';
import { useContextoAcademico } from '../hooks/useContextoAcademico';

const columnasBoletin = (materias = []) => {
  const incluyeLegacy = materias.some(usaEvaluacionesLegacy);
  return [
    { key: 'materia', label: 'Materia' },
    ...(incluyeLegacy ? [1, 2, 3, 4].map(numero => ({
      key: `eval${numero}`, label: `Eval ${numero}`, align: 'center',
    })) : [{ key: 'progreso', label: 'Progreso', align: 'center' }]),
    { key: 'resultado', label: 'Resultado', align: 'center' },
    { key: 'estado', label: 'Estado', align: 'center' },
  ];
};

const inputStyle = {
  border: '0.5px solid var(--border-md)',
  background: '#fff',
  color: 'var(--jet)',
  fontSize: '16px',
};

const CABECERAS_BOLETIN = ['Materia', 'Eval 1', 'Eval 2', 'Eval 3', 'Eval 4', 'Definitiva', 'Aprobado'];

const SkeletonFilaBoletin = () => (
  <tr style={{ borderBottom: '0.5px solid var(--border)' }}>
    {CABECERAS_BOLETIN.map((_, i) => (
      <td key={i} className="px-4 py-3">
        <div className="h-4 rounded animate-pulse" style={{ background: 'var(--border-md)' }} />
      </td>
    ))}
  </tr>
);

const SkeletonBoletin = () => (
  <div className="rounded-xl overflow-hidden animate-pulse" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
    {/* Header del colegio */}
    <div className="px-6 py-5 text-center space-y-2" style={{ background: 'var(--pb)' }}>
      <div className="h-5 w-56 rounded mx-auto" style={{ background: 'rgba(255,255,255,0.35)' }} />
      <div className="h-3 w-40 rounded mx-auto" style={{ background: 'rgba(255,255,255,0.25)' }} />
    </div>

    {/* Datos del alumno */}
    <div
      className="grid grid-cols-2 md:grid-cols-4 gap-4 px-6 py-4"
      style={{ borderBottom: '0.5px solid var(--border-md)' }}
    >
      {[...Array(4)].map((_, i) => (
        <div key={i} className="space-y-2">
          <div className="h-2.5 w-16 rounded" style={{ background: 'var(--border-md)' }} />
          <div className="h-3.5 w-24 rounded" style={{ background: 'var(--border-md)' }} />
        </div>
      ))}
    </div>

    {/* Tabla de materias */}
    <div className="overflow-x-auto">
      <table className="w-full text-left border-collapse">
        <thead>
          <tr>
            {CABECERAS_BOLETIN.map(h => (
              <th
                key={h}
                className="px-4 py-3 text-[11px] uppercase tracking-widest"
                style={{ color: 'var(--ash)', background: 'var(--porcelain)', borderBottom: '0.5px solid var(--border-md)' }}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {[...Array(5)].map((_, i) => <SkeletonFilaBoletin key={i} />)}
        </tbody>
      </table>
    </div>
  </div>
);

const Boletin = () => {
  const contexto = useContextoAcademico();
  const institucion = useInstitucionPDF(contexto.sedeId);
  const institucionCargando = Boolean(institucion?.loading);
  const {
    busqueda, alumnos, busquedaLoading, alumnoSeleccionado,
    lapsos, lapsoId, boletin, loading, showDropdown, promedioGeneral,
    setShowDropdown, handleChangeBusqueda, handleChangeLapso,
    handleSelectAlumno, handleVistaPrev,
  } = useBoletin({ periodoId: contexto.periodoId, sedeId: contexto.sedeId });
  const columnas = columnasBoletin(boletin?.materias);
  const incluyeLegacy = columnas.some(columna => columna.key === 'eval1');
  const institucionBoletin = useMemo(
    () => normalizarInstitucionDocumento(institucion, boletin?.colegio),
    [institucion, boletin?.colegio],
  );

  const handleDescargarPDF = () => {
    if (!boletin || loading || institucionCargando) return;
    try {
      generarBoletinPDF(boletin, institucion);
    } catch {
      toast.error('No se pudo generar el PDF del boletín.');
    }
  };

  const searchRef = useRef(null);

  // Cerrar dropdown al hacer click fuera del buscador
  useEffect(() => {
    if (!showDropdown) return;
    const handler = (e) => {
      if (searchRef.current && !searchRef.current.contains(e.target)) {
        setShowDropdown(false);
      }
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, [showDropdown, setShowDropdown]);

  return (
    <div className="animate-fadeIn">
      <PageHeader
        titulo="Boletines de Calificaciones"
        descripcion="Genera y descarga el boletín académico de cada alumno"
        acciones={
          <div className="flex flex-col sm:flex-row gap-2 w-full sm:w-auto">
            <Link
              to="/boletines/lotes"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2 min-h-[44px] rounded-lg text-sm font-medium text-white transition-colors outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={{ background: 'var(--pb)' }}
            >
              <FileStack size={16} aria-hidden="true" />
              Lotes Media General
            </Link>
            <Link
              to="/boletines/configuracion"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2 min-h-[44px] rounded-lg text-sm font-medium transition-colors outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--border-md)',
                color: 'var(--jet)',
              }}
            >
              <Settings size={16} aria-hidden="true" />
              Configurar boletines
            </Link>
          </div>
        }
      />

      {/* Filtros */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <PeriodoEscolarSelect
          id="boletin-periodo"
          periodos={contexto.periodos}
          value={contexto.periodoId}
          onChange={contexto.setPeriodoId}
          loading={contexto.loadingPeriodos}
        />
        {/* Buscador alumno */}
        <div className="relative lg:col-span-2" ref={searchRef}>
          <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>
            Buscar Alumno
          </label>
          <div className="relative">
            <Search className="absolute left-3 top-2.5" size={16} style={{ color: 'var(--ash)' }} />
            <input
              type="text"
              placeholder="Nombre o cédula escolar..."
              className="w-full pl-9 pr-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
              style={inputStyle}
              value={busqueda}
              onChange={e => handleChangeBusqueda(e.target.value)}
            />
            {busquedaLoading && (
              <Loader2 size={14} className="absolute right-3 top-2.5 animate-spin" style={{ color: 'var(--pb)' }} />
            )}
          </div>

          {showDropdown && (
            <div
              className="absolute top-full left-0 right-0 z-50 mt-1 rounded-xl shadow-xl overflow-hidden"
              style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
            >
              {alumnos.length > 0 ? (
                alumnos.slice(0, 8).map(a => (
                  <button
                    key={a.id}
                    type="button"
                    className="w-full text-left px-4 py-2.5 text-sm flex items-center gap-3 transition-colors outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[var(--pb)]/40"
                    style={{ color: 'var(--jet)', borderBottom: '0.5px solid var(--border)' }}
                    onMouseEnter={e => e.currentTarget.style.background = 'var(--pb-light)'}
                    onMouseLeave={e => e.currentTarget.style.background = 'transparent'}
                    onClick={() => handleSelectAlumno(a)}
                  >
                    <User size={15} style={{ color: 'var(--ash)' }} />
                    <span>{a.nombre} {a.apellido}</span>
                    <span className="text-xs ml-auto" style={{ color: 'var(--ash)' }}>
                      {a.grado_seccion || 'Sin grado'}
                    </span>
                  </button>
                ))
              ) : (
                !busquedaLoading && (
                  <p className="px-4 py-3 text-sm" style={{ color: 'var(--ash)' }}>
                    Sin resultados para &quot;{busqueda}&quot;
                  </p>
                )
              )}
            </div>
          )}
        </div>

        {/* Selector lapso */}
        <div>
          <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>
            Lapso
          </label>
          <select
            className="w-full px-3 py-2 rounded-lg text-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40"
            style={inputStyle}
            value={lapsoId}
            onChange={e => handleChangeLapso(e.target.value)}
          >
            <option value="">Seleccionar lapso...</option>
            {lapsos.map(l => (
              <option key={l.id} value={l.id}>{l.nombre} — {l.periodo_detalle?.nombre || l.periodo_escolar}</option>
            ))}
          </select>
        </div>
      </div>

      {/* Acciones */}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-3 mb-6">
        <button
          type="button"
          onClick={handleVistaPrev}
          disabled={loading || !alumnoSeleccionado || !lapsoId}
          className="w-full sm:w-auto flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white transition-all disabled:opacity-50 min-h-[44px] outline-none focus-visible:ring-2 focus-visible:ring-[var(--pb)]/40 hover:enabled:bg-[var(--pb-mid)]"
          style={{ background: 'var(--pb)' }}
        >
          {loading ? <Loader2 size={16} className="animate-spin" /> : <Eye size={16} />}
          {loading ? 'Cargando...' : 'Vista previa'}
        </button>

        {boletin && (
          <button
            type="button"
            onClick={handleDescargarPDF}
            disabled={loading || institucionCargando}
            className="w-full sm:w-auto flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white transition-all disabled:opacity-50 min-h-[44px] outline-none focus-visible:ring-2 focus-visible:ring-[var(--green)]/40 hover:enabled:brightness-95"
            style={{ background: 'var(--success, #16a34a)' }}
          >
            <Download size={16} />
            {institucionCargando ? 'Preparando configuración...' : 'Descargar PDF'}
          </button>
        )}
      </div>

      {/* Vista previa del boletín */}
      {loading && <SkeletonBoletin />}

      {!loading && boletin && (
        <div
          className="rounded-2xl border border-slate-200 shadow-sm overflow-hidden bg-white"
          style={{ background: '#ffffff' }}
        >
          {/* Header institucional configurable (unificado con ConfiguracionBoletin) */}
          <EncabezadoInstitucionalPreview
            institucion={institucionBoletin}
            colegio={boletin.colegio}
            titulo={boletin.configuracion?.titulo_encabezado || 'BOLETÍN DE CALIFICACIONES'}
            subtitulo={boletin.configuracion?.subtitulo_encabezado || ''}
            cargando={institucionCargando}
          />

          <div className="p-4 sm:p-6 space-y-5 bg-white">
            {/* Datos del alumno en tarjeta semi redondeada */}
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3 sm:gap-4 p-4 rounded-xl border border-slate-200/90 bg-slate-50/70">
              {[
                { label: 'Alumno', val: `${boletin.alumno?.nombre} ${boletin.alumno?.apellido}` },
                { label: 'Cédula Escolar', val: formatearCedula(boletin.alumno?.cedula_escolar, 'N/A') },
                { label: 'Grado', val: boletin.alumno?.grado_seccion || 'N/A' },
                { label: 'Lapso', val: `${boletin.lapso?.nombre} — ${boletin.lapso?.periodo_escolar}` },
              ].map(item => (
                <div key={item.label}>
                  <p className="text-[10px] uppercase tracking-widest font-bold text-slate-500">
                    {item.label}
                  </p>
                  <p className="text-sm font-medium mt-0.5 text-slate-900">{item.val}</p>
                </div>
              ))}
            </div>

            {/* Tabla de materias con contenedor semi redondeado */}
            <div className="rounded-xl border border-slate-200 overflow-hidden bg-white shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
              <Tabla columnas={columnas} minWidth={incluyeLegacy ? 760 : 520}>
            {[
              ...(boletin.materias || []).map((materia) => {
                const m = normalizarCalificacion(materia);
                const valorVisible = valorVisibleCalificacion(m);
                const provisional = esResultadoProvisional(m);
                return (
                <tr key={m.materia_id ?? m.materia_nombre}>
                  <td className="px-4 py-3 text-sm font-medium" style={{ color: 'var(--jet)' }}>
                    {m.materia_nombre}
                  </td>
                  {incluyeLegacy ? (
                    [m.evaluacion_1, m.evaluacion_2, m.evaluacion_3, m.evaluacion_4].map((v, j) => (
                      <td key={j} className="px-4 py-3 text-sm text-center" style={{ color: 'var(--ash)' }}>
                        {usaEvaluacionesLegacy(m) ? (v ?? '—') : 'No aplica'}
                      </td>
                    ))
                  ) : (
                    <td className="px-4 py-3 text-sm text-center tabular-nums" style={{ color: 'var(--ash)' }}>
                      {resumenProgresoCalificacion(m)}
                    </td>
                  )}
                  <td className="px-4 py-3 text-center">
                    <span
                      className="block text-sm font-bold"
                      style={{ color: m.aprobado === true ? '#16a34a' : m.aprobado === false ? 'var(--red)' : 'var(--ash)' }}
                    >
                      {valorVisible ?? '—'}
                    </span>
                    {provisional && <span className="block text-[10px] font-medium text-amber-700">Provisional</span>}
                  </td>
                  <td className="px-4 py-3 text-center">
                    {m.aprobado === true && (
                      <span className="text-xs font-bold text-green-600" aria-label="Aprobado">Aprobado</span>
                    )}
                    {m.aprobado === false && (
                      <span className="text-xs font-bold" style={{ color: 'var(--red)' }} aria-label="Reprobado">Reprobado</span>
                    )}
                    {m.aprobado == null && (
                      <span className="text-xs" style={{ color: 'var(--ash)' }}>{etiquetaEstadoCalificacion(m.estado)}</span>
                    )}
                  </td>
                </tr>
                );
              }),
              ...(promedioGeneral != null ? [(
                <tr key="promedio-general" style={{ background: 'var(--pb-light)' }}>
                  <td className="px-4 py-3 text-sm font-bold" style={{ color: 'var(--pb)' }}>
                    Promedio General
                  </td>
                  <td colSpan={incluyeLegacy ? 4 : 1} />
                  <td className="px-4 py-3 text-center text-sm font-bold" style={{ color: 'var(--pb)' }}>
                    {promedioGeneral}
                  </td>
                  <td />
                </tr>
              )] : []),
            ]}
            </Tabla>
            </div>

            {/* Asistencia */}
            {boletin.asistencia && (
              <div className="p-4 rounded-xl border border-slate-200/90 bg-slate-50/60 flex flex-wrap gap-6">
                <p className="text-[11px] uppercase tracking-widest font-bold w-full text-slate-500">
                  Asistencia
                </p>
                {[
                  { label: 'Días presentes', val: boletin.asistencia.dias_presentes },
                  { label: 'Total de días', val: boletin.asistencia.total_dias },
                  { label: 'Ausencias', val: boletin.asistencia.ausencias ?? '—' },
                ].map(item => (
                  <div key={item.label} className="text-center">
                    <p className="text-xl font-bold text-slate-900">{item.val ?? '—'}</p>
                    <p className="text-xs text-slate-500">{item.label}</p>
                  </div>
                ))}
              </div>
            )}

            {/* Firmas (unificadas con firmante de ConfiguracionBoletin) */}
            {(() => {
              const firmante = boletin.configuracion?.firmante || {};
              const nombreFirmante = [firmante.nombres, firmante.apellidos].filter(Boolean).join(' ').trim();
              const cargoFirmante = firmante.cargo || 'Director(a)';
              return (
                <div className="pt-6 flex flex-col sm:flex-row gap-8 sm:gap-4 justify-between items-center sm:items-end border-t border-slate-200">
                  <div className="text-center w-full sm:w-auto">
                    <div className="w-40 max-w-full mx-auto border-t border-slate-400 pt-2">
                      <p className="text-xs text-slate-500">Firma del Representante</p>
                    </div>
                  </div>
                  <div className="text-center w-full sm:w-auto">
                    <div className="w-48 max-w-full mx-auto border-t border-slate-400 pt-2">
                      <p className="text-xs font-semibold text-slate-700">{nombreFirmante || cargoFirmante}</p>
                      {(nombreFirmante || firmante.cedula) && (
                        <p className="text-[11px] text-slate-500">
                          {[nombreFirmante ? cargoFirmante : '', firmante.cedula ? `C.I.: ${formatearCedula(firmante.cedula, firmante.cedula)}` : '']
                            .filter(Boolean)
                            .join(' · ')}
                        </p>
                      )}
                    </div>
                  </div>
                </div>
              );
            })()}
          </div>

          {/* Pie de página institucional */}
          <PieInstitucionalPreview
            institucion={institucionBoletin}
            colegio={boletin.colegio}
            cargando={institucionCargando}
          />
        </div>
      )}

      {!loading && !boletin && (
        <Card>
          <div className="py-16 text-center" style={{ color: 'var(--ash)' }}>
            <GraduationCap size={40} className="mx-auto mb-3 opacity-30" />
            <p className="text-sm">Busca un alumno y selecciona un lapso para generar el boletín.</p>
          </div>
        </Card>
      )}
    </div>
  );
};

export default Boletin;
