import { useState, useCallback, useRef, useMemo, useEffect } from 'react';
import * as XLSX from 'xlsx';
import { toast } from 'react-toastify';
import { parseStatement, PRESETS, FORMATO_DEFECTO } from '../utils/bankParsers';
import apiClient from '../api/apiClient';
import { borrarRetornoConciliador, leerRetornoConciliador } from '../components/comprobantes/cajaComprobante';

const COLOR_NEUTRO = '#64748b';

// Adapta un BancoInstitucional de la API al modelo del selector. El formato
// viene solo del banco (formato_estado_cuenta); si falta o es desconocido se
// usa el genérico. config_estado_cuenta se conserva para el parser.
function mapBanco(b) {
  const declarado = b.formato_estado_cuenta;
  return {
    id:      String(b.id),
    label:   b.nombre,
    color:   b.color || COLOR_NEUTRO,
    formato: declarado && PRESETS[declarado] ? declarado : FORMATO_DEFECTO,
    config:  b.config_estado_cuenta && typeof b.config_estado_cuenta === 'object' ? b.config_estado_cuenta : null,
  };
}

const MAX_STATEMENT_FILE_SIZE = 10 * 1024 * 1024;
const STATEMENT_FILE_PATTERN = /\.(pdf|xls|xlsx|csv)$/i;

function anotarOrdenOrigen(lista, preservar = false) {
  if (!Array.isArray(lista)) return [];
  return lista.map((tx, idx) => (
    preservar && typeof tx?._ordenOrigen === 'number'
      ? tx
      : { ...tx, _ordenOrigen: idx }
  ));
}

// Recorta bytes de espacio en blanco (\t \n \r espacio) al inicio del buffer
// para que XLSX.read detecte correctamente formatos como HTML (<table>)
// cuya firma de bytes cae en el mismo caso que "texto plano" si hay padding.
function trimLeadingWhitespace(buffer) {
  const bytes = new Uint8Array(buffer);
  const whitespace = new Set([0x09, 0x0a, 0x0d, 0x20]);
  let start = 0;
  while (start < bytes.length && whitespace.has(bytes[start])) start++;
  return start === 0 ? buffer : bytes.slice(start).buffer;
}

export function useConciliador() {
  // Al volver de procesar un comprobante en caja se restaura el estado de
  // cuenta que estaba cargado (ver useProcesarEnCaja).
  const [retorno] = useState(leerRetornoConciliador);
  const [bank, setBank]                       = useState(() => retorno?.banco || '');
  const [transactions, setTransactions]       = useState(() => anotarOrdenOrigen(retorno?.transactions, true));
  const [fileName, setFileName]               = useState(() => retorno?.fileName || '');
  const [dragging, setDragging]               = useState(false);
  const [loading, setLoading]                 = useState(false);
  const [searchOpen, setSearchOpen]           = useState(false);
  const [query, setQuery]                     = useState('');
  const [results, setResults]                 = useState(null); // null = sin buscar, [] = sin resultados, [...] = encontrados
  const [showClearConfirm, setShowClearConfirm] = useState(false);
  const [page, setPage]                       = useState(1);
  const fileRef                               = useRef();

  const [banks, setBanks]                 = useState([]);
  const [banksLoading, setBanksLoading]   = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    (async () => {
      try {
        const { data } = await apiClient.get('cobranza/bancos/', {
          params: { para: 'conciliador' },
          signal: controller.signal,
        });
        const lista = Array.isArray(data) ? data : (data?.results ?? []);
        // activo_conciliador (si el backend lo expone) habilita el banco en el conciliador.
        setBanks(lista.filter(b => b.activo_conciliador !== false).map(mapBanco));
      } catch (err) {
        if (controller.signal.aborted || err?.code === 'ERR_CANCELED') return;
        toast.error('No se pudieron cargar los bancos del conciliador.');
      } finally {
        if (!controller.signal.aborted) setBanksLoading(false);
      }
    })();
    return () => controller.abort();
  }, []);

  useEffect(() => { borrarRetornoConciliador(); }, []);

  const bankInfo = useMemo(() => banks.find(b => b.id === bank), [banks, bank]);

  // Devuelve rows: string[][], mismo formato que produce
  // XLSX.utils.sheet_to_json(ws, { header: 1 }) para el flujo Excel/CSV,
  // así ambos caminos alimentan la misma parseStatement() sin cambios.
  const extractRowsFromExcel = useCallback(async (file) => {
    const buffer = await file.arrayBuffer();
    // Algunos bancos (ej. Banco del Tesoro) exportan tablas HTML con extensión
    // .xls/.xlsx que arrancan con saltos de línea/espacios en blanco. SheetJS
    // detecta el formato leyendo el primer byte crudo, así que ese padding lo
    // hace confundir el archivo con texto plano y no detecta ninguna fila.
    const trimmed = trimLeadingWhitespace(buffer);
    // raw:true evita que SheetJS "adivine" números en tablas HTML (ej. interpreta
    // "124000,00" como 12400000 al asumir la coma como separador de miles en vez
    // de decimal). Dejamos el texto crudo y parseAmount() hace la conversión.
    const wb = XLSX.read(trimmed, { type: 'array', cellDates: false, raw: true });
    const ws = wb.Sheets[wb.SheetNames[0]];
    return XLSX.utils.sheet_to_json(ws, { header: 1, defval: '' });
  }, []);

  // El PDF se procesa en el backend con pdfplumber (extracción de tablas
  // mucho más robusta que reconstruirlas a mano en el navegador desde
  // texto+coordenadas). Es genérico para cualquier banco: el backend solo
  // devuelve filas crudas, la detección de columnas la sigue haciendo
  // parseStatement() como con Excel/CSV.
  const extractRowsFromPdf = useCallback(async (file) => {
    const formData = new FormData();
    formData.append('archivo', file);
    // apiClient trae Content-Type: application/json por defecto. Si no se
    // anula aquí, axios detecta ese "application/json" y convierte el
    // FormData a JSON con JSON.stringify() en vez de enviarlo como
    // multipart (ver axios/lib/defaults/index.js: hasJSONContentType),
    // rompiendo la subida del archivo. Al poner Content-Type en undefined,
    // el navegador genera el header multipart/form-data con el boundary
    // correcto a partir del FormData.
    const { data } = await apiClient.post('cobranza/conciliacion/extraer-pdf/', formData, {
      headers: { 'Content-Type': undefined },
    });
    return data.rows;
  }, []);

  const processFile = useCallback(async (file) => {
    if (!bank) {
      toast.error('Selecciona un banco antes de cargar el archivo.');
      return;
    }
    if (!STATEMENT_FILE_PATTERN.test(file.name)) {
      toast.error('Selecciona un archivo PDF, XLS, XLSX o CSV.');
      return;
    }
    if (file.size > MAX_STATEMENT_FILE_SIZE) {
      toast.error('El estado de cuenta no puede superar 10 MiB.');
      return;
    }
    setLoading(true);
    try {
      const isPdf = file.name.toLowerCase().endsWith('.pdf');
      const rows  = isPdf ? await extractRowsFromPdf(file) : await extractRowsFromExcel(file);
      const txs   = anotarOrdenOrigen(parseStatement(rows, bankInfo?.formato, bankInfo?.config));
      if (txs.length === 0) {
        toast.warning('No se detectaron transacciones. Verifica que el banco seleccionado coincida con el archivo.');
      } else {
        toast.success(`${txs.length} transacciones cargadas correctamente.`);
      }
      setTransactions(txs);
      setFileName(file.name);
      setPage(1);
    } catch (err) {
      const backendError = err?.response?.data?.error;
      if (backendError) {
        toast.error(backendError);
      } else if (file.name.toLowerCase().endsWith('.pdf')) {
        toast.error('Error al leer el PDF. Verifica que no esté dañado o protegido con contraseña.');
      } else {
        toast.error('Error al leer el archivo. Verifica que sea un Excel o CSV válido.');
      }
    } finally {
      setLoading(false);
    }
  }, [bank, bankInfo, extractRowsFromExcel, extractRowsFromPdf]);

  const handleDrop = useCallback((e) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (file) processFile(file);
  }, [processFile]);

  const handleFileInput = useCallback((e) => {
    const file = e.target.files[0];
    if (file) processFile(file);
    e.target.value = '';
  }, [processFile]);

  const handleSearch = useCallback(() => {
    if (query.length < 4 || query.length > 6) return;
    const n = query.length;
    const found = transactions.filter(
      tx => tx.referencia.replace(/\D/g, '').slice(-n) === query
    );
    setResults(found);
  }, [query, transactions]);

  const openSearch = useCallback(() => {
    if (transactions.length === 0) {
      toast.warning('Primero carga un estado de cuenta.');
      return;
    }
    setQuery('');
    setResults(null);
    setSearchOpen(true);
  }, [transactions.length]);

  const clearFile = useCallback(() => {
    setTransactions([]);
    setFileName('');
    setResults(null);
    setShowClearConfirm(false);
    setPage(1);
  }, []);

  const selectBank = useCallback((id) => {
    setBank(id);
    setTransactions([]);
    setFileName('');
    setResults(null);
    setPage(1);
  }, []);

  return {
    bank,
    selectBank,
    transactions,
    fileName,
    dragging,
    setDragging,
    loading,
    searchOpen,
    setSearchOpen,
    query,
    setQuery,
    results,
    setResults,
    showClearConfirm,
    setShowClearConfirm,
    page,
    setPage,
    banks,
    banksLoading,
    bankInfo,
    fileRef,
    processFile,
    handleDrop,
    handleFileInput,
    handleSearch,
    openSearch,
    clearFile,
    retorno,
  };
}
