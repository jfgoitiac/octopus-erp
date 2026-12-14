import * as XLSX from 'xlsx';
import jsPDF from 'jspdf';
import autoTable from 'jspdf-autotable';
import { format, isValid, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';

export const COLUMNAS_LIBRO_BANCO = [
  'FECHA BANCO',
  'BANCO',
  'REFERENCIA BANCARIA',
  'PAGADOR',
  'ESTUDIANTE(S)',
  'CONCEPTO DETALLADO',
  'PERÍODO',
  'REFERENCIA SISTEMA',
  'FECHA SISTEMA',
  'MONTO BANCO BS.',
  'MONTO OPERACIÓN BS.',
  'DIFERENCIA BS.',
  'ESTADO',
  'CONFIANZA CONCEPTO',
  'EVIDENCIAS DEL MATCH',
  'OBSERVACIÓN',
  'OPERACIÓN UUID',
  'LOTE',
];

const ETIQUETAS_ESTADO = {
  exacta: 'EXACTA',
  dentro_tolerancia: 'DENTRO DE TOLERANCIA',
  fuera_tolerancia: 'FUERA DE TOLERANCIA',
  conciliada: 'CONCILIADA',
  ambigua: 'AMBIGUA / REVISIÓN REQUERIDA',
  requiere_caja: 'PENDIENTE DE PROCESAR EN CAJA',
  sin_operacion: 'SIN OPERACIÓN EN SISTEMA',
  sin_banco: 'SIN COINCIDENCIA BANCARIA',
  sin_conciliar: 'SIN CONCILIAR',
};

const ETIQUETAS_CONFIANZA = {
  alta: 'ALTA',
  media: 'MEDIA',
  baja: 'BAJA',
};

const ORDEN_ESTADOS_RESUMEN = [
  'exacta',
  'dentro_tolerancia',
  'fuera_tolerancia',
  'conciliada',
  'ambigua',
  'requiere_caja',
  'sin_operacion',
  'sin_banco',
  'sin_conciliar',
];

const redondear = (valor) => Math.round(valor * 100) / 100;

const esNumeroFinito = (valor) => {
  if (valor === null || valor === undefined || valor === '') return false;
  const n = Number(valor);
  return Number.isFinite(n);
};

const numeroOPorDefecto = (valor) => (esNumeroFinito(valor) ? redondear(Number(valor)) : '');

const formatearMontoBs = (valor) => {
  if (!esNumeroFinito(valor)) return '—';
  return Number(valor).toLocaleString('es-VE', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
};

const normalizarFechaISO = (fecha) => {
  if (!fecha) return '';
  const texto = String(fecha).trim();
  const m = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(texto);
  if (m) return `${m[3]}-${m[2]}-${m[1]}`;
  if (/^\d{4}-\d{2}-\d{2}/.test(texto)) return texto.slice(0, 10);
  return texto;
};

const preservarTexto = (valor) => {
  if (valor === null || valor === undefined) return '';
  return String(valor).trim();
};

/**
 * Convierte un valor de texto a MAYÚSCULAS usando la configuración regional es-VE.
 */
export function aMayusculasSegura(valor) {
  if (valor === null || valor === undefined) return '';
  return String(valor).toLocaleUpperCase('es-VE');
}

/**
 * Neutraliza posible inyección de fórmulas en celdas de texto de hojas de cálculo.
 * Si el texto comienza (o comienza tras espacios iniciales) con =, +, -, @, \t o \r,
 * prefija una comilla simple ('). No debe aplicarse a celdas numéricas.
 */
export function sanitizarCeldaTexto(valor) {
  if (valor === null || valor === undefined) return '';
  const texto = String(valor);
  if (!texto) return '';
  const peligroso = /^[\t\r=+\-@]/.test(texto) || /^[=+\-@]/.test(texto.trimStart());
  return peligroso ? `'${texto}` : texto;
}

const normalizarSegmentoArchivo = (valor, respaldo) => {
  const base = String(valor || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');
  return base || respaldo;
};

const formatearTimestampArchivo = (fechaGeneracion) => {
  let fecha = new Date();
  if (fechaGeneracion instanceof Date && isValid(fechaGeneracion)) {
    fecha = fechaGeneracion;
  } else if (typeof fechaGeneracion === 'string' && fechaGeneracion.trim()) {
    const parsed = parseISO(fechaGeneracion);
    if (isValid(parsed)) {
      fecha = parsed;
    } else {
      const d = new Date(fechaGeneracion);
      if (isValid(d)) fecha = d;
    }
  }
  return format(fecha, 'yyyyMMdd_HHmmss');
};

const formatearFechaLegible = (fechaGeneracion) => {
  let fecha = new Date();
  if (fechaGeneracion instanceof Date && isValid(fechaGeneracion)) {
    fecha = fechaGeneracion;
  } else if (typeof fechaGeneracion === 'string' && fechaGeneracion.trim()) {
    const parsed = parseISO(fechaGeneracion);
    if (isValid(parsed)) {
      fecha = parsed;
    } else {
      const d = new Date(fechaGeneracion);
      if (isValid(d)) fecha = d;
    }
  }
  return format(fecha, 'dd/MM/yyyy HH:mm', { locale: es });
};

/**
 * Genera un nombre de archivo seguro y estandarizado para el Libro de Banco:
 * `libro_banco_<colegio>_<banco>_<desde>_<hasta>_<timestamp>.<extension>`
 */
export function nombreArchivoLibroBanco({
  colegio,
  banco,
  desde,
  hasta,
  fechaGeneracion,
  extension = 'xlsx',
} = {}) {
  const segColegio = normalizarSegmentoArchivo(colegio, 'institucion');
  const segBanco = normalizarSegmentoArchivo(banco, 'banco');
  const segDesde = normalizarSegmentoArchivo(desde, 'inicio');
  const segHasta = normalizarSegmentoArchivo(hasta, 'fin');
  const segTimestamp = formatearTimestampArchivo(fechaGeneracion);
  const ext = normalizarSegmentoArchivo(String(extension || 'xlsx').replace(/^\.+/, ''), 'xlsx');
  return `libro_banco_${segColegio}_${segBanco}_${segDesde}_${segHasta}_${segTimestamp}.${ext}`;
}

const claveTxExacta = (tx) => {
  if (!tx) return '';
  const ref = preservarTexto(tx.referencia ?? tx.referencia_banco ?? tx.ref);
  const fecha = normalizarFechaISO(tx.fecha ?? tx.fecha_banco);
  const monto = esNumeroFinito(tx.monto ?? tx.monto_banco ?? tx.monto_banco_ves)
    ? Number(tx.monto ?? tx.monto_banco ?? tx.monto_banco_ves).toFixed(2)
    : '';
  if (!ref && !fecha && !monto) return '';
  return `${ref}|${fecha}|${monto}`;
};

const claveTxRefMonto = (tx) => {
  if (!tx) return '';
  const ref = preservarTexto(tx.referencia ?? tx.referencia_banco ?? tx.ref);
  const monto = esNumeroFinito(tx.monto ?? tx.monto_banco ?? tx.monto_banco_ves)
    ? Number(tx.monto ?? tx.monto_banco ?? tx.monto_banco_ves).toFixed(2)
    : '';
  if (!ref || !monto) return '';
  return `${ref}|${monto}`;
};

const extraerEstudiantes = (item) => {
  const fuente = item?.estudiantes ?? item?.alumnos ?? item?.estudiante ?? item?.alumno;
  if (!fuente) return '';
  if (typeof fuente === 'string') return fuente.trim();
  if (Array.isArray(fuente)) {
    return fuente
      .map((e) => {
        if (!e) return '';
        if (typeof e === 'string') return e.trim();
        return String(
          e.nombre_completo
          || [e.nombre, e.apellido].filter(Boolean).join(' ')
          || e.nombres
          || e.nombre
          || ''
        ).trim();
      })
      .filter(Boolean)
      .join(', ');
  }
  if (typeof fuente === 'object') {
    return String(
      fuente.nombre_completo
      || [fuente.nombre, fuente.apellido].filter(Boolean).join(' ')
      || fuente.nombre
      || ''
    ).trim();
  }
  return '';
};

const extraerConcepto = (item, tieneOperacion) => {
  const detalle = item?.detalle_concepto || item?.detalleConcepto || item?.detalle || null;
  const lista = [];
  if (Array.isArray(detalle?.conceptos) && detalle.conceptos.length > 0) {
    for (const c of detalle.conceptos) {
      if (!c) continue;
      if (typeof c === 'string') {
        if (c.trim()) lista.push(c.trim());
      } else if (typeof c === 'object') {
        const base = preservarTexto(c.concepto || c.descripcion || c.nombre || c.titulo || '');
        const per = preservarTexto(c.periodo || '');
        const incluyePer = per && base.toLocaleLowerCase('es-VE').includes(per.toLocaleLowerCase('es-VE'));
        const texto = [base, per && !incluyePer ? `(${per})` : ''].filter(Boolean).join(' ').trim();
        if (texto) lista.push(texto);
      }
    }
  }
  if (lista.length > 0) return { texto: lista.join(' · '), noIdentificado: false };

  const resumen = preservarTexto(
    item?.concepto_detallado
    || item?.conceptoDetallado
    || item?.concepto_resumen
    || item?.conceptoResumen
    || detalle?.concepto_resumen
    || detalle?.resumen
    || item?.concepto
    || item?.descripcion_concepto
  );
  if (resumen) return { texto: resumen, noIdentificado: false };

  if (tieneOperacion) {
    return { texto: 'CONCEPTO NO IDENTIFICADO', noIdentificado: true };
  }
  return { texto: '', noIdentificado: false };
};

const extraerPeriodo = (item, tieneOperacion) => {
  const detalle = item?.detalle_concepto || item?.detalleConcepto || item?.detalle || null;
  const candidatos = item?.periodos ?? detalle?.periodos ?? item?.periodo ?? detalle?.periodo;
  let lista = [];
  if (Array.isArray(candidatos)) {
    lista = candidatos
      .map((p) => (typeof p === 'object' && p ? (p.nombre || p.periodo || p.etiqueta || '') : String(p || '')))
      .map((s) => s.trim())
      .filter(Boolean);
  } else if (typeof candidatos === 'string' && candidatos.trim()) {
    lista = [candidatos.trim()];
  }

  if (lista.length > 0) {
    return { texto: lista.join(', '), noIdentificado: false };
  }
  if (detalle?.periodo_no_identificado || item?.periodo_no_identificado || tieneOperacion) {
    return { texto: 'PERÍODO NO IDENTIFICADO', noIdentificado: true };
  }
  return { texto: '', noIdentificado: false };
};

const normalizarEstadoInterno = (estado) => {
  const limpio = String(estado || '').trim().toLowerCase();
  if (limpio in ETIQUETAS_ESTADO) return limpio;
  if (limpio === 'conciliado') return 'conciliada';
  if (limpio === 'exacto') return 'exacta';
  if (limpio === 'pendiente_caja') return 'requiere_caja';
  if (limpio === 'sin_match' || limpio === 'sin_coincidencia') return 'sin_operacion';
  return limpio || 'sin_conciliar';
};

const normalizarConfianza = (valor) => {
  const limpio = String(valor || '').trim().toLowerCase();
  if (limpio in ETIQUETAS_CONFIANZA) return limpio;
  return '';
};

const construirEvidencias = (item, tolerancia, digitos) => {
  const partes = [];
  const detalle = item?.detalle_concepto || item?.detalleConcepto || item?.detalle || null;
  const listas = [
    item?.evidencias_match,
    item?.evidenciasMatch,
    item?.evidencias,
    item?.evidencias_concepto,
    item?.evidenciasConcepto,
    detalle?.evidencias,
  ];
  for (const lista of listas) {
    if (Array.isArray(lista)) {
      for (const ev of lista) {
        const t = preservarTexto(typeof ev === 'object' && ev ? (ev.descripcion || ev.texto || ev.detalle || ev.tipo) : ev);
        if (t) partes.push(t);
      }
    } else if (typeof lista === 'string' && lista.trim()) {
      partes.push(lista.trim());
    }
  }
  if (esNumeroFinito(tolerancia)) {
    partes.push(`TOLERANCIA: ${Number(tolerancia).toFixed(2)} BS.`);
  }
  if (esNumeroFinito(digitos)) {
    partes.push(`DÍGITOS: ${Number(digitos)}`);
  }
  return [...new Set(partes.map((p) => aMayusculasSegura(p)))].join(' · ');
};

const construirObservacion = (item, tx, observaciones = {}) => {
  const partes = [];
  const obsMapa = item?.id !== undefined && item?.id !== null ? observaciones[item.id] : '';
  const obsPropia = item?.observacion ?? item?.observaciones ?? obsMapa;
  if (preservarTexto(obsPropia)) partes.push(preservarTexto(obsPropia));

  const detalle = item?.detalle_concepto || item?.detalleConcepto || item?.detalle || null;
  const advertencias = [
    ...(Array.isArray(item?.advertencias) ? item.advertencias : []),
    ...(Array.isArray(detalle?.advertencias) ? detalle.advertencias : []),
  ];
  for (const adv of advertencias) {
    const t = preservarTexto(adv);
    if (t) partes.push(t);
  }

  if (item?.requiere_revision || item?.requiereRevision || detalle?.requiere_revision) {
    partes.push('REQUIERE REVISIÓN');
  }
  if (item?.conjuntoIds && item.conjuntoIds.length > 1) {
    partes.push(`PAGO CONJUNTO (${item.conjuntoIds.length} OPERACIONES)`);
  } else if (item?.grupo?.operaciones > 1) {
    partes.push(`PAGO CONJUNTO (${item.grupo.operaciones} OPERACIONES)`);
  }
  if (!item && tx?.descripcion && preservarTexto(tx.descripcion)) {
    partes.push(preservarTexto(tx.descripcion));
  }

  return [...new Set(partes.map((p) => aMayusculasSegura(p)))].join(' · ');
};

const resolverTransaccionDeOperacion = (op, elecciones = {}) => {
  if (op?.transaccionEfectiva) return op.transaccionEfectiva;
  if (op?.estado === 'ambigua' && Array.isArray(op.candidatas) && op.id !== undefined && elecciones[op.id]) {
    const claveElegida = elecciones[op.id];
    const encontrada = op.candidatas.find((c) => `${c.referencia}|${c.fecha}|${c.monto}` === claveElegida);
    if (encontrada) return encontrada;
  }
  if (op?.transaccion) return op.transaccion;
  if (op?.referencia_banco || op?.fecha_banco || esNumeroFinito(op?.monto_banco) || esNumeroFinito(op?.monto_banco_ves)) {
    return {
      referencia: op.referencia_banco || op.referencia || '',
      fecha: op.fecha_banco || '',
      monto: op.monto_banco ?? op.monto_banco_ves,
      banco: op.banco || op.banco_nombre || '',
      pagador: op.pagador || '',
      _ordenOrigen: op._ordenOrigen,
    };
  }
  return null;
};

const fusionarOperaciones = (propuestas = [], conciliadas = []) => {
  const porUuid = new Map();
  const resultado = [];

  for (const p of propuestas) {
    const copia = { ...p };
    if (copia.operacion_uuid) {
      porUuid.set(String(copia.operacion_uuid), copia);
    }
    resultado.push(copia);
  }

  for (const c of conciliadas) {
    const uuid = c?.operacion_uuid ? String(c.operacion_uuid) : '';
    if (uuid && porUuid.has(uuid)) {
      const existente = porUuid.get(uuid);
      Object.assign(existente, {
        ...c,
        estado: c.estado || 'conciliada',
        transaccion: c.transaccion || existente.transaccion,
        transaccionEfectiva: c.transaccionEfectiva || existente.transaccionEfectiva,
        detalle_concepto: c.detalle_concepto || existente.detalle_concepto,
        evidencias_match: c.evidencias_match || existente.evidencias_match,
        confianza_concepto: c.confianza_concepto || c.confianza || existente.confianza_concepto || existente.confianza,
        lote: c.lote || existente.lote,
      });
    } else {
      resultado.push({
        ...c,
        estado: c?.estado || 'conciliada',
      });
    }
  }

  return resultado;
};

/**
 * Construye las filas normalizadas del Libro de Banco conservando el orden exacto
 * del estado de cuenta original, incluyendo todas las filas (conciliadas, propuestas,
 * sin operación, sin banco, ambiguas, revisión requerida o sin conciliar).
 */
export function construirFilasLibroBanco({
  transactions = [],
  propuestas = [],
  conciliadas = [],
  observaciones = {},
  elecciones = {},
  bancoNombre = '',
  tolerancia = null,
  digitos = null,
  lote = '',
  filtroEstado = 'todas',
} = {}) {
  const operaciones = fusionarOperaciones(propuestas, conciliadas);
  const hayConciliacion = operaciones.length > 0;

  // 1. Preparar transacciones bancarias en su orden original exacto.
  const txsOrdenadas = transactions
    .map((tx, idx) => ({
      tx,
      orden: esNumeroFinito(tx?._ordenOrigen) ? Number(tx._ordenOrigen) : idx,
      idxOriginal: idx,
    }))
    .sort((a, b) => (a.orden !== b.orden ? a.orden - b.orden : a.idxOriginal - b.idxOriginal));

  const gruposPorTx = new Map();
  const indicePorOrden = new Map();
  const indicePorClaveExacta = new Map();
  const indicePorRefMonto = new Map();

  txsOrdenadas.forEach((entry, pos) => {
    gruposPorTx.set(pos, []);
    if (esNumeroFinito(entry.tx?._ordenOrigen)) {
      indicePorOrden.set(Number(entry.tx._ordenOrigen), pos);
    }
    const cExacta = claveTxExacta(entry.tx);
    if (cExacta && !indicePorClaveExacta.has(cExacta)) {
      indicePorClaveExacta.set(cExacta, pos);
    }
    const cRefMonto = claveTxRefMonto(entry.tx);
    if (cRefMonto && !indicePorRefMonto.has(cRefMonto)) {
      indicePorRefMonto.set(cRefMonto, pos);
    }
  });

  // 2. Vincular operaciones con su transacción bancaria original (sin reordenar el banco).
  const operacionesSinTxEnLista = [];
  for (const op of operaciones) {
    const txOp = resolverTransaccionDeOperacion(op, elecciones);
    let posTx = -1;

    if (txOp && txsOrdenadas.length > 0) {
      if (esNumeroFinito(txOp._ordenOrigen) && indicePorOrden.has(Number(txOp._ordenOrigen))) {
        posTx = indicePorOrden.get(Number(txOp._ordenOrigen));
      } else if (esNumeroFinito(op._ordenOrigen) && indicePorOrden.has(Number(op._ordenOrigen))) {
        posTx = indicePorOrden.get(Number(op._ordenOrigen));
      } else {
        const cExacta = claveTxExacta(txOp);
        if (cExacta && indicePorClaveExacta.has(cExacta)) {
          posTx = indicePorClaveExacta.get(cExacta);
        } else {
          const cRefMonto = claveTxRefMonto(txOp);
          if (cRefMonto && indicePorRefMonto.has(cRefMonto)) {
            posTx = indicePorRefMonto.get(cRefMonto);
          }
        }
      }
    }

    if (posTx >= 0) {
      gruposPorTx.get(posTx).push({ op, txOp });
    } else {
      operacionesSinTxEnLista.push({ op, txOp });
    }
  }

  const construirFila = ({ tx, op, ordenOrigen, txClaveUnica }) => {
    const tieneOperacion = Boolean(op);
    const estadoInterno = tieneOperacion
      ? normalizarEstadoInterno(
        op.estado === 'ambigua' && op.transaccionEfectiva
          ? (op.fueraEfectiva ? 'fuera_tolerancia' : 'dentro_tolerancia')
          : op.estado
      )
      : (hayConciliacion ? 'sin_operacion' : 'sin_conciliar');

    const fechaBanco = preservarTexto(tx?.fecha ?? tx?.fecha_banco ?? '');
    const bancoTexto = aMayusculasSegura(
      preservarTexto(tx?.banco || op?.banco || op?.banco_nombre || bancoNombre || '')
    );
    const referenciaBancaria = preservarTexto(tx?.referencia ?? tx?.referencia_banco ?? '');
    const pagador = aMayusculasSegura(
      preservarTexto(
        op?.representante
        || op?.representante_nombre
        || op?.pagador
        || tx?.pagador
        || ''
      )
    );
    const estudiantes = aMayusculasSegura(extraerEstudiantes(op));
    const conceptoInfo = extraerConcepto(op, tieneOperacion);
    const periodoInfo = extraerPeriodo(op, tieneOperacion);
    const referenciaSistema = preservarTexto(op?.referencia_sistema ?? op?.referenciaSistema ?? '');
    const fechaSistema = preservarTexto(op?.fecha ?? op?.fecha_sistema ?? op?.fechaSistema ?? '');

    const montoBanco = numeroOPorDefecto(tx?.monto ?? tx?.monto_banco ?? tx?.monto_banco_ves);
    const montoOperacion = tieneOperacion
      ? numeroOPorDefecto(op?.monto_sistema_ves ?? op?.monto_operacion_ves ?? op?.monto_sistema ?? op?.monto_ves)
      : '';

    let diferencia = '';
    if (tieneOperacion && esNumeroFinito(op?.difEfectiva)) {
      diferencia = redondear(Number(op.difEfectiva));
    } else if (tieneOperacion && esNumeroFinito(op?.diferencia_ves ?? op?.diferencia)) {
      diferencia = redondear(Number(op.diferencia_ves ?? op.diferencia));
    } else if (typeof montoBanco === 'number' && typeof montoOperacion === 'number') {
      diferencia = redondear(montoBanco - montoOperacion);
    }

    const confianzaInterna = tieneOperacion
      ? normalizarConfianza(
        op?.confianza_concepto
        || op?.confianzaConcepto
        || op?.confianza
        || op?.detalle_concepto?.confianza
        || op?.detalle?.confianza
      )
      : '';

    const estadoLabel = ETIQUETAS_ESTADO[estadoInterno] || aMayusculasSegura(estadoInterno);
    const confianzaLabel = confianzaInterna ? ETIQUETAS_CONFIANZA[confianzaInterna] : '';
    const evidenciasMatch = construirEvidencias(op, tolerancia, digitos);
    const observacion = construirObservacion(op, tx, observaciones);
    const operacionUuid = preservarTexto(op?.operacion_uuid ?? op?.operacionUuid ?? '');
    const loteBruto = op?.lote_id ?? op?.lote ?? op?.conciliacion?.lote_id ?? lote ?? '';
    const loteFila = loteBruto && typeof loteBruto === 'object'
      ? preservarTexto(loteBruto.id ?? loteBruto.lote_id ?? '')
      : preservarTexto(loteBruto);

    const requiereRevision = Boolean(
      op?.requiere_revision
      || op?.requiereRevision
      || op?.detalle_concepto?.requiere_revision
      || estadoInterno === 'ambigua'
      || estadoInterno === 'fuera_tolerancia'
      || estadoInterno === 'requiere_caja'
      || confianzaInterna === 'baja'
      || conceptoInfo.noIdentificado
      || periodoInfo.noIdentificado
    );

    return {
      // Campos de visualización / exportación (18 columnas)
      fechaBanco,
      banco: bancoTexto,
      referenciaBancaria,
      pagador,
      estudiantes,
      conceptoDetallado: aMayusculasSegura(conceptoInfo.texto),
      periodo: aMayusculasSegura(periodoInfo.texto),
      referenciaSistema,
      fechaSistema,
      montoBanco,
      montoOperacion,
      diferencia,
      estado: estadoLabel,
      confianzaConcepto: confianzaLabel,
      evidenciasMatch,
      observacion,
      operacionUuid,
      lote: loteFila,
      // Metadatos internos (no se exportan como columnas)
      _estadoInterno: estadoInterno,
      _confianzaInterna: confianzaInterna,
      _ordenOrigen: ordenOrigen,
      _txClaveUnica: txClaveUnica,
      _conceptoNoIdentificado: conceptoInfo.noIdentificado,
      _periodoNoIdentificado: periodoInfo.noIdentificado,
      _requiereRevision: requiereRevision,
    };
  };

  // 3. Emitir todas las filas bancarias en el orden original exacto del estado de cuenta.
  const filas = [];
  txsOrdenadas.forEach((entry, pos) => {
    const vinculadas = gruposPorTx.get(pos) || [];
    const txClaveUnica = `tx:${pos}`;
    if (vinculadas.length === 0) {
      filas.push(construirFila({
        tx: entry.tx,
        op: null,
        ordenOrigen: entry.orden,
        txClaveUnica,
      }));
    } else {
      vinculadas.forEach(({ op }) => {
        filas.push(construirFila({
          tx: entry.tx,
          op,
          ordenOrigen: entry.orden,
          txClaveUnica,
        }));
      });
    }
  });

  // 4. Emitir operaciones sin transacción en el array `transactions` después de las bancarias,
  // conservando su orden relativo. Si tienen transacción propia (p. ej. exportando solo conciliadas),
  // agrupar clave única por transacción para no duplicar totales en pagos conjuntos.
  operacionesSinTxEnLista.forEach(({ op, txOp }, idx) => {
    const clavePropia = txOp ? claveTxExacta(txOp) : '';
    filas.push(construirFila({
      tx: txOp,
      op,
      ordenOrigen: txsOrdenadas.length + idx,
      txClaveUnica: clavePropia ? `op-tx:${clavePropia}` : null,
    }));
  });

  if (filtroEstado && filtroEstado !== 'todas') {
    const filtroNorm = normalizarEstadoInterno(filtroEstado);
    return filas.filter((f) => f._estadoInterno === filtroNorm);
  }

  return filas;
}

/**
 * Calcula el resumen consolidado del Libro de Banco.
 * Suma cada transacción bancaria única UNA sola vez para no duplicar pagos conjuntos.
 */
export function construirResumenLibroBanco({
  filas = [],
  institucion = {},
  bancoNombre = '',
  desde = '',
  hasta = '',
  fechaGeneracion = new Date(),
  archivoOrigen = '',
  tolerancia = null,
  digitos = null,
} = {}) {
  const conteosPorEstado = Object.fromEntries(ORDEN_ESTADOS_RESUMEN.map((e) => [e, 0]));
  const conteosPorConfianza = { alta: 0, media: 0, baja: 0 };

  const txsSumadas = new Set();
  let totalBancario = 0;
  let totalSistema = 0;
  let conceptosNoIdentificados = 0;
  let periodosNoIdentificados = 0;
  let filasRequierenRevision = 0;
  const detallesRevision = [];

  for (const fila of filas) {
    const est = fila._estadoInterno;
    if (est in conteosPorEstado) {
      conteosPorEstado[est] += 1;
    } else {
      conteosPorEstado[est] = (conteosPorEstado[est] || 0) + 1;
    }

    if (fila._confianzaInterna && fila._confianzaInterna in conteosPorConfianza) {
      conteosPorConfianza[fila._confianzaInterna] += 1;
    }

    if (typeof fila.montoBanco === 'number') {
      const clave = fila._txClaveUnica;
      if (!clave || !txsSumadas.has(clave)) {
        if (clave) txsSumadas.add(clave);
        totalBancario = redondear(totalBancario + fila.montoBanco);
      }
    }

    if (typeof fila.montoOperacion === 'number') {
      totalSistema = redondear(totalSistema + fila.montoOperacion);
    }

    if (fila._conceptoNoIdentificado) conceptosNoIdentificados += 1;
    if (fila._periodoNoIdentificado) periodosNoIdentificados += 1;
    if (fila._requiereRevision) {
      filasRequierenRevision += 1;
      const motivo = [
        fila.estado,
        fila._conceptoNoIdentificado ? 'CONCEPTO NO IDENTIFICADO' : '',
        fila._periodoNoIdentificado ? 'PERÍODO NO IDENTIFICADO' : '',
        fila._confianzaInterna === 'baja' ? 'CONFIANZA BAJA' : '',
      ].filter(Boolean).join(' · ');
      detallesRevision.push({
        referencia: fila.referenciaBancaria || fila.referenciaSistema || '—',
        pagador: fila.pagador || '—',
        estado: fila.estado,
        motivo: aMayusculasSegura(motivo),
      });
    }
  }

  const diferenciaTotal = redondear(totalBancario - totalSistema);

  return {
    institucion: {
      nombre: aMayusculasSegura(institucion?.nombre || 'INSTITUCIÓN EDUCATIVA'),
      rif: aMayusculasSegura(institucion?.rif || ''),
      direccion: aMayusculasSegura(institucion?.direccion || ''),
      telefono: aMayusculasSegura(institucion?.telefono || ''),
      logoColegio: institucion?.logoColegio || institucion?.logo || '',
    },
    banco: aMayusculasSegura(bancoNombre || 'NO ESPECIFICADO'),
    desde: preservarTexto(desde) || 'INICIO',
    hasta: preservarTexto(hasta) || 'FIN',
    fechaGeneracion: formatearFechaLegible(fechaGeneracion),
    archivoOrigen: aMayusculasSegura(archivoOrigen || 'NO ESPECIFICADO'),
    tolerancia: esNumeroFinito(tolerancia) ? redondear(Number(tolerancia)) : null,
    digitos: esNumeroFinito(digitos) ? Number(digitos) : null,
    totalFilas: filas.length,
    conteosPorEstado,
    conteosPorConfianza,
    totales: {
      totalBancario,
      totalSistema,
      diferenciaTotal,
    },
    revision: {
      conceptosNoIdentificados,
      periodosNoIdentificados,
      filasRequierenRevision,
      detallesRevision,
    },
  };
}

const aplicarFormatoMoneda = (hoja, filaIndice, columnaIndice) => {
  const ref = XLSX.utils.encode_cell({ r: filaIndice, c: columnaIndice });
  const celda = hoja[ref];
  if (celda && typeof celda.v === 'number') {
    celda.t = 'n';
    celda.z = '#,##0.00';
  }
};

/**
 * Construye el workbook de Excel (`Movimientos` + `Resumen`) listo para descarga o inspección.
 */
export function construirWorkbookConciliacion(params = {}) {
  const {
    institucion = {},
    bancoNombre = '',
    desde = '',
    hasta = '',
    fechaGeneracion = new Date(),
    archivoOrigen = '',
    tolerancia = null,
    digitos = null,
  } = params;

  const filas = construirFilasLibroBanco(params);
  const resumen = construirResumenLibroBanco({
    filas,
    institucion,
    bancoNombre,
    desde,
    hasta,
    fechaGeneracion,
    archivoOrigen,
    tolerancia,
    digitos,
  });

  // --- Hoja 1: Movimientos ---
  const datosInstitucion = [
    resumen.institucion.rif ? `RIF: ${resumen.institucion.rif}` : '',
    resumen.institucion.direccion,
    resumen.institucion.telefono ? `TEL: ${resumen.institucion.telefono}` : '',
  ].filter(Boolean).join(' · ') || 'LIBRO DE BANCO — CONCILIACIÓN BANCARIA';

  const rangoTexto = `${resumen.desde} AL ${resumen.hasta}`;

  const aoaMovimientos = [
    [sanitizarCeldaTexto(resumen.institucion.nombre)],
    [sanitizarCeldaTexto(datosInstitucion)],
    [
      'BANCO',
      sanitizarCeldaTexto(resumen.banco),
      'RANGO EXPORTADO',
      sanitizarCeldaTexto(rangoTexto),
    ],
    [
      'FECHA DE GENERACIÓN',
      sanitizarCeldaTexto(resumen.fechaGeneracion),
      'ARCHIVO ORIGEN',
      sanitizarCeldaTexto(resumen.archivoOrigen),
    ],
    [
      'TOLERANCIA APLICADA (BS.)',
      resumen.tolerancia !== null ? resumen.tolerancia : 'NO ESPECIFICADA',
      'DÍGITOS COMPARADOS',
      resumen.digitos !== null ? resumen.digitos : 'NO ESPECIFICADOS',
    ],
    [],
    COLUMNAS_LIBRO_BANCO,
    ...filas.map((f) => [
      sanitizarCeldaTexto(f.fechaBanco),
      sanitizarCeldaTexto(f.banco),
      sanitizarCeldaTexto(f.referenciaBancaria),
      sanitizarCeldaTexto(f.pagador),
      sanitizarCeldaTexto(f.estudiantes),
      sanitizarCeldaTexto(f.conceptoDetallado),
      sanitizarCeldaTexto(f.periodo),
      sanitizarCeldaTexto(f.referenciaSistema),
      sanitizarCeldaTexto(f.fechaSistema),
      typeof f.montoBanco === 'number' ? f.montoBanco : '',
      typeof f.montoOperacion === 'number' ? f.montoOperacion : '',
      typeof f.diferencia === 'number' ? f.diferencia : '',
      sanitizarCeldaTexto(f.estado),
      sanitizarCeldaTexto(f.confianzaConcepto),
      sanitizarCeldaTexto(f.evidenciasMatch),
      sanitizarCeldaTexto(f.observacion),
      sanitizarCeldaTexto(f.operacionUuid),
      sanitizarCeldaTexto(f.lote),
    ]),
  ];

  const hojaMovimientos = XLSX.utils.aoa_to_sheet(aoaMovimientos);

  // Formato numérico para tolerancia en bloque superior (fila índice 4, col 1)
  aplicarFormatoMoneda(hojaMovimientos, 4, 1);

  // Formato numérico para columnas 10, 11, 12 (índices 9, 10, 11) desde fila 7 (0-indexed)
  const filaInicioDatos = 7;
  for (let i = 0; i < filas.length; i += 1) {
    const r = filaInicioDatos + i;
    aplicarFormatoMoneda(hojaMovimientos, r, 9);
    aplicarFormatoMoneda(hojaMovimientos, r, 10);
    aplicarFormatoMoneda(hojaMovimientos, r, 11);
  }

  const anchosBaseMov = [14, 22, 22, 28, 28, 36, 22, 22, 14, 18, 20, 16, 28, 20, 38, 38, 38, 18];
  hojaMovimientos['!cols'] = anchosBaseMov.map((base, colIdx) => {
    let maxLen = base;
    for (let r = 6; r < aoaMovimientos.length; r += 1) {
      const val = aoaMovimientos[r]?.[colIdx];
      if (val !== undefined && val !== null) {
        const len = String(val).length + 3;
        if (len > maxLen) maxLen = len;
      }
    }
    return { wch: Math.min(maxLen, 50) };
  });
  hojaMovimientos['!merges'] = [
    { s: { r: 0, c: 0 }, e: { r: 0, c: COLUMNAS_LIBRO_BANCO.length - 1 } },
    { s: { r: 1, c: 0 }, e: { r: 1, c: COLUMNAS_LIBRO_BANCO.length - 1 } },
  ];
  hojaMovimientos['!rows'] = [
    { hpt: 24 },
    { hpt: 18 },
    { hpt: 18 },
    { hpt: 18 },
    { hpt: 18 },
    { hpt: 10 },
    { hpt: 24 },
    ...filas.map(() => ({ hpt: 20 })),
  ];
  const ultimaFilaMov = Math.max(7, 7 + filas.length);
  hojaMovimientos['!autofilter'] = {
    ref: `A7:${XLSX.utils.encode_col(COLUMNAS_LIBRO_BANCO.length - 1)}${ultimaFilaMov}`,
  };

  // --- Hoja 2: Resumen ---
  const aoaResumen = [
    ['RESUMEN DE CONCILIACIÓN BANCARIA — LIBRO DE BANCO'],
    [],
    ['CONFIGURACIÓN E IDENTIFICACIÓN', 'VALOR'],
    ['INSTITUCIÓN', sanitizarCeldaTexto(resumen.institucion.nombre)],
    ['BANCO', sanitizarCeldaTexto(resumen.banco)],
    ['RANGO EXPORTADO', sanitizarCeldaTexto(rangoTexto)],
    ['FECHA DE GENERACIÓN', sanitizarCeldaTexto(resumen.fechaGeneracion)],
    ['ARCHIVO ORIGEN', sanitizarCeldaTexto(resumen.archivoOrigen)],
    ['TOLERANCIA APLICADA (BS.)', resumen.tolerancia !== null ? resumen.tolerancia : 'NO ESPECIFICADA'],
    ['DÍGITOS COMPARADOS', resumen.digitos !== null ? resumen.digitos : 'NO ESPECIFICADOS'],
    [],
    ['CONTEOS POR ESTADO', 'CANTIDAD'],
    ...ORDEN_ESTADOS_RESUMEN.map((clave) => [
      ETIQUETAS_ESTADO[clave],
      resumen.conteosPorEstado[clave] || 0,
    ]),
    ['TOTAL DE FILAS', resumen.totalFilas],
    [],
    ['CONTEOS POR CONFIANZA DEL CONCEPTO', 'CANTIDAD'],
    ['ALTA', resumen.conteosPorConfianza.alta],
    ['MEDIA', resumen.conteosPorConfianza.media],
    ['BAJA', resumen.conteosPorConfianza.baja],
    [],
    ['TOTALES MONETARIOS (BS.)', 'MONTO BS.'],
    ['TOTAL BANCARIO BS.', resumen.totales.totalBancario],
    ['TOTAL SISTEMA BS.', resumen.totales.totalSistema],
    ['DIFERENCIA TOTAL BS.', resumen.totales.diferenciaTotal],
    [],
    ['REVISIÓN Y HALLAZGOS', 'CANTIDAD'],
    ['CONCEPTOS NO IDENTIFICADOS', resumen.revision.conceptosNoIdentificados],
    ['PERÍODOS NO IDENTIFICADOS', resumen.revision.periodosNoIdentificados],
    ['FILAS QUE REQUIEREN REVISIÓN', resumen.revision.filasRequierenRevision],
  ];

  if (resumen.revision.detallesRevision.length > 0) {
    aoaResumen.push(
      [],
      ['DETALLE DE FILAS QUE REQUIEREN REVISIÓN', 'PAGADOR', 'ESTADO', 'MOTIVO'],
      ...resumen.revision.detallesRevision.map((d) => [
        sanitizarCeldaTexto(d.referencia),
        sanitizarCeldaTexto(d.pagador),
        sanitizarCeldaTexto(d.estado),
        sanitizarCeldaTexto(d.motivo),
      ])
    );
  }

  const hojaResumen = XLSX.utils.aoa_to_sheet(aoaResumen);

  // Formato numérico en hoja Resumen: tolerancia (fila 8, col 1) y totales monetarios
  aplicarFormatoMoneda(hojaResumen, 8, 1);
  const idxTotalBancario = aoaResumen.findIndex((r) => r[0] === 'TOTAL BANCARIO BS.');
  if (idxTotalBancario >= 0) {
    aplicarFormatoMoneda(hojaResumen, idxTotalBancario, 1);
    aplicarFormatoMoneda(hojaResumen, idxTotalBancario + 1, 1);
    aplicarFormatoMoneda(hojaResumen, idxTotalBancario + 2, 1);
  }

  hojaResumen['!cols'] = [
    { wch: 40 },
    { wch: 34 },
    { wch: 28 },
    { wch: 44 },
  ];
  hojaResumen['!merges'] = [
    { s: { r: 0, c: 0 }, e: { r: 0, c: 3 } },
  ];
  hojaResumen['!rows'] = aoaResumen.map((fila, idx) => ({
    hpt: idx === 0 ? 24 : (fila.length === 0 ? 10 : 19),
  }));

  const workbook = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(workbook, hojaMovimientos, 'Movimientos');
  XLSX.utils.book_append_sheet(workbook, hojaResumen, 'Resumen');

  const nombreArchivo = nombreArchivoLibroBanco({
    colegio: institucion?.nombre,
    banco: bancoNombre,
    desde,
    hasta,
    fechaGeneracion,
    extension: 'xlsx',
  });

  return { workbook, filas, resumen, nombreArchivo };
}

/**
 * Genera y descarga el archivo Excel (.xlsx) del Libro de Banco.
 */
export function exportarConciliacionExcel(params = {}) {
  const resultado = construirWorkbookConciliacion(params);
  XLSX.writeFile(resultado.workbook, resultado.nombreArchivo);
  return resultado;
}

/**
 * Genera y descarga el PDF complementario del Libro de Banco en formato A4 horizontal.
 */
export function exportarConciliacionPDF(params = {}) {
  const {
    institucion = {},
    bancoNombre = '',
    desde = '',
    hasta = '',
    fechaGeneracion = new Date(),
    archivoOrigen = '',
    tolerancia = null,
    digitos = null,
  } = params;

  const filas = construirFilasLibroBanco(params);
  const resumen = construirResumenLibroBanco({
    filas,
    institucion,
    bancoNombre,
    desde,
    hasta,
    fechaGeneracion,
    archivoOrigen,
    tolerancia,
    digitos,
  });

  const doc = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4' });
  const ancho = doc.internal.pageSize.getWidth();
  const alto = doc.internal.pageSize.getHeight();
  const margenX = 14;
  const anchoUtil = ancho - margenX * 2; // 269 mm en A4 horizontal

  // Membrete institucional con control dinámico de altura para evitar solapamientos
  const tieneLogo = Boolean(resumen.institucion.logoColegio);
  if (tieneLogo) {
    try {
      doc.addImage(resumen.institucion.logoColegio, 'PNG', margenX, 10, 16, 16);
    } catch {
      // El PDF sigue siendo válido si el logo no puede leerse.
    }
  }

  const maxAnchoHeader = tieneLogo ? anchoUtil - 44 : anchoUtil - 10;
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(11);
  const lineasNombre = typeof doc.splitTextToSize === 'function'
    ? doc.splitTextToSize(resumen.institucion.nombre, maxAnchoHeader)
    : [resumen.institucion.nombre];
  let yCursor = 13;
  doc.text(lineasNombre, ancho / 2, yCursor, { align: 'center' });
  yCursor += Math.max(1, lineasNombre.length) * 4.6;

  doc.setFont('helvetica', 'normal');
  doc.setFontSize(7.5);
  const lineaContacto = [
    resumen.institucion.rif ? `RIF: ${resumen.institucion.rif}` : '',
    resumen.institucion.telefono ? `TEL: ${resumen.institucion.telefono}` : '',
  ].filter(Boolean).join('  ·  ');
  if (lineaContacto) {
    doc.text(lineaContacto, ancho / 2, yCursor, { align: 'center' });
    yCursor += 4.2;
  }

  const yLinea = Math.max(27, yCursor + 2);
  doc.setDrawColor(190, 200, 210);
  doc.line(margenX, yLinea, ancho - margenX, yLinea);

  // Título y metadatos en MAYÚSCULAS con espaciado holgado
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(11.5);
  const yTitulo = yLinea + 6;
  doc.text('LIBRO DE BANCO — CONCILIACIÓN BANCARIA', ancho / 2, yTitulo, { align: 'center' });

  doc.setFont('helvetica', 'normal');
  doc.setFontSize(7.5);
  const tolTexto = resumen.tolerancia !== null
    ? `${formatearMontoBs(resumen.tolerancia)} BS.`
    : 'NO ESPECIFICADA';
  const digTexto = resumen.digitos !== null ? String(resumen.digitos) : 'NO ESPECIFICADOS';

  const yMeta1 = yTitulo + 5.5;
  const yMeta2 = yMeta1 + 4.2;
  doc.text(
    `BANCO: ${resumen.banco}  ·  RANGO: ${resumen.desde} AL ${resumen.hasta}  ·  GENERADO: ${resumen.fechaGeneracion}`,
    margenX,
    yMeta1
  );
  doc.text(
    `TOLERANCIA APLICADA (BS.): ${tolTexto}  ·  DÍGITOS COMPARADOS: ${digTexto}  ·  FILAS: ${resumen.totalFilas}`,
    margenX,
    yMeta2
  );

  const encabezadosPdf = [
    'FECHA BANCO',
    'REF. BANCO',
    'PAGADOR',
    'ESTUDIANTE(S)',
    'CONCEPTO DETALLADO',
    'PERÍODO',
    'MONTO BANCO',
    'MONTO SIST.',
    'DIF.',
    'ESTADO',
    'CONFIANZA',
  ];

  const cuerpoPdf = filas.map((f) => [
    f.fechaBanco || '—',
    f.referenciaBancaria || '—',
    f.pagador || '—',
    f.estudiantes || '—',
    f.conceptoDetallado || '—',
    f.periodo || '—',
    typeof f.montoBanco === 'number' ? formatearMontoBs(f.montoBanco) : '—',
    typeof f.montoOperacion === 'number' ? formatearMontoBs(f.montoOperacion) : '—',
    typeof f.diferencia === 'number' ? formatearMontoBs(f.diferencia) : '—',
    f.estado || '—',
    f.confianzaConcepto || '—',
  ]);

  autoTable(doc, {
    startY: yMeta2 + 4,
    head: [encabezadosPdf],
    body: cuerpoPdf,
    theme: 'grid',
    styles: {
      fontSize: 6.5,
      cellPadding: 2,
      overflow: 'linebreak',
      valign: 'middle',
      lineColor: [215, 222, 228],
      lineWidth: 0.2,
    },
    headStyles: {
      fillColor: [12, 130, 141],
      textColor: 255,
      fontStyle: 'bold',
      fontSize: 6.5,
      halign: 'left',
    },
    alternateRowStyles: { fillColor: [248, 250, 252] },
    columnStyles: {
      0: { cellWidth: 18 },
      1: { cellWidth: 22 },
      2: { cellWidth: 32 },
      3: { cellWidth: 32 },
      4: { cellWidth: 37 },
      5: { cellWidth: 22 },
      6: { cellWidth: 22, halign: 'right' },
      7: { cellWidth: 22, halign: 'right' },
      8: { cellWidth: 18, halign: 'right' },
      9: { cellWidth: 25 },
      10: { cellWidth: 19, halign: 'center' },
    },
    margin: { top: 14, left: margenX, right: margenX, bottom: 18 },
  });

  // Bloque de totales en caja limpia sin solaparse con el pie de página
  const altoCajaTotales = 16;
  const yFinal = (doc.lastAutoTable?.finalY || 56) + 6;
  const yCaja = yFinal + altoCajaTotales > alto - 16 ? (doc.addPage(), 16) : yFinal;

  if (typeof doc.setFillColor === 'function' && typeof doc.rect === 'function') {
    doc.setFillColor(245, 248, 250);
    doc.setDrawColor(200, 212, 220);
    doc.rect(margenX, yCaja, anchoUtil, altoCajaTotales, 'FD');
  }

  doc.setFont('helvetica', 'bold');
  doc.setFontSize(8);
  doc.text(
    `TOTAL BANCARIO BS.: ${formatearMontoBs(resumen.totales.totalBancario)}   ·   `
    + `TOTAL SISTEMA BS.: ${formatearMontoBs(resumen.totales.totalSistema)}   ·   `
    + `DIFERENCIA TOTAL BS.: ${formatearMontoBs(resumen.totales.diferenciaTotal)}`,
    margenX + 4,
    yCaja + 6
  );
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(7.5);
  doc.text(
    `FILAS QUE REQUIEREN REVISIÓN: ${resumen.revision.filasRequierenRevision}   ·   `
    + `CONCEPTOS NO IDENTIFICADOS: ${resumen.revision.conceptosNoIdentificados}   ·   `
    + `PERÍODOS NO IDENTIFICADOS: ${resumen.revision.periodosNoIdentificados}`,
    margenX + 4,
    yCaja + 11.5
  );

  // Numeración de páginas ("PÁGINA X DE Y") en todas las páginas
  const totalPaginas = typeof doc.getNumberOfPages === 'function' ? doc.getNumberOfPages() : 1;
  for (let p = 1; p <= totalPaginas; p += 1) {
    if (typeof doc.setPage === 'function') doc.setPage(p);
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(7);
    doc.text(`PÁGINA ${p} DE ${totalPaginas}`, ancho - margenX, alto - 8, { align: 'right' });
  }

  const nombreArchivo = nombreArchivoLibroBanco({
    colegio: institucion?.nombre,
    banco: bancoNombre,
    desde,
    hasta,
    fechaGeneracion,
    extension: 'pdf',
  });

  doc.save(nombreArchivo);
  return { nombreArchivo, filas, resumen, doc };
}
