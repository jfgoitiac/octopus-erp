import { useEffect, useState } from 'react';
import {
  CheckCircle2, Clock, Eye, FileCheck2, Link2, Unlink,
} from 'lucide-react';
import { Modal } from '../ui/Modal';
import VisorComprobante from './VisorComprobante';
import { listarComprobantesConMeta, obtenerComprobante } from '../../services/comprobantesRevisionService';
import {
  formatearFechaHora, formatearMonto, formatearTiempoEspera,
} from './comprobantesUtils';

/**
 * Muestra reportes pendientes del portal asociados al representante buscado en
 * Cobranza, permitiendo revisar el respaldo y confirmar explícitamente
 * «Vincular y registrar pago» para enviar `comprobante_portal_id` en la misma
 * operación transaccional.
 */
export default function ReportesPendientesCobranza({
  representanteCedula,
  comprobanteVinculadoId = null,
  onVincular,
  onDesvincular,
}) {
  const [reportes, setReportes] = useState([]);
  const [cargando, setCargando] = useState(false);
  const [visorDetalle, setVisorDetalle] = useState(null);
  const [cargandoVisor, setCargandoVisor] = useState(false);

  useEffect(() => {
    const cedula = (representanteCedula || '').trim();
    if (!cedula) {
      setReportes([]);
      return undefined;
    }
    const controller = new AbortController();
    setCargando(true);
    listarComprobantesConMeta({ estatus: 'pendiente', representante_cedula: cedula }, controller.signal)
      .then(({ data }) => {
        const lista = Array.isArray(data) ? data : data?.results || [];
        setReportes(lista);
      })
      .catch((error) => {
        if (error?.code === 'ERR_CANCELED') return;
        setReportes([]);
      })
      .finally(() => {
        if (!controller.signal.aborted) setCargando(false);
      });
    return () => controller.abort();
  }, [representanteCedula]);

  const abrirRespaldo = async (reporte) => {
    setVisorDetalle(reporte);
    setCargandoVisor(true);
    try {
      const { data } = await obtenerComprobante(reporte.id);
      setVisorDetalle(data);
    } catch {
      // Mantiene datos básicos si falla el detalle.
    } finally {
      setCargandoVisor(false);
    }
  };

  if (cargando || reportes.length === 0) return null;

  return (
    <section
      aria-label="Reportes pendientes del portal"
      className="rounded-xl p-3 sm:p-4 space-y-3"
      style={{ border: '1px solid var(--pb)', background: 'var(--pb-light)' }}
    >
      <div className="flex items-center gap-2">
        <FileCheck2 size={16} aria-hidden="true" className="shrink-0" style={{ color: 'var(--pb)' }} />
        <p className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--pb)' }}>
          Reportes pendientes del portal ({reportes.length})
        </p>
      </div>
      <p className="text-xs" style={{ color: 'var(--jet-mid)' }}>
        Si este cobro corresponde a un reporte enviado por el representante, vincúlalo antes de registrar
        para evitar pagos duplicados y cerrar el pendiente en la misma transacción.
      </p>

      <div className="space-y-2">
        {reportes.map((rep) => {
          const vinculado = Number(comprobanteVinculadoId) === Number(rep.id);
          const alumnosLista = rep.alumnos?.length
            ? rep.alumnos.map((a) => a.nombre).join(', ')
            : rep.alumno;
          const periodosLista = rep.mensualidades?.length
            ? rep.mensualidades.map((m) => `${m.mes_nombre} ${m.anio}${rep.alumnos?.length > 1 ? ` (${m.alumno})` : ''}`).join(', ')
            : rep.mensualidad;
          return (
            <div
              key={rep.id}
              className="rounded-xl p-3 space-y-2"
              style={{
                background: '#fff',
                border: vinculado ? '1.5px solid #16a34a' : '0.5px solid var(--border-md)',
              }}
            >
              <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>
                      Reporte #{rep.id}
                    </span>
                    <span className="text-xs font-semibold tabular-nums" style={{ color: 'var(--pb-mid)' }}>
                      {formatearMonto(rep.monto_usd)}
                    </span>
                    {vinculado && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-green-100 px-2 py-0.5 text-[11px] font-semibold text-green-700">
                        <CheckCircle2 size={12} aria-hidden="true" /> Vinculado a este pago
                      </span>
                    )}
                  </div>
                  <p className="text-xs" style={{ color: 'var(--jet-mid)' }}>
                    <strong>Alumno(s):</strong> {alumnosLista}
                  </p>
                  <p className="text-xs" style={{ color: 'var(--jet-mid)' }}>
                    <strong>Períodos:</strong> {periodosLista}
                  </p>
                  <p className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px]" style={{ color: 'var(--ash)' }}>
                    <span className="inline-flex items-center gap-1">
                      <Clock size={11} aria-hidden="true" />
                      {formatearFechaHora(rep.fecha_subida)} ({formatearTiempoEspera(rep.fecha_subida)})
                    </span>
                    {rep.referencia_bancaria && <span>· Ref. {rep.referencia_bancaria}</span>}
                    {rep.banco_receptor_nombre && <span>· {rep.banco_receptor_nombre}</span>}
                  </p>
                </div>

                <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:shrink-0">
                  <button
                    type="button"
                    onClick={() => abrirRespaldo(rep)}
                    className="inline-flex w-full min-h-[40px] items-center justify-center gap-1.5 rounded-xl px-3 text-xs font-medium sm:w-auto"
                    style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)', background: 'var(--surface)' }}
                  >
                    <Eye size={14} aria-hidden="true" /> Ver respaldo
                  </button>
                  {vinculado ? (
                    <button
                      type="button"
                      onClick={() => onDesvincular?.()}
                      className="inline-flex w-full min-h-[40px] items-center justify-center gap-1.5 rounded-xl px-3 text-xs font-semibold text-red-700 sm:w-auto"
                      style={{ border: '0.5px solid #fca5a5', background: '#fff' }}
                    >
                      <Unlink size={14} aria-hidden="true" /> Desvincular
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => onVincular?.(rep)}
                      className="inline-flex w-full min-h-[40px] items-center justify-center gap-1.5 rounded-xl px-3 text-xs font-semibold text-white sm:w-auto"
                      style={{ background: 'var(--pb)' }}
                    >
                      <Link2 size={14} aria-hidden="true" /> Vincular y registrar pago
                    </button>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {visorDetalle && (
        <Modal
          open
          onClose={() => setVisorDetalle(null)}
          size="lg"
          titulo={`Respaldo del reporte #${visorDetalle.id}`}
          bodyClassName="p-3 sm:p-4"
        >
          {cargandoVisor && !visorDetalle.archivo_tipo ? (
            <p className="py-8 text-center text-sm" style={{ color: 'var(--ash)' }}>Cargando respaldo…</p>
          ) : (
            <VisorComprobante
              key={visorDetalle.archivo_url || 'sin-archivo'}
              archivoUrl={visorDetalle.archivo_url}
              archivoTipo={visorDetalle.archivo_tipo}
            />
          )}
        </Modal>
      )}
    </section>
  );
}
