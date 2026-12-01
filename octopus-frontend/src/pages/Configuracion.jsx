import { useEffect, useContext, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
    Settings, Calendar, Wallet, AlertTriangle, Save,
    RefreshCcw, CheckCircle, X, Loader2, BarChart3, Clock,
    Building, Plus, Pencil, Trash2, Briefcase, School, Phone, Mail, MapPin, Landmark,
    Image, Upload, Trash, MessageCircle, Bell, CheckCircle2, XCircle, ExternalLink, Check,
    GraduationCap, Sparkles,
} from 'lucide-react';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import { AuthContext } from '../context/AuthContext';
import DatePickerES from '../components/DatePickerES';
import ConfirmDeleteModal from '../components/ConfirmDeleteModal';
import RecortadorImagen from '../components/ui/RecortadorImagen';
import { Modal } from '../components/ui/Modal';
import { useConfiguracion } from '../hooks/useConfiguracion';
import { useGrados } from '../hooks/useGrados';
import { useBancosCobranza } from '../hooks/useBancosCobranza';
import { useBancosNomina } from '../hooks/useBancosNomina';
import { useTiposCargo } from '../hooks/useTiposCargo';
import TiposCargoEspecialTab from '../components/configuracion/TiposCargoEspecialTab';
import ConciliadorBancoCampos from '../components/configuracion/ConciliadorBancoCampos';
import BecasTab from '../components/configuracion/BecasTab';
import ReglasRecargoPagoTab from '../components/configuracion/ReglasRecargoPagoTab';
import ConfiguracionCobranzaInteligente from './ConfiguracionCobranzaInteligente';
import MetasBancoTab from '../components/configuracion/MetasBancoTab';
import { useNotificaciones, PAGE_SIZE_LOGS } from '../hooks/useNotificaciones';
import { useLogosRecibo } from '../hooks/useLogosRecibo';
import { useBranding } from '../context/BrandingContext';

const TIPO_LABELS = {
    transferencia:  'Transferencia',
    pago_movil:     'Pago Móvil',
    punto_de_venta: 'Punto de Venta',
    zelle:          'Zelle',
};

// Índice de secciones de la página: chips que saltan con scroll suave y marcan la sección visible.
const SECCIONES = [
    { id: 'cfg-general', label: 'General', Icono: School },
    { id: 'cfg-academico', label: 'Académico', Icono: GraduationCap },
    { id: 'cfg-financiero', label: 'Financiero', Icono: Wallet },
    { id: 'cfg-comunicacion', label: 'Comunicación', Icono: Bell },
];

// Título de cada grupo de parámetros (General, Académico, Financiero, Comunicación).
const GrupoTitulo = ({ Icono, titulo, descripcion }) => (
    <div className="flex items-center gap-3 pb-3" style={{ borderBottom: '0.5px solid var(--border-md)' }}>
        <div className="p-2 rounded-xl shrink-0" style={{ background: 'var(--pb-light)' }}>
            <Icono size={18} style={{ color: 'var(--pb)' }} aria-hidden="true" />
        </div>
        <div className="min-w-0">
            <h2 className="text-base sm:text-lg font-semibold leading-tight" style={{ color: 'var(--jet)' }}>{titulo}</h2>
            <p className="text-xs" style={{ color: 'var(--ash)' }}>{descripcion}</p>
        </div>
    </div>
);

const NavSecciones = () => {
    const [activa, setActiva] = useState(SECCIONES[0].id);
    // Tras pulsar un chip, la selección manda mientras dura el salto (las secciones cortas del final
    // de la página no pueden llegar arriba del todo y el cálculo por posición marcaría otra).
    const bloqueado = useRef(false);

    // Sección actual = la última cuyo borde superior ya pasó por debajo del índice fijo.
    useEffect(() => {
        const nav = document.querySelector('nav[aria-label="Secciones de configuración"]');
        let scroller = nav?.parentElement;
        while (scroller && !(/(auto|scroll)/.test(getComputedStyle(scroller).overflowY))) scroller = scroller.parentElement;
        const destino = scroller || window;
        let pendiente = false;

        const calcular = () => {
            pendiente = false;
            if (bloqueado.current) return;
            // El bloque fijo (encabezado + índice) es el padre del nav.
            // Debe quedar por debajo de donde aterriza una sección tras saltar (scroll-mt-44).
            const linea = (nav?.parentElement?.getBoundingClientRect().bottom ?? 0) + 72;
            let actual = SECCIONES[0].id;
            SECCIONES.forEach(s => {
                const el = document.getElementById(s.id);
                if (el && el.getBoundingClientRect().top <= linea) actual = s.id;
            });
            const fin = scroller ? scroller.scrollTop + scroller.clientHeight >= scroller.scrollHeight - 4 : false;
            setActiva(fin ? SECCIONES[SECCIONES.length - 1].id : actual);
        };
        const alScroll = () => { if (!pendiente) { pendiente = true; requestAnimationFrame(calcular); } };

        destino.addEventListener('scroll', alScroll, { passive: true });
        calcular();
        return () => destino.removeEventListener('scroll', alScroll);
    }, []);

    // Mantiene el chip activo a la vista dentro de la barra (sin mover la página).
    useEffect(() => {
        const chip = document.querySelector(`[data-cfg-chip="${activa}"]`);
        const barra = chip?.parentElement;
        if (!chip || !barra) return;
        barra.scrollTo({ left: chip.offsetLeft - (barra.clientWidth - chip.offsetWidth) / 2, behavior: 'smooth' });
    }, [activa]);

    const irA = (id) => {
        setActiva(id);
        bloqueado.current = true;
        setTimeout(() => { bloqueado.current = false; }, 1200);
        const reducido = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        document.getElementById(id)?.scrollIntoView({ behavior: reducido ? 'auto' : 'smooth', block: 'start' });
    };

    return (
        <nav aria-label="Secciones de configuración">
            <div className="flex gap-2 overflow-x-auto scroll-fino pb-1">
                {SECCIONES.map(({ id, label, Icono }) => {
                    const on = activa === id;
                    return (
                        <button key={id} type="button" data-cfg-chip={id} onClick={() => irA(id)}
                            aria-current={on ? 'true' : undefined}
                            className="shrink-0 inline-flex items-center gap-1.5 px-3.5 min-h-[40px] rounded-full text-xs sm:text-[13px] font-medium whitespace-nowrap transition-colors"
                            style={on
                                ? { background: 'var(--pb)', color: '#fff', border: '0.5px solid var(--pb)' }
                                : { background: 'var(--porcelain)', color: 'var(--ash)', border: '0.5px solid var(--border-md)' }}>
                            <Icono size={14} aria-hidden="true" />
                            {label}
                        </button>
                    );
                })}
            </div>
        </nav>
    );
};

const Configuracion = () => {
    const { user } = useContext(AuthContext);
    const [showQuitarGradosModal, setShowQuitarGradosModal] = useState(false);
    const [notifAbierto, setNotifAbierto] = useState(false);
    // Se abre solo al llegar con #cobranza-inteligente (enlaces y la ruta vieja redirigen aquí).
    const [inteligenteAbierto, setInteligenteAbierto] = useState(() => window.location.hash === '#cobranza-inteligente');

    const {
        config, loading, saving, cargandoCuotas, quitandoGrados,
        fetchConfig, handleConfigChange, handleSaveConfig, handleCargarCuotasInscripcion,
        handleQuitarGradosAlumnos,
    } = useConfiguracion();

    // El backend guarda "adelantos_requieren_usd" y "abonos_parciales_requieren_usd"
    // como dos flags independientes (permite activar uno sin el otro), pero
    // esta pantalla los presenta como un único control — se escriben siempre
    // juntos al mismo valor. Desde 2026-09-17 "abonos_parciales_requieren_usd"
    // solo restringe abonos parciales de ADELANTOS (meses futuros) — nunca de
    // mensualidades ya vencidas, sin importar este switch (ver
    // NOTAS_TECNICAS.md / cobranza/serializers.py::validate).
    const handleToggleDivisas = (e) => {
        const { checked } = e.target;
        handleConfigChange({ target: { name: 'adelantos_requieren_usd', type: 'checkbox', checked } });
        handleConfigChange({ target: { name: 'abonos_parciales_requieren_usd', type: 'checkbox', checked } });
    };

    const {
        grados, gradosLoading,
        showGradoModal, setShowGradoModal, gradoEditando, gradoForm, setGradoForm,
        gradoSaving, showDeleteGradoModal, setShowDeleteGradoModal, gradoAEliminar, setGradoAEliminar,
        fetchGrados, handleUpdateCupos, openCreateGrado, openEditGrado, handleSaveGrado,
        confirmarEliminarGrado, handleDeleteGrado,
    } = useGrados();

    const {
        bancos, bancosLoading,
        showBancoModal, setShowBancoModal, bancoEditando, bancoForm, setBancoForm, bancoSaving,
        showDeleteBancoModal, setShowDeleteBancoModal, bancoAEliminar, setBancoAEliminar,
        fetchBancos, openCreateModal, openEditModal, handleSaveBanco,
        handleToggleActivo, confirmarEliminarBanco, handleDeleteBanco,
    } = useBancosCobranza();

    const {
        bancosNomina, bancosNominaLoading,
        showBancoNominaModal, setShowBancoNominaModal, bancoNominaEditando,
        bancoNominaForm, setBancoNominaForm, bancoNominaSaving,
        showDeleteBancoNominaModal, setShowDeleteBancoNominaModal,
        bancoNominaAEliminar, setBancoNominaAEliminar,
        fetchBancosNomina, openCreateBancoNomina, openEditBancoNomina,
        handleSaveBancoNomina, confirmarEliminarBancoNomina, handleDeleteBancoNomina,
    } = useBancosNomina();

    const {
        tiposCargo, tiposCargoLoading,
        showTipoCargoModal, setShowTipoCargoModal, tipoCargoEditando,
        tipoCargoForm, setTipoCargoForm, tipoCargoSaving,
        showDeleteTipoModal, setShowDeleteTipoModal, tipoCargoAEliminar, setTipoCargoAEliminar,
        fetchTiposCargo, openCreateTipoCargo, openEditTipoCargo, handleSaveTipoCargo,
        confirmarEliminarTipo, handleDeleteTipoCargo,
    } = useTiposCargo();

    const {
        configNotif, logsNotif, pruebaForm, setPruebaForm,
        pruebaCargando, pruebaResultado, logsFiltro, setLogsFiltro,
        logsLoading, cargarConfigNotificaciones, handleEnviarPrueba,
        aplicarFiltrosLogs, cambiarPaginaLogs,
    } = useNotificaciones(notifAbierto);

    const { refreshBranding } = useBranding();
    const {
        logosRecibo, showLogosModal, setShowLogosModal, logosForm,
        afiliacionNombreForm, setAfiliacionNombreForm,
        openLogosModal, handleLogosUpload, handleImagenRecortada, handleRemoveLogo, handleSaveLogos, savingLogos,
    } = useLogosRecibo(config, fetchConfig, refreshBranding);
    const [archivoParaRecortar, setArchivoParaRecortar] = useState(null);
    const [campoParaRecortar, setCampoParaRecortar] = useState(null);

    const handleGuardarConfiguracion = async (e) => {
        e.preventDefault();
        await handleSaveConfig(e);
        refreshBranding();
    };

    const handleRefreshAll = () => {
        fetchConfig();
        fetchGrados();
        fetchBancos();
        fetchBancosNomina();
        fetchTiposCargo();
        cargarConfigNotificaciones();
    };

    // Cerrar cualquier modal al presionar Escape
    useEffect(() => {
        const handler = (e) => {
            if (e.key !== 'Escape') return;
            setShowLogosModal(false);
            setShowGradoModal(false);
            setShowBancoModal(false);
            setShowBancoNominaModal(false);
            setShowTipoCargoModal(false);
        };
        document.addEventListener('keydown', handler);
        return () => document.removeEventListener('keydown', handler);
    // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    // Con #cobranza-inteligente, llevar la vista a esa sección cuando la página termina de cargar.
    useEffect(() => {
        if (!loading && window.location.hash === '#cobranza-inteligente') {
            document.getElementById('cobranza-inteligente')?.scrollIntoView({ behavior: 'smooth' });
        }
    }, [loading]);

    const isAuthorized = user && ['director', 'sistemas', 'administrador'].includes(user.rol);

    if (!isAuthorized && !loading) return (
        <div className="flex flex-col items-center justify-center p-20 text-center">
            <AlertTriangle size={48} className="mb-4 text-red-500" />
            <h2 className="text-xl font-bold" style={{ color: 'var(--jet)' }}>Acceso Restringido</h2>
            <p className="text-sm mt-2" style={{ color: 'var(--ash)' }}>
                Su perfil no tiene permisos para modificar los parámetros maestros del sistema.
            </p>
        </div>
    );

    if (loading) return (
        <div className="flex flex-col items-center justify-center p-20">
            <Loader2 className="animate-spin mb-4" size={40} style={{ color: 'var(--pb)' }} />
            <p className="font-medium text-sm" style={{ color: 'var(--ash)' }}>Sincronizando parámetros Octopus...</p>
        </div>
    );

    return (
        <div className="max-w-6xl mx-auto space-y-6 animate-fadeIn pb-20">

            {/* Encabezado + índice de secciones: bloque fijo. -top-6 compensa el padding del
                contenedor que scrollea para que se pegue al borde real y no deje pasar contenido. */}
            <div className="sticky -top-6 z-20 -mx-4 px-4 md:-mx-6 md:px-6 pt-3 pb-2 space-y-2"
                style={{ background: 'var(--bg)', borderBottom: '0.5px solid var(--border-md)', boxShadow: '0 8px 12px -10px rgba(43,48,58,0.18)' }}>
                <div className="flex flex-row justify-between items-center gap-3">
                    <div className="flex items-center gap-3 min-w-0 flex-1">
                        <div className="hidden sm:block p-2 rounded-xl shrink-0" style={{ background: 'var(--pb-light)' }}>
                            <Settings size={18} style={{ color: 'var(--pb)' }} />
                        </div>
                        <div className="min-w-0">
                            <h2 className="text-sm sm:text-base font-semibold truncate" style={{ color: 'var(--jet)' }}>Configuración del Sistema</h2>
                            <p className="hidden md:block text-xs mt-0.5 truncate" style={{ color: 'var(--ash)' }}>Períodos escolares, inscripciones y parámetros de cobro</p>
                        </div>
                    </div>
                    <div className="flex flex-nowrap items-center gap-2 shrink-0">
                        {config?.periodo_escolar_activo && (
                            <span className="hidden lg:inline-block px-2.5 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider"
                                style={{ background: 'var(--pb-light)', color: 'var(--pb)' }}>
                                {config.periodo_escolar_activo}
                            </span>
                        )}
                        <span className="hidden lg:inline-block px-2.5 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider"
                            style={config?.inscripciones_abiertas
                                ? { background: '#dcfce7', color: '#16a34a' }
                                : { background: 'var(--red-light)', color: 'var(--red)' }}>
                            {config?.inscripciones_abiertas ? 'Inscripciones abiertas' : 'Inscripciones cerradas'}
                        </span>
                        <button onClick={handleRefreshAll} disabled={loading} aria-label="Actualizar"
                            className="flex items-center justify-center gap-1.5 min-w-[40px] min-h-[40px] px-2.5 sm:px-3 rounded-lg text-xs font-medium transition-all disabled:opacity-50"
                            style={{ border: '0.5px solid var(--border-md)', color: 'var(--ash)', background: 'var(--porcelain)' }}>
                            <RefreshCcw size={13} className={loading ? 'animate-spin' : ''} />
                            <span className="hidden sm:inline">Actualizar</span>
                        </button>
                        <button type="button" onClick={handleGuardarConfiguracion} disabled={saving}
                            className="flex items-center justify-center gap-2 min-h-[40px] px-3.5 rounded-lg text-xs sm:text-sm font-semibold text-white transition-all disabled:opacity-50"
                            style={{ background: 'var(--pb)' }}>
                            {saving ? <Loader2 className="animate-spin" size={15} /> : <Save size={15} />}
                            Guardar
                        </button>
                    </div>
                </div>

                <NavSecciones />
            </div>

            {/* ── GENERAL ── */}
            <section id="cfg-general" className="space-y-5 pt-2 scroll-mt-44">
                <GrupoTitulo Icono={School} titulo="General" descripcion="Identidad del colegio y de sus recibos" />

                {/* Datos del Colegio */}
                <div id="cfg-colegio" className="rounded-xl overflow-hidden scroll-mt-44" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                    <div className="px-5 py-3.5 flex items-center gap-3" style={{ borderBottom: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                        <div className="p-1.5 rounded-lg" style={{ background: 'var(--pb-light)' }}>
                            <School size={15} style={{ color: 'var(--pb)' }} />
                        </div>
                        <h3 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>Datos del Colegio</h3>
                    </div>
                    <div className="p-5 space-y-4">
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                            <div className="col-span-2">
                                <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Nombre del Colegio</label>
                                <input type="text" name="nombre_colegio" value={config?.nombre_colegio || ''} onChange={handleConfigChange}
                                    className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                    style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                    placeholder="Ej. U.E. Mi Colegio" />
                            </div>
                            <div>
                                <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>RIF</label>
                                <input type="text" name="rif" value={config?.rif || ''} onChange={handleConfigChange}
                                    className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                    style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                    placeholder="Ej. J-12345678-9" />
                            </div>
                            <div>
                                <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Teléfono</label>
                                <div className="relative">
                                    <Phone size={13} className="absolute left-3 top-1/2 -translate-y-1/2" style={{ color: 'var(--ash)' }} />
                                    <input type="tel" name="telefono_colegio" value={config?.telefono_colegio || ''} onChange={handleConfigChange}
                                        className="w-full pl-8 pr-3 py-2 rounded-lg text-sm outline-none"
                                        style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                        placeholder="Ej. 0212-1234567" />
                                </div>
                            </div>
                            <div className="col-span-2">
                                <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Correo Electrónico</label>
                                <div className="relative">
                                    <Mail size={13} className="absolute left-3 top-1/2 -translate-y-1/2" style={{ color: 'var(--ash)' }} />
                                    <input type="email" name="correo_colegio" value={config?.correo_colegio || ''} onChange={handleConfigChange}
                                        className="w-full pl-8 pr-3 py-2 rounded-lg text-sm outline-none"
                                        style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                        placeholder="Ej. info@colegio.edu.ve" />
                                </div>
                            </div>
                            <div>
                                <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Municipio</label>
                                <input type="text" name="municipio" value={config?.municipio || ''} onChange={handleConfigChange}
                                    className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                    style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                    placeholder="Ej. Sucre" />
                            </div>
                            <div>
                                <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Estado</label>
                                <input type="text" name="estado_colegio" value={config?.estado_colegio || ''} onChange={handleConfigChange}
                                    className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                    style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                    placeholder="Ej. Miranda" />
                            </div>
                            <div className="col-span-2">
                                <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Dirección</label>
                                <div className="relative">
                                    <MapPin size={13} className="absolute left-3 top-3" style={{ color: 'var(--ash)' }} />
                                    <textarea name="direccion_colegio" value={config?.direccion_colegio || ''} onChange={handleConfigChange}
                                        rows={2}
                                        className="w-full pl-8 pr-3 py-2 rounded-lg text-sm outline-none resize-none"
                                        style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                        placeholder="Dirección completa del colegio" />
                                </div>
                            </div>

                            {/* Personalización visual del portal */}
                            <div className="col-span-2 pt-2" style={{ borderTop: '0.5px solid var(--border-md)' }}>
                                <p className="text-[11px] uppercase tracking-widest mb-3 font-medium" style={{ color: 'var(--pb)' }}>Personalización visual del portal</p>
                                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                                    <div>
                                        <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Color Primario</label>
                                        <div className="flex items-center gap-2">
                                            <input type="color" name="color_primario" value={config?.color_primario || '#0fa3b1'} onChange={handleConfigChange}
                                                className="h-9 w-10 rounded cursor-pointer border-0 p-0.5"
                                                style={{ border: '0.5px solid var(--border-md)' }} />
                                            <input type="text" name="color_primario" value={config?.color_primario || '#0fa3b1'} onChange={handleConfigChange}
                                                maxLength={7}
                                                className="flex-1 px-3 py-2 rounded-lg text-sm outline-none font-mono"
                                                style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                                placeholder="#0fa3b1" />
                                        </div>
                                    </div>
                                    <div>
                                        <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Color Secundario</label>
                                        <div className="flex items-center gap-2">
                                            <input type="color" name="color_secundario" value={config?.color_secundario || '#1f3864'} onChange={handleConfigChange}
                                                className="h-9 w-10 rounded cursor-pointer border-0 p-0.5"
                                                style={{ border: '0.5px solid var(--border-md)' }} />
                                            <input type="text" name="color_secundario" value={config?.color_secundario || '#1f3864'} onChange={handleConfigChange}
                                                maxLength={7}
                                                className="flex-1 px-3 py-2 rounded-lg text-sm outline-none font-mono"
                                                style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                                placeholder="#1f3864" />
                                        </div>
                                    </div>
                                    <div className="sm:col-span-2">
                                        <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>URL del Logo</label>
                                        <input type="url" name="logo_url" value={config?.logo_url || ''} onChange={handleConfigChange}
                                            className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                            style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                            placeholder="https://ejemplo.com/logo.png" />
                                        {config?.logo_url && (
                                            <div className="mt-2 flex items-center gap-3">
                                                <img src={config.logo_url} alt="Preview logo"
                                                    className="h-10 w-auto object-contain rounded border"
                                                    style={{ border: '0.5px solid var(--border-md)' }}
                                                    onError={e => { e.target.style.display = 'none'; }} />
                                                <span className="text-xs" style={{ color: 'var(--ash)' }}>Vista previa del logo</span>
                                            </div>
                                        )}
                                    </div>
                                    <div>
                                        <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Título del sitio</label>
                                        <input type="text" name="titulo_web" value={config?.titulo_web || ''} onChange={handleConfigChange}
                                            className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                            style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                            placeholder="Ej. Mi Colegio (si vacío, usa el Nombre del Colegio)" maxLength={200} />
                                    </div>
                                    <div>
                                        <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Descripción del sitio (SEO)</label>
                                        <input type="text" name="descripcion_web" value={config?.descripcion_web || ''} onChange={handleConfigChange}
                                            className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                            style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                            placeholder="Ej. Sistema de gestión escolar de Mi Colegio" maxLength={300} />
                                    </div>
                                    <div className="sm:col-span-2 flex flex-wrap gap-3">
                                        <button type="button"
                                            onClick={() => window.open('/portal', '_blank')}
                                            className="flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors"
                                            style={{ background: 'var(--pb-light)', color: 'var(--pb)' }}>
                                            <ExternalLink size={14} />
                                            Vista previa del portal
                                        </button>
                                        <button type="button"
                                            onClick={() => window.open('/login', '_blank')}
                                            className="flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors"
                                            style={{ background: 'var(--pb-light)', color: 'var(--pb)' }}>
                                            <GraduationCap size={14} />
                                            Ir al Portal Docente
                                        </button>
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>

                {/* Logos del Recibo */}
                <div id="cfg-recibos" className="rounded-xl overflow-hidden scroll-mt-44" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                    <div className="px-5 py-3.5 flex items-center justify-between" style={{ borderBottom: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                        <div className="flex items-center gap-3">
                            <div className="p-1.5 rounded-lg" style={{ background: 'var(--pb-light)' }}>
                                <Image size={15} style={{ color: 'var(--pb)' }} />
                            </div>
                            <div>
                                <h3 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>Logo del Colegio</h3>
                                <p className="text-[11px]" style={{ color: 'var(--ash)' }}>Se usa en recibos, favicon/ícono de la app, páginas de login y el logo lateral junto al nombre del colegio</p>
                            </div>
                        </div>
                        <button type="button" onClick={openLogosModal}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white"
                            style={{ background: 'var(--pb)' }}>
                            <Pencil size={13} /> Configurar
                        </button>
                    </div>
                    <div className="p-5">
                        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">

                            {/* Logo Colegio */}
                            <div className="rounded-lg p-4 flex flex-col gap-3" style={{ border: '0.5px solid var(--border)', background: 'var(--bg)' }}>
                                <div className="flex items-center justify-between gap-2">
                                    <p className="text-[11px] uppercase tracking-widest font-medium" style={{ color: 'var(--ash)' }}>Logo Colegio</p>
                                    {logosRecibo.logoColegio ? (
                                        <span className="flex items-center gap-1 text-[10px] font-semibold" style={{ color: '#16a34a' }}>
                                            <CheckCircle2 size={12} /> Configurado
                                        </span>
                                    ) : (
                                        <span className="flex items-center gap-1 text-[10px] font-medium" style={{ color: 'var(--ash)' }}>
                                            <XCircle size={12} /> Sin configurar
                                        </span>
                                    )}
                                </div>
                                <div className="w-full h-24 rounded-lg flex items-center justify-center" style={{ background: '#fff', border: '0.5px solid var(--border-md)' }}>
                                    {logosRecibo.logoColegio
                                        ? <img src={logosRecibo.logoColegio} alt="Logo Colegio" className="max-w-[80%] max-h-[80%] object-contain" />
                                        : <div className="flex flex-col items-center gap-1" style={{ color: 'var(--ash)' }}>
                                            <Image size={20} className="opacity-30" />
                                            <span className="text-[10px]">Sin logo</span>
                                        </div>
                                    }
                                </div>
                                {config?.afiliacion_nombre && (
                                    <p className="text-[11px] leading-snug" style={{ color: 'var(--ash)' }}>
                                        Afiliado a: <span className="font-semibold" style={{ color: 'var(--jet)' }}>{config.afiliacion_nombre}</span>
                                    </p>
                                )}
                            </div>

                            {/* Encabezado personalizado */}
                            <div className="rounded-lg p-4 flex flex-col gap-3" style={{ border: '0.5px solid var(--border)', background: 'var(--bg)' }}>
                                <div className="flex items-center justify-between gap-2">
                                    <p className="text-[11px] uppercase tracking-widest font-medium" style={{ color: 'var(--ash)' }}>Encabezado personalizado</p>
                                    {logosRecibo.encabezadoPersonalizado ? (
                                        <span className="flex items-center gap-1 text-[10px] font-semibold" style={{ color: '#16a34a' }}>
                                            <CheckCircle2 size={12} /> Configurado
                                        </span>
                                    ) : (
                                        <span className="flex items-center gap-1 text-[10px] font-medium" style={{ color: 'var(--ash)' }}>
                                            <XCircle size={12} /> Sin configurar
                                        </span>
                                    )}
                                </div>
                                <div className="w-full h-24 rounded-lg flex items-center justify-center overflow-hidden" style={{ background: '#fff', border: '0.5px solid var(--border-md)' }}>
                                    {logosRecibo.encabezadoPersonalizado
                                        ? <img src={logosRecibo.encabezadoPersonalizado} alt="Encabezado personalizado" className="max-w-full max-h-full object-contain" />
                                        : <div className="flex flex-col items-center gap-1 px-3 text-center" style={{ color: 'var(--ash)' }}>
                                            <Image size={20} className="opacity-30" />
                                            <span className="text-[10px]">Se usa el encabezado por defecto</span>
                                        </div>
                                    }
                                </div>
                                <p className="text-[11px] leading-snug" style={{ color: 'var(--ash)' }}>
                                    {logosRecibo.encabezadoPersonalizado
                                        ? 'Reemplaza el encabezado estructurado del recibo.'
                                        : 'Por defecto se arma con nombre, RIF, dirección, teléfono y logo.'}
                                </p>
                            </div>

                            {/* Pie de página personalizado */}
                            <div className="rounded-lg p-4 flex flex-col gap-3" style={{ border: '0.5px solid var(--border)', background: 'var(--bg)' }}>
                                <div className="flex items-center justify-between gap-2">
                                    <p className="text-[11px] uppercase tracking-widest font-medium" style={{ color: 'var(--ash)' }}>Pie de página personalizado</p>
                                    {logosRecibo.piePaginaPersonalizado ? (
                                        <span className="flex items-center gap-1 text-[10px] font-semibold" style={{ color: '#16a34a' }}>
                                            <CheckCircle2 size={12} /> Configurado
                                        </span>
                                    ) : (
                                        <span className="flex items-center gap-1 text-[10px] font-medium" style={{ color: 'var(--ash)' }}>
                                            <XCircle size={12} /> Sin configurar
                                        </span>
                                    )}
                                </div>
                                <div className="w-full h-24 rounded-lg flex items-center justify-center overflow-hidden" style={{ background: '#fff', border: '0.5px solid var(--border-md)' }}>
                                    {logosRecibo.piePaginaPersonalizado
                                        ? <img src={logosRecibo.piePaginaPersonalizado} alt="Pie de página personalizado" className="max-w-full max-h-full object-contain" />
                                        : <div className="flex flex-col items-center gap-1 px-3 text-center" style={{ color: 'var(--ash)' }}>
                                            <Image size={20} className="opacity-30" />
                                            <span className="text-[10px]">Se usa el pie de página por defecto</span>
                                        </div>
                                    }
                                </div>
                                <p className="text-[11px] leading-snug" style={{ color: 'var(--ash)' }}>
                                    {logosRecibo.piePaginaPersonalizado
                                        ? 'Reemplaza el pie de página estructurado del recibo.'
                                        : 'Por defecto se arma con dirección y teléfono.'}
                                </p>
                            </div>
                        </div>
                    </div>
                </div>
            </section>

            {/* ── ACADÉMICO ── */}
            <section id="cfg-academico" className="space-y-5 pt-2 scroll-mt-44">
                <GrupoTitulo Icono={GraduationCap} titulo="Académico" descripcion="Año escolar, inscripciones y cupos por grado" />

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-stretch">
                    {/* Año Escolar */}
                    <div id="cfg-anio" className="rounded-xl overflow-hidden scroll-mt-44" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                        <div className="px-5 py-3.5 flex items-center gap-3" style={{ borderBottom: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                            <div className="p-1.5 rounded-lg" style={{ background: 'var(--pb-light)' }}>
                                <Calendar size={15} style={{ color: 'var(--pb)' }} />
                            </div>
                            <h3 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>Año Escolar</h3>
                        </div>
                        <div className="p-5 space-y-4">
                            <div>
                                <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Período Activo</label>
                                <input type="text" name="periodo_escolar_activo" value={config?.periodo_escolar_activo || ''} onChange={handleConfigChange}
                                    className="w-full px-3 py-2 rounded-lg text-sm outline-none font-medium"
                                    style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }} />
                            </div>
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                                <div>
                                    <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Inicio del Año</label>
                                    <DatePickerES name="fecha_inicio_ano_escolar" value={config?.fecha_inicio_ano_escolar || ''} onChange={handleConfigChange}
                                        className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                        style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }} />
                                </div>
                                <div>
                                    <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Fin del Año</label>
                                    <DatePickerES name="fecha_fin_ano_escolar" value={config?.fecha_fin_ano_escolar || ''} onChange={handleConfigChange}
                                        className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                        style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }} />
                                </div>
                            </div>
                            <p className="text-xs leading-5" style={{ color: 'var(--ash)' }}>
                                Al guardar, el período escolar se crea o actualiza automáticamente.{' '}
                                <Link to="/configuracion/periodos-escolares" className="font-medium underline" style={{ color: 'var(--pb)' }}>
                                    Ver períodos escolares
                                </Link>
                            </p>
                        </div>
                    </div>

                    {/* Inscripciones */}
                    <div className="rounded-xl overflow-hidden" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                        <div className="px-5 py-3.5 flex items-center justify-between" style={{ borderBottom: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                            <div className="flex items-center gap-3">
                                <div className="p-1.5 rounded-lg" style={{ background: '#dcfce7' }}>
                                    <CheckCircle size={15} style={{ color: '#16a34a' }} />
                                </div>
                                <h3 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>Proceso de Inscripción</h3>
                            </div>
                            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider"
                                style={config?.inscripciones_abiertas
                                    ? { background: '#dcfce7', color: '#16a34a' }
                                    : { background: 'var(--red-light)', color: 'var(--red)' }}>
                                {config?.inscripciones_abiertas ? 'Abiertas' : 'Cerradas'}
                            </span>
                        </div>
                        <div className="p-5">
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                                <div>
                                    <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Inicio Inscripciones</label>
                                    <DatePickerES name="fecha_inicio_inscripciones" value={config?.fecha_inicio_inscripciones || ''} onChange={handleConfigChange}
                                        className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                        style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }} />
                                </div>
                                <div>
                                    <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Cierre Inscripciones</label>
                                    <DatePickerES name="fecha_fin_inscripciones" value={config?.fecha_fin_inscripciones || ''} onChange={handleConfigChange}
                                        className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                        style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }} />
                                </div>
                            </div>
                        </div>
                    </div>
                </div>

                {/* Iniciar Nueva Inscripción — quita el grado a todos los alumnos */}
                <div className="rounded-xl overflow-hidden" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                    <div className="px-5 py-3 flex items-center gap-2" style={{ background: 'var(--bg)', borderBottom: '0.5px solid var(--border-md)' }}>
                        <GraduationCap size={13} style={{ color: 'var(--red)' }} />
                        <span className="text-[10px] font-bold uppercase tracking-widest" style={{ color: 'var(--ash)' }}>Nuevo Período</span>
                    </div>
                    <div className="p-5 space-y-3">
                        <p className="text-xs leading-relaxed" style={{ color: 'var(--ash)' }}>
                            Quita el grado a todos los alumnos activos para arrancar el proceso de inscripción del nuevo período. Todos quedarán como "sin inscribir" hasta que se les asigne grado de nuevo. Esta acción no elimina alumnos ni su historial de pagos.
                        </p>
                        <button type="button" onClick={() => setShowQuitarGradosModal(true)} disabled={quitandoGrados}
                            className="flex items-center justify-center gap-2 w-full py-2.5 rounded-lg text-sm font-semibold text-white disabled:opacity-50"
                            style={{ background: 'var(--red)' }}>
                            {quitandoGrados ? <Loader2 className="animate-spin" size={15} /> : <GraduationCap size={15} />}
                            Quitar Grado a Todos los Alumnos
                        </button>
                    </div>
                </div>

                {/* Control de Cupos — tabla, ancho completo */}
                <div id="cfg-cupos" className="rounded-xl overflow-hidden scroll-mt-44" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                    <div className="px-5 py-3.5 flex items-center justify-between" style={{ borderBottom: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                        <div className="flex items-center gap-3">
                            <div className="p-1.5 rounded-lg" style={{ background: 'var(--pb-light)' }}>
                                <BarChart3 size={15} style={{ color: 'var(--pb)' }} />
                            </div>
                            <h3 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>Control de Cupos</h3>
                        </div>
                        <button type="button" onClick={openCreateGrado}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white"
                            style={{ background: 'var(--pb)' }}>
                            <Plus size={13} /> Agregar Grado
                        </button>
                    </div>
                    {gradosLoading ? (
                        <div className="flex justify-center py-10">
                            <Loader2 className="animate-spin" size={22} style={{ color: 'var(--pb)' }} />
                        </div>
                    ) : grados.length === 0 ? (
                        <div className="flex flex-col items-center py-10" style={{ color: 'var(--ash)' }}>
                            <BarChart3 size={30} className="mb-2 opacity-20" />
                            <p className="text-sm">No hay grados configurados.</p>
                        </div>
                    ) : (
                        <div className="overflow-x-auto scroll-fino">
                            <table className="w-full text-left min-w-[480px]">
                                <thead>
                                    <tr style={{ borderBottom: '0.5px solid var(--border-md)' }}>
                                        {['Grado', 'Ocupación', 'Límite', 'Acciones'].map(h => (
                                            <th key={h} className="px-5 py-3 text-[11px] uppercase tracking-widest"
                                                style={{ color: 'var(--ash)', background: 'var(--bg)' }}>{h}</th>
                                        ))}
                                    </tr>
                                </thead>
                                <tbody>
                                    {grados.map((g) => {
                                        const pct = Math.min(100, (g?.cupos_utilizados / (g?.cupos_maximos || 1)) * 100);
                                        const isOver = pct > 90;
                                        return (
                                            <tr key={g.id} style={{ borderBottom: '0.5px solid var(--border)' }}>
                                                <td className="px-5 py-3.5 text-sm font-medium" style={{ color: 'var(--jet)' }}>
                                                    {g?.grado_seccion}
                                                </td>
                                                <td className="px-5 py-3.5 w-1/3">
                                                    <div className="flex items-center gap-3">
                                                        <div className="flex-1 h-1.5 rounded-full overflow-hidden" style={{ background: 'var(--ash-light)' }}>
                                                            <div className="h-full rounded-full transition-all"
                                                                style={{ width: `${pct}%`, background: isOver ? 'var(--red)' : 'var(--pb)' }} />
                                                        </div>
                                                        <span className="text-[11px] font-semibold w-12 text-right"
                                                            style={{ color: isOver ? 'var(--red)' : 'var(--ash)' }}>
                                                            {g?.cupos_utilizados}/{g?.cupos_maximos}
                                                        </span>
                                                    </div>
                                                </td>
                                                <td className="px-5 py-3.5">
                                                    <input type="number" defaultValue={g.cupos_maximos}
                                                        onBlur={(e) => handleUpdateCupos(g.id, parseInt(e.target.value))}
                                                        className="w-16 px-2 py-1.5 rounded-lg text-xs font-bold text-center outline-none"
                                                        style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }} />
                                                </td>
                                                <td className="px-5 py-3.5">
                                                    <div className="flex items-center gap-1.5">
                                                        <button type="button" onClick={() => openEditGrado(g)}
                                                            className="p-1.5 rounded-lg"
                                                            style={{ color: 'var(--pb)', background: 'var(--pb-light)' }}
                                                            title="Editar">
                                                            <Pencil size={13} />
                                                        </button>
                                                        <button type="button" onClick={() => confirmarEliminarGrado(g)}
                                                            className="p-1.5 rounded-lg"
                                                            style={{ color: 'var(--red)', background: 'var(--red-light)' }}
                                                            title="Eliminar">
                                                            <Trash2 size={13} />
                                                        </button>
                                                    </div>
                                                </td>
                                            </tr>
                                        );
                                    })}
                                </tbody>
                            </table>
                        </div>
                    )}
                </div>
            </section>

            {/* ── FINANCIERO ── */}
            <section id="cfg-financiero" className="space-y-6 pt-2 scroll-mt-44">
                <GrupoTitulo Icono={Wallet} titulo="Financiero" descripcion="Cobros, bancos, cargos, becas y recargos" />

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-stretch">
                    {/* Panel Cobros */}
                    <div id="cfg-cobros" className="rounded-xl overflow-hidden scroll-mt-44" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                        <div className="px-5 py-3.5 flex items-center gap-3" style={{ borderBottom: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                            <div className="p-1.5 rounded-lg" style={{ background: '#fef9c3' }}>
                                <Clock size={15} style={{ color: '#ca8a04' }} />
                            </div>
                            <h3 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>Panel de Cobros</h3>
                        </div>
                        <div className="p-5 space-y-4">
                            <div>
                                <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Día Límite de Pago</label>
                                <input type="number" name="dia_limite_pago" value={config?.dia_limite_pago || 5} onChange={handleConfigChange}
                                    className="w-full px-3 py-2 rounded-lg text-sm outline-none font-bold"
                                    style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }} />
                            </div>
                            <div>
                                <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Tolerancia de conciliación (Bs.)</label>
                                <input type="number" min="0" step="0.01" name="tolerancia_conciliacion_ves" value={config?.tolerancia_conciliacion_ves ?? 200} onChange={handleConfigChange}
                                    className="w-full px-3 py-2 rounded-lg text-sm outline-none font-bold"
                                    style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }} />
                                <p className="text-[11px] mt-1" style={{ color: 'var(--ash)' }}>Diferencia máxima entre el monto del banco y el del sistema sin exigir observación.</p>
                            </div>
                            <div className="flex items-center justify-between p-3 rounded-lg" style={{ background: 'var(--bg)', border: '0.5px solid var(--border)' }}>
                                <span className="text-[11px] uppercase tracking-widest" style={{ color: 'var(--ash)' }}>Notificaciones</span>
                                <label className="relative inline-flex items-center cursor-pointer">
                                    <input type="checkbox" name="notificaciones_activas" className="sr-only peer"
                                        checked={config?.notificaciones_activas || false} onChange={handleConfigChange} />
                                    <div className="w-11 h-6 rounded-full peer peer-checked:after:translate-x-full after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all"
                                        style={{ background: config?.notificaciones_activas ? 'var(--pb)' : 'var(--ash-light)' }}></div>
                                </label>
                            </div>
                            <div className="flex items-center justify-between p-3 rounded-lg" style={{ background: 'var(--bg)', border: '0.5px solid var(--border)' }}>
                                <span className="text-[11px] uppercase tracking-widest" style={{ color: 'var(--ash)' }}>Adelantos (incluye abonos parciales) solo en USD</span>
                                <label className="relative inline-flex items-center cursor-pointer">
                                    <input type="checkbox" name="restriccion_divisas" className="sr-only peer"
                                        checked={Boolean(config?.adelantos_requieren_usd) && Boolean(config?.abonos_parciales_requieren_usd)}
                                        onChange={handleToggleDivisas} />
                                    <div className="w-11 h-6 rounded-full peer peer-checked:after:translate-x-full after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all"
                                        style={{ background: (config?.adelantos_requieren_usd && config?.abonos_parciales_requieren_usd) ? 'var(--pb)' : 'var(--ash-light)' }}></div>
                                </label>
                            </div>
                        </div>
                    </div>

                    <div className="flex flex-col gap-6">
                        {/* Convenio de Nómina */}
                        <div className="rounded-xl overflow-hidden" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                            <div className="px-5 py-3.5 flex items-center gap-3" style={{ borderBottom: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                                <div className="p-1.5 rounded-lg" style={{ background: 'var(--pb-light)' }}>
                                    <GraduationCap size={15} style={{ color: 'var(--pb)' }} />
                                </div>
                                <h3 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>Convenio de Nómina</h3>
                            </div>
                            <div className="p-5 space-y-3">
                                <div>
                                    <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Convenio docente</label>
                                    <select name="convenio_nomina" value={config?.convenio_nomina || 'generico'} onChange={handleConfigChange}
                                        className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                        style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}>
                                        <option value="generico">Genérico</option>
                                        <option value="avec_ve">Convenio AVEC (Venezuela)</option>
                                    </select>
                                </div>
                                <p className="text-xs leading-relaxed" style={{ color: 'var(--ash)' }}>
                                    Con <strong>Convenio AVEC</strong> se activa la categoría docente (D-I a D-VI) y su prima docente/geográfica. Con <strong>Genérico</strong>, el sueldo del docente se ingresa directo y solo aplican las primas universales (antigüedad, hijos, asistencial, postgrado).
                                </p>
                            </div>
                        </div>

                        {/* Cargar Monto de Inscripción */}
                        <div className="rounded-xl overflow-hidden flex-1 " style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                            <div className="px-5 py-3 flex items-center gap-2" style={{ background: 'var(--bg)', borderBottom: '0.5px solid var(--border-md)' }}>
                                <Wallet size={13} style={{ color: 'var(--pb)' }} />
                                <span className="text-[10px] font-bold uppercase tracking-widest" style={{ color: 'var(--ash)' }}>Cobranza</span>
                            </div>
                            <div className="p-5 space-y-3">
                                <p className="text-xs leading-relaxed" style={{ color: 'var(--ash)' }}>
                                    Genera la cuota de inscripción y la cuota de Proyecto de Inversión del período activo, pero <strong>solo</strong> para los alumnos que aún no tienen grado asignado (no inscritos) — los alumnos ya inscritos no reciben ninguna cuota nueva. Es seguro repetir esta acción: a quien ya se le cargó, no se le vuelve a cobrar.
                                </p>
                                <button type="button" onClick={handleCargarCuotasInscripcion} disabled={cargandoCuotas}
                                    className="flex items-center justify-center gap-2 w-full py-2.5 rounded-lg text-sm font-semibold text-white disabled:opacity-50"
                                    style={{ background: 'var(--pb)' }}>
                                    {cargandoCuotas ? <Loader2 className="animate-spin" size={15} /> : <Wallet size={15} />}
                                    Cargar Cuotas de Inscripción y Proyecto de Inversión
                                </button>
                            </div>
                        </div>
                    </div>
                </div>

                {/* Bancos y cargos: dos columnas; tipos de cargo y metas ocupan el ancho completo */}
                <div id="cfg-bancos" className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-stretch scroll-mt-44">

                    {/* Bancos y Medios de Pago */}
                    <div className="rounded-xl overflow-hidden" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                        <div className="px-5 py-3.5 flex items-center justify-between" style={{ borderBottom: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                            <div className="flex items-center gap-3">
                                <div className="p-1.5 rounded-lg" style={{ background: 'var(--pb-light)' }}>
                                    <Building size={15} style={{ color: 'var(--pb)' }} />
                                </div>
                                <h3 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>Bancos y Medios de Pago</h3>
                            </div>
                            <button type="button" onClick={openCreateModal}
                                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white"
                                style={{ background: 'var(--pb)' }}>
                                <Plus size={13} /> Agregar
                            </button>
                        </div>
                        {bancosLoading ? (
                            <div className="flex justify-center py-10">
                                <Loader2 className="animate-spin" size={22} style={{ color: 'var(--pb)' }} />
                            </div>
                        ) : bancos.length === 0 ? (
                            <div className="flex flex-col items-center py-10" style={{ color: 'var(--ash)' }}>
                                <Building size={30} className="mb-2 opacity-20" />
                                <p className="text-sm">No hay bancos registrados.</p>
                            </div>
                        ) : (
                            <div className="overflow-x-auto scroll-fino">
                                <table className="w-full text-left">
                                    <thead>
                                        <tr style={{ borderBottom: '0.5px solid var(--border-md)' }}>
                                            {['Banco / Tipo', 'Estado', ''].map((h, i) => (
                                                <th key={i} className="px-5 py-3 text-[11px] uppercase tracking-widest"
                                                    style={{ color: 'var(--ash)', background: 'var(--bg)' }}>{h}</th>
                                            ))}
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {bancos.map(banco => (
                                            <tr key={banco.id} style={{ borderBottom: '0.5px solid var(--border)' }}>
                                                <td className="px-5 py-3.5">
                                                    <p className="text-sm font-medium" style={{ color: 'var(--jet)' }}>{banco.nombre}</p>
                                                    <div className="flex items-center flex-wrap gap-1.5 mt-0.5">
                                                        <span className="text-[10px]" style={{ color: 'var(--ash)' }}>{banco.numero_cuenta || '—'}</span>
                                                        {(banco.tipos || []).map(t => (
                                                            <span key={t} className="px-1.5 py-0.5 rounded text-[9px] font-bold uppercase"
                                                                style={{ background: 'var(--pb-light)', color: 'var(--pb)' }}>
                                                                {TIPO_LABELS[t] || t}
                                                            </span>
                                                        ))}
                                                    </div>
                                                </td>
                                                <td className="px-5 py-3.5">
                                                    <label className="relative inline-flex items-center cursor-pointer">
                                                        <input type="checkbox" className="sr-only peer" checked={banco.activo}
                                                            onChange={() => handleToggleActivo(banco)} />
                                                        <div className="w-10 h-5 rounded-full peer peer-checked:after:translate-x-full after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-4 after:w-4 after:transition-all"
                                                            style={{ background: banco.activo ? 'var(--pb)' : 'var(--ash-light)' }}></div>
                                                    </label>
                                                </td>
                                                <td className="px-5 py-3.5">
                                                    <div className="flex items-center gap-1.5 justify-end">
                                                        <button type="button" onClick={() => openEditModal(banco)}
                                                            className="p-1.5 rounded-lg"
                                                            style={{ color: 'var(--pb)', background: 'var(--pb-light)' }}
                                                            title="Editar">
                                                            <Pencil size={13} />
                                                        </button>
                                                        <button type="button" onClick={() => confirmarEliminarBanco(banco)}
                                                            className="p-1.5 rounded-lg"
                                                            style={{ color: 'var(--red)', background: 'var(--red-light)' }}
                                                            title="Eliminar">
                                                            <Trash2 size={13} />
                                                        </button>
                                                    </div>
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        )}
                    </div>

                    {/* Bancos de Nómina */}
                    <div className="rounded-xl overflow-hidden" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                        <div className="px-5 py-3.5 flex items-center justify-between" style={{ borderBottom: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                            <div className="flex items-center gap-3">
                                <div className="p-1.5 rounded-lg" style={{ background: 'var(--pb-light)' }}>
                                    <Landmark size={15} style={{ color: 'var(--pb)' }} />
                                </div>
                                <h3 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>Bancos de Nómina</h3>
                            </div>
                            <button type="button" onClick={openCreateBancoNomina}
                                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white"
                                style={{ background: 'var(--pb)' }}>
                                <Plus size={13} /> Agregar
                            </button>
                        </div>
                        {bancosNominaLoading ? (
                            <div className="flex justify-center py-10">
                                <Loader2 className="animate-spin" size={22} style={{ color: 'var(--pb)' }} />
                            </div>
                        ) : bancosNomina.length === 0 ? (
                            <div className="flex flex-col items-center py-10" style={{ color: 'var(--ash)' }}>
                                <Landmark size={30} className="mb-2 opacity-20" />
                                <p className="text-sm">No hay bancos de nómina registrados.</p>
                            </div>
                        ) : (
                            <div className="overflow-x-auto scroll-fino">
                                <table className="w-full text-left">
                                    <thead>
                                        <tr style={{ borderBottom: '0.5px solid var(--border-md)' }}>
                                            {['Banco', 'Estado', ''].map((h, i) => (
                                                <th key={i} className="px-5 py-3 text-[11px] uppercase tracking-widest"
                                                    style={{ color: 'var(--ash)', background: 'var(--bg)' }}>{h}</th>
                                            ))}
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {bancosNomina.map(banco => (
                                            <tr key={banco.id} style={{ borderBottom: '0.5px solid var(--border)' }}>
                                                <td className="px-5 py-3.5">
                                                    <p className="text-sm font-medium" style={{ color: 'var(--jet)' }}>{banco.nombre}</p>
                                                </td>
                                                <td className="px-5 py-3.5">
                                                    <span className="px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider"
                                                        style={banco.activo
                                                            ? { background: '#dcfce7', color: '#16a34a' }
                                                            : { background: 'var(--red-light)', color: 'var(--red)' }}>
                                                        {banco.activo ? 'Activo' : 'Inactivo'}
                                                    </span>
                                                </td>
                                                <td className="px-5 py-3.5">
                                                    <div className="flex items-center gap-1.5 justify-end">
                                                        <button type="button" onClick={() => openEditBancoNomina(banco)}
                                                            className="p-1.5 rounded-lg"
                                                            style={{ color: 'var(--pb)', background: 'var(--pb-light)' }}
                                                            title="Editar">
                                                            <Pencil size={13} />
                                                        </button>
                                                        <button type="button" onClick={() => confirmarEliminarBancoNomina(banco)}
                                                            className="p-1.5 rounded-lg"
                                                            style={{ color: 'var(--red)', background: 'var(--red-light)' }}
                                                            title="Eliminar">
                                                            <Trash2 size={13} />
                                                        </button>
                                                    </div>
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        )}
                    </div>

                    {/* Tipos de Cargo */}
                    <div className="rounded-xl overflow-hidden lg:col-span-2" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                        <div className="px-5 py-3.5 flex items-center justify-between" style={{ borderBottom: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                            <div className="flex items-center gap-3">
                                <div className="p-1.5 rounded-lg" style={{ background: 'var(--pb-light)' }}>
                                    <Briefcase size={15} style={{ color: 'var(--pb)' }} />
                                </div>
                                <h3 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>Tipos de Cargo</h3>
                            </div>
                            <button type="button" onClick={openCreateTipoCargo}
                                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white"
                                style={{ background: 'var(--pb)' }}>
                                <Plus size={13} /> Agregar
                            </button>
                        </div>
                        {tiposCargoLoading ? (
                            <div className="flex justify-center py-10">
                                <Loader2 className="animate-spin" size={22} style={{ color: 'var(--pb)' }} />
                            </div>
                        ) : tiposCargo.length === 0 ? (
                            <div className="flex flex-col items-center py-10" style={{ color: 'var(--ash)' }}>
                                <Briefcase size={30} className="mb-2 opacity-20" />
                                <p className="text-sm">No hay tipos de cargo registrados.</p>
                            </div>
                        ) : (
                            <div className="overflow-x-auto scroll-fino">
                                <table className="w-full text-left">
                                    <thead>
                                        <tr style={{ borderBottom: '0.5px solid var(--border-md)' }}>
                                            {['Cargo', 'Estado', ''].map((h, i) => (
                                                <th key={i} className="px-5 py-3 text-[11px] uppercase tracking-widest"
                                                    style={{ color: 'var(--ash)', background: 'var(--bg)' }}>{h}</th>
                                            ))}
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {tiposCargo.map(tipo => (
                                            <tr key={tipo.id} style={{ borderBottom: '0.5px solid var(--border)' }}>
                                                <td className="px-5 py-3.5">
                                                    <p className="text-sm font-medium" style={{ color: 'var(--jet)' }}>{tipo.nombre}</p>
                                                    {tipo.descripcion && (
                                                        <p className="text-[11px] mt-0.5" style={{ color: 'var(--ash)' }}>{tipo.descripcion}</p>
                                                    )}
                                                </td>
                                                <td className="px-5 py-3.5">
                                                    <span className="px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider"
                                                        style={tipo.activo
                                                            ? { background: '#dcfce7', color: '#16a34a' }
                                                            : { background: 'var(--red-light)', color: 'var(--red)' }}>
                                                        {tipo.activo ? 'Activo' : 'Inactivo'}
                                                    </span>
                                                </td>
                                                <td className="px-5 py-3.5">
                                                    <div className="flex items-center gap-1.5 justify-end">
                                                        <button type="button" onClick={() => openEditTipoCargo(tipo)}
                                                            className="p-1.5 rounded-lg"
                                                            style={{ color: 'var(--pb)', background: 'var(--pb-light)' }}
                                                            title="Editar">
                                                            <Pencil size={13} />
                                                        </button>
                                                        <button type="button" onClick={() => confirmarEliminarTipo(tipo)}
                                                            className="p-1.5 rounded-lg"
                                                            style={{ color: 'var(--red)', background: 'var(--red-light)' }}
                                                            title="Eliminar">
                                                            <Trash2 size={13} />
                                                        </button>
                                                    </div>
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        )}
                    </div>

                    <MetasBancoTab bancos={bancos} />
                </div>

                {/* Cargos especiales, becas y recargos — tablas anchas, cada una a ancho completo */}
                <div id="cfg-cargos" className="space-y-6 scroll-mt-44">
                    <TiposCargoEspecialTab />
                    <BecasTab />
                    <ReglasRecargoPagoTab />
                </div>
            </section>

            {/* ── COMUNICACIÓN ── */}
            <section id="cfg-comunicacion" className="space-y-5 pt-2 scroll-mt-44">
                <GrupoTitulo Icono={Bell} titulo="Comunicación" descripcion="Cobranza inteligente y notificaciones" />

                {/* Cobranza Inteligente — toggle y ajustes; carga diferida igual que Notificaciones */}
                <div id="cobranza-inteligente" className="rounded-xl overflow-hidden scroll-mt-44"
                    style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                    <button type="button" onClick={() => setInteligenteAbierto(v => !v)} aria-expanded={inteligenteAbierto}
                        className="w-full px-5 py-3.5 flex items-center gap-3 text-left"
                        style={{ borderBottom: inteligenteAbierto ? '0.5px solid var(--border-md)' : 'none', background: 'var(--bg)' }}>
                        <div className="p-1.5 rounded-lg" style={{ background: 'var(--pb-light)' }}>
                            <Sparkles size={15} style={{ color: 'var(--pb)' }} />
                        </div>
                        <div className="flex-1 min-w-0">
                            <h3 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>Cobranza Inteligente</h3>
                            <p className="text-[11px]" style={{ color: 'var(--ash)' }}>Encender o apagar el seguimiento automático, modo sombra y etapas de envío</p>
                        </div>
                        <span className="text-xs font-medium shrink-0" style={{ color: 'var(--pb)' }}>
                            {inteligenteAbierto ? 'Ocultar' : 'Configurar'}
                        </span>
                    </button>
                    {inteligenteAbierto && (
                        <div className="p-4 sm:p-5">
                            <ConfiguracionCobranzaInteligente embebido />
                        </div>
                    )}
                </div>

                {/* Panel de Notificaciones — carga diferida: no pide datos hasta abrirse, para no sobrecargar esta página */}
                <div id="cfg-notificaciones" className="rounded-xl overflow-hidden scroll-mt-44" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
                    <button type="button" onClick={() => setNotifAbierto(v => !v)}
                        className="w-full px-5 py-3.5 flex items-center gap-3 text-left"
                        style={{ borderBottom: notifAbierto ? '0.5px solid var(--border-md)' : 'none', background: 'var(--bg)' }}>
                        <div className="p-1.5 rounded-lg" style={{ background: 'var(--pb-light)' }}>
                            <Bell size={15} style={{ color: 'var(--pb)' }} />
                        </div>
                        <div className="flex-1">
                            <h3 className="text-sm font-semibold" style={{ color: 'var(--jet)' }}>Notificaciones</h3>
                            <p className="text-[11px]" style={{ color: 'var(--ash)' }}>Estado de canales, pruebas de envío e historial</p>
                        </div>
                        <span className="text-xs font-medium" style={{ color: 'var(--pb)' }}>
                            {notifAbierto ? 'Ocultar' : 'Ver notificaciones'}
                        </span>
                    </button>

                    {notifAbierto && (
                    <div className="p-5 space-y-6">

                        {/* Estado de canales */}
                        {configNotif && (
                            <div>
                                <p className="text-[11px] uppercase tracking-widest mb-3 font-medium" style={{ color: 'var(--pb)' }}>Estado de canales</p>
                                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                                    <div className="rounded-xl p-4" style={{ border: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                                        <div className="flex items-center gap-2 mb-3">
                                            <Mail size={18} className="text-[#0fa3b1]" />
                                            <span className="font-semibold text-sm" style={{ color: 'var(--jet)' }}>Email</span>
                                            <span className={`ml-auto text-xs px-2 py-0.5 rounded-full font-medium ${
                                                configNotif.email?.activo ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'
                                            }`}>
                                                {configNotif.email?.activo ? 'Activo' : 'Solo consola'}
                                            </span>
                                        </div>
                                        <div className="space-y-1 text-xs" style={{ color: 'var(--ash)' }}>
                                            <p>Backend: <span style={{ color: 'var(--jet)' }}>{configNotif.email?.backend || '—'}</span></p>
                                            <p>Host: <span style={{ color: 'var(--jet)' }}>{configNotif.email?.host || '—'}</span></p>
                                            <p>Desde: <span style={{ color: 'var(--jet)' }}>{configNotif.email?.from || '—'}</span></p>
                                        </div>
                                    </div>
                                    <div className="rounded-xl p-4" style={{ border: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                                        <div className="flex items-center gap-2 mb-3">
                                            <MessageCircle size={18} className="text-green-600" />
                                            <span className="font-semibold text-sm" style={{ color: 'var(--jet)' }}>WhatsApp</span>
                                            <span className={`ml-auto text-xs px-2 py-0.5 rounded-full font-medium ${
                                                configNotif.whatsapp?.activo ? 'bg-green-100 text-green-700' : 'bg-gray-100 text-gray-500'
                                            }`}>
                                                {configNotif.whatsapp?.activo ? configNotif.whatsapp?.proveedor : 'No configurado'}
                                            </span>
                                        </div>
                                        <div className="space-y-1 text-xs" style={{ color: 'var(--ash)' }}>
                                            <p>Twilio: <span className={configNotif.whatsapp?.twilio_configurado ? 'text-green-600 inline-flex items-center gap-1' : 'text-gray-400 inline-flex items-center gap-1'}>
                                                {configNotif.whatsapp?.twilio_configurado
                                                    ? <><Check size={11} />Configurado</>
                                                    : <><X size={11} />Sin configurar</>}
                                            </span></p>
                                            <p>Meta Business: <span className={configNotif.whatsapp?.meta_configurado ? 'text-green-600 inline-flex items-center gap-1' : 'text-gray-400 inline-flex items-center gap-1'}>
                                                {configNotif.whatsapp?.meta_configurado
                                                    ? <><Check size={11} />Configurado</>
                                                    : <><X size={11} />Sin configurar</>}
                                            </span></p>
                                        </div>
                                    </div>
                                </div>
                            </div>
                        )}

                        {/* Enviar mensaje de prueba */}
                        <div style={{ borderTop: '0.5px solid var(--border-md)', paddingTop: '1.25rem' }}>
                            <p className="text-[11px] uppercase tracking-widest mb-3 font-medium" style={{ color: 'var(--pb)' }}>Enviar mensaje de prueba</p>
                            <form onSubmit={handleEnviarPrueba} className="space-y-3">
                                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                                    <div>
                                        <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Canal</label>
                                        <select
                                            value={pruebaForm.canal}
                                            onChange={e => setPruebaForm(p => ({ ...p, canal: e.target.value }))}
                                            className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                            style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}>
                                            <option value="email">Email</option>
                                            <option value="whatsapp">WhatsApp</option>
                                            <option value="ambos">Ambos</option>
                                        </select>
                                    </div>
                                    <div>
                                        <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>
                                            {pruebaForm.canal === 'whatsapp' ? 'Número de teléfono' : 'Correo electrónico'}
                                        </label>
                                        <input
                                            type={pruebaForm.canal === 'whatsapp' ? 'tel' : 'email'}
                                            value={pruebaForm.destino}
                                            onChange={e => setPruebaForm(p => ({ ...p, destino: e.target.value }))}
                                            placeholder={pruebaForm.canal === 'whatsapp' ? '+58 4XX XXXXXXX' : 'correo@ejemplo.com'}
                                            className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                            style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                            required />
                                    </div>
                                </div>
                                <div>
                                    <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Mensaje (opcional — usa el predeterminado si se omite)</label>
                                    <textarea
                                        value={pruebaForm.mensaje}
                                        onChange={e => setPruebaForm(p => ({ ...p, mensaje: e.target.value }))}
                                        rows={2}
                                        placeholder="Mensaje de prueba desde el sistema Octopus..."
                                        className="w-full px-3 py-2 rounded-lg text-sm outline-none resize-none"
                                        style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }} />
                                </div>
                                <div className="flex items-center gap-3 flex-wrap">
                                    <button type="submit" disabled={pruebaCargando}
                                        className="flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-semibold text-white disabled:opacity-50 transition-all"
                                        style={{ background: 'var(--pb)' }}>
                                        {pruebaCargando ? <Loader2 size={15} className="animate-spin" /> : <Bell size={15} />}
                                        Enviar prueba
                                    </button>
                                    {pruebaResultado && (
                                        <div className="flex items-center gap-2 flex-wrap">
                                            {pruebaResultado.ok ? (
                                                Object.entries(pruebaResultado.data || {}).map(([canal, estado]) => (
                                                    <span key={canal} className={`flex items-center gap-1 text-xs px-2.5 py-1 rounded-full font-medium ${
                                                        estado === 'enviado' ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'
                                                    }`}>
                                                        {estado === 'enviado' ? <CheckCircle2 size={12} /> : <XCircle size={12} />}
                                                        {canal}: {estado}
                                                    </span>
                                                ))
                                            ) : (
                                                <span className="flex items-center gap-1 text-xs px-2.5 py-1 rounded-full font-medium bg-red-100 text-red-700">
                                                    <XCircle size={12} /> {pruebaResultado.error}
                                                </span>
                                            )}
                                        </div>
                                    )}
                                </div>
                            </form>
                        </div>

                        {/* Historial de notificaciones */}
                        <div style={{ borderTop: '0.5px solid var(--border-md)', paddingTop: '1.25rem' }}>
                            <div className="flex items-center justify-between mb-3 flex-wrap gap-2">
                                <p className="text-[11px] uppercase tracking-widest font-medium" style={{ color: 'var(--pb)' }}>Historial de notificaciones</p>
                                <div className="flex items-center gap-2 flex-wrap">
                                    <select
                                        value={logsFiltro.canal}
                                        onChange={e => setLogsFiltro(p => ({ ...p, canal: e.target.value }))}
                                        className="px-2.5 py-1.5 rounded-lg text-xs outline-none"
                                        style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}>
                                        <option value="">Todos los canales</option>
                                        <option value="email">Email</option>
                                        <option value="whatsapp">WhatsApp</option>
                                    </select>
                                    <select
                                        value={logsFiltro.estado}
                                        onChange={e => setLogsFiltro(p => ({ ...p, estado: e.target.value }))}
                                        className="px-2.5 py-1.5 rounded-lg text-xs outline-none"
                                        style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}>
                                        <option value="">Todos los estados</option>
                                        <option value="enviado">Enviado</option>
                                        <option value="fallido">Fallido</option>
                                        <option value="pendiente">Pendiente</option>
                                    </select>
                                    <button type="button" onClick={aplicarFiltrosLogs}
                                        className="px-3 py-1.5 rounded-lg text-xs font-semibold text-white"
                                        style={{ background: 'var(--pb)' }}>
                                        Aplicar
                                    </button>
                                </div>
                            </div>

                            {logsLoading ? (
                                <div className="flex justify-center py-8">
                                    <Loader2 className="animate-spin" size={22} style={{ color: 'var(--pb)' }} />
                                </div>
                            ) : (logsNotif.results || []).length === 0 ? (
                                <div className="flex flex-col items-center py-10" style={{ color: 'var(--ash)' }}>
                                    <Bell size={30} className="mb-2 opacity-20" />
                                    <p className="text-sm">No hay notificaciones registradas.</p>
                                </div>
                            ) : (
                                <div className="overflow-x-auto scroll-fino rounded-xl" style={{ border: '0.5px solid var(--border-md)' }}>
                                    <table className="w-full text-left">
                                        <thead>
                                            <tr style={{ borderBottom: '0.5px solid var(--border-md)' }}>
                                                {['Fecha', 'Canal', 'Tipo', 'Destinatario', 'Estado', 'Proveedor', 'Error'].map(h => (
                                                    <th key={h} className="px-4 py-3 text-[11px] uppercase tracking-widest whitespace-nowrap"
                                                        style={{ color: 'var(--ash)', background: 'var(--bg)' }}>{h}</th>
                                                ))}
                                            </tr>
                                        </thead>
                                        <tbody>
                                            {(logsNotif.results || []).map((log, idx) => (
                                                <tr key={log.id ?? idx} style={{ borderBottom: '0.5px solid var(--border)' }}>
                                                    <td className="px-4 py-3 text-xs whitespace-nowrap" style={{ color: 'var(--ash)' }}>
                                                        {log.fecha_envio
                                                            ? format(new Date(log.fecha_envio), 'dd/MM/yy HH:mm', { locale: es })
                                                            : '—'}
                                                    </td>
                                                    <td className="px-4 py-3">
                                                        <span className={`text-[10px] px-2 py-0.5 rounded-full font-bold uppercase tracking-wider ${
                                                            log.canal === 'email' ? 'bg-blue-100 text-blue-700' : 'bg-green-100 text-green-700'
                                                        }`}>
                                                            {log.canal === 'email' ? 'Email' : 'WhatsApp'}
                                                        </span>
                                                    </td>
                                                    <td className="px-4 py-3 text-xs" style={{ color: 'var(--jet)' }}>{log.tipo || '—'}</td>
                                                    <td className="px-4 py-3 text-xs" style={{ color: 'var(--jet)' }}>{log.destinatario || '—'}</td>
                                                    <td className="px-4 py-3">
                                                        <span className={`flex items-center gap-1 w-fit text-[10px] px-2 py-0.5 rounded-full font-bold uppercase tracking-wider ${
                                                            log.estado === 'enviado'
                                                                ? 'bg-green-100 text-green-700'
                                                                : log.estado === 'fallido'
                                                                    ? 'bg-red-100 text-red-700'
                                                                    : 'bg-yellow-100 text-yellow-700'
                                                        }`}>
                                                            {log.estado === 'enviado' && <CheckCircle2 size={10} />}
                                                            {log.estado === 'fallido' && <XCircle size={10} />}
                                                            {log.estado === 'pendiente' && <Clock size={10} />}
                                                            {log.estado || '—'}
                                                        </span>
                                                    </td>
                                                    <td className="px-4 py-3 text-xs" style={{ color: 'var(--ash)' }}>{log.proveedor || '—'}</td>
                                                    <td className="px-4 py-3 text-xs max-w-xs truncate" title={log.error_detalle || ''} style={{ color: 'var(--red)' }}>
                                                        {log.error_detalle || '—'}
                                                    </td>
                                                </tr>
                                            ))}
                                        </tbody>
                                    </table>
                                </div>
                            )}

                            {logsNotif.total > PAGE_SIZE_LOGS && (
                                <div className="flex items-center justify-between mt-3">
                                    <span className="text-xs" style={{ color: 'var(--ash)' }}>
                                        {logsNotif.total} registros — página {logsFiltro.page} de {Math.ceil(logsNotif.total / PAGE_SIZE_LOGS)}
                                    </span>
                                    <div className="flex items-center gap-2">
                                        <button type="button"
                                            disabled={logsFiltro.page <= 1}
                                            onClick={() => cambiarPaginaLogs(logsFiltro.page - 1)}
                                            className="px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-40"
                                            style={{ border: '0.5px solid var(--border-md)', color: 'var(--ash)', background: 'var(--bg)' }}>
                                            Anterior
                                        </button>
                                        <button type="button"
                                            disabled={logsFiltro.page >= Math.ceil(logsNotif.total / PAGE_SIZE_LOGS)}
                                            onClick={() => cambiarPaginaLogs(logsFiltro.page + 1)}
                                            className="px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-40"
                                            style={{ border: '0.5px solid var(--border-md)', color: 'var(--ash)', background: 'var(--bg)' }}>
                                            Siguiente
                                        </button>
                                    </div>
                                </div>
                            )}
                        </div>
                    </div>
                    )}
                </div>
            </section>

            {/* ── Modales ── */}

            {showLogosModal && (
                <Modal
                    open
                    onClose={() => setShowLogosModal(false)}
                    titulo={(
                        <>
                            <Image size={18} />
                            Configurar Logo del Colegio
                        </>
                    )}
                    footer={(
                        <>
                            <button type="button" onClick={() => setShowLogosModal(false)} disabled={savingLogos}
                                className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium"
                                style={{ background: 'var(--bg)', color: 'var(--ash)', border: '0.5px solid var(--border-md)' }}>
                                Cancelar
                            </button>
                            <button type="button" onClick={handleSaveLogos} disabled={savingLogos}
                                className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium text-white flex items-center justify-center gap-2"
                                style={{ background: 'var(--pb)' }}>
                                {savingLogos ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
                                Guardar logos
                            </button>
                        </>
                    )}
                    size="md"
                >
                    <div className="mb-4 max-w-xs">
                        <p className="text-[11px] uppercase tracking-widest font-semibold self-start mb-1.5" style={{ color: 'var(--ash)' }}>Logo Colegio</p>
                        <div className="w-full flex flex-col items-center gap-3 p-4 rounded-xl" style={{ border: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                            {logosForm.logoColegio
                                ? <img src={logosForm.logoColegio} alt="Logo Colegio" className="w-24 h-24 object-contain rounded-lg" style={{ border: '0.5px solid var(--border-md)' }} />
                                : <div className="w-24 h-24 rounded-lg flex flex-col items-center justify-center gap-2"
                                    style={{ border: '1.5px dashed var(--border-md)', color: 'var(--ash)' }}>
                                    <Image size={28} className="opacity-25" />
                                    <span className="text-[10px]">Sin imagen</span>
                                </div>
                            }
                            <label className="flex items-center gap-1.5 text-xs px-3 py-2 rounded-lg cursor-pointer w-full justify-center font-medium"
                                style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)', border: '0.5px dashed var(--pb)' }}>
                                <Upload size={13} />
                                {logosForm.logoColegio ? 'Cambiar imagen' : 'Subir imagen'}
                                <input type="file" accept="image/*" className="hidden" onChange={e => handleLogosUpload('logoColegio', e)} />
                            </label>
                            {logosForm.logoColegio && (
                                <button type="button" onClick={() => handleRemoveLogo('logoColegio')}
                                    className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg w-full justify-center font-medium"
                                    style={{ color: 'var(--red)', background: 'var(--red-light)' }}>
                                    <Trash size={13} /> Eliminar
                                </button>
                            )}
                        </div>
                    </div>

                    <div className="mb-4">
                        <label className="block text-[11px] uppercase tracking-widest font-semibold mb-1.5" style={{ color: 'var(--ash)' }}>
                            Nombre de la afiliación (ej. AVEC)
                        </label>
                        <input
                            type="text"
                            value={afiliacionNombreForm}
                            onChange={e => setAfiliacionNombreForm(e.target.value)}
                            placeholder="Vacío si el colegio no está afiliado a nada"
                            className="w-full px-3 py-2 rounded-lg text-sm"
                            style={{ border: '0.5px solid var(--border-md)', background: 'var(--bg)' }}
                        />
                        <p className="text-[10px] mt-1" style={{ color: 'var(--ash)' }}>
                            Se muestra como "AFILIADO A {'{'}valor{'}'}" en los recibos. Vacío = no se muestra nada de afiliación.
                        </p>
                    </div>

                    <div className="mb-4">
                        <p className="text-[11px] uppercase tracking-widest font-semibold mb-1.5" style={{ color: 'var(--ash)' }}>
                            Encabezado personalizado del recibo
                        </p>
                        <p className="text-[10px] mb-2" style={{ color: 'var(--ash)' }}>
                            Reemplaza el bloque de logos y texto por un banner propio. Subí una imagen o un PDF de tu membrete y recortalo a la proporción correcta (2200×410px). Vacío = se sigue usando el encabezado por defecto.
                        </p>
                        <div className="w-full flex flex-col items-center gap-3 p-4 rounded-xl" style={{ border: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                            {logosForm.encabezadoPersonalizado
                                ? <img src={logosForm.encabezadoPersonalizado} alt="Encabezado personalizado" className="w-full rounded-lg" style={{ border: '0.5px solid var(--border-md)' }} />
                                : <div className="w-full h-16 rounded-lg flex flex-col items-center justify-center gap-1"
                                    style={{ border: '1.5px dashed var(--border-md)', color: 'var(--ash)' }}>
                                    <Image size={20} className="opacity-25" />
                                    <span className="text-[10px]">Sin encabezado personalizado</span>
                                </div>
                            }
                            <label className="flex items-center gap-1.5 text-xs px-3 py-2 rounded-lg cursor-pointer w-full justify-center font-medium"
                                style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)', border: '0.5px dashed var(--pb)' }}>
                                <Upload size={13} />
                                {logosForm.encabezadoPersonalizado ? 'Cambiar y recortar' : 'Subir imagen o PDF para recortar'}
                                <input
                                    type="file" accept="image/png,image/jpeg,application/pdf" className="hidden"
                                    onChange={e => {
                                        const archivo = e.target.files?.[0];
                                        e.target.value = '';
                                        if (archivo) { setCampoParaRecortar('encabezadoPersonalizado'); setArchivoParaRecortar(archivo); }
                                    }}
                                />
                            </label>
                            {logosForm.encabezadoPersonalizado && (
                                <button type="button" onClick={() => handleRemoveLogo('encabezadoPersonalizado')}
                                    className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg w-full justify-center font-medium"
                                    style={{ color: 'var(--red)', background: 'var(--red-light)' }}>
                                    <Trash size={13} /> Eliminar
                                </button>
                            )}
                        </div>
                    </div>

                    <div className="mb-4">
                        <p className="text-[11px] uppercase tracking-widest font-semibold mb-1.5" style={{ color: 'var(--ash)' }}>
                            Pie de página personalizado del recibo
                        </p>
                        <p className="text-[10px] mb-2" style={{ color: 'var(--ash)' }}>
                            Reemplaza el bloque de dirección/contacto al final del recibo por un banner propio. Subí una imagen o un PDF y recortalo a la proporción correcta (2200×220px). Vacío = se sigue usando el pie de página por defecto.
                        </p>
                        <div className="w-full flex flex-col items-center gap-3 p-4 rounded-xl" style={{ border: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                            {logosForm.piePaginaPersonalizado
                                ? <img src={logosForm.piePaginaPersonalizado} alt="Pie de página personalizado" className="w-full rounded-lg" style={{ border: '0.5px solid var(--border-md)' }} />
                                : <div className="w-full h-16 rounded-lg flex flex-col items-center justify-center gap-1"
                                    style={{ border: '1.5px dashed var(--border-md)', color: 'var(--ash)' }}>
                                    <Image size={20} className="opacity-25" />
                                    <span className="text-[10px]">Sin pie de página personalizado</span>
                                </div>
                            }
                            <label className="flex items-center gap-1.5 text-xs px-3 py-2 rounded-lg cursor-pointer w-full justify-center font-medium"
                                style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)', border: '0.5px dashed var(--pb)' }}>
                                <Upload size={13} />
                                {logosForm.piePaginaPersonalizado ? 'Cambiar y recortar' : 'Subir imagen o PDF para recortar'}
                                <input
                                    type="file" accept="image/png,image/jpeg,application/pdf" className="hidden"
                                    onChange={e => {
                                        const archivo = e.target.files?.[0];
                                        e.target.value = '';
                                        if (archivo) { setCampoParaRecortar('piePaginaPersonalizado'); setArchivoParaRecortar(archivo); }
                                    }}
                                />
                            </label>
                            {logosForm.piePaginaPersonalizado && (
                                <button type="button" onClick={() => handleRemoveLogo('piePaginaPersonalizado')}
                                    className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg w-full justify-center font-medium"
                                    style={{ color: 'var(--red)', background: 'var(--red-light)' }}>
                                    <Trash size={13} /> Eliminar
                                </button>
                            )}
                        </div>
                    </div>

                    <p className="text-[11px] px-3 py-2 rounded-lg" style={{ color: 'var(--ash)', background: 'var(--bg)', border: '0.5px solid var(--border)' }}>
                        El logo se guarda en el servidor y estará disponible desde cualquier dispositivo — se usa en recibos, favicon/ícono de la app, páginas de login y el logo lateral junto al nombre del colegio.
                    </p>
                </Modal>
            )}

            {archivoParaRecortar && (
                <RecortadorImagen
                    archivo={archivoParaRecortar}
                    salidaW={campoParaRecortar === 'piePaginaPersonalizado' ? 2200 : 2200}
                    salidaH={campoParaRecortar === 'piePaginaPersonalizado' ? 220 : 410}
                    titulo={campoParaRecortar === 'piePaginaPersonalizado' ? 'Recortar pie de página personalizado' : 'Recortar encabezado personalizado'}
                    ayuda={campoParaRecortar === 'piePaginaPersonalizado'
                        ? 'Arrastrá y hacé zoom para encuadrar tu banner en la proporción del pie de página (2200×220px).'
                        : 'Arrastrá y hacé zoom para encuadrar tu membrete en la proporción del encabezado (2200×410px).'}
                    onCancelar={() => { setArchivoParaRecortar(null); setCampoParaRecortar(null); }}
                    onRecortado={(blob) => {
                        handleImagenRecortada(campoParaRecortar, blob);
                        setArchivoParaRecortar(null);
                        setCampoParaRecortar(null);
                    }}
                />
            )}

            {showGradoModal && (
                <Modal
                    open
                    onClose={() => setShowGradoModal(false)}
                    titulo={(
                        <>
                            <BarChart3 size={18} />
                            {gradoEditando ? 'Editar Grado' : 'Agregar Grado'}
                        </>
                    )}
                    footer={(
                        <>
                            <button type="button" onClick={() => setShowGradoModal(false)}
                                className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium"
                                style={{ background: 'var(--bg)', color: 'var(--ash)', border: '0.5px solid var(--border-md)' }}>
                                Cancelar
                            </button>
                            <button type="button" onClick={handleSaveGrado} disabled={gradoSaving}
                                className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium text-white flex items-center justify-center gap-2 disabled:opacity-50"
                                style={{ background: 'var(--pb)' }}>
                                {gradoSaving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
                                Guardar
                            </button>
                        </>
                    )}
                    size="sm"
                >
                    <div className="space-y-4">
                        <div>
                            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Nombre del Grado *</label>
                            <input type="text" value={gradoForm.grado_seccion}
                                onChange={e => setGradoForm(p => ({ ...p, grado_seccion: e.target.value }))}
                                className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                placeholder="Ej. Sala de 4, Kinder primera etapa, 1er Grado" />
                        </div>
                        <div>
                            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Cupos Máximos</label>
                            <input type="number" value={gradoForm.cupos_maximos} min={1}
                                onChange={e => setGradoForm(p => ({ ...p, cupos_maximos: parseInt(e.target.value) || 1 }))}
                                className="w-full px-3 py-2 rounded-lg text-sm outline-none font-bold"
                                style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }} />
                        </div>
                        <div>
                            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Aula Fija (opcional)</label>
                            <input type="text" value={gradoForm.aula_fija}
                                onChange={e => setGradoForm(p => ({ ...p, aula_fija: e.target.value }))}
                                className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                placeholder="Ej. Aula 12" />
                            <p className="text-[11px] mt-1" style={{ color: 'var(--ash)' }}>
                                El generador automático de Horarios asigna esta aula a todas las clases del grado.
                            </p>
                        </div>
                    </div>
                </Modal>
            )}

            {showTipoCargoModal && (
                <Modal
                    open
                    onClose={() => setShowTipoCargoModal(false)}
                    titulo={(
                        <>
                            <Briefcase size={18} />
                            {tipoCargoEditando ? 'Editar Tipo de Cargo' : 'Agregar Tipo de Cargo'}
                        </>
                    )}
                    footer={(
                        <>
                            <button type="button" onClick={() => setShowTipoCargoModal(false)}
                                className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium"
                                style={{ background: 'var(--bg)', color: 'var(--ash)', border: '0.5px solid var(--border-md)' }}>
                                Cancelar
                            </button>
                            <button type="button" onClick={handleSaveTipoCargo} disabled={tipoCargoSaving}
                                className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium text-white flex items-center justify-center gap-2 disabled:opacity-50"
                                style={{ background: 'var(--pb)' }}>
                                {tipoCargoSaving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
                                Guardar
                            </button>
                        </>
                    )}
                    size="sm"
                >
                    <div className="space-y-4">
                        <div>
                            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Nombre del Cargo *</label>
                            <input type="text" value={tipoCargoForm.nombre}
                                onChange={e => setTipoCargoForm(p => ({ ...p, nombre: e.target.value }))}
                                className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                placeholder="Ej. Profesor, Administrativo" />
                        </div>
                        <div>
                            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Descripción</label>
                            <input type="text" value={tipoCargoForm.descripcion}
                                onChange={e => setTipoCargoForm(p => ({ ...p, descripcion: e.target.value }))}
                                className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                placeholder="Opcional" />
                        </div>
                        {tipoCargoEditando && (
                            <div className="flex items-center justify-between p-3 rounded-lg" style={{ background: 'var(--bg)', border: '0.5px solid var(--border)' }}>
                                <span className="text-[11px] uppercase tracking-widest" style={{ color: 'var(--ash)' }}>Activo</span>
                                <label className="relative inline-flex items-center cursor-pointer">
                                    <input type="checkbox" className="sr-only peer" checked={tipoCargoForm.activo}
                                        onChange={e => setTipoCargoForm(p => ({ ...p, activo: e.target.checked }))} />
                                    <div className="w-11 h-6 rounded-full peer peer-checked:after:translate-x-full after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all"
                                        style={{ background: tipoCargoForm.activo ? 'var(--pb)' : 'var(--ash-light)' }}></div>
                                </label>
                            </div>
                        )}
                    </div>
                </Modal>
            )}

            {showBancoModal && (
                <Modal
                    open
                    onClose={() => setShowBancoModal(false)}
                    titulo={(
                        <>
                            <Building size={18} />
                            {bancoEditando ? 'Editar Banco' : 'Agregar Banco'}
                        </>
                    )}
                    footer={(
                        <>
                            <button type="button" onClick={() => setShowBancoModal(false)}
                                className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium"
                                style={{ background: 'var(--bg)', color: 'var(--ash)', border: '0.5px solid var(--border-md)' }}>
                                Cancelar
                            </button>
                            <button type="button" onClick={handleSaveBanco} disabled={bancoSaving}
                                className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium text-white flex items-center justify-center gap-2 disabled:opacity-50"
                                style={{ background: 'var(--pb)' }}>
                                {bancoSaving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
                                Guardar
                            </button>
                        </>
                    )}
                    size="lg"
                >
                    <div className="space-y-4">
                        <div>
                            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Nombre del Banco *</label>
                            <input type="text" value={bancoForm.nombre} onChange={e => setBancoForm(p => ({ ...p, nombre: e.target.value }))}
                                className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                placeholder="Ej. Banesco" />
                        </div>
                        <div>
                            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Número de Cuenta</label>
                            <input type="text" value={bancoForm.numero_cuenta} onChange={e => setBancoForm(p => ({ ...p, numero_cuenta: e.target.value }))}
                                className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                placeholder="Opcional" />
                        </div>
                        <div>
                            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Métodos de Pago Aceptados</label>
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                                {Object.entries(TIPO_LABELS).map(([val, label]) => {
                                    const checked = (bancoForm.tipos || []).includes(val);
                                    return (
                                        <label key={val} className="flex items-center gap-2 px-3 py-2 rounded-lg text-sm cursor-pointer"
                                            style={{ border: '0.5px solid var(--border-md)', background: checked ? 'var(--pb-light)' : '#fff', color: 'var(--jet)' }}>
                                            <input type="checkbox" checked={checked}
                                                onChange={e => setBancoForm(p => ({
                                                    ...p,
                                                    tipos: e.target.checked
                                                        ? [...(p.tipos || []), val]
                                                        : (p.tipos || []).filter(t => t !== val),
                                                }))} />
                                            {label}
                                        </label>
                                    );
                                })}
                            </div>
                        </div>
                        {(bancoForm.tipos || []).length > 0 && (
                            <div className="space-y-3">
                                <div>
                                    <label className="block text-[11px] uppercase tracking-widest mb-1" style={{ color: 'var(--ash)' }}>Datos para el portal de representantes</label>
                                    <p className="text-xs" style={{ color: 'var(--ash)' }}>Muestra solo los métodos que el representante puede usar. Cada uno tiene datos propios.</p>
                                </div>
                                {(bancoForm.tipos || []).map(tipo => {
                                    const datos = bancoForm.portal_metodos?.[tipo] || {};
                                    const actualizar = (campo, valor) => setBancoForm(p => ({ ...p, portal_metodos: { ...(p.portal_metodos || {}), [tipo]: { ...(p.portal_metodos?.[tipo] || {}), [campo]: valor } } }));
                                    const campos = tipo === 'transferencia'
                                        ? [['titular', 'Titular'], ['identificacion', 'Cédula / RIF'], ['numero_cuenta', 'Número de cuenta']]
                                        : tipo === 'pago_movil'
                                        ? [['titular', 'Titular'], ['identificacion', 'Cédula'], ['telefono', 'Teléfono']]
                                        : tipo === 'zelle'
                                        ? [['titular', 'Titular'], ['correo', 'Correo Zelle']]
                                        : [['instrucciones', 'Instrucciones para el representante']];
                                    return <div key={tipo} className="rounded-lg p-3 space-y-2" style={{ border: '0.5px solid var(--border-md)', background: 'var(--bg)' }}>
                                        <label className="flex items-center justify-between text-sm font-medium" style={{ color: 'var(--jet)' }}>
                                            {TIPO_LABELS[tipo] || tipo}
                                            <span className="flex items-center gap-2 text-xs font-normal" style={{ color: 'var(--ash)' }}>Mostrar en portal <input type="checkbox" checked={Boolean(datos.visible)} onChange={e => actualizar('visible', e.target.checked)} /></span>
                                        </label>
                                        {datos.visible && campos.map(([campo, etiqueta]) => <input key={campo} type={campo === 'correo' ? 'email' : 'text'} value={datos[campo] || ''} onChange={e => actualizar(campo, e.target.value)} className="w-full px-3 py-2 rounded-lg text-sm outline-none" style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }} placeholder={etiqueta} />)}
                                    </div>;
                                })}
                            </div>
                        )}
                        <ConciliadorBancoCampos form={bancoForm} setForm={setBancoForm} />
                        {bancoEditando && (
                            <div className="flex items-center justify-between p-3 rounded-lg" style={{ background: 'var(--bg)', border: '0.5px solid var(--border)' }}>
                                <span className="text-[11px] uppercase tracking-widest" style={{ color: 'var(--ash)' }}>Activo</span>
                                <label className="relative inline-flex items-center cursor-pointer">
                                    <input type="checkbox" className="sr-only peer" checked={bancoForm.activo}
                                        onChange={e => setBancoForm(p => ({ ...p, activo: e.target.checked }))} />
                                    <div className="w-11 h-6 rounded-full peer peer-checked:after:translate-x-full after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all"
                                        style={{ background: bancoForm.activo ? 'var(--pb)' : 'var(--ash-light)' }}></div>
                                </label>
                            </div>
                        )}
                    </div>
                </Modal>
            )}

            {showBancoNominaModal && (
                <Modal
                    open
                    onClose={() => setShowBancoNominaModal(false)}
                    titulo={(
                        <>
                            <Landmark size={18} />
                            {bancoNominaEditando ? 'Editar Banco de Nómina' : 'Agregar Banco de Nómina'}
                        </>
                    )}
                    footer={(
                        <>
                            <button type="button" onClick={() => setShowBancoNominaModal(false)}
                                className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium"
                                style={{ background: 'var(--bg)', color: 'var(--ash)', border: '0.5px solid var(--border-md)' }}>
                                Cancelar
                            </button>
                            <button type="button" onClick={handleSaveBancoNomina} disabled={bancoNominaSaving}
                                className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium text-white flex items-center justify-center gap-2 disabled:opacity-50"
                                style={{ background: 'var(--pb)' }}>
                                {bancoNominaSaving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
                                Guardar
                            </button>
                        </>
                    )}
                    size="sm"
                >
                    <div className="space-y-4">
                        <div>
                            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Nombre del Banco *</label>
                            <input type="text" value={bancoNominaForm.nombre}
                                onChange={e => setBancoNominaForm(p => ({ ...p, nombre: e.target.value }))}
                                className="w-full px-3 py-2 rounded-lg text-sm outline-none"
                                style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                placeholder="Ej. Banesco, Mercantil, BNC" />
                        </div>
                        <div>
                            <label className="block text-[11px] uppercase tracking-widest mb-1.5" style={{ color: 'var(--ash)' }}>Código bancario (4 dígitos)</label>
                            <input type="text" value={bancoNominaForm.codigo_bancario || ''} maxLength={4}
                                onChange={e => setBancoNominaForm(p => ({ ...p, codigo_bancario: e.target.value.replace(/\D/g, '') }))}
                                className="w-full px-3 py-2 rounded-lg text-sm outline-none font-mono"
                                style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)', fontSize: '16px' }}
                                placeholder="Ej. 0114" />
                            <p className="text-[10px] mt-1" style={{ color: 'var(--ash)' }}>
                                Usado para identificar automáticamente pagos a este banco (ej. planillas Bancaribe).
                            </p>
                        </div>
                        {bancoNominaEditando && (
                            <div className="flex items-center justify-between p-3 rounded-lg" style={{ background: 'var(--bg)', border: '0.5px solid var(--border)' }}>
                                <span className="text-[11px] uppercase tracking-widest" style={{ color: 'var(--ash)' }}>Activo</span>
                                <label className="relative inline-flex items-center cursor-pointer">
                                    <input type="checkbox" className="sr-only peer" checked={bancoNominaForm.activo}
                                        onChange={e => setBancoNominaForm(p => ({ ...p, activo: e.target.checked }))} />
                                    <div className="w-11 h-6 rounded-full peer peer-checked:after:translate-x-full after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all"
                                        style={{ background: bancoNominaForm.activo ? 'var(--pb)' : 'var(--ash-light)' }}></div>
                                </label>
                            </div>
                        )}
                    </div>
                </Modal>
            )}

            {/* Modales de confirmación de eliminación */}
            {showDeleteGradoModal && (
                <ConfirmDeleteModal
                    titulo="Eliminar Grado"
                    nombre={gradoAEliminar?.grado_seccion}
                    onConfirm={handleDeleteGrado}
                    onCancel={() => { setShowDeleteGradoModal(false); setGradoAEliminar(null); }}
                />
            )}
            {showDeleteTipoModal && (
                <ConfirmDeleteModal
                    titulo="Eliminar Tipo de Cargo"
                    nombre={tipoCargoAEliminar?.nombre}
                    onConfirm={handleDeleteTipoCargo}
                    onCancel={() => { setShowDeleteTipoModal(false); setTipoCargoAEliminar(null); }}
                />
            )}
            {showDeleteBancoModal && (
                <ConfirmDeleteModal
                    titulo="Eliminar Banco"
                    nombre={bancoAEliminar?.nombre}
                    onConfirm={handleDeleteBanco}
                    onCancel={() => { setShowDeleteBancoModal(false); setBancoAEliminar(null); }}
                />
            )}
            {showDeleteBancoNominaModal && (
                <ConfirmDeleteModal
                    titulo="Eliminar Banco de Nómina"
                    nombre={bancoNominaAEliminar?.nombre}
                    onConfirm={handleDeleteBancoNomina}
                    onCancel={() => { setShowDeleteBancoNominaModal(false); setBancoNominaAEliminar(null); }}
                />
            )}

            {showQuitarGradosModal && (
                <Modal
                    open
                    onClose={() => setShowQuitarGradosModal(false)}
                    footer={(
                        <>
                            <button type="button" onClick={() => setShowQuitarGradosModal(false)}
                                className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium"
                                style={{ background: 'var(--bg)', color: 'var(--ash)', border: '0.5px solid var(--border-md)' }}>
                                Cancelar
                            </button>
                            <button type="button"
                                onClick={async () => { setShowQuitarGradosModal(false); await handleQuitarGradosAlumnos(); }}
                                className="w-full sm:w-auto px-4 py-2.5 rounded-lg text-sm font-medium text-white flex items-center justify-center gap-2"
                                style={{ background: 'var(--red)' }}>
                                <GraduationCap size={16} /> Quitar Grados
                            </button>
                        </>
                    )}
                    size="sm"
                >
                    <div className="-m-6 mb-0 p-6 flex flex-col items-center text-center"
                        style={{ background: 'var(--red-light)', color: 'var(--red)' }}>
                        <AlertTriangle size={28} className="mb-3" />
                        <h3 className="text-base font-bold">Quitar Grado a Todos los Alumnos</h3>
                        <p className="text-sm mt-1 opacity-80">
                            Se le quitará el grado a <b>todos los alumnos activos</b> y quedarán "sin inscribir".
                            Esta acción no se puede deshacer. ¿Continuar?
                        </p>
                    </div>
                </Modal>
            )}
        </div>
    );
};

export default Configuracion;
