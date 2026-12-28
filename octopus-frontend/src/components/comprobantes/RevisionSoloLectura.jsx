import { AlertTriangle, Lock, Printer } from 'lucide-react';
import { etiquetaMetodo, formatearFecha, formatearFechaHora, formatearMonto } from './comprobantesUtils';
import { imprimirReciboPago } from '../../utils/reciboCobranza';

const Fila = ({ etiqueta, valor }) => (
  <div className="flex flex-col gap-0.5 py-2 sm:flex-row sm:items-center sm:justify-between sm:gap-3" style={{ borderBottom: '0.5px solid var(--border)' }}>
    <dt className="text-xs sm:text-sm" style={{ color: 'var(--ash)' }}>{etiqueta}</dt>
    <dd className="text-sm font-medium break-words sm:text-right" style={{ color: 'var(--jet)' }}>{valor || '—'}</dd>
  </div>
);

const montoPago = (pago) => {
  const usd = Number(pago?.monto_usd) || 0;
  const ves = Number(pago?.monto_ves) || 0;
  if (usd > 0 && ves > 0) return `${formatearMonto(usd)} · ${formatearMonto(ves, 'VES')}`;
  if (ves > 0) return formatearMonto(ves, 'VES');
  return formatearMonto(usd);
};

/**
 * Comprobante ya procesado. Aprobado = se registró un pago en caja o se vinculó
 * a una operación previa; se muestra el `pago` resumido y el botón del recibo.
 * Rechazado = motivo comunicado.
 */
export default function RevisionSoloLectura({ comprobante }) {
  const revisadoPor = comprobante.revisado_por ?? comprobante.revision?.revisado_por;
  const fechaRevision = comprobante.fecha_revision ?? comprobante.revision?.fecha_revision;
  const aprobado = comprobante.estatus === 'aprobado';
  const pago = comprobante.pago || null;
  const pagoAnulado = Boolean(pago?.anulado || pago?.estatus === 'anulado');
  const etiquetaCanal = comprobante.canal_evidencia === 'correo' ? 'Correo institucional' : 'Portal de representantes';

  return (
    <div className="space-y-3">
      <p className="flex items-center gap-2 rounded-xl px-3 py-2.5 text-sm" style={{ background: 'var(--surface-sunken)', color: 'var(--jet-mid)' }}>
        <Lock size={15} aria-hidden="true" className="shrink-0" />
        Este comprobante ya fue {aprobado ? 'aprobado' : 'rechazado'}; la revisión es de solo lectura.
      </p>

      {pagoAnulado && (
        <div role="alert" className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-800">
          <AlertTriangle size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
          <p>
            El pago vinculado fue <strong>anulado</strong>. Revisa el estado del alumno en Cobranza
            antes de emitir un nuevo recibo.
          </p>
        </div>
      )}

      <dl>
        {aprobado ? (
          <>
            {comprobante.etiqueta_origen && (
              <Fila etiqueta="Origen de resolución" valor={comprobante.etiqueta_origen} />
            )}
            {comprobante.canal_evidencia && (
              <Fila etiqueta="Canal de evidencia" valor={etiquetaCanal} />
            )}
            {pago ? (
              <>
                <Fila etiqueta="Pago registrado" valor={pago.factura_id ? `Recibo ${pago.factura_id}` : `#${pago.id}`} />
                <Fila etiqueta="Fecha del pago" valor={formatearFecha(pago.fecha_pago)} />
                <Fila etiqueta="Monto" valor={montoPago(pago)} />
                <Fila etiqueta="Método" valor={etiquetaMetodo(pago.metodo_pago)} />
                {pago.banco_receptor_nombre && <Fila etiqueta="Banco receptor" valor={pago.banco_receptor_nombre} />}
                <Fila etiqueta="Referencia" valor={pago.referencia} />
              </>
            ) : (
              <Fila etiqueta="Pago registrado" valor="Sin pago asociado" />
            )}
          </>
        ) : (
          <Fila etiqueta="Motivo comunicado" valor={<span className="whitespace-pre-line">{comprobante.observaciones}</span>} />
        )}
        <Fila etiqueta="Revisado por" valor={revisadoPor} />
        <Fila etiqueta="Fecha de revisión" valor={fechaRevision ? formatearFechaHora(fechaRevision) : null} />
        {aprobado && comprobante.observaciones && <Fila etiqueta="Observaciones" valor={comprobante.observaciones} />}
      </dl>

      {aprobado && pago?.id && !pagoAnulado && (
        <button
          type="button"
          onClick={() => imprimirReciboPago(pago.id)}
          className="inline-flex w-full items-center justify-center gap-2 rounded-xl px-4 min-h-[44px] text-sm font-semibold sm:w-auto"
          style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)', background: 'var(--surface)' }}
        >
          <Printer size={16} aria-hidden="true" /> Ver recibo
        </button>
      )}
    </div>
  );
}
