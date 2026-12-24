import { useEffect, useState } from 'react';
import { ArrowLeft, Edit3, MessageSquareText, Plus, Save, Trash2 } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { toast } from 'react-toastify';
import { Card } from '../../components/ui/Card';
import { Modal } from '../../components/ui/Modal';
import EditorPlantillaWhatsApp from '../../components/whatsapp/EditorPlantillaWhatsApp';
import VistaPreviaWhatsApp from '../../components/whatsapp/VistaPreviaWhatsApp';
import {
  actualizarPlantillaWhatsAppCxc,
  crearPlantillaWhatsAppCxc,
  eliminarPlantillaWhatsAppCxc,
  listarPlantillasWhatsAppCxc,
  obtenerVariablesWhatsAppCxc,
} from '../../api/notificaciones.service';

const AREA_LABEL = {
  todas: 'Cantina y librería', cantina: 'Solo cantina', libreria: 'Solo librería',
};

export default function PlantillasRecordatorioCxc() {
  const navigate = useNavigate();
  const [plantillas, setPlantillas] = useState([]);
  const [cargando, setCargando] = useState(true);
  const [seleccionada, setSeleccionada] = useState(null);
  const [borrador, setBorrador] = useState(null);
  const [abierto, setAbierto] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [borrando, setBorrando] = useState(null);

  const cargar = async () => {
    setCargando(true);
    try {
      const { data } = await listarPlantillasWhatsAppCxc();
      setPlantillas(data);
    } catch (error) {
      toast.error(error?.response?.data?.error || 'No se pudieron cargar las plantillas.');
    } finally {
      setCargando(false);
    }
  };

  useEffect(() => {
    let activo = true;
    listarPlantillasWhatsAppCxc()
      .then(({ data }) => { if (activo) setPlantillas(data); })
      .catch(error => toast.error(error?.response?.data?.error || 'No se pudieron cargar las plantillas.'))
      .finally(() => { if (activo) setCargando(false); });
    return () => { activo = false; };
  }, []);

  const abrir = (plantilla = null) => {
    setSeleccionada(plantilla);
    setBorrador(plantilla);
    setAbierto(true);
  };

  const guardar = async (datos) => {
    setGuardando(true);
    try {
      if (seleccionada) await actualizarPlantillaWhatsAppCxc(seleccionada.id, datos);
      else await crearPlantillaWhatsAppCxc(datos);
      toast.success('Plantilla guardada correctamente.');
      setAbierto(false);
      await cargar();
    } catch (error) {
      toast.error(error?.response?.data?.error || 'No se pudo guardar la plantilla.');
    } finally {
      setGuardando(false);
    }
  };

  const eliminar = async (plantilla) => {
    if (!window.confirm(`¿Eliminar la plantilla "${plantilla.nombre}"?`)) return;
    setBorrando(plantilla.id);
    try {
      await eliminarPlantillaWhatsAppCxc(plantilla.id);
      toast.success('Plantilla eliminada.');
      await cargar();
    } catch (error) {
      toast.error(error?.response?.data?.error || 'No se pudo eliminar la plantilla.');
    } finally {
      setBorrando(null);
    }
  };

  return (
    <div className="flex flex-col gap-5 sm:gap-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start">
        <button
          type="button"
          onClick={() => navigate('/cantina/cuentas')}
          className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg px-3 text-sm sm:w-auto"
          style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
        >
          <ArrowLeft size={16} /> Volver a cuentas
        </button>
        <div className="min-w-0 flex-1">
          <h1 className="flex items-center gap-2 text-xl font-semibold" style={{ color: 'var(--jet)' }}>
            <MessageSquareText size={21} style={{ color: 'var(--pb)' }} /> Plantillas de recordatorio
          </h1>
          <p className="mt-1 text-sm" style={{ color: 'var(--ash)' }}>
            Mensajes reutilizables en bolívares para deudas de cantina y librería. Los precios corresponden al valor registrado cuando se realizó la compra.
          </p>
        </div>
        <button
          type="button"
          onClick={() => abrir()}
          className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg px-4 text-sm font-semibold text-white sm:w-auto"
          style={{ background: 'var(--pb)' }}
        >
          <Plus size={16} /> Nueva plantilla
        </button>
      </div>

      {cargando ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-busy="true">
          {[0, 1, 2].map(i => <div key={i} className="h-48 animate-pulse rounded-xl bg-[var(--border)]" />)}
        </div>
      ) : plantillas.length === 0 ? (
        <Card><p className="text-sm" style={{ color: 'var(--ash)' }}>Aún no hay plantillas configuradas.</p></Card>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {plantillas.map(plantilla => (
            <Card key={plantilla.id}>
              <div className="flex items-start gap-2">
                <div className="min-w-0 flex-1">
                  <h2 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>{plantilla.nombre}</h2>
                  <p className="mt-1 text-xs" style={{ color: 'var(--ash)' }}>{AREA_LABEL[plantilla.area_cxc]}</p>
                </div>
                {plantilla.predeterminada && (
                  <span className="rounded-full bg-green-100 px-2 py-1 text-[10px] font-semibold text-green-700">Predeterminada</span>
                )}
              </div>
              <p className="mt-3 line-clamp-4 whitespace-pre-line break-words text-xs leading-relaxed" style={{ color: 'var(--jet)' }}>{plantilla.cuerpo}</p>
              <div className="mt-4 flex flex-col gap-2 sm:flex-row">
                <button type="button" onClick={() => abrir(plantilla)} className="inline-flex min-h-[44px] flex-1 items-center justify-center gap-2 rounded-lg px-3 text-sm" style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}>
                  <Edit3 size={15} /> Editar
                </button>
                <button type="button" disabled={borrando === plantilla.id} onClick={() => eliminar(plantilla)} className="inline-flex min-h-[44px] flex-1 items-center justify-center gap-2 rounded-lg px-3 text-sm text-red-700 disabled:opacity-50" style={{ border: '0.5px solid #fca5a5' }}>
                  <Trash2 size={15} /> Eliminar
                </button>
              </div>
            </Card>
          ))}
        </div>
      )}

      <Modal
        open={abierto}
        onClose={() => { if (!guardando) setAbierto(false); }}
        size="lg"
        titulo={seleccionada ? 'Editar plantilla' : 'Nueva plantilla'}
        footer={(
          <button
            type="submit"
            form="form-plantilla-recordatorio-cxc"
            disabled={guardando}
            className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg px-4 text-sm font-semibold text-white disabled:opacity-60 sm:w-auto"
            style={{ background: 'var(--pb)' }}
          >
            <Save size={16} /> {guardando ? 'Guardando…' : 'Guardar plantilla'}
          </button>
        )}
      >
        <p className="mb-4 rounded-lg px-3 py-2 text-xs leading-relaxed" style={{ background: 'var(--bg)', color: 'var(--ash)', border: '0.5px solid var(--border-md)' }}>
          Todos los importes se muestran exclusivamente en bolívares (Bs.). Los precios corresponden al valor registrado cuando se realizó la compra.
        </p>
        <div className="flex flex-col gap-5 lg:flex-row">
          <div className="min-w-0 flex-1">
            <EditorPlantillaWhatsApp
              key={seleccionada?.id || 'nueva'}
              plantilla={seleccionada}
              onGuardar={guardar}
              guardando={guardando}
              onCambio={setBorrador}
              cargarVariables={obtenerVariablesWhatsAppCxc}
              mostrarAreaCxc
              formId="form-plantilla-recordatorio-cxc"
              ocultarBotonGuardar
            />
          </div>
          <div className="min-w-0 flex-1">
            <VistaPreviaWhatsApp mensaje={borrador?.cuerpo || ''} />
          </div>
        </div>
      </Modal>
    </div>
  );
}
