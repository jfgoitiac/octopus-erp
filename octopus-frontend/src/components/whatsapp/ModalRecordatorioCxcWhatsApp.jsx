import { useEffect, useState } from 'react';
import { AlertTriangle } from 'lucide-react';
import { toast } from 'react-toastify';
import { Modal } from '../ui/Modal';
import WhatsAppIcon from '../ui/WhatsAppIcon';
import {
  listarPlantillasWhatsAppCxc,
  previsualizarCobroWhatsAppCxc,
  registrarEnvioManualCobroWhatsAppCxc,
} from '../../api/notificaciones.service';

const payloadTitular = (titular) => ({
  titular_tipo: titular?.tipo || 'representante',
  titular_id: titular?.id,
});

export default function ModalRecordatorioCxcWhatsApp({ open, onClose, titular, area }) {
  const [plantillas, setPlantillas] = useState([]);
  const [plantillaId, setPlantillaId] = useState('');
  const [preview, setPreview] = useState(null);
  const [mensaje, setMensaje] = useState('');
  const [cargando, setCargando] = useState(true);
  const [enviando, setEnviando] = useState(false);
  const [confirmar, setConfirmar] = useState(false);
  const [errorPreview, setErrorPreview] = useState('');

  const preparar = async (id) => {
    if (!id || !titular?.id) return;
    setCargando(true);
    setConfirmar(false);
    setErrorPreview('');
    try {
      const { data } = await previsualizarCobroWhatsAppCxc({
        ...payloadTitular(titular), plantilla_id: Number(id),
      });
      setPreview(data);
      setMensaje(data.mensaje || '');
    } catch (error) {
      const detalle = error?.response?.data?.error || 'No se pudo preparar el recordatorio.';
      setPreview(null);
      setMensaje('');
      setErrorPreview(detalle);
      toast.error(detalle);
    } finally {
      setCargando(false);
    }
  };

  useEffect(() => {
    if (!open || !titular?.id) return;
    let activo = true;
    listarPlantillasWhatsAppCxc(area)
      .then(async ({ data }) => {
        if (!activo) return;
        const disponibles = data.filter(p => p.activa);
        const elegida = disponibles.find(p => p.predeterminada) || disponibles[0];
        setPlantillas(disponibles);
        setPlantillaId(elegida ? String(elegida.id) : '');
        setErrorPreview('');
        if (elegida) {
          const { data: vista } = await previsualizarCobroWhatsAppCxc({
            ...payloadTitular(titular), plantilla_id: Number(elegida.id),
          });
          if (activo) {
            setPreview(vista);
            setMensaje(vista.mensaje || '');
          }
        } else {
          setPreview(null);
          setMensaje('');
        }
      })
      .catch(error => {
        const detalle = error?.response?.data?.error || 'No se pudieron cargar las plantillas.';
        if (activo) {
          setPreview(null);
          setMensaje('');
          setErrorPreview(detalle);
        }
        toast.error(detalle);
      })
      .finally(() => { if (activo) setCargando(false); });
    return () => { activo = false; };
  }, [open, titular, area]);

  const enviar = async () => {
    if (!preview?.telefono_valido) {
      toast.error('El titular no tiene un teléfono válido.');
      return;
    }
    if (preview.envio_reciente && !confirmar) {
      toast.warning('Confirma el reenvío antes de continuar.');
      return;
    }
    setEnviando(true);
    try {
      const telefono = preview.telefono.replace(/\+/g, '');
      window.open(`https://wa.me/${telefono}?text=${encodeURIComponent(mensaje)}`, '_blank', 'noopener,noreferrer');
      await registrarEnvioManualCobroWhatsAppCxc({
        ...payloadTitular(titular), plantilla_id: Number(plantillaId), mensaje,
        confirmar: Boolean(confirmar),
      });
      toast.success('Se abrió WhatsApp y se registró el recordatorio.');
      onClose();
    } catch (error) {
      toast.error(error?.response?.data?.error || 'No se pudo registrar el recordatorio.');
    } finally {
      setEnviando(false);
    }
  };

  const sinPlantillas = !cargando && plantillas.length === 0;
  const puedeEnviar = Boolean(
    preview?.telefono_valido && mensaje.trim() && plantillaId
    && (!preview.envio_reciente || confirmar),
  );

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      titulo="Recordatorio de pago por WhatsApp"
      footer={(
        <button
          type="button"
          disabled={!puedeEnviar || enviando}
          onClick={enviar}
          className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-50 sm:w-auto"
          style={{ background: 'var(--pb)' }}
        >
          <WhatsAppIcon size={18} /> {enviando ? 'Registrando…' : 'Abrir WhatsApp'}
        </button>
      )}
    >
      <div className="flex flex-col gap-4">
        <div className="min-w-0">
          <p className="break-words text-sm font-semibold" style={{ color: 'var(--jet)' }}>
            {titular?.nombre} {titular?.apellido}
          </p>
          <p className="mt-0.5 text-xs leading-relaxed" style={{ color: 'var(--ash)' }}>
            Los precios corresponden al valor registrado cuando se realizó la compra.
          </p>
        </div>
        <label className="text-sm font-medium" style={{ color: 'var(--jet)' }}>
          Plantilla
          <select
            value={plantillaId}
            disabled={cargando || sinPlantillas}
            onChange={e => { setPlantillaId(e.target.value); preparar(e.target.value); }}
            className="mt-1 min-h-[44px] w-full rounded-lg px-3 text-sm"
            style={{ border: '0.5px solid var(--border-md)', background: '#fff' }}
          >
            {sinPlantillas && <option>No hay plantillas activas</option>}
            {plantillas.map(p => <option key={p.id} value={p.id}>{p.nombre}</option>)}
          </select>
        </label>
        {cargando ? (
          <div className="flex flex-col gap-2" aria-label="Preparando mensaje" aria-busy="true">
            <div className="h-4 w-1/3 animate-pulse rounded bg-[var(--border)]" />
            <div className="h-40 animate-pulse rounded-xl bg-[var(--border)]" />
          </div>
        ) : (
          <label className="text-sm font-medium" style={{ color: 'var(--jet)' }}>
            Mensaje
            <textarea
              value={mensaje}
              onChange={e => setMensaje(e.target.value)}
              disabled={!preview}
              className="mt-1 min-h-56 w-full rounded-lg px-3 py-2 text-sm leading-relaxed"
              style={{ border: '0.5px solid var(--border-md)', background: '#fff' }}
            />
          </label>
        )}
        {errorPreview && (
          <p role="alert" className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            {errorPreview}
          </p>
        )}
        {preview && !preview.telefono_valido && (
          <p className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            Este titular no tiene un teléfono válido. Actualiza sus datos para poder enviarle el recordatorio.
          </p>
        )}
        {preview?.envio_reciente && (
          <label className="flex min-h-[44px] items-start gap-3 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            <AlertTriangle className="mt-0.5 shrink-0" size={18} />
            <span className="flex-1">Ya recibió un recordatorio en las últimas 24 horas.</span>
            <input type="checkbox" checked={confirmar} onChange={e => setConfirmar(e.target.checked)} className="mt-0.5 h-4 w-4" />
            <span className="sr-only">Confirmar reenvío</span>
          </label>
        )}
      </div>
    </Modal>
  );
}
