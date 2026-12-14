import { useState, useCallback, useMemo, useRef } from 'react';
import { toast } from 'react-toastify';
import apiClient from '../api/apiClient';
import {
  TOLERANCIA_KEY, TOLERANCIA_DEFECTO, leerToleranciaSesion, guardarToleranciaSesion, msgError,
} from './useConciliacionSemiauto';
import {
  rangoFechas, filtrarPorFechas, fechaBancoAISO, ordenarPropuestas, filtrarPorEstado,
  contarPorEstado, efectivasDe, idsAlternables, esSeleccionable, faltaObservacion, seleccionInicial,
  propuestasAEnviar, construirItems, resumenConfirmacion, dividirEnLotes, agregarResultados,
  DIGITOS_MIN, DIGITOS_MAX,
} from '../utils/conciliacionMasiva';
import { useProcesarEnCaja } from './useProcesarEnCaja';

const DIGITOS_DEFECTO = 6;

/**
 * Lógica del modal "Conciliar todos": propone coincidencias entre el estado de
 * cuenta cargado y los pagos/comprobantes del sistema, y confirma en bloque.
 * `onConciliado` se llama tras confirmar para refrescar el lote abierto.
 */
export function useConciliacionMasiva({ banco, bancoNombre = '', transactions, fileName, onConciliado }) {
  const [open, setOpen] = useState(false);
  const [bancoReceptor, setBancoReceptor] = useState('');
  const [desde, setDesde] = useState('');
  const [hasta, setHasta] = useState('');
  const [digitos, setDigitos] = useState(DIGITOS_DEFECTO);
  const [toleranciaGlobal, setToleranciaGlobal] = useState(TOLERANCIA_DEFECTO);
  const [toleranciaInput, setToleranciaInput] = useState(
    () => leerToleranciaSesion() ?? String(TOLERANCIA_DEFECTO)
  );
  const [buscando, setBuscando] = useState(false);
  const [buscado, setBuscado] = useState(false);
  const [propuestas, setPropuestas] = useState([]);
  const [resumenApi, setResumenApi] = useState(null);
  const [sinOperacion, setSinOperacion] = useState([]);
  const [seleccion, setSeleccion] = useState({});
  const [elecciones, setElecciones] = useState({});
  const [observaciones, setObservaciones] = useState({});
  const [filtroEstado, setFiltroEstado] = useState('todas');
  const [confirmando, setConfirmando] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [erroresFila, setErroresFila] = useState({});
  const [ultimoResultado, setUltimoResultado] = useState(null);
  const [conciliadasDetalle, setConciliadasDetalle] = useState([]);
  const sesionEditada = useRef(leerToleranciaSesion() !== null);
  const reqId = useRef(0);

  const limpiarUltimoResultado = useCallback(() => setUltimoResultado(null), []);

  const fetchToleranciaGlobal = useCallback(async () => {
    try {
      const { data } = await apiClient.get('secretaria/configuracion/');
      const v = data?.tolerancia_conciliacion_ves;
      if (v !== undefined && v !== null && v !== '') {
        setToleranciaGlobal(Number(v));
        if (!sesionEditada.current) setToleranciaInput(String(v));
      }
    } catch (err) {
      toast.error(msgError(err, 'No se pudo cargar la tolerancia global de conciliación.'));
    }
  }, []);

  const limpiarResultados = useCallback(() => {
    reqId.current += 1;
    setBuscando(false);
    setBuscado(false);
    setPropuestas([]);
    setResumenApi(null);
    setSinOperacion([]);
    setSeleccion({});
    setElecciones({});
    setObservaciones({});
    setFiltroEstado('todas');
    setErroresFila({});
    setUltimoResultado(null);
    setConciliadasDetalle([]);
  }, []);

  const abrir = useCallback(() => {
    if (!banco) {
      toast.warning('Selecciona un banco primero.');
      return;
    }
    if (transactions.length === 0) {
      toast.warning('Primero carga un estado de cuenta.');
      return;
    }
    const rango = rangoFechas(transactions);
    setBancoReceptor(banco);
    setDesde(rango.desde);
    setHasta(rango.hasta);
    setDigitos(DIGITOS_DEFECTO);
    limpiarResultados();
    setConfirmando(false);
    setOpen(true);
    fetchToleranciaGlobal();
  }, [banco, transactions, limpiarResultados, fetchToleranciaGlobal]);

  const cerrar = useCallback(() => {
    if (enviando) return;
    setConfirmando(false);
    setOpen(false);
  }, [enviando]);

  const bancoActivo = bancoReceptor || banco;

  // Cualquier cambio de parámetros invalida la propuesta anterior.
  const cambiarBanco = useCallback((id) => { setBancoReceptor(id); limpiarResultados(); }, [limpiarResultados]);
  const cambiarDesde = useCallback((v) => { setDesde(v || ''); limpiarResultados(); }, [limpiarResultados]);
  const cambiarHasta = useCallback((v) => { setHasta(v || ''); limpiarResultados(); }, [limpiarResultados]);
  const cambiarDigitos = useCallback((v) => { setDigitos(Number(v)); limpiarResultados(); }, [limpiarResultados]);

  const cambiarTolerancia = useCallback((valor) => {
    setToleranciaInput(valor);
    sesionEditada.current = true;
    if (valor !== '' && !Number.isNaN(Number(valor))) guardarToleranciaSesion(valor);
    limpiarResultados();
  }, [limpiarResultados]);

  const restablecerTolerancia = useCallback(() => {
    sesionEditada.current = false;
    try { sessionStorage.removeItem(TOLERANCIA_KEY); } catch { /* sin storage */ }
    setToleranciaInput(String(toleranciaGlobal));
    limpiarResultados();
  }, [toleranciaGlobal, limpiarResultados]);

  const tolerancia = Math.abs(Number(toleranciaInput));
  const toleranciaValida = toleranciaInput !== '' && !Number.isNaN(tolerancia);
  const rangoInvalido = Boolean(desde && hasta && desde > hasta);
  const digitosValidos = Number.isInteger(digitos) && digitos >= DIGITOS_MIN && digitos <= DIGITOS_MAX;

  const transaccionesEnviar = useMemo(
    () => filtrarPorFechas(transactions, desde, hasta).filter(tx => tx.tipo !== 'egreso'),
    [transactions, desde, hasta]
  );

  const puedeBuscar = Boolean(
    bancoActivo && desde && hasta && !rangoInvalido && toleranciaValida && digitosValidos
    && transaccionesEnviar.length > 0 && !buscando && !enviando
  );

  const buscar = useCallback(async () => {
    if (!puedeBuscar) return;
    const id = ++reqId.current;
    setBuscando(true);
    setBuscado(false);
    setErroresFila({});
    setUltimoResultado(null);
    try {
      const { data } = await apiClient.post('cobranza/conciliacion/auto/propuestas/', {
        banco: bancoActivo,
        desde,
        hasta,
        tolerancia,
        digitos,
        transacciones: transaccionesEnviar.map((tx, idx) => ({
          referencia: tx.referencia,
          fecha: fechaBancoAISO(tx.fecha),
          monto: tx.monto,
          orden_origen: typeof tx._ordenOrigen === 'number' ? tx._ordenOrigen : idx,
        })),
      });
      if (id !== reqId.current) return;
      const lista = ordenarPropuestas(data?.propuestas || []);
      setPropuestas(lista);
      setResumenApi(data?.resumen || null);
      setSinOperacion(data?.sin_operacion || []);
      setSeleccion(seleccionInicial(lista));
      setElecciones({});
      setObservaciones({});
      setFiltroEstado('todas');
      setBuscado(true);
    } catch (err) {
      if (id !== reqId.current) return;
      toast.error(msgError(err, 'No se pudieron calcular las coincidencias.'));
    } finally {
      if (id === reqId.current) setBuscando(false);
    }
  }, [puedeBuscar, bancoActivo, desde, hasta, tolerancia, digitos, transaccionesEnviar]);

  // Propuestas con la candidata elegida resuelta (ambiguas), la diferencia
  // efectiva y los pagos conjuntos (una transferencia → varias operaciones).
  const efectivas = useMemo(
    () => efectivasDe(propuestas, elecciones, tolerancia),
    [propuestas, elecciones, tolerancia]
  );

  const visibles = useMemo(() => filtrarPorEstado(efectivas, filtroEstado), [efectivas, filtroEstado]);

  const resumen = useMemo(() => {
    const base = contarPorEstado(propuestas);
    return resumenApi ? { ...base, ...resumenApi, total: base.total } : base;
  }, [propuestas, resumenApi]);

  const puedeMarcar = useCallback(
    (e) => esSeleccionable(e) && !faltaObservacion(e, observaciones),
    [observaciones]
  );

  // Un pago conjunto propuesto por el servidor se marca o desmarca entero:
  // conciliar solo una parte dejaría la transferencia fuera de tolerancia.
  const alternarSeleccion = useCallback((idProp) => {
    const fila = efectivas.find(e => e.id === idProp);
    const ids = idsAlternables(fila || { id: idProp });
    setSeleccion(prev => {
      const marcar = !prev[idProp];
      const next = { ...prev };
      ids.forEach(id => { next[id] = marcar; });
      return next;
    });
  }, [efectivas]);

  const seleccionables = useMemo(() => visibles.filter(puedeMarcar), [visibles, puedeMarcar]);
  const todasMarcadas = seleccionables.length > 0 && seleccionables.every(e => seleccion[e.id]);

  const alternarTodas = useCallback(() => {
    setSeleccion(prev => {
      const marcar = !(seleccionables.length > 0 && seleccionables.every(e => prev[e.id]));
      const next = { ...prev };
      seleccionables.forEach(e => { next[e.id] = marcar; });
      return next;
    });
  }, [seleccionables]);

  const elegirCandidata = useCallback((idProp, clave) => {
    setElecciones(prev => ({ ...prev, [idProp]: clave }));
    // Al resolver la ambigüedad la fila queda marcada para conciliar.
    setSeleccion(prev => ({ ...prev, [idProp]: Boolean(clave) }));
  }, []);

  const cambiarObservacion = useCallback((idProp, texto) => {
    setObservaciones(prev => ({ ...prev, [idProp]: texto }));
  }, []);

  const enviables = useMemo(
    () => propuestasAEnviar(propuestas, { seleccion, elecciones, observaciones, tolerancia }),
    [propuestas, seleccion, elecciones, observaciones, tolerancia]
  );
  const resumenSeleccion = useMemo(() => resumenConfirmacion(enviables), [enviables]);

  const pedirConfirmacion = useCallback(() => {
    if (enviables.length > 0) setConfirmando(true);
  }, [enviables.length]);
  const cancelarConfirmacion = useCallback(() => { if (!enviando) setConfirmando(false); }, [enviando]);

  const confirmar = useCallback(async () => {
    if (enviables.length === 0 || enviando) return;
    const items = construirItems(enviables, observaciones);
    const lotes = dividirEnLotes(items);
    const tamanos = lotes.map(l => l.length);
    setEnviando(true);
    const respuestas = [];
    const fallosDeLote = [];
    for (let n = 0; n < lotes.length; n += 1) {
      try {
        const { data } = await apiClient.post('cobranza/conciliacion/auto/confirmar/', {
          banco: bancoActivo,
          tolerancia,
          archivo: fileName || '',
          items: lotes[n],
        });
        respuestas.push(data);
      } catch (err) {
        // Todo el lote falló (red, permisos, validación global): sus filas quedan pendientes.
        const mensaje = msgError(err, 'No se pudo enviar el lote.');
        respuestas.push({ conciliadas: [], errores: lotes[n].map((_, i) => ({ indice: i, error: mensaje })) });
        fallosDeLote.push(mensaje);
      }
    }
    const { conciliadas, errores, lote } = agregarResultados(respuestas, tamanos);
    const idsConciliados = new Set(conciliadas.map(c => enviables[c.indice]?.id));
    const nuevosErrores = {};
    const erroresDetallados = [];
    errores.forEach(e => {
      const fila = enviables[e.indice];
      if (fila) nuevosErrores[fila.id] = e.error;
      erroresDetallados.push({
        indice: e.indice,
        id: fila?.id ?? `err-${e.indice}`,
        referencia: fila?.transaccionEfectiva?.referencia || fila?.referencia_sistema || '',
        representante: fila?.representante || '',
        error: e.error,
      });
    });

    const toleranciaAplicada =
      respuestas.find(r => r?.tolerancia_aplicada_ves !== undefined)?.tolerancia_aplicada_ves ?? tolerancia;

    const filasConciliadas = conciliadas.map((c) => {
      const fila = enviables[c.indice] || {};
      const conc = c.conciliacion || {};
      const tx = fila.transaccionEfectiva || conc.transaccion || null;
      const ordenOrigen = tx?.orden_origen ?? tx?._ordenOrigen ?? conc.orden_origen ?? fila.orden_origen;
      const detalle = conc.detalle_concepto ?? fila.detalle_concepto ?? null;
      return {
        id: fila.id || conc.operacion_uuid || `conc-${c.conciliacion_id ?? c.indice}`,
        indice: c.indice,
        conciliacion_id: c.conciliacion_id ?? conc.id ?? null,
        operacion_uuid: conc.operacion_uuid ?? fila.operacion_uuid ?? null,
        representante: conc.representante ?? fila.representante ?? '',
        alumnos: conc.alumnos ?? fila.alumnos ?? [],
        referencia_sistema: conc.referencia_sistema ?? fila.referencia_sistema ?? '',
        fecha_sistema: conc.fecha_sistema ?? fila.fecha ?? '',
        transaccion: tx,
        orden_origen: ordenOrigen,
        detalle_concepto: detalle,
        concepto_resumen: conc.concepto_resumen ?? detalle?.concepto_resumen ?? fila.concepto_resumen ?? '',
        periodo_resumen: conc.periodo_resumen ?? detalle?.periodo_resumen ?? fila.periodo_resumen ?? '',
        periodos: conc.periodos ?? detalle?.periodos ?? fila.periodos ?? [],
        confianza_concepto: conc.confianza_concepto ?? detalle?.confianza_concepto ?? fila.confianza_concepto ?? null,
        requiere_revision: conc.requiere_revision ?? detalle?.requiere_revision ?? fila.requiere_revision ?? false,
        advertencias: c.advertencias ?? conc.advertencias ?? detalle?.advertencias ?? fila.advertencias ?? [],
        evidencias_match: fila.evidencias_match || [],
        evidencias_concepto: conc.evidencias_concepto ?? detalle?.evidencias_concepto ?? fila.evidencias_concepto ?? [],
        estado_match: fila.estado_match || (fila.fueraEfectiva ? 'fuera_tolerancia' : fila.estado || 'exacta'),
        monto_banco_ves: conc.monto_banco_ves ?? tx?.monto ?? null,
        monto_sistema_ves: conc.monto_sistema_ves ?? fila.montoConjunto ?? fila.monto_sistema_ves ?? null,
        monto_operacion_ves: conc.monto_operacion_ves ?? fila.monto_sistema_ves ?? null,
        diferencia_ves: conc.diferencia_ves ?? fila.difEfectiva ?? 0,
        tolerancia_aplicada_ves: conc.tolerancia_aplicada_ves ?? toleranciaAplicada,
        fuera_tolerancia: conc.fuera_tolerancia ?? Boolean(fila.fueraEfectiva),
        observacion: conc.observacion ?? String(observaciones[fila.id] || '').trim(),
        lote_id: conc.lote_id ?? lote?.id ?? null,
        conciliacion: conc,
        propuesta: fila,
      };
    });

    setPropuestas(prev => prev.filter(p => !idsConciliados.has(p.id)));
    setSeleccion(prev => {
      const next = { ...prev };
      enviables.forEach(e => { delete next[e.id]; });
      return next;
    });
    setErroresFila(nuevosErrores);
    setConciliadasDetalle(prev => [...prev, ...filasConciliadas]);
    setUltimoResultado({
      origen: 'masiva',
      fecha: new Date().toISOString(),
      bancoId: bancoActivo,
      bancoNombre,
      tolerancia: toleranciaAplicada,
      digitos,
      lote,
      conciliadas: filasConciliadas,
      errores: erroresDetallados,
      conciliadasCount: filasConciliadas.length,
      erroresCount: erroresDetallados.length,
      totalFilasExportables: transactions.length,
    });
    setConfirmando(false);
    setEnviando(false);
    if (onConciliado) onConciliado(lote);

    if (errores.length === 0) {
      toast.success(`${conciliadas.length} ${conciliadas.length === 1 ? 'operación conciliada' : 'operaciones conciliadas'}.`);
    } else if (conciliadas.length === 0) {
      toast.error(`No se concilió ninguna operación: ${errores.length} con error.`);
    } else {
      toast.warning(`${conciliadas.length} conciliadas, ${errores.length} con error. Revisa las filas marcadas.`);
    }
  }, [enviables, enviando, observaciones, bancoActivo, bancoNombre, tolerancia, digitos, fileName, transactions.length, onConciliado]);

  // Sugerencia `requiere_caja`: abre la caja con el comprobante y su línea.
  const irACaja = useProcesarEnCaja({ banco, transactions, fileName });
  const procesarEnCaja = useCallback(
    (e) => irACaja(e, e.transaccionEfectiva, bancoActivo),
    [irACaja, bancoActivo],
  );

  return {
    open, abrir, cerrar, procesarEnCaja,
    bancoActivo, cambiarBanco,
    desde, hasta, cambiarDesde, cambiarHasta, rangoInvalido,
    digitos, cambiarDigitos, digitosValidos,
    toleranciaInput, cambiarTolerancia, restablecerTolerancia, toleranciaGlobal, toleranciaValida, tolerancia,
    transaccionesEnviar,
    puedeBuscar, buscar, buscando, buscado,
    propuestas, efectivas, visibles, resumen, sinOperacion,
    filtroEstado, setFiltroEstado,
    seleccion, alternarSeleccion, alternarTodas, todasMarcadas, puedeMarcar,
    elecciones, elegirCandidata,
    observaciones, cambiarObservacion,
    enviables, resumenSeleccion,
    confirmando, pedirConfirmacion, cancelarConfirmacion, confirmar, enviando,
    erroresFila,
    ultimoResultado: transactions.length === 0 ? null : ultimoResultado,
    conciliadasDetalle: transactions.length === 0 ? [] : conciliadasDetalle,
    limpiarUltimoResultado,
  };
}
