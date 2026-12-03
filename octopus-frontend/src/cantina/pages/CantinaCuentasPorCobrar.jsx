import { useState, useEffect, useCallback, useContext } from 'react';
import { HandCoins, Download, ChevronLeft, ChevronRight, RefreshCw, UserPlus, MessageSquareText } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { toast } from 'react-toastify';
import { AuthContext } from '../../context/AuthContext';
import { listarCuentasCxc, exportarCuentasCxc, getTasaVigenteCantina } from '../../api/cantina.service';
import BuscadorRepresentanteCxc from '../../components/cantina/cxc/BuscadorRepresentanteCxc';
import ListaCuentasCxc from '../../components/cantina/cxc/ListaCuentasCxc';
import EstadoCuentaCxc from '../../components/cantina/cxc/EstadoCuentaCxc';
import ClienteFormModal from '../../components/cantina/cxc/ClienteFormModal';
import {
  ROLES_ADMIN_CANTINA, listaDe, num, esCancelacion, mensajeError, descargarBlob,
} from '../../components/cantina/cxc/utilsCxc';
import { suscribirTasaCantinaCambiada } from '../tasaCantinaEvento';
import ModalRecordatorioCxcWhatsApp from '../../components/whatsapp/ModalRecordatorioCxcWhatsApp';

const AREAS = [
  { value: '', label: 'Todas las áreas' },
  { value: 'cantina', label: 'Cantina' },
  { value: 'libreria', label: 'Librería' },
];

const TIPOS = [
  { value: '', label: 'Todos los tipos' },
  { value: 'representante', label: 'Representantes' },
  { value: 'personal', label: 'Personal' },
  { value: 'otro', label: 'Otros clientes' },
];

const FIELD_STYLE = { border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '15px' };

// Cuentas por cobrar a representantes y clientes generales (ventas de cantina/librería cargadas a
// cuenta). Lista de deudores + estado de cuenta con abonos.
export default function CantinaCuentasPorCobrar() {
  const { user } = useContext(AuthContext);
  const navigate = useNavigate();
  const esAdmin = ROLES_ADMIN_CANTINA.includes((user?.rol || '').toLowerCase().trim());

  const [area, setArea] = useState('');
  const [tipo, setTipo] = useState('');
  const [agregando, setAgregando] = useState(false);
  const [soloDeuda, setSoloDeuda] = useState(true);
  const [pagina, setPagina] = useState(1);
  const [cuentas, setCuentas] = useState([]);
  const [total, setTotal] = useState(0);
  const [hayMas, setHayMas] = useState(false);
  const [cargadoPara, setCargadoPara] = useState(null);
  const [errorCarga, setErrorCarga] = useState(false);
  const [tasa, setTasa] = useState(0);
  const [exportando, setExportando] = useState(false);
  const [seleccionado, setSeleccionado] = useState(null);
  const [recordatorio, setRecordatorio] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    getTasaVigenteCantina(controller.signal)
      .then(res => setTasa(num(res.data?.valor_bs)))
      .catch(err => {
        if (!esCancelacion(err)) toast.warning('No se pudo cargar la tasa BCV: no se mostrará el equivalente en bolívares.');
      });
    return () => controller.abort();
  }, []);

  useEffect(() => suscribirTasaCantinaCambiada((detalle) => {
    setTasa(num(detalle?.valor_bs));
  }), []);

  const claveFiltros = `${area}|${tipo}|${soloDeuda}|${pagina}`;
  const cargando = cargadoPara !== claveFiltros;

  const cargar = useCallback((signal) => {
    setErrorCarga(false);
    return listarCuentasCxc({
      area: area || undefined,
      tipo: tipo || undefined,
      con_deuda: soloDeuda ? 1 : undefined,
      page: pagina,
    }, signal)
      .then(res => {
        const lista = listaDe(res.data);
        setCuentas(lista);
        setTotal(res.data?.count ?? lista.length);
        setHayMas(Boolean(res.data?.next));
      })
      .catch(async err => {
        if (esCancelacion(err)) return;
        setErrorCarga(true);
        toast.error(await mensajeError(err, 'No se pudieron cargar las cuentas por cobrar.'));
      })
      .finally(() => { if (!signal?.aborted) setCargadoPara(claveFiltros); });
  }, [area, tipo, soloDeuda, pagina, claveFiltros]);

  useEffect(() => {
    const controller = new AbortController();
    cargar(controller.signal);
    return () => controller.abort();
  }, [cargar]);

  const cambiarFiltro = (setter) => (valor) => {
    setter(valor);
    setPagina(1);
  };

  const exportar = async () => {
    if (exportando) return;
    setExportando(true);
    try {
      const res = await exportarCuentasCxc({ area: area || undefined, tipo: tipo || undefined });
      descargarBlob(new Blob([res.data], {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      }), `cuentas_por_cobrar${area ? `_${area}` : ''}.xlsx`);
      toast.success('Archivo Excel descargado.');
    } catch (err) {
      toast.error(await mensajeError(err, 'No se pudo generar el Excel.'));
    } finally {
      setExportando(false);
    }
  };

  if (seleccionado) {
    return (
      <EstadoCuentaCxc
        titular={seleccionado}
        area={area}
        tasa={tasa}
        esAdmin={esAdmin}
        onVolver={() => setSeleccionado(null)}
        onCambio={() => cargar()}
      />
    );
  }

  return (
    <div className="flex flex-col gap-4 sm:gap-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start">
        <div className="min-w-0 flex-1">
          <h1 className="text-xl font-semibold flex items-center gap-2" style={{ color: 'var(--jet)' }}>
            <HandCoins size={20} style={{ color: 'var(--pb)' }} /> Cuentas por cobrar
          </h1>
          <p className="text-sm mt-0.5" style={{ color: 'var(--ash)' }}>
            Consumos de cantina y librería cargados a la cuenta de representantes y clientes.
          </p>
        </div>
        {esAdmin && (
          <button type="button" onClick={() => navigate('/cantina/recordatorios')} className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg px-4 text-sm font-medium sm:w-auto" style={{ border: '0.5px solid var(--pb)', color: 'var(--pb)' }}>
            <MessageSquareText size={16} /> Gestionar plantillas
          </button>
        )}
      </div>

      <div className="rounded-xl p-3 sm:p-4 flex flex-col gap-3" style={{ background: '#fff', border: '0.5px solid var(--border-md)' }}>
        <BuscadorRepresentanteCxc
          onSelect={t => setSeleccionado({ tipo: t.tipo || 'representante', id: t.id })}
          permitirAgregarCliente
        />
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-3">
          <select
            value={area}
            onChange={e => cambiarFiltro(setArea)(e.target.value)}
            aria-label="Filtrar por área"
            className="w-full sm:w-auto px-3 py-2 rounded-lg outline-none min-h-[40px]"
            style={FIELD_STYLE}
          >
            {AREAS.map(a => <option key={a.value} value={a.value}>{a.label}</option>)}
          </select>
          <select
            value={tipo}
            onChange={e => cambiarFiltro(setTipo)(e.target.value)}
            aria-label="Filtrar por tipo"
            className="w-full sm:w-auto px-3 py-2 rounded-lg outline-none min-h-[40px]"
            style={FIELD_STYLE}
          >
            {TIPOS.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}
          </select>
          <label className="flex items-center gap-2 text-sm cursor-pointer min-h-[40px]" style={{ color: 'var(--jet)' }}>
            <input
              type="checkbox"
              checked={soloDeuda}
              onChange={e => cambiarFiltro(setSoloDeuda)(e.target.checked)}
              className="h-4 w-4"
            />
            Solo con deuda
          </label>
          <button
            type="button"
            onClick={() => setAgregando(true)}
            className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl text-sm font-medium min-h-[40px] w-full sm:w-auto sm:ml-auto"
            style={{ border: '0.5px solid var(--pb)', color: 'var(--pb)' }}
          >
            <UserPlus size={15} /> Agregar cliente
          </button>
          {esAdmin && (
            <button
              type="button"
              onClick={exportar}
              disabled={exportando}
              className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl text-sm font-medium text-white min-h-[40px] w-full sm:w-auto disabled:opacity-60"
              style={{ background: 'var(--pb)' }}
            >
              <Download size={15} /> {exportando ? 'Generando…' : 'Exportar Excel'}
            </button>
          )}
        </div>
      </div>

      {agregando && (
        <ClienteFormModal
          open
          onClose={() => setAgregando(false)}
          onGuardado={nuevo => setSeleccionado({ tipo: nuevo.tipo, id: nuevo.id })}
        />
      )}

      {errorCarga && !cargando ? (
        <div className="rounded-xl p-6 flex flex-col items-center gap-3 text-center" role="alert" style={{ background: '#fff', border: '0.5px solid var(--border-md)' }}>
          <p className="text-sm" style={{ color: 'var(--red)' }}>No se pudieron cargar las cuentas por cobrar.</p>
          <button
            type="button"
            onClick={() => { setCargadoPara(null); cargar(); }}
            className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl text-sm font-medium text-white min-h-[40px] w-full sm:w-auto"
            style={{ background: 'var(--pb)' }}
          >
            <RefreshCw size={15} /> Reintentar
          </button>
        </div>
      ) : (
        <ListaCuentasCxc
          cuentas={cuentas}
          cargando={cargando}
          tasa={tasa}
          onVer={c => setSeleccionado({ tipo: c.tipo || 'representante', id: c.id })}
          onRecordatorio={setRecordatorio}
        />
      )}

      {!cargando && !errorCarga && (pagina > 1 || hayMas) && (
        <div className="flex items-center justify-between gap-3 text-sm" style={{ color: 'var(--ash)' }}>
          <button
            type="button"
            onClick={() => setPagina(p => Math.max(p - 1, 1))}
            disabled={pagina === 1}
            className="inline-flex items-center gap-1 px-3 py-2 rounded-lg min-h-[40px] disabled:opacity-40"
            style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
          >
            <ChevronLeft size={15} /> Anterior
          </button>
          <span>Página {pagina}{total ? ` · ${total} cuentas` : ''}</span>
          <button
            type="button"
            onClick={() => setPagina(p => p + 1)}
            disabled={!hayMas}
            className="inline-flex items-center gap-1 px-3 py-2 rounded-lg min-h-[40px] disabled:opacity-40"
            style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
          >
            Siguiente <ChevronRight size={15} />
          </button>
        </div>
      )}
      {recordatorio && (
        <ModalRecordatorioCxcWhatsApp
          key={`${recordatorio.tipo || 'representante'}:${recordatorio.id}:${area || 'todas'}`}
          open
          titular={recordatorio}
          area={area}
          onClose={() => setRecordatorio(null)}
        />
      )}
    </div>
  );
}
