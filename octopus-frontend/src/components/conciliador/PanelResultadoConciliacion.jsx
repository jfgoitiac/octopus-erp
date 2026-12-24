import { Link } from 'react-router-dom';
import {
  CheckCircle2,
  AlertCircle,
  FileSpreadsheet,
  FileText,
  ArrowRight,
  X,
  SlidersHorizontal,
  Layers,
} from 'lucide-react';
import { format, isValid, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';
import { Tabla } from '../ui/Tabla';
import { DetalleConceptoPago } from './DetalleConceptoPago';

const esNumero = (v) => v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v));

const fmtBs = (v) =>
  Number(v).toLocaleString('es-VE', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const formatearFecha = (valor) => {
  if (!valor) return '—';
  if (/^\d{2}\/\d{2}\/\d{4}$/.test(String(valor))) return String(valor);
  try {
    const d = valor instanceof Date ? valor : parseISO(String(valor));
    return isValid(d) ? format(d, 'dd/MM/yyyy', { locale: es }) : String(valor);
  } catch {
    return String(valor);
  }
};

const ESTADO_BADGE = {
  exacta: { label: 'Exacta', color: 'var(--green, #16a34a)', bg: 'var(--green-light, #dcfce7)' },
  conciliada: { label: 'Conciliada', color: 'var(--green, #16a34a)', bg: 'var(--green-light, #dcfce7)' },
  dentro_tolerancia: { label: 'Dentro de tolerancia', color: 'var(--amber-ink, #b45309)', bg: 'var(--yellow-light, #fef3c7)' },
  fuera_tolerancia: { label: 'Fuera de tolerancia', color: 'var(--red, #9e2b25)', bg: 'var(--red-light, #faebea)' },
  ambigua: { label: 'Ambigua', color: 'var(--orange, #c2410c)', bg: 'var(--orange-light, #ffedd5)' },
  requiere_caja: { label: 'Pendiente en caja', color: 'var(--amber-ink, #b45309)', bg: 'var(--yellow-light, #fef3c7)' },
};

const COLUMNAS_TABLA = [
  { key: 'banco', label: 'Banco' },
  { key: 'pagador', label: 'Representante / Estudiantes' },
  { key: 'concepto', label: 'Concepto y período' },
  { key: 'montos', label: 'Montos (Bs.)', align: 'right' },
  { key: 'estado', label: 'Estado' },
];

const extraerAlumnosTexto = (fila) => {
  const fuente = fila?.estudiantes ?? fila?.alumnos ?? fila?.estudiante ?? fila?.alumno;
  if (!fuente) return '';
  if (typeof fuente === 'string') return fuente.trim();
  if (Array.isArray(fuente)) {
    return fuente
      .map((a) => (typeof a === 'object' && a
        ? (a.nombre_completo || [a.nombre, a.apellido].filter(Boolean).join(' ') || a.nombre || '')
        : String(a || '')))
      .map((s) => s.trim())
      .filter(Boolean)
      .join(', ');
  }
  return '';
};

const obtenerMontosFila = (fila) => {
  const montoBanco = fila?.monto_banco_ves ?? fila?.monto_banco ?? fila?.transaccion?.monto ?? null;
  const montoSistema = fila?.monto_sistema_ves ?? fila?.monto_operacion_ves ?? fila?.monto_ves ?? null;
  let diferencia = fila?.diferencia_ves ?? fila?.diferencia ?? fila?.difEfectiva ?? null;
  if (!esNumero(diferencia) && esNumero(montoBanco) && esNumero(montoSistema)) {
    diferencia = Math.round((Number(montoBanco) - Number(montoSistema)) * 100) / 100;
  }
  return { montoBanco, montoSistema, diferencia };
};

function BadgeEstado({ estado }) {
  const clave = String(estado || 'conciliada').trim().toLowerCase();
  const info = ESTADO_BADGE[clave] || ESTADO_BADGE.conciliada;
  return (
    <span
      className="inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold whitespace-nowrap"
      style={{ background: info.bg, color: info.color }}
    >
      {info.label}
    </span>
  );
}

const formatearLote = (lote) => {
  if (!lote) return '';
  if (typeof lote === 'object') {
    const id = lote.id ?? lote.lote_id ?? '';
    const total = lote.total_operaciones;
    if (id !== '' && total !== undefined && total !== null) {
      return `#${id} (${total} op.)`;
    }
    return id !== '' ? `#${id}` : '';
  }
  return String(lote);
};

const formatearOrigen = (origen) => {
  if (origen === 'masiva') return 'Conciliar todos';
  if (origen === 'referencia') return 'Por referencia';
  return String(origen || '');
};

export function PanelResultadoConciliacion({
  resultado,
  onExportarExcel,
  onExportarPdf,
  onLimpiar,
  compacto = false,
}) {
  if (!resultado) return null;

  const {
    origen,
    fecha,
    bancoNombre,
    tolerancia,
    digitos,
    lote,
    conciliadas = [],
    errores = [],
    totalFilasExportables,
  } = resultado;

  const totalConciliadas = conciliadas.length;
  const totalErrores = errores.length;
  const tieneErrores = totalErrores > 0;
  const totalExportables = esNumero(totalFilasExportables) ? Number(totalFilasExportables) : totalConciliadas;

  const loteTexto = formatearLote(lote);
  const origenTexto = formatearOrigen(origen);

  return (
    <section
      aria-label="Resultado de conciliación bancaria"
      className={`w-full min-w-0 rounded-2xl border shadow-sm ${compacto ? 'p-3.5 sm:p-4 space-y-3' : 'p-4 sm:p-5 space-y-4'}`}
      style={{
        background: 'var(--porcelain)',
        borderColor: tieneErrores ? 'rgba(158, 43, 37, 0.28)' : 'rgba(15, 163, 177, 0.30)',
      }}
    >
      {/* Encabezado y resumen de parámetros */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full"
              style={{
                background: tieneErrores ? 'var(--red-light)' : 'var(--green-light)',
                color: tieneErrores ? 'var(--red)' : 'var(--green)',
              }}
            >
              {tieneErrores ? <AlertCircle size={16} /> : <CheckCircle2 size={16} />}
            </span>
            <h3 className="text-sm sm:text-base font-semibold leading-tight" style={{ color: 'var(--jet)' }}>
              Resultado de conciliación
            </h3>
            {origenTexto && (
              <span
                className="inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium"
                style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)' }}
              >
                {origenTexto}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs" style={{ color: 'var(--ash)' }}>
            {bancoNombre && (
              <span>
                Banco: <strong style={{ color: 'var(--jet)' }}>{bancoNombre}</strong>
              </span>
            )}
            {fecha && (
              <span>
                Fecha: <strong style={{ color: 'var(--jet)' }}>{formatearFecha(fecha)}</strong>
              </span>
            )}
            {loteTexto && (
              <span className="inline-flex items-center gap-1 font-mono">
                <Layers size={12} className="shrink-0" />
                Lote: <strong style={{ color: 'var(--jet)' }}>{loteTexto}</strong>
              </span>
            )}
            {(esNumero(tolerancia) || esNumero(digitos)) && (
              <span className="inline-flex flex-wrap items-center gap-2">
                <SlidersHorizontal size={12} className="shrink-0" style={{ color: 'var(--pb-mid)' }} />
                {esNumero(tolerancia) && (
                  <span className="tabular-nums">
                    Tolerancia: <strong style={{ color: 'var(--jet)' }}>Bs. {fmtBs(tolerancia)}</strong>
                  </span>
                )}
                {esNumero(digitos) && (
                  <span className="tabular-nums">
                    Dígitos: <strong style={{ color: 'var(--jet)' }}>{Number(digitos)}</strong>
                  </span>
                )}
              </span>
            )}
          </div>
        </div>

        {onLimpiar && (
          <button
            type="button"
            onClick={onLimpiar}
            aria-label="Ocultar resultado de conciliación"
            className="self-end sm:self-start inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors hover:bg-[var(--surface-sunken)]"
            style={{ color: 'var(--ash)', border: '1px solid var(--border-md)' }}
          >
            <X size={14} />
            <span>Ocultar</span>
          </button>
        )}
      </div>

      {/* KPIs rápidos + Acciones de exportación */}
      <div
        className="flex flex-col gap-3 rounded-xl p-3 sm:p-3.5 lg:flex-row lg:items-center lg:justify-between"
        style={{ background: 'var(--surface-sunken, #f3f3ee)', border: '1px solid var(--border)' }}
      >
        <div className="flex flex-wrap items-center gap-2 sm:gap-3">
          <div
            className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-semibold tabular-nums"
            style={{ background: 'var(--green-light)', color: 'var(--green)' }}
          >
            <CheckCircle2 size={14} />
            <span>{totalConciliadas} conciliada{totalConciliadas === 1 ? '' : 's'}</span>
          </div>

          {tieneErrores && (
            <div
              className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-semibold tabular-nums"
              style={{ background: 'var(--red-light)', color: 'var(--red)' }}
            >
              <AlertCircle size={14} />
              <span>{totalErrores} error{totalErrores === 1 ? '' : 'es'}</span>
            </div>
          )}

          {totalExportables > 0 && (
            <span className="text-xs tabular-nums" style={{ color: 'var(--ash)' }}>
              {totalExportables} fila{totalExportables === 1 ? '' : 's'} disponibles para exportar
            </span>
          )}
        </div>

        {/* Botones de exportación prominentes y accesibles */}
        <div className="flex flex-col sm:flex-row flex-wrap items-stretch sm:items-center gap-2">
          {onExportarExcel && (
            <button
              type="button"
              onClick={onExportarExcel}
              className="w-full sm:w-auto min-h-[42px] inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2 text-xs sm:text-sm font-semibold text-white shadow-sm transition-opacity hover:opacity-95 focus-visible:outline-2 focus-visible:outline-offset-2"
              style={{
                background: 'var(--pb)',
                outlineColor: 'var(--pb-mid)',
              }}
            >
              <FileSpreadsheet size={16} className="shrink-0" />
              <span>Descargar Excel (Libro de Banco)</span>
            </button>
          )}

          {onExportarPdf && (
            <button
              type="button"
              onClick={onExportarPdf}
              className="w-full sm:w-auto min-h-[42px] inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2 text-xs sm:text-sm font-semibold transition-colors hover:bg-[var(--pb-light)] focus-visible:outline-2 focus-visible:outline-offset-2"
              style={{
                background: 'var(--porcelain)',
                color: 'var(--pb-mid)',
                border: '1.5px solid var(--pb)',
                outlineColor: 'var(--pb-mid)',
              }}
            >
              <FileText size={16} className="shrink-0" />
              <span>Descargar PDF</span>
            </button>
          )}
        </div>
      </div>

      {/* Detalle de operaciones conciliadas */}
      {totalConciliadas > 0 && (
        <div className="space-y-2">
          <p className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--ash)' }}>
            Operaciones conciliadas ({totalConciliadas})
          </p>

          {/* Vista móvil: tarjetas */}
          <div className="sm:hidden space-y-2.5">
            {conciliadas.map((fila, idx) => {
              const refBanco = fila.referencia_banco || fila.transaccion?.referencia || '—';
              const fechaBanco = formatearFecha(fila.fecha_banco || fila.transaccion?.fecha);
              const representante = fila.representante || fila.representante_nombre || fila.pagador || '—';
              const alumnos = extraerAlumnosTexto(fila);
              const { montoBanco, montoSistema, diferencia } = obtenerMontosFila(fila);
              const difNum = esNumero(diferencia) ? Number(diferencia) : null;

              return (
                <article
                  key={fila.operacion_uuid || fila.id || idx}
                  className="rounded-xl border p-3 space-y-2"
                  style={{ borderColor: 'var(--border-md)', background: 'var(--porcelain)' }}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="font-mono text-xs font-semibold break-all" style={{ color: 'var(--jet)' }}>
                        {refBanco}
                      </p>
                      <p className="text-[11px]" style={{ color: 'var(--ash)' }}>{fechaBanco}</p>
                    </div>
                    <BadgeEstado estado={fila.estado || 'conciliada'} />
                  </div>

                  <div className="min-w-0">
                    <p className="text-xs font-semibold break-words" style={{ color: 'var(--jet)' }}>
                      {representante}
                    </p>
                    {alumnos && (
                      <p className="text-[11px] break-words" style={{ color: 'var(--ash)' }}>
                        {alumnos}
                      </p>
                    )}
                  </div>

                  <DetalleConceptoPago
                    detalle={fila.detalle_concepto || fila.detalle}
                    conceptoResumen={fila.concepto_detallado || fila.concepto_resumen || fila.concepto}
                    periodos={fila.periodos || fila.periodo}
                    confianza={fila.confianza_concepto || fila.confianza}
                    requiereRevision={Boolean(fila.requiere_revision)}
                    advertencias={fila.advertencias}
                    compacto
                  />

                  <div
                    className="grid grid-cols-3 gap-2 rounded-lg p-2 text-[11px] tabular-nums"
                    style={{ background: 'var(--surface-sunken, #f3f3ee)' }}
                  >
                    <div>
                      <span className="block text-[10px]" style={{ color: 'var(--ash)' }}>Banco</span>
                      <strong style={{ color: 'var(--jet)' }}>
                        {esNumero(montoBanco) ? `Bs. ${fmtBs(montoBanco)}` : '—'}
                      </strong>
                    </div>
                    <div>
                      <span className="block text-[10px]" style={{ color: 'var(--ash)' }}>Sistema</span>
                      <strong style={{ color: 'var(--jet)' }}>
                        {esNumero(montoSistema) ? `Bs. ${fmtBs(montoSistema)}` : '—'}
                      </strong>
                    </div>
                    <div>
                      <span className="block text-[10px]" style={{ color: 'var(--ash)' }}>Dif.</span>
                      <strong style={{ color: difNum && Math.abs(difNum) > 0 ? 'var(--amber-ink)' : 'var(--green)' }}>
                        {difNum !== null ? `${difNum > 0 ? '+' : ''}Bs. ${fmtBs(difNum)}` : '—'}
                      </strong>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>

          {/* Vista escritorio: Tabla existente */}
          <div className="hidden sm:block rounded-xl border overflow-hidden" style={{ borderColor: 'var(--border)' }}>
            <Tabla columnas={COLUMNAS_TABLA} minWidth={720}>
              {conciliadas.map((fila, idx) => {
                const refBanco = fila.referencia_banco || fila.transaccion?.referencia || '—';
                const fechaBanco = formatearFecha(fila.fecha_banco || fila.transaccion?.fecha);
                const representante = fila.representante || fila.representante_nombre || fila.pagador || '—';
                const alumnos = extraerAlumnosTexto(fila);
                const { montoBanco, montoSistema, diferencia } = obtenerMontosFila(fila);
                const difNum = esNumero(diferencia) ? Number(diferencia) : null;

                return (
                  <tr key={fila.operacion_uuid || fila.id || idx}>
                    <td className="px-3 py-2.5 sm:px-4 align-top">
                      <p className="font-mono text-xs font-semibold break-all" style={{ color: 'var(--jet)' }}>
                        {refBanco}
                      </p>
                      <p className="text-[11px]" style={{ color: 'var(--ash)' }}>
                        {fechaBanco}
                      </p>
                    </td>
                    <td className="px-3 py-2.5 sm:px-4 align-top max-w-[220px]">
                      <p className="text-xs font-semibold break-words" style={{ color: 'var(--jet)' }}>
                        {representante}
                      </p>
                      {alumnos && (
                        <p className="text-[11px] break-words mt-0.5" style={{ color: 'var(--ash)' }}>
                          {alumnos}
                        </p>
                      )}
                    </td>
                    <td className="px-3 py-2.5 sm:px-4 align-top max-w-[280px]">
                      <DetalleConceptoPago
                        detalle={fila.detalle_concepto || fila.detalle}
                        conceptoResumen={fila.concepto_detallado || fila.concepto_resumen || fila.concepto}
                        periodos={fila.periodos || fila.periodo}
                        confianza={fila.confianza_concepto || fila.confianza}
                        requiereRevision={Boolean(fila.requiere_revision)}
                        advertencias={fila.advertencias}
                        compacto
                      />
                    </td>
                    <td className="px-3 py-2.5 sm:px-4 align-top text-right tabular-nums whitespace-nowrap">
                      <p className="text-xs font-semibold" style={{ color: 'var(--jet)' }}>
                        Banco: {esNumero(montoBanco) ? `Bs. ${fmtBs(montoBanco)}` : '—'}
                      </p>
                      <p className="text-[11px]" style={{ color: 'var(--ash)' }}>
                        Sist.: {esNumero(montoSistema) ? `Bs. ${fmtBs(montoSistema)}` : '—'}
                      </p>
                      {difNum !== null && (
                        <p
                          className="text-[11px] font-semibold"
                          style={{
                            color: fila.estado === 'fuera_tolerancia'
                              ? 'var(--red)'
                              : Math.abs(difNum) > 0
                                ? 'var(--amber-ink)'
                                : 'var(--green)',
                          }}
                        >
                          Dif.: {difNum > 0 ? '+' : ''}Bs. {fmtBs(difNum)}
                        </p>
                      )}
                    </td>
                    <td className="px-3 py-2.5 sm:px-4 align-top">
                      <BadgeEstado estado={fila.estado || 'conciliada'} />
                    </td>
                  </tr>
                );
              })}
            </Tabla>
          </div>
        </div>
      )}

      {/* Lista de errores si los hubo */}
      {tieneErrores && (
        <div
          className="rounded-xl border p-3 space-y-1.5"
          style={{
            background: 'var(--red-light)',
            borderColor: 'rgba(158, 43, 37, 0.25)',
            color: 'var(--red)',
          }}
        >
          <p className="flex items-center gap-1.5 text-xs font-semibold">
            <AlertCircle size={14} className="shrink-0" />
            Incidencias durante la conciliación ({totalErrores})
          </p>
          <ul className="space-y-1 text-xs pl-5 list-disc">
            {errores.map((err, idx) => (
              <li key={idx} className="break-words">
                {err.referencia || err.operacion_uuid ? (
                  <span className="font-mono font-semibold mr-1.5">
                    {err.referencia || err.operacion_uuid}:
                  </span>
                ) : null}
                <span>{err.error || err.mensaje || err.motivo || 'Error al conciliar la operación'}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Pie con enlace a reportes de conciliación */}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t" style={{ borderColor: 'var(--border)' }}>
        <p className="text-[11px]" style={{ color: 'var(--ash)' }}>
          Puedes consultar el historial completo de lotes conciliados en Reportes.
        </p>
        <Link
          to="/reportes?tab=conciliacion"
          className="inline-flex items-center gap-1 text-xs font-semibold hover:underline"
          style={{ color: 'var(--pb-mid)' }}
        >
          <span>Ir a Reportes de Conciliación</span>
          <ArrowRight size={13} />
        </Link>
      </div>
    </section>
  );
}

export default PanelResultadoConciliacion;
