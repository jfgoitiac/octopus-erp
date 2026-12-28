import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle, CheckCircle2, Link2, Loader2, ReceiptText, Search,
} from 'lucide-react';
import { toast } from 'react-toastify';
import { Modal } from '../ui/Modal';
import { Bone } from '../shared/Skeleton';
import {
  buscarPagosCompatibles, vincularComprobanteAPago,
} from '../../services/comprobantesRevisionService';
import {
  etiquetaMetodo, formatearFecha, formatearMonto, mensajeError,
} from './comprobantesUtils';

/**
 * Modal reutilizable para vincular un comprobante pendiente del portal a una
 * operación de pago ya registrada en Cobranza (sin crear pagos, movimientos,
 * aplicaciones ni recibos nuevos).
 *
 * Se usa desde RevisarComprobante y desde el conflicto de referencia en Cobranza.
 */
export default function ModalVincularPago({
  open,
  onClose,
  comprobanteId,
  comprobante = null,
  referenciaInicial = '',
  pagoIdInicial = null,
  onVinculado,
}) {
  const [query, setQuery] = useState(referenciaInicial || '');
  const [data, setData] = useState(null);
  const [cargando, setCargando] = useState(true);
  const [errorCarga, setErrorCarga] = useState(null);
  const [seleccionadoId, setSeleccionadoId] = useState(pagoIdInicial ? Number(pagoIdInicial) : null);
  const [observaciones, setObservaciones] = useState('');
  const [canalEvidencia, setCanalEvidencia] = useState('portal');
  const [confirmadoSufijo, setConfirmadoSufijo] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const enviandoRef = useRef(false);

  const cargar = useCallback(async (textoBusqueda, signal) => {
    if (!comprobanteId) return;
    setCargando(true);
    setErrorCarga(null);
    try {
      const resp = await buscarPagosCompatibles(comprobanteId, textoBusqueda, signal);
      setData(resp.data);
      const ops = resp.data?.operaciones || [];
      if (pagoIdInicial && ops.some((o) => Number(o.pago_id) === Number(pagoIdInicial) && o.compatible)) {
        setSeleccionadoId(Number(pagoIdInicial));
      } else if (!pagoIdInicial) {
        const compatibles = ops.filter((o) => o.compatible);
        // Solo preselecciona si hay una única coincidencia compatible inequívoca.
        setSeleccionadoId(compatibles.length === 1 ? compatibles[0].pago_id : null);
      }
    } catch (error) {
      if (error?.code === 'ERR_CANCELED') return;
      setErrorCarga(mensajeError(error, 'No se pudieron buscar operaciones de pago compatibles.'));
    } finally {
      if (!signal?.aborted) setCargando(false);
    }
  }, [comprobanteId, pagoIdInicial]);

  useEffect(() => {
    if (!open || !comprobanteId) return undefined;
    const controller = new AbortController();
    const timer = setTimeout(() => cargar(query, controller.signal), 200);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [open, comprobanteId, query, cargar]);

  const operaciones = data?.operaciones || [];
  const esAmbigua = Boolean(data?.es_ambigua);
  const opSeleccionada = operaciones.find((o) => Number(o.pago_id) === Number(seleccionadoId)) || null;
  const requiereConfirmacionRef = Boolean(opSeleccionada?.requiere_confirmacion_referencia);
  const puedeConfirmar = Boolean(
    opSeleccionada
    && (
      opSeleccionada.compatible
      || (opSeleccionada.permite_vinculo_confirmado && confirmadoSufijo && observaciones.trim().length > 0)
    )
  );

  const confirmarVinculo = async () => {
    if (!puedeConfirmar || enviandoRef.current) return;
    enviandoRef.current = true;
    setEnviando(true);
    try {
      const resp = await vincularComprobanteAPago(comprobanteId, {
        pago_id: opSeleccionada.pago_id,
        observaciones: observaciones.trim(),
        canal_evidencia: canalEvidencia,
        confirmar_referencia_parcial: requiereConfirmacionRef,
      });
      toast.success(
        resp.data?.mensaje
        || 'Comprobante vinculado al pago existente sin crear nuevos pagos ni recibos.'
      );
      onVinculado?.(resp.data);
      onClose?.();
    } catch (error) {
      const status = error?.response?.status;
      if (status === 409) {
        toast.warning(mensajeError(error, 'Conflicto al vincular. Actualiza e intenta de nuevo.'));
        cargar(query);
      } else {
        toast.error(mensajeError(error, 'No se pudo vincular el comprobante.'));
      }
    } finally {
      enviandoRef.current = false;
      setEnviando(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={() => { if (!enviando) onClose?.(); }}
      size="lg"
      titulo={<><Link2 size={18} aria-hidden="true" /> Vincular a pago existente</>}
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={enviando}
            className="inline-flex w-full min-h-[44px] items-center justify-center rounded-xl px-4 text-sm font-medium disabled:opacity-60 sm:w-auto"
            style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
          >
            Cancelar
          </button>
          <button
            type="button"
            onClick={confirmarVinculo}
            disabled={!puedeConfirmar || enviando}
            className="inline-flex w-full min-h-[44px] items-center justify-center gap-2 rounded-xl px-4 text-sm font-semibold text-white disabled:opacity-50 sm:w-auto"
            style={{ background: 'var(--pb)' }}
          >
            {enviando ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <Link2 size={16} aria-hidden="true" />}
            {enviando ? 'Vinculando…' : 'Confirmar vínculo'}
          </button>
        </>
      }
    >
      <div className="space-y-4">
        <p className="rounded-xl px-3 py-2.5 text-xs sm:text-sm" style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)' }}>
          Este vínculo cierra el reporte #{comprobanteId} reutilizando el recibo original.
          No se crean pagos, movimientos, aplicaciones ni recibos nuevos.
        </p>

        {comprobante && (
          <div className="rounded-xl p-3 text-xs sm:text-sm" style={{ background: 'var(--surface-sunken)', border: '0.5px solid var(--border)' }}>
            <p className="font-semibold" style={{ color: 'var(--jet)' }}>
              {comprobante.representante} · {comprobante.alumno}
            </p>
            <p style={{ color: 'var(--ash)' }}>
              {comprobante.mensualidad} · Monto reportado: {formatearMonto(comprobante.monto_usd)}
              {comprobante.referencia_bancaria ? ` · Ref. ${comprobante.referencia_bancaria}` : ''}
            </p>
          </div>
        )}

        <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
          <div className="relative flex-1">
            <Search size={15} aria-hidden="true" className="absolute left-3 top-1/2 -translate-y-1/2" style={{ color: 'var(--ash)' }} />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Buscar por referencia bancaria o N° de recibo…"
              aria-label="Buscar operación por referencia o recibo"
              className="w-full min-h-[44px] rounded-xl pl-9 pr-3 text-sm outline-none"
              style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)', color: 'var(--jet)' }}
            />
          </div>
          <label className="flex flex-col gap-1 text-xs sm:w-48">
            <span style={{ color: 'var(--ash)' }}>Canal de evidencia</span>
            <select
              value={canalEvidencia}
              onChange={(e) => setCanalEvidencia(e.target.value)}
              aria-label="Canal de evidencia"
              className="min-h-[44px] rounded-xl px-3 text-sm"
              style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)', color: 'var(--jet)' }}
            >
              <option value="portal">Portal</option>
              <option value="correo">Correo institucional</option>
            </select>
          </label>
        </div>

        {esAmbigua && (
          <div role="alert" className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs sm:text-sm text-amber-900">
            <AlertTriangle size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
            <p>
              Hay varias operaciones compatibles. Verifica cuidadosamente la referencia, fecha,
              monto y mensualidades antes de elegir una; si hay duda, deja el reporte pendiente.
            </p>
          </div>
        )}

        {errorCarga && (
          <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-800">
            {errorCarga}
          </div>
        )}

        <div className="space-y-2">
          {cargando ? (
            <>
              <Bone className="h-24 w-full rounded-xl" />
              <Bone className="h-24 w-full rounded-xl" />
            </>
          ) : operaciones.length === 0 ? (
            <div className="rounded-xl p-5 text-center text-sm" style={{ background: 'var(--surface-sunken)', color: 'var(--ash)' }}>
              No se encontraron operaciones registradas que coincidan con este reporte en tu sede.
            </div>
          ) : operaciones.map((op) => {
            const activa = Number(seleccionadoId) === Number(op.pago_id);
            const seleccionable = op.compatible || op.permite_vinculo_confirmado;
            const deshabilitada = !seleccionable;
            return (
              <label
                key={op.operacion_uuid}
                className={`block rounded-xl p-3 sm:p-4 transition-colors ${deshabilitada ? 'opacity-70 cursor-not-allowed' : 'cursor-pointer'}`}
                style={{
                  border: activa ? '1.5px solid var(--pb)' : '0.5px solid var(--border-md)',
                  background: activa ? 'var(--pb-light)' : '#fff',
                }}
              >
                <div className="flex items-start gap-3">
                  <input
                    type="radio"
                    name="operacion_pago"
                    disabled={deshabilitada}
                    checked={activa}
                    onChange={() => { setSeleccionadoId(op.pago_id); setConfirmadoSufijo(false); }}
                    className="mt-1 shrink-0"
                    style={{ accentColor: 'var(--pb)' }}
                  />
                  <div className="min-w-0 flex-1 space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 text-sm font-semibold" style={{ color: 'var(--jet)' }}>
                        <ReceiptText size={14} aria-hidden="true" />
                        {op.factura_id ? `Recibo ${op.factura_id}` : `Operación #${op.pago_id}`}
                      </span>
                      <span className="text-sm font-semibold tabular-nums" style={{ color: 'var(--pb-mid)' }}>
                        {formatearMonto(op.total_usd)} · {formatearMonto(op.total_ves, 'VES')}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs" style={{ color: 'var(--ash)' }}>
                      <span>Fecha: {formatearFecha(op.fecha_pago)}</span>
                      {op.total_lineas > 1 && <span>{op.total_lineas} líneas</span>}
                      {op.compatible && (
                        <span className="inline-flex items-center gap-1 font-medium text-green-700">
                          <CheckCircle2 size={12} aria-hidden="true" /> Compatible
                        </span>
                      )}
                      {op.requiere_confirmacion_referencia && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 font-semibold text-amber-800">
                          Coincidencia parcial (sufijo)
                        </span>
                      )}
                      {op.anulado && (
                        <span className="rounded-full bg-red-100 px-2 py-0.5 font-semibold text-red-700">
                          Anulada
                        </span>
                      )}
                    </div>
                    {op.lineas?.length > 0 && (
                      <ul className="space-y-0.5 text-xs" style={{ color: 'var(--jet-mid)' }}>
                        {op.lineas.map((l) => (
                          <li key={l.id}>
                            {etiquetaMetodo(l.metodo_pago)}
                            {l.banco_receptor_nombre ? ` · ${l.banco_receptor_nombre}` : ''}
                            {l.referencia ? ` · Ref. ${l.referencia}` : ' · Sin referencia'}
                            {` · ${formatearMonto(l.monto_usd)}`}
                          </li>
                        ))}
                      </ul>
                    )}
                    {op.mensualidades?.length > 0 && (
                      <p className="text-xs" style={{ color: 'var(--ash)' }}>
                        Aplicado a: {op.mensualidades.map((m) => `${m.mes_nombre} ${m.anio} (${m.alumno})`).join(', ')}
                      </p>
                    )}
                    {op.diferencias?.length > 0 && (
                      <ul className={`list-disc pl-4 text-xs ${op.requiere_confirmacion_referencia ? 'text-amber-800' : 'text-red-700'}`}>
                        {op.diferencias.map((d) => <li key={d}>{d}</li>)}
                      </ul>
                    )}
                  </div>
                </div>
              </label>
            );
          })}
        </div>

        {requiereConfirmacionRef && (
          <label className="flex items-start gap-2.5 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs sm:text-sm text-amber-900 cursor-pointer">
            <input
              type="checkbox"
              checked={confirmadoSufijo}
              onChange={(e) => setConfirmadoSufijo(e.target.checked)}
              className="mt-0.5 shrink-0"
              style={{ accentColor: 'var(--pb)' }}
            />
            <span>
              Verifiqué el comprobante y confirmo que la referencia{' '}
              <strong>{comprobante?.referencia_bancaria}</strong> corresponde a la misma operación registrada como{' '}
              <strong>{opSeleccionada?.referencia_linea_sufijo}</strong>.
            </span>
          </label>
        )}

        <label className="block text-sm font-medium" style={{ color: 'var(--jet)' }}>
          Nota interna de auditoría {requiereConfirmacionRef ? <span className="text-red-600">* (obligatoria)</span> : '(opcional)'}
          <textarea
            rows={2}
            value={observaciones}
            onChange={(e) => setObservaciones(e.target.value)}
            placeholder={
              requiereConfirmacionRef
                ? 'Indica qué verificaste (ej.: Caja registró los últimos 6 dígitos del comprobante Banesco).'
                : 'Ej.: Evidencia recibida por correo; corresponde al recibo ya emitido en caja.'
            }
            className="mt-1 w-full rounded-xl px-3 py-2 text-sm"
            style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)', color: 'var(--jet)' }}
          />
        </label>
      </div>
    </Modal>
  );
}
