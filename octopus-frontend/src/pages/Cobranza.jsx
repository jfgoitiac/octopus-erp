import { useState, useEffect, useMemo, useRef, useCallback } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import {
    DollarSign, Building2, Smartphone, CreditCard, Banknote,
} from 'lucide-react';
import axiosInstance from '../api/apiClient';
import { getBancos } from '../api/cobranza.service';
import { toast } from 'react-toastify';
import { useTasaBCV } from '../hooks/useTasaBCV';
import { useTasaPorFecha } from '../hooks/useTasaPorFecha';
import { imprimirReciboPago, enviarReciboPorWhatsApp } from '../utils/reciboCobranza';
import WhatsAppIcon from '../components/ui/WhatsAppIcon';
import { esDivisa, esBolivares, requiereBanco } from '../utils/metodosPago';
import { today } from '../constants/reportes';
import CobranzaStep1 from './components/CobranzaStep1';
import CobranzaStep2 from './components/CobranzaStep2';
import ResumenPago from './components/ResumenPago';
import Stepper from '../components/shared/Stepper';
import CajaComprobanteLayout from '../components/comprobantes/CajaComprobanteLayout';
import {
    RUTA_CONCILIADOR, RUTA_REVISION, aplicarPrellenadoALinea, clasificarSobrante,
    leerPrellenadoCaja, motivoComprobante,
} from '../components/comprobantes/cajaComprobante';
import { buscarSiguientePendiente, obtenerComprobante } from '../services/comprobantesRevisionService';
import ModalVincularPago from '../components/comprobantes/ModalVincularPago';

const MOTIVO_MIN_LEN = 10;

const COBRANZA_STEPS = ['Buscar y seleccionar deuda', 'Registrar pago'];

const crearLinea = () => ({
    id: Date.now() + Math.random(),
    metodo_pago: 'transferencia',
    monto_usd: '',
    monto_ves: '',
    banco_receptor_id: '',
    referencia: '',
    numero_lote: '',
});

const crearSeleccionAlumno = () => ({
    selectedMens: [],
    selectedCuotas: [],
    selectedSolvencias: [],
    selectedFuturas: [],
    montosParciales: {},
});

const metodoPagoIcons = {
    transferencia:  <Building2 size={16} />,
    pago_movil:     <Smartphone size={16} />,
    punto_de_venta: <CreditCard size={16} />,
    zelle:          <DollarSign size={16} />,
    efectivo:       <Banknote size={16} />,
    efectivo_ves:   <Banknote size={16} />,
};

const Cobranza = () => {
    const location = useLocation();
    const navigate = useNavigate();
    const { tasa: tasaBCV, error: tasaError, ultimaActualizacion, refetch: refetchTasa } = useTasaBCV();

    // Prellenado por URL (CONTRATO_V2_COMPROBANTES_CAJA): comprobante del
    // portal a procesar y, desde el conciliador, los datos de la línea del banco.
    const prellenado = useMemo(() => leerPrellenadoCaja(location.search), [location.search]);
    const [comprobanteManual, setComprobanteManual] = useState(null);
    const comprobanteId = prellenado.comprobanteId ?? comprobanteManual?.id ?? null;
    const [comprobantePortal, setComprobantePortal] = useState(null);
    const [errorComprobante, setErrorComprobante] = useState(false);
    const [conflictoReferencia, setConflictoReferencia] = useState(null);
    const [modalVincularAbierto, setModalVincularAbierto] = useState(false);
    const [registrarComoExcedente, setRegistrarComoExcedente] = useState(false);

    // ── Modo retroactivo: el dinero ya se recibió en una fecha pasada. Cuando
    // está activo, la tasa manual del operador reemplaza a la del BCV de hoy
    // en TODOS los cálculos en vivo de esta pantalla (ver `tasa` más abajo).
    const [retroActivo, setRetroActivo]       = useState(false);
    const [fechaPagoRetro, setFechaPagoRetro] = useState(() => today());
    const [tasaManual, setTasaManual]         = useState('');
    const [motivoRetro, setMotivoRetro]       = useState('');
    const [comprobanteRetroactivo, setComprobanteRetroactivo] = useState(null);
    const [metaBancoRevision, setMetaBancoRevision] = useState(0);

    const {
        valor: tasaSugerida,
        exacta: tasaSugerenciaExacta,
        fechaReal: tasaSugerenciaFechaReal,
        loading: tasaSugerenciaLoading,
    } = useTasaPorFecha(retroActivo ? fechaPagoRetro : null);

    // Se precarga/reemplaza el campo con la sugerencia cada vez que cambia la
    // fecha consultada — el operador puede seguir editándolo a mano después;
    // lo que escriba manda sobre la sugerencia (no se vuelve a sobreescribir
    // hasta el próximo cambio de fecha)..
    useEffect(() => {
        if (retroActivo) setTasaManual(tasaSugerida != null ? String(tasaSugerida) : '');
    }, [tasaSugerida, retroActivo, fechaPagoRetro]);

    // Tasa efectiva usada en TODOS los cálculos en vivo de esta pantalla
    // (equivalentes Bs/USD, vuelto, totales, máximos por línea). Apagado el
    // modo retroactivo, es idéntica a la del badge BCV — comportamiento actual.
    const tasa = retroActivo ? (parseFloat(tasaManual) || 0) : tasaBCV;

    const [step, setStep]           = useState(1);
    const [cedula, setCedula]       = useState('');
    const [representanteNombre, setRepresentanteNombre] = useState('');
    const [representanteCedula, setRepresentanteCedula] = useState('');
    const [alumnosRep, setAlumnosRep]             = useState([]);

    // Selección multi-alumno: un representante puede pagar la deuda de varios
    // hijos en una misma operación/recibo. `alumnosSeleccionados` guarda el
    // orden de selección; `datosAlumnos` guarda los datos crudos devueltos
    // por la API (deudas pendientes) por alumno; `seleccion` guarda qué
    // deudas concretas se marcaron para cada alumno.
    const [alumnosSeleccionados, setAlumnosSeleccionados] = useState([]);
    const [datosAlumnos, setDatosAlumnos]         = useState({});
    const [seleccion, setSeleccion]               = useState({});

    // Proyecto de Inversión es una cuota por REPRESENTANTE (no por alumno), así
    // que se comparte entre todos los hermanos en vez de duplicarse por hijo.
    const [cuotasProyectoInversion, setCuotasProyectoInversion] = useState([]);
    const [selectedProyectos, setSelectedProyectos] = useState([]);
    const [montosParcialesProyectos, setMontosParcialesProyectos] = useState({});

    const [adelantosRequierenUSD, setAdelantosRequierenUSD] = useState(true);
    const [abonosParcialesRequierenUSD, setAbonosParcialesRequierenUSD] = useState(true);
    const [concepto, setConcepto]                 = useState('mensualidad');
    const [lineas, setLineas]                     = useState(() => [aplicarPrellenadoALinea(crearLinea(), prellenado)]);
    const [bancos, setBancos]                     = useState([]);
    const [loading, setLoading]                   = useState(false);

    const searchRef = useRef(null);
    const abortRef  = useRef(null);
    // Guarda síncrona contra doble envío: `loading` (estado de React) no se
    // refleja en el DOM (botón disabled) hasta el siguiente render, así que
    // un doble clic muy rápido puede disparar handleSubmit dos veces antes
    // de que el botón se deshabilite. Este ref se lee/escribe de forma
    // síncrona en el mismo evento, sin esperar al re-render.
    const enviandoPagoRef = useRef(false);
    const [loadingBusqueda, setLoadingBusqueda] = useState(false);
    const [loadingCotizacion, setLoadingCotizacion] = useState(false);
    const [errorCotizacion, setErrorCotizacion] = useState(false);
    const cotizacionAbortRef = useRef(null);
    const cotizacionAplicadaRef = useRef(null);
    const [confirming, setConfirming]           = useState(false);

    const totalUSD = useMemo(() => {
        return parseFloat(lineas.reduce((acc, l) => {
            if (esDivisa(l.metodo_pago)) return acc + (parseFloat(l.monto_usd) || 0);
            const ves = parseFloat(l.monto_ves) || 0;
            return acc + (tasa > 0 ? ves / tasa : 0);
        }, 0).toFixed(2));
    }, [lineas, tasa]);

    const totalVES = useMemo(() => {
        return parseFloat(lineas.reduce((acc, l) => {
            if (esBolivares(l.metodo_pago)) return acc + (parseFloat(l.monto_ves) || 0);
            return acc + (parseFloat(l.monto_usd) || 0) * tasa;
        }, 0).toFixed(2));
    }, [lineas, tasa]);

    // Subtotal en USD de un alumno concreto, sumando todas sus deudas
    // seleccionadas (respetando montos parciales/adelantos).
    const subtotalAlumnoUSD = useCallback((alumnoId) => {
        const datos = datosAlumnos[alumnoId];
        const sel   = seleccion[alumnoId];
        if (!datos || !sel) return 0;

        // Cada categoría de deuda tiene su propia tabla en el backend (Mensualidad,
        // CuotaInscripcion, CuotaSolvencia), así que sus IDs autoincrementales
        // pueden coincidir entre sí. Se prefija la clave por categoría para que
        // los montos parciales de una no se pisen con los de otra.
        const sumarLista = (categoria, lista, ids) => ids.reduce((s, id) => {
            const item = (lista || []).find(x => x.id === id);
            if (!item) return s;
            const ov = sel.montosParciales[`${categoria}_${id}`];
            // Fallback sin override: saldo_a_pagar_hoy (saldo + recargo -
            // descuento, resuelto HOY) cuando está disponible, si no el saldo
            // nominal (monto_usd - monto_pagado ya considerando abonos
            // previos) — nunca el monto_usd bruto, que ignoraría ambos.
            const fallback = item.saldo_a_pagar_hoy !== undefined
                ? item.saldo_a_pagar_hoy
                : (item.saldo !== undefined ? item.saldo : item.monto_usd);
            return s + (ov !== undefined && ov !== '' ? parseFloat(ov) || 0 : parseFloat(fallback) || 0);
        }, 0);

        return sumarLista('mens', datos.mensualidades_pendientes, sel.selectedMens)
             + sumarLista('futura', datos.mensualidades_futuras, sel.selectedFuturas)
             + sumarLista('cuota', datos.cuotas_inscripcion_pendientes, sel.selectedCuotas)
             + sumarLista('solv', datos.cuotas_solvencia_pendientes, sel.selectedSolvencias);
    }, [datosAlumnos, seleccion]);

    const proyectosUSD = useMemo(() =>
        selectedProyectos.reduce((s, id) => {
            const c = cuotasProyectoInversion.find(x => x.id === id);
            if (!c) return s;
            const ov = montosParcialesProyectos[id];
            const saldo = c.saldo !== undefined ? c.saldo : c.monto_usd;
            return s + (ov !== undefined && ov !== '' ? parseFloat(ov) || 0 : parseFloat(saldo) || 0);
        }, 0), [cuotasProyectoInversion, selectedProyectos, montosParcialesProyectos]);

    const totalSelUSD = useMemo(() =>
        alumnosSeleccionados.reduce((s, id) => s + subtotalAlumnoUSD(id), 0) + proyectosUSD,
        [alumnosSeleccionados, subtotalAlumnoUSD, proyectosUSD]);

    const haySeleccion = useMemo(() =>
        alumnosSeleccionados.some(id => {
            const sel = seleccion[id];
            return sel && (sel.selectedMens.length || sel.selectedCuotas.length || sel.selectedSolvencias.length || sel.selectedFuturas.length);
        }) || selectedProyectos.length > 0,
        [alumnosSeleccionados, seleccion, selectedProyectos]);

    const deudaVES   = haySeleccion ? totalSelUSD * tasa : 0;
    const pagoVES    = totalVES;
    const totalGenUSD = haySeleccion ? totalSelUSD : totalUSD;
    const totalGenVES = haySeleccion ? totalSelUSD * tasa : totalVES;
    const saldoVES   = Math.max(0, deudaVES - pagoVES);
    const sobranteVES = deudaVES > 0 ? Math.max(0, pagoVES - deudaVES) : 0;
    const sobranteUSD = tasa > 0 ? sobranteVES / tasa : 0;
    const sobrante = clasificarSobrante({ lineas, sobranteVES, tasa, registrarComoExcedente });
    const pct        = deudaVES > 0 ? Math.min(100, Math.round((pagoVES / deudaVES) * 100)) : 0;

    const todosDivisas    = lineas.length > 0 && lineas.every(l => esDivisa(l.metodo_pago));
    const hayAdelantos    = alumnosSeleccionados.some(id => seleccion[id]?.selectedFuturas.length > 0);
    const restriccionAdelantoActiva = adelantosRequierenUSD && hayAdelantos;

    // Solo el abono PARCIAL de un ADELANTO (mes futuro) exige divisas
    // (Efectivo USD / Zelle). Inscripción, solvencia y proyecto de inversión
    // se pueden abonar con cualquier método de pago, incluido Bs. Regla
    // independiente de adelantos_requieren_usd (ConfiguracionSistema
    // .abonos_parciales_requieren_usd, ambas pueden estar activas a la vez;
    // ver validate() en cobranza/serializers.py del backend).
    //
    // Desde 2026-09-17 un abono parcial de una mensualidad YA VENCIDA
    // (mensualidades_pendientes/selectedMens) queda exento — se acepta en
    // cualquier moneda sin importar este flag, porque bloquear la
    // recuperación de deuda real ya vencida no tiene el mismo respaldo de
    // negocio que bloquear un adelanto. Ver NOTAS_TECNICAS.md.
    const hayAbonoParcial = useMemo(() => alumnosSeleccionados.some(id => {
        const datos = datosAlumnos[id];
        const sel   = seleccion[id];
        if (!datos || !sel) return false;
        const parcialEn = (categoria, lista, ids) => ids.some(mid => {
            const m  = (lista || []).find(x => x.id === mid);
            if (!m) return false;
            // Un pago que cubre exactamente el monto con descuento (menor al
            // saldo nominal) es un pago COMPLETO, no parcial — se compara
            // contra saldo_a_pagar_hoy cuando existe, no contra el saldo bruto.
            const saldo = m.saldo_a_pagar_hoy !== undefined
                ? m.saldo_a_pagar_hoy
                : (m.saldo !== undefined ? m.saldo : m.monto_usd);
            const ov = sel.montosParciales[`${categoria}_${mid}`];
            return ov !== undefined && ov !== '' && parseFloat(ov) < parseFloat(saldo) - 0.01;
        });
        return parcialEn('futura', datos.mensualidades_futuras, sel.selectedFuturas);
    }), [alumnosSeleccionados, datosAlumnos, seleccion]);
    const hayParciales = abonosParcialesRequierenUSD && hayAbonoParcial;

    const requiereDivisas = restriccionAdelantoActiva || hayParciales;

    // Auto-convertir líneas a dólares cuando se seleccionan adelantos o se
    // escribe un abono parcial (antes solo reaccionaba a la restricción de
    // adelanto: si el cajero elegía Efectivo Bs. y DESPUÉS tipeaba el monto
    // parcial, la línea se quedaba en Bs. sin forzar el cambio).
    useEffect(() => {
        if (requiereDivisas) {
            setLineas(p => p.map(l =>
                esDivisa(l.metodo_pago) ? l : { ...l, metodo_pago: 'efectivo', banco_receptor_id: '', monto_ves: '' }
            ));
        }
    }, [requiereDivisas]);

    const resetBusqueda = useCallback(() => {
        setRepresentanteNombre(''); setRepresentanteCedula(''); setAlumnosRep([]);
        setAlumnosSeleccionados([]); setDatosAlumnos({}); setSeleccion({});
        setCuotasProyectoInversion([]); setSelectedProyectos([]); setMontosParcialesProyectos({});
        setRetroActivo(false); setFechaPagoRetro(today()); setTasaManual(''); setMotivoRetro('');
        setComprobanteManual(null); setConflictoReferencia(null);
    }, []);

    // Pre-rellena banco y método de pago de la primera línea con el más usado
    // por el representante en sus últimos 3 pagos (queda editable, no bloqueado).
    // Best-effort: si falla, el operador simplemente los completa a mano.
    const autocompletarPagoRepresentante = useCallback(async (cedulaRepresentante) => {
        if (prellenado.metodo) return; // la línea ya trae los datos del banco
        try {
            const res = await axiosInstance.get('cobranza/pagos/lista/', {
                params: { representante_documento: cedulaRepresentante, page_size: 3, page: 1 },
            });
            const ultimosPagos = res.data?.results || [];
            const masFrecuente = (campo) => {
                const conteo = new Map();
                ultimosPagos.forEach(p => {
                    const val = p[campo];
                    if (val === null || val === undefined || val === '') return;
                    conteo.set(val, (conteo.get(val) || 0) + 1);
                });
                let mejor = null, max = 0;
                conteo.forEach((count, val) => { if (count > max) { mejor = val; max = count; } });
                return mejor;
            };
            const metodoFrecuente = masFrecuente('metodo_pago');
            if (!metodoFrecuente) return;
            const bancoFrecuente = masFrecuente('banco_receptor_id');
            setLineas(prev => prev.map((l, i) => i === 0 ? {
                ...l,
                metodo_pago: metodoFrecuente,
                banco_receptor_id: requiereBanco(metodoFrecuente) && bancoFrecuente
                    ? String(bancoFrecuente)
                    : l.banco_receptor_id,
            } : l));
        } catch {
            // Autocompletado no crítico: no interrumpe la búsqueda del representante.
        }
    }, [prellenado.metodo]);

    const buscarAlumno = useCallback((val) => {
        setCedula(val);
        clearTimeout(searchRef.current);
        abortRef.current?.abort();
        if (val.length > 6) {
            setLoadingBusqueda(true);
            searchRef.current = setTimeout(async () => {
                abortRef.current = new AbortController();
                try {
                    const res = await axiosInstance.get(`cobranza/buscar/${val}/`, {
                        signal: abortRef.current.signal,
                    });
                    const alumnos = res.data.alumnos || [];
                    const rep = res.data.representante || {};
                    setRepresentanteNombre(
                        rep.nombre_completo ||
                        `${rep.nombre || ''} ${rep.apellido || ''}`.trim() ||
                        ''
                    );
                    setRepresentanteCedula(rep.cedula || '');
                    setAlumnosRep(alumnos);
                    cotizacionAplicadaRef.current = today();
                    setErrorCotizacion(false);
                    if (rep.cedula) autocompletarPagoRepresentante(rep.cedula);
                    setAlumnosSeleccionados([]); setDatosAlumnos({}); setSeleccion({});
                    setCuotasProyectoInversion(alumnos[0]?.cuotas_proyecto_inversion_pendientes || []);
                    setSelectedProyectos([]); setMontosParcialesProyectos({});
                    // Si hay exactamente un alumno, seleccionarlo automáticamente
                    if (alumnos.length === 1) {
                        const alu = alumnos[0];
                        setAlumnosSeleccionados([alu.id]);
                        setDatosAlumnos({ [alu.id]: alu });
                        setSeleccion({ [alu.id]: crearSeleccionAlumno() });
                    }
                } catch (err) {
                    if (err.name === 'CanceledError' || err.code === 'ERR_CANCELED') return;
                    resetBusqueda();
                    const status = err.response?.status;
                    if (status === 404) toast.info('Representante no encontrado.');
                    else toast.error('Error al buscar. Verifica tu conexión.');
                } finally {
                    setLoadingBusqueda(false);
                }
            }, 350);
        } else {
            setLoadingBusqueda(false);
            resetBusqueda();
        }
    }, [resetBusqueda, autocompletarPagoRepresentante]);

    // La búsqueda inicial cotiza a hoy. Al activar el modo retroactivo (o
    // cambiar su fecha) se pide la misma fotografía de deuda evaluada en la
    // fecha REAL del pago. Se reemplazan solo los datos cotizados: la
    // selección y los montos parciales escritos por el cajero se conservan.
    useEffect(() => {
        if (cedula.length <= 6 || alumnosRep.length === 0) return undefined;
        const fechaReferencia = retroActivo ? fechaPagoRetro : today();
        if (!fechaReferencia || cotizacionAplicadaRef.current === fechaReferencia) return undefined;

        cotizacionAbortRef.current?.abort();
        const controller = new AbortController();
        cotizacionAbortRef.current = controller;
        setLoadingCotizacion(true);
        setErrorCotizacion(false);

        const timer = setTimeout(async () => {
            try {
                const res = await axiosInstance.get(`cobranza/buscar/${cedula}/`, {
                    params: retroActivo ? { fecha_referencia: fechaReferencia } : undefined,
                    signal: controller.signal,
                });
                const alumnosCotizados = res.data.alumnos || [];
                const porId = new Map(alumnosCotizados.map(alumno => [alumno.id, alumno]));
                setAlumnosRep(alumnosCotizados);
                setDatosAlumnos(prev => Object.fromEntries(
                    Object.entries(prev).map(([id, alumno]) => [id, porId.get(Number(id)) || alumno])
                ));
                setCuotasProyectoInversion(alumnosCotizados[0]?.cuotas_proyecto_inversion_pendientes || []);
                cotizacionAplicadaRef.current = fechaReferencia;
            } catch (err) {
                if (err.name === 'CanceledError' || err.code === 'ERR_CANCELED') return;
                setErrorCotizacion(true);
                toast.error('No se pudo actualizar el recargo para la fecha seleccionada. Intenta nuevamente.');
            } finally {
                if (!controller.signal.aborted) setLoadingCotizacion(false);
            }
        }, 250);

        return () => {
            clearTimeout(timer);
            controller.abort();
        };
    }, [cedula, alumnosRep.length, retroActivo, fechaPagoRetro]);

    const bancosAbortRef = useRef(null);

    useEffect(() => {
        bancosAbortRef.current?.abort();
        bancosAbortRef.current = new AbortController();
        const init = async () => {
            try {
                const res = await getBancos(bancosAbortRef.current.signal);
                setBancos(res.data);
                const cedulaParam = new URLSearchParams(location.search).get('cedula');
                if (cedulaParam) buscarAlumno(cedulaParam);
            } catch (err) {
                if (err.name === 'CanceledError' || err.code === 'ERR_CANCELED') return;
                toast.error('Error al cargar bancos. Recarga la página.');
            }
        };
        init();
        return () => {
            clearTimeout(searchRef.current);
            abortRef.current?.abort();
            bancosAbortRef.current?.abort();
        };
    }, [location.search, buscarAlumno]);

    // Se relee en cada envío (ver handleSubmit) además de al montar: los
    // toggles viven en Configuración y esta pantalla suele quedar abierta
    // toda la jornada, así que un fetch único al montar podía validar contra
    // un valor ya desactualizado si el admin cambiaba el flag en otra pestaña.
    // Un solo fetch trae ambos flags (mismo endpoint, misma respuesta).
    const fetchFlagsDivisas = useCallback(async () => {
        try {
            const res = await axiosInstance.get('secretaria/configuracion/');
            const adelantos = res.data?.adelantos_requieren_usd ?? true;
            const parciales = res.data?.abonos_parciales_requieren_usd ?? true;
            setAdelantosRequierenUSD(adelantos);
            setAbonosParcialesRequierenUSD(parciales);
            return { adelantos, parciales };
        } catch {
            return null; // fetch falló: handleSubmit conserva el último valor conocido
        }
    }, []);

    useEffect(() => { fetchFlagsDivisas(); }, [fetchFlagsDivisas]);

    // Comprobante del portal: se carga para el visor y para preseleccionar
    // alumno y mensualidad cuando llega la búsqueda del representante.
    useEffect(() => {
        if (!prellenado.comprobanteId) return undefined;
        const controller = new AbortController();
        obtenerComprobante(prellenado.comprobanteId, controller.signal)
            .then(({ data }) => setComprobantePortal(data))
            .catch(err => {
                if (err.code === 'ERR_CANCELED') return;
                setErrorComprobante(true);
                toast.error(err.response?.data?.error || 'No se pudo cargar el comprobante del portal.');
            });
        return () => controller.abort();
    }, [prellenado.comprobanteId]);

    useEffect(() => {
        if (!prellenado.comprobanteId || !comprobantePortal || !alumnosRep.length) return;
        const detalles = comprobantePortal.mensualidades?.length
            ? comprobantePortal.mensualidades
            : [{ id: comprobantePortal.mensualidad_id, alumno_id: comprobantePortal.alumno_id }];
        const idsPorAlumno = detalles.reduce((grupos, mensualidad) => {
            if (!grupos[mensualidad.alumno_id]) grupos[mensualidad.alumno_id] = [];
            grupos[mensualidad.alumno_id].push(mensualidad.id);
            return grupos;
        }, {});
        const alumnosIncluidos = alumnosRep.filter(alu => idsPorAlumno[alu.id]?.length);
        if (!alumnosIncluidos.length) return;
        const nuevaSeleccion = {};
        const nuevosDatos = {};
        alumnosIncluidos.forEach((alu) => {
            const ids = idsPorAlumno[alu.id];
            nuevaSeleccion[alu.id] = {
                ...crearSeleccionAlumno(),
                selectedMens: ids.filter(mid => (
                    alu.mensualidades_pendientes || []
                ).some(m => m.id === mid)),
                selectedFuturas: ids.filter(mid => (
                    alu.mensualidades_futuras || []
                ).some(m => m.id === mid)),
            };
            nuevosDatos[alu.id] = alu;
        });
        // eslint-disable-next-line react-hooks/set-state-in-effect -- preselección tras respuesta HTTP
        setAlumnosSeleccionados(alumnosIncluidos.map(alu => alu.id));
        setDatosAlumnos(nuevosDatos);
        setSeleccion(nuevaSeleccion);
    }, [prellenado.comprobanteId, comprobantePortal, alumnosRep]);

    // Fecha de la línea del banco distinta de hoy → modo retroactivo.
    useEffect(() => {
        if (prellenado.fecha && prellenado.fecha !== today()) {
            // eslint-disable-next-line react-hooks/set-state-in-effect -- prellenado por URL, tras la búsqueda
            setRetroActivo(true);
            setFechaPagoRetro(prellenado.fecha);
        }
    }, [prellenado.fecha, alumnosRep]);

    // En modo retroactivo, el motivo se prellena con el comprobante (editable).
    useEffect(() => {
        // eslint-disable-next-line react-hooks/set-state-in-effect -- solo rellena si está vacío
        if (comprobanteId && retroActivo) setMotivoRetro(m => m || motivoComprobante(comprobanteId));
    }, [comprobanteId, retroActivo]);

    const vincularComprobanteManual = useCallback(async (reporte) => {
        setComprobanteManual(reporte);
        setComprobantePortal(reporte);
        setErrorComprobante(false);
        setConflictoReferencia(null);
        const detalles = reporte.mensualidades?.length
            ? reporte.mensualidades
            : (reporte.mensualidad_id ? [{ id: reporte.mensualidad_id, alumno_id: reporte.alumno_id }] : []);
        const idsPorAlumno = detalles.reduce((grupos, m) => {
            if (!grupos[m.alumno_id]) grupos[m.alumno_id] = [];
            grupos[m.alumno_id].push(m.id);
            return grupos;
        }, {});
        const alumnosIncluidos = alumnosRep.filter(alu => idsPorAlumno[alu.id]?.length);
        if (alumnosIncluidos.length) {
            const nuevaSeleccion = {};
            const nuevosDatos = {};
            alumnosIncluidos.forEach((alu) => {
                const ids = idsPorAlumno[alu.id];
                nuevaSeleccion[alu.id] = {
                    ...crearSeleccionAlumno(),
                    selectedMens: ids.filter(mid => (alu.mensualidades_pendientes || []).some(m => m.id === mid)),
                    selectedFuturas: ids.filter(mid => (alu.mensualidades_futuras || []).some(m => m.id === mid)),
                };
                nuevosDatos[alu.id] = alu;
            });
            setAlumnosSeleccionados(alumnosIncluidos.map(alu => alu.id));
            setDatosAlumnos(nuevosDatos);
            setSeleccion(nuevaSeleccion);
        }
        toast.info(`Reporte #${reporte.id} vinculado. Confirma el pago para registrarlo y cerrar el pendiente.`);
    }, [alumnosRep]);

    const desvincularComprobanteManual = useCallback(() => {
        setComprobanteManual(null);
        setComprobantePortal(null);
        setConflictoReferencia(null);
        toast.info('Reporte desvinculado de este pago.');
    }, []);

    // Alterna la inclusión de un alumno en la operación de pago (checkbox).
    const toggleAlumno = (alu) => {
        setAlumnosSeleccionados(prev => {
            if (prev.includes(alu.id)) {
                setDatosAlumnos(d => { const nd = { ...d }; delete nd[alu.id]; return nd; });
                setSeleccion(s => { const ns = { ...s }; delete ns[alu.id]; return ns; });
                return prev.filter(id => id !== alu.id);
            }
            setDatosAlumnos(d => ({ ...d, [alu.id]: alu }));
            setSeleccion(s => ({ ...s, [alu.id]: crearSeleccionAlumno() }));
            return [...prev, alu.id];
        });
    };

    const actualizarSeleccion = (alumnoId, campo, valor) =>
        setSeleccion(s => ({ ...s, [alumnoId]: { ...s[alumnoId], [campo]: valor } }));

    const toggleEnLista = (alumnoId, campo, id) => {
        const actual = seleccion[alumnoId]?.[campo] || [];
        actualizarSeleccion(alumnoId, campo, actual.includes(id) ? actual.filter(x => x !== id) : [...actual, id]);
    };

    const toggleFutura    = (alumnoId, id) => toggleEnLista(alumnoId, 'selectedFuturas', id);
    const toggleMens      = (alumnoId, id) => toggleEnLista(alumnoId, 'selectedMens', id);
    const toggleCuota     = (alumnoId, id) => toggleEnLista(alumnoId, 'selectedCuotas', id);
    const toggleSolvencia = (alumnoId, id) => toggleEnLista(alumnoId, 'selectedSolvencias', id);

    const setMontoParcial = (alumnoId, categoria, id, val) =>
        setSeleccion(s => ({
            ...s,
            [alumnoId]: { ...s[alumnoId], montosParciales: { ...s[alumnoId].montosParciales, [`${categoria}_${id}`]: val } },
        }));

    const toggleProyecto = (id) =>
        setSelectedProyectos(p => p.includes(id) ? p.filter(x => x !== id) : [...p, id]);

    const setMontoParcialProyecto = (id, val) =>
        setMontosParcialesProyectos(p => ({ ...p, [id]: val }));

    const actualizarLinea = (idx, field, val) =>
        setLineas(p => p.map((l, i) => i === idx ? { ...l, [field]: val } : l));

    const handleSubmit = async (e) => {
        e?.preventDefault();
        if (alumnosSeleccionados.length === 0) { toast.error('Selecciona al menos un alumno.'); return; }
        if (loadingCotizacion) { toast.info('Espera mientras se actualizan los recargos para la fecha seleccionada.'); return; }
        if (errorCotizacion) { toast.error('Actualiza la fecha del pago para volver a calcular los recargos antes de confirmar.'); return; }
        // Relee los flags justo antes de validar: si el admin los desactivó en
        // Configuración mientras esta pantalla estaba abierta, el valor en
        // estado puede estar desactualizado (ver fetchFlagsDivisas).
        const flagsVigentes = await fetchFlagsDivisas();
        const restriccionVigente = (flagsVigentes?.adelantos ?? adelantosRequierenUSD) && hayAdelantos;
        const parcialesVigente   = (flagsVigentes?.parciales ?? abonosParcialesRequierenUSD) && hayAbonoParcial;
        if ((restriccionVigente || parcialesVigente) && !todosDivisas) {
            toast.error('Los adelantos y pagos parciales requieren Efectivo USD o Zelle como método de pago.');
            return;
        }
        // Un comprobante puede cubrir solo una parte de la deuda seleccionada.
        // El backend distribuye el dinero realmente recibido entre recargos y
        // capital y conserva el resto como saldo pendiente.
        const sinBanco = lineas.some(l => requiereBanco(l.metodo_pago) && !l.banco_receptor_id);
        if (sinBanco) { toast.error('Selecciona el banco receptor para todos los métodos de pago.'); return; }
        const posInvalido = lineas.some(l => l.metodo_pago === 'punto_de_venta' &&
            (!/^\d{4}$/.test(l.referencia || '') || !/^\d{4}$/.test(l.numero_lote || '')));
        if (posInvalido) { toast.error('Punto de Venta requiere referencia y número de lote de 4 dígitos.'); return; }
        if (retroActivo) {
            if (!fechaPagoRetro) { toast.error('Indica la fecha real en que se recibió el pago.'); return; }
            const tasaRetroNum = parseFloat(tasaManual);
            if (isNaN(tasaRetroNum) || tasaRetroNum <= 0) { toast.error('La tasa debe ser mayor a 0.'); return; }
            if (motivoRetro.trim().length < MOTIVO_MIN_LEN) {
                toast.error(`Explica el motivo del pago retroactivo (mínimo ${MOTIVO_MIN_LEN} caracteres).`);
                return;
            }
        }
        if (enviandoPagoRef.current) return;
        enviandoPagoRef.current = true;
        setLoading(true);
        setConflictoReferencia(null);
        try {
            const alumnosPayload = alumnosSeleccionados.map(id => {
                const sel = seleccion[id];
                return {
                    alumno_id: id,
                    mensualidad_ids: sel.selectedMens,
                    mensualidad_adelanto_ids: sel.selectedFuturas,
                    cuota_inscripcion_ids: sel.selectedCuotas,
                    cuota_solvencia_ids: sel.selectedSolvencias,
                };
            });

            // Se incluye una mensualidad (pendiente o adelanto) en el payload
            // cuando: (a) el cajero escribió un override en "Monto a abonar", o
            // (b) tiene un recargo/descuento vigente para la fecha cotizada
            // (saldo_a_pagar_hoy distinto
            // del saldo nominal) — en ese caso se envía saldo_a_pagar_hoy aunque
            // el cajero no haya tocado el input, para no cobrar de más ni de
            // menos por default. El resto (sin override y sin recargo/descuento)
            // no entra aquí: el backend las interpreta como pago del saldo
            // completo (comportamiento actual, sin regresión).
            const montosMensualidades = {};
            alumnosSeleccionados.forEach(id => {
                const sel = seleccion[id];
                if (!sel) return;
                const datos = datosAlumnos[id];
                const agregar = (categoria, ids, lista) => ids.forEach(mid => {
                    const ov = sel.montosParciales[`${categoria}_${mid}`];
                    if (ov !== undefined && ov !== '') {
                        montosMensualidades[mid] = parseFloat(ov) || 0;
                        return;
                    }
                    const m = lista?.find(x => x.id === mid);
                    if (m?.saldo_a_pagar_hoy !== undefined) {
                        const saldoNominal = m.saldo !== undefined ? m.saldo : m.monto_usd;
                        if (parseFloat(m.saldo_a_pagar_hoy) !== parseFloat(saldoNominal)) {
                            montosMensualidades[mid] = parseFloat(m.saldo_a_pagar_hoy) || 0;
                        }
                    }
                });
                agregar('mens', sel.selectedMens, datos?.mensualidades_pendientes);
                agregar('futura', sel.selectedFuturas);
            });

            // Abono parcial de solvencia: el cajero puede escribir un monto
            // menor al saldo en "Monto a abonar" (CobranzaStep1) — sin este
            // envío, ese override se perdía y el backend saldaba la cuota
            // completa aunque se cobró menos (ver diagnóstico del bug).
            // Abono parcial de inscripción: mismo contrato que solvencia. Sin
            // este envío el backend saldaba la cuota completa aunque se
            // hubiera cobrado menos.
            const montosCuotaInscripcion = {};
            alumnosSeleccionados.forEach(id => {
                const sel = seleccion[id];
                if (!sel) return;
                sel.selectedCuotas.forEach(cid => {
                    const ov = sel.montosParciales[`cuota_${cid}`];
                    if (ov !== undefined && ov !== '') {
                        montosCuotaInscripcion[cid] = parseFloat(ov) || 0;
                    }
                });
            });

            const montosCuotaSolvencia = {};
            alumnosSeleccionados.forEach(id => {
                const sel = seleccion[id];
                if (!sel) return;
                sel.selectedSolvencias.forEach(sid => {
                    const ov = sel.montosParciales[`solv_${sid}`];
                    if (ov !== undefined && ov !== '') {
                        montosCuotaSolvencia[sid] = parseFloat(ov) || 0;
                    }
                });
            });

            const payloadPago = {
                alumnos: alumnosPayload,
                concepto,
                representante_documento: representanteCedula || cedula,
                representante_nombre: representanteNombre,
                proyecto_inversion_ids: selectedProyectos,
                montos_mensualidades: montosMensualidades,
                montos_cuota_inscripcion: montosCuotaInscripcion,
                montos_cuota_solvencia: montosCuotaSolvencia,
                montos_proyecto_inversion: Object.fromEntries(
                    selectedProyectos
                        .filter(id => montosParcialesProyectos[id] !== undefined && montosParcialesProyectos[id] !== '')
                        .map(id => [id, parseFloat(montosParcialesProyectos[id]) || 0])
                ),
                // Lo pagado de más va como excedente o como vuelto, nunca ambos.
                ...sobrante.payload,
                ...(comprobanteId ? { comprobante_portal_id: comprobanteId } : {}),
                pagos: lineas.map(l => ({
                    metodo_pago: l.metodo_pago,
                    concepto,
                    monto_usd: esDivisa(l.metodo_pago)    ? parseFloat(l.monto_usd) || 0 : 0,
                    monto_ves: esBolivares(l.metodo_pago) ? parseFloat(l.monto_ves) || 0 : 0,
                    banco_receptor_id: l.banco_receptor_id || null,
                    referencia: l.referencia || '',
                    numero_lote: l.numero_lote || '',
                    observaciones: '',
                })),
                // Solo se agregan cuando el modo retroactivo está encendido; con el
                // modo apagado el backend se comporta idéntico a hoy (sin estos campos).
                ...(retroActivo ? {
                    fecha_pago: fechaPagoRetro,
                    tasa_aplicada: parseFloat(tasaManual),
                    motivo: motivoRetro.trim(),
                } : {}),
            };
            const cuerpo = retroActivo ? new FormData() : payloadPago;
            if (retroActivo) {
                cuerpo.append('payload', JSON.stringify(payloadPago));
                // Con comprobante del portal no se adjunta: su archivo es el respaldo.
                if (comprobanteRetroactivo && !comprobanteId) cuerpo.append('comprobante_retroactivo', comprobanteRetroactivo);
            }
            const res = await axiosInstance.post('cobranza/registrar-pago/', cuerpo);

            if (res.status === 201) {
                toast.success('¡Pago registrado correctamente!');
                setMetaBancoRevision(revision => revision + 1);
                // Recibo: el mismo PDF que descarga el portal y llega por correo,
                // generado en el backend con el N° del primer pago de la operación.
                const pagoPrincipalId = res.data.pagos?.[0]?.id;
                if (pagoPrincipalId) {
                    imprimirReciboPago(pagoPrincipalId);
                    toast.info(
                        <button
                            type="button"
                            onClick={() => enviarReciboPorWhatsApp(pagoPrincipalId)}
                            className="flex items-center gap-2 text-sm font-medium text-left"
                        >
                            <WhatsAppIcon size={16} />
                            Enviar recibo por WhatsApp
                        </button>,
                        { autoClose: 15000 },
                    );
                }

                setCedula(''); setRepresentanteNombre(''); setRepresentanteCedula(''); setAlumnosRep([]);
                setLineas([crearLinea()]);
                setAlumnosSeleccionados([]); setDatosAlumnos({}); setSeleccion({});
                setCuotasProyectoInversion([]); setSelectedProyectos([]); setMontosParcialesProyectos({});
                setRetroActivo(false); setFechaPagoRetro(today()); setTasaManual(''); setMotivoRetro('');
                setRegistrarComoExcedente(false);
                setComprobanteManual(null);
                setConflictoReferencia(null);
                setConfirming(false);
                setStep(1);

                if (prellenado.volverConciliacion) {
                    const operacion = res.data.pagos?.[0]?.operacion_uuid;
                    navigate(operacion ? `${RUTA_CONCILIADOR}?operacion=${operacion}` : RUTA_CONCILIADOR);
                } else if (prellenado.comprobanteId) {
                    const siguienteId = await buscarSiguientePendiente(prellenado.comprobanteId);
                    navigate(siguienteId ? `${RUTA_REVISION}/${siguienteId}` : RUTA_REVISION);
                }
            }
        } catch (err) {
            const data = err.response?.data;
            const refDup = data?.referencia_duplicada;
            if (refDup && typeof refDup === 'object') {
                setConflictoReferencia(refDup);
            }
            const msg = data?.error || data?.detail || data?.non_field_errors?.[0] || data?.pagos?.[0]
                || (typeof data === 'object' ? Object.values(data).filter(v => typeof v === 'string' || Array.isArray(v)).flat().join(' ') : null)
                || (!err.response ? 'Sin conexión con el servidor. Verifica tu internet e intenta de nuevo.' : 'Error al registrar el pago.');
            toast.error(msg);
        } finally {
            enviandoPagoRef.current = false;
            setLoading(false);
        }
    };


    const maxForLine = useMemo(() => (idx) => {
        if (deudaVES <= 0 || tasa <= 0) return undefined;
        const otherVES = lineas.reduce((acc, line, i) => {
            if (i === idx) return acc;
            if (esBolivares(line.metodo_pago)) return acc + (parseFloat(line.monto_ves) || 0);
            return acc + (parseFloat(line.monto_usd) || 0) * tasa;
        }, 0);
        const maxVES = Math.max(0, deudaVES - otherVES);
        return esDivisa(lineas[idx].metodo_pago)
            ? parseFloat((maxVES / tasa).toFixed(2))
            : parseFloat(maxVES.toFixed(2));
    }, [deudaVES, tasa, lineas]);

    const nombresSeleccionados = alumnosSeleccionados
        .map(id => datosAlumnos[id]?.nombre_completo || datosAlumnos[id]?.nombre)
        .filter(Boolean)
        .join(', ');

    // Con comprobante del portal, la caja va dentro del marco con su visor.
    const conMarco = (contenido) => (prellenado.comprobanteId ? (
        <CajaComprobanteLayout
            comprobanteId={comprobanteId}
            comprobante={comprobantePortal}
            error={errorComprobante}
            volverConciliacion={prellenado.volverConciliacion}
        >
            {contenido}
        </CajaComprobanteLayout>
    ) : contenido);

    /* ── STEP 1: Búsqueda ── */
    if (step === 1) return conMarco(
        <>
        <Stepper steps={COBRANZA_STEPS} current={step} />
        <CobranzaStep1
            cedula={cedula}
            buscarAlumno={buscarAlumno}
            loadingBusqueda={loadingBusqueda}
            representanteNombre={representanteNombre}
            alumnosRep={alumnosRep}
            alumnosSeleccionados={alumnosSeleccionados}
            toggleAlumno={toggleAlumno}
            datosAlumnos={datosAlumnos}
            seleccion={seleccion}
            toggleCuota={toggleCuota}
            toggleSolvencia={toggleSolvencia}
            cuotasProyectoInversion={cuotasProyectoInversion}
            selectedProyectos={selectedProyectos}
            toggleProyecto={toggleProyecto}
            montosParcialesProyectos={montosParcialesProyectos}
            setMontoParcialProyecto={setMontoParcialProyecto}
            toggleMens={toggleMens}
            setMontoParcial={setMontoParcial}
            toggleFutura={toggleFutura}
            tasa={tasa}
            totalGenVES={totalGenVES}
            totalGenUSD={totalGenUSD}
            setStep={setStep}
            haySeleccion={haySeleccion}
            adelantosRequierenUSD={adelantosRequierenUSD}
            representanteCedula={representanteCedula}
            comprobanteVinculadoId={comprobanteId}
            ocultarReportesPendientes={Boolean(prellenado.comprobanteId)}
            onVincularComprobante={vincularComprobanteManual}
            onDesvincularComprobante={desvincularComprobanteManual}
        />
        </>
    );

    /* ── STEP 2: Pago ── */
    return conMarco(
        <>
        <Stepper steps={COBRANZA_STEPS} current={step} />
        <CobranzaStep2
            nombreAlumno={nombresSeleccionados}
            cedula={cedula}
            setStep={setStep}
            concepto={concepto}
            setConcepto={setConcepto}
            haySeleccion={haySeleccion}
            hayMens={alumnosSeleccionados.some(id => (seleccion[id]?.selectedMens.length || seleccion[id]?.selectedFuturas.length))}
            hayInscripcion={alumnosSeleccionados.some(id => seleccion[id]?.selectedCuotas.length)}
            haySolvencia={alumnosSeleccionados.some(id => seleccion[id]?.selectedSolvencias.length)}
            hayProyecto={selectedProyectos.length > 0}
            alumnosSeleccionados={alumnosSeleccionados}
            datosAlumnos={datosAlumnos}
            seleccion={seleccion}
            requiereDivisas={requiereDivisas}
            hayAdelantos={hayAdelantos}
            todosDivisas={todosDivisas}
            lineas={lineas}
            setLineas={setLineas}
            bancos={bancos}
            actualizarLinea={actualizarLinea}
            tasa={tasa}
            tasaError={tasaError}
            ultimaActualizacion={ultimaActualizacion}
            refetchTasa={refetchTasa}
            deudaVES={deudaVES}
            maxForLine={maxForLine}
            metodoPagoIcons={metodoPagoIcons}
            retroActivo={retroActivo}
            setRetroActivo={setRetroActivo}
            fechaPagoRetro={fechaPagoRetro}
            setFechaPagoRetro={setFechaPagoRetro}
            tasaManual={tasaManual}
            setTasaManual={setTasaManual}
            motivoRetro={motivoRetro}
            setMotivoRetro={setMotivoRetro}
            comprobanteRetroactivo={comprobanteRetroactivo}
            setComprobanteRetroactivo={setComprobanteRetroactivo}
            tasaSugerida={tasaSugerida}
            tasaSugerenciaExacta={tasaSugerenciaExacta}
            tasaSugerenciaFechaReal={tasaSugerenciaFechaReal}
            tasaSugerenciaLoading={tasaSugerenciaLoading}
            metaBancoRevision={metaBancoRevision}
            comprobantePortalId={comprobanteId}
            conVisor={Boolean(prellenado.comprobanteId)}
        >
            <ResumenPago
                nombreAlumno={nombresSeleccionados}
                cedula={cedula}
                alumnosSeleccionados={alumnosSeleccionados}
                datosAlumnos={datosAlumnos}
                seleccion={seleccion}
                cuotasProyectoInversion={cuotasProyectoInversion}
                selectedProyectos={selectedProyectos}
                montosParcialesProyectos={montosParcialesProyectos}
                confirming={confirming}
                deudaVES={deudaVES}
                sobranteVES={sobranteVES}
                sobranteUSD={sobranteUSD}
                esExcedente={sobrante.esExcedente}
                hayEfectivo={sobrante.hayEfectivo}
                registrarComoExcedente={registrarComoExcedente}
                setRegistrarComoExcedente={setRegistrarComoExcedente}
                conVisor={Boolean(prellenado.comprobanteId)}
                pct={pct}
                saldoVES={saldoVES}
                totalGenUSD={totalGenUSD}
                totalGenVES={totalGenVES}
                loading={loading || loadingCotizacion}
                setConfirming={setConfirming}
                handleSubmit={handleSubmit}
            />
        </CobranzaStep2>
        {conflictoReferencia && (
            <div
                role="alert"
                className="max-w-4xl mx-auto mt-4 rounded-xl border border-amber-300 bg-amber-50 p-3 sm:p-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"
            >
                <div className="min-w-0 space-y-1">
                    <p className="text-sm font-semibold text-amber-900">
                        {conflictoReferencia.tipo_conflicto === 'pago_registrado'
                            ? 'Esta referencia ya corresponde a un cobro registrado'
                            : conflictoReferencia.tipo_conflicto === 'comprobante_portal'
                                ? 'Esta referencia ya está reservada por un reporte del portal'
                                : 'Esta referencia ya fue usada en otro flujo (Cantina)'}
                    </p>
                    <p className="text-xs text-amber-800">
                        Ref. {conflictoReferencia.referencia} · {conflictoReferencia.detalle}
                        {conflictoReferencia.factura_id ? ` · Recibo ${conflictoReferencia.factura_id}` : ''}
                    </p>
                </div>
                {conflictoReferencia.puede_vincular && comprobanteId && (
                    <button
                        type="button"
                        onClick={() => setModalVincularAbierto(true)}
                        className="inline-flex w-full min-h-[44px] items-center justify-center gap-2 rounded-xl px-4 text-sm font-semibold text-white shrink-0 sm:w-auto"
                        style={{ background: 'var(--pb)' }}
                    >
                        Vincular a pago existente
                    </button>
                )}
            </div>
        )}
        {modalVincularAbierto && comprobanteId && (
            <ModalVincularPago
                open
                onClose={() => setModalVincularAbierto(false)}
                comprobanteId={comprobanteId}
                comprobante={comprobantePortal}
                referenciaInicial={conflictoReferencia?.referencia || ''}
                pagoIdInicial={conflictoReferencia?.pago_id || null}
                onVinculado={async () => {
                    setConflictoReferencia(null);
                    setComprobanteManual(null);
                    if (prellenado.comprobanteId) {
                        const siguienteId = await buscarSiguientePendiente(prellenado.comprobanteId);
                        navigate(siguienteId ? `${RUTA_REVISION}/${siguienteId}` : RUTA_REVISION);
                    } else {
                        setStep(1);
                    }
                }}
            />
        )}
        </>
    );
};

export default Cobranza;
