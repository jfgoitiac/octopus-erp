import { useCallback, useEffect, useMemo, useRef } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { toast } from 'react-toastify';
import {
  Upload, Search, FileSpreadsheet, FileText, Link2, ListChecks,
  CheckCircle, AlertCircle, Building2, Trash2,
  ChevronLeft, ChevronRight,
} from 'lucide-react';
import { useConciliador } from '../hooks/useConciliador';
import { useConciliacionSemiauto } from '../hooks/useConciliacionSemiauto';
import { useConciliacionMasiva } from '../hooks/useConciliacionMasiva';
import { useInstitucionPDF } from '../hooks/useInstitucionPDF';
import { rangoFechas } from '../utils/conciliacionMasiva';
import { exportarConciliacionExcel, exportarConciliacionPDF } from '../utils/exportarConciliacion';
import ModalConciliarReferencia from '../components/conciliador/ModalConciliarReferencia';
import ModalConciliarTodos from '../components/conciliador/ModalConciliarTodos';
import PanelResultadoConciliacion from '../components/conciliador/PanelResultadoConciliacion';
import LoteAbiertoBadge from '../components/conciliador/LoteAbiertoBadge';
import ConfirmDeleteModal from '../components/ConfirmDeleteModal';
import { Modal } from '../components/ui/Modal';
import { PageHeader } from '../components/ui/PageHeader';
import { Card } from '../components/ui/Card';
import { Tabla } from '../components/ui/Tabla';

// Formateador de montos fuera del componente para evitar recreaciones
const fmt = (v) =>
  Number(v || 0).toLocaleString('es-VE', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

// ─── Sub-componente: selector de banco ────────────────────────────────────────
function BankSelector({ banks, loading, bank, onSelect }) {
  return (
    <Card>
      <p
        className="text-[11px] font-medium uppercase tracking-wider mb-3"
        style={{ color: 'var(--ash)' }}
      >
        1 · Selecciona el banco
      </p>
      {loading ? (
        <div className="space-y-2" aria-busy="true" aria-label="Cargando bancos">
          {[0, 1, 2].map(i => (
            <div key={i} className="h-10 rounded-lg animate-pulse" style={{ background: 'var(--border-md)' }} />
          ))}
        </div>
      ) : banks.length === 0 ? (
        <p className="text-xs" style={{ color: 'var(--ash)' }}>No hay bancos disponibles para el conciliador.</p>
      ) : (
      <div className="space-y-2">
        {banks.map(b => (
          <button
            key={b.id}
            type="button"
            onClick={() => onSelect(b.id)}
            className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-sm text-left transition-all duration-150"
            style={{
              border:      `1.5px solid ${bank === b.id ? b.color : 'var(--border-md)'}`,
              background:  bank === b.id ? `${b.color}18` : 'transparent',
              color:       bank === b.id ? b.color : 'var(--ash)',
              fontWeight:  bank === b.id ? 600 : 400,
            }}
          >
            <Building2 size={14} />
            <span className="flex-1">{b.label}</span>
            {bank === b.id && <CheckCircle size={13} />}
          </button>
        ))}
      </div>
      )}
    </Card>
  );
}

// ─── Sub-componente: zona de carga drag & drop ────────────────────────────────
function DropZone({ dragging, loading, fileName, transactions, bankInfo, fileRef, onDrop, onDragOver, onDragLeave, onFileInput, onClick }) {
  return (
    <div
      role="button"
      tabIndex={0}
      aria-label="Zona de carga de estado de cuenta bancario"
      className="lg:col-span-2 rounded-xl flex flex-col items-center justify-center gap-3 cursor-pointer select-none outline-none focus-visible:ring-2"
      style={{
        border:     `2px dashed ${dragging ? 'var(--pb)' : 'var(--border-md)'}`,
        background: dragging ? 'var(--pb-light)' : 'var(--porcelain)',
        minHeight:  180,
        transition: 'all 0.2s ease',
      }}
      onDragOver={onDragOver}
      onDragLeave={onDragLeave}
      onDrop={onDrop}
      onClick={onClick}
      onKeyDown={e => (e.key === 'Enter' || e.key === ' ') && !loading && fileRef.current?.click()}
    >
      <input
        ref={fileRef}
        type="file"
        accept=".xlsx,.xls,.csv,.pdf"
        className="hidden"
        onChange={onFileInput}
      />

      {loading ? (
        <div className="flex flex-col items-center gap-2">
          <div
            className="w-8 h-8 rounded-full border-2 animate-spin"
            style={{ borderColor: 'var(--pb)', borderTopColor: 'transparent' }}
          />
          <span className="text-sm" style={{ color: 'var(--ash)' }}>Procesando archivo…</span>
        </div>
      ) : fileName ? (
        <div className="flex flex-col items-center gap-2 text-center">
          <FileSpreadsheet size={28} style={{ color: 'var(--pb)' }} />
          <span className="text-sm font-medium" style={{ color: 'var(--jet)' }}>{fileName}</span>
          <span className="text-xs" style={{ color: 'var(--ash)' }}>
            {transactions.length} transacciones · {bankInfo?.label}
          </span>
          <span className="text-[11px]" style={{ color: 'var(--pb)' }}>
            Arrastra otro archivo para reemplazar
          </span>
        </div>
      ) : (
        <div className="flex flex-col items-center gap-2 text-center px-6">
          <Upload size={28} style={{ color: dragging ? 'var(--pb)' : 'var(--ash)' }} />
          <span className="text-sm font-medium" style={{ color: 'var(--jet)' }}>
            {dragging ? 'Suelta el archivo aquí' : 'Arrastra tu estado de cuenta'}
          </span>
          <span className="text-xs" style={{ color: 'var(--ash)' }}>
            o presiona Enter para seleccionar · Excel (.xlsx, .xls), CSV o PDF
          </span>
        </div>
      )}
    </div>
  );
}

// ─── Sub-componente: tabla de transacciones ───────────────────────────────────
const PAGE_SIZE = 20;

const TRANSACCIONES_COLUMNAS = [
  { key: 'fecha', label: 'Fecha' },
  { key: 'referencia', label: 'Referencia' },
  { key: 'descripcion', label: 'Descripción' },
  { key: 'tipo', label: 'Tipo' },
  { key: 'monto', label: 'Monto (Bs.)', align: 'right' },
];

function TransactionsTable({ transactions, page, setPage }) {
  const totalPages = Math.max(1, Math.ceil(transactions.length / PAGE_SIZE));
  const currentPage = Math.min(page, totalPages);
  const start = (currentPage - 1) * PAGE_SIZE;
  const visible = transactions.slice(start, start + PAGE_SIZE);

  return (
    <Card padding="none">
      <Tabla columnas={TRANSACCIONES_COLUMNAS} minWidth={640}>
        {visible.map((tx, i) => (
          <tr key={`${tx.referencia}-${i}`}>
            <td className="px-4 py-2.5 text-xs tabular-nums" style={{ color: 'var(--ash)' }}>{tx.fecha}</td>
            <td className="px-4 py-2.5 font-mono text-xs" style={{ color: 'var(--jet)' }}>{tx.referencia}</td>
            <td className="px-4 py-2.5 text-xs max-w-xs truncate" style={{ color: 'var(--ash)' }} title={tx.descripcion}>
              {tx.descripcion || '—'}
            </td>
            <td className="px-4 py-2.5 text-xs">
              <span
                className="px-2 py-0.5 rounded-full text-[10px] font-medium uppercase tracking-wide"
                style={{
                  color:      tx.tipo === 'egreso' ? 'var(--red)' : 'var(--green, #16a34a)',
                  background: tx.tipo === 'egreso' ? 'var(--red-light)' : 'var(--green-light, #f0fdf4)',
                }}
              >
                {tx.tipo === 'egreso' ? 'Egreso' : 'Ingreso'}
              </span>
            </td>
            <td className="px-4 py-2.5 text-right font-semibold tabular-nums text-xs" style={{ color: 'var(--jet)' }}>
              {fmt(tx.monto)}
            </td>
          </tr>
        ))}
      </Tabla>

      {totalPages > 1 && (
        <div
          className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between px-4 py-3 text-xs"
          style={{ color: 'var(--ash)', background: 'var(--porcelain)', borderTop: '0.5px solid var(--border-md)' }}
        >
          <span>
            Página <span className="font-semibold" style={{ color: 'var(--jet)' }}>{currentPage}</span> de {totalPages}
            {' · '}{transactions.length} transacciones en total
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setPage(p => Math.max(1, p - 1))}
              disabled={currentPage === 1}
              className="p-1.5 rounded-lg disabled:opacity-40"
              style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
              aria-label="Página anterior"
            >
              <ChevronLeft size={14} />
            </button>
            <button
              type="button"
              onClick={() => setPage(p => Math.min(totalPages, p + 1))}
              disabled={currentPage === totalPages}
              className="p-1.5 rounded-lg disabled:opacity-40"
              style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
              aria-label="Página siguiente"
            >
              <ChevronRight size={14} />
            </button>
          </div>
        </div>
      )}
    </Card>
  );
}

// ─── Sub-componente: modal de búsqueda ────────────────────────────────────────
function SearchModal({ bankInfo, transactions, query, setQuery, results, setResults, onSearch, onClose }) {
  const handleQueryChange = useCallback((e) => {
    setQuery(e.target.value.replace(/\D/g, '').slice(0, 6));
    setResults(null);
  }, [setQuery, setResults]);

  const isValidLength = query.length >= 4 && query.length <= 6;

  const titulo = (
    <div className="flex items-center gap-2.5">
      <div className="w-8 h-8 rounded-lg flex items-center justify-center" style={{ background: 'var(--pb-light)' }}>
        <Search size={15} style={{ color: 'var(--pb)' }} />
      </div>
      <div>
        <div className="text-sm font-semibold">Buscar transacción</div>
        <p className="text-[11px] font-normal" style={{ color: 'rgba(255,255,255,0.8)' }}>
          {bankInfo?.label} · {transactions.length} movimientos cargados
        </p>
      </div>
    </div>
  );

  return (
    <Modal open onClose={onClose} titulo={titulo} size="sm">
      <div className="space-y-4">
          {/* Input */}
          <div>
            <label htmlFor="ref-search" className="block text-xs font-medium mb-1.5" style={{ color: 'var(--ash)' }}>
              Últimos 4 a 6 dígitos de la referencia
            </label>
            <div className="flex gap-2">
              <input
                id="ref-search"
                type="text"
                inputMode="numeric"
                value={query}
                onChange={handleQueryChange}
                onKeyDown={e => e.key === 'Enter' && isValidLength && onSearch()}
                placeholder="ej. 1234 a 123456"
                maxLength={6}
                autoFocus
                className="flex-1 px-3 py-2.5 rounded-lg text-sm font-mono tracking-[0.3em] outline-none"
                style={{
                  border:     '1.5px solid var(--border-md)',
                  background: 'var(--porcelain)',
                  color:      'var(--jet)',
                  fontSize:   '16px',
                }}
              />
              <button
                type="button"
                onClick={onSearch}
                disabled={!isValidLength}
                className="px-4 py-2.5 rounded-lg text-sm font-medium text-white disabled:opacity-40 transition-opacity"
                style={{ background: 'linear-gradient(135deg, var(--pb) 0%, var(--pb-mid) 100%)' }}
              >
                Buscar
              </button>
            </div>
          </div>

          {/* Resultados */}
          {results !== null && (
            results.length > 0 ? (
              <div className="space-y-3">
                {results.length > 1 && (
                  <p className="text-xs px-1" style={{ color: 'var(--ash)' }}>
                    <span className="font-semibold" style={{ color: 'var(--jet)' }}>{results.length}</span> coincidencias encontradas
                  </p>
                )}
                {results.map((tx, i) => (
                  <div
                    key={`${tx.referencia}-${i}`}
                    className="rounded-xl p-4"
                    style={{ background: 'var(--green-light, #f0fdf4)', border: '1.5px solid var(--green, #16a34a)' }}
                  >
                    <div className="flex items-center justify-between gap-2 mb-3">
                      <div className="flex items-center gap-2">
                        <CheckCircle size={16} style={{ color: 'var(--green, #16a34a)' }} />
                        <span className="text-sm font-semibold" style={{ color: 'var(--green, #16a34a)' }}>
                          {results.length > 1 ? `Coincidencia ${i + 1}` : 'Transacción encontrada'}
                        </span>
                      </div>
                      <span
                        className="px-2 py-0.5 rounded-full text-[10px] font-medium uppercase tracking-wide"
                        style={{
                          color:      tx.tipo === 'egreso' ? 'var(--red)' : 'var(--green, #16a34a)',
                          background: tx.tipo === 'egreso' ? 'var(--red-light)' : 'var(--white, #fff)',
                          border:     `1px solid ${tx.tipo === 'egreso' ? 'var(--red)' : 'var(--green, #16a34a)'}`,
                        }}
                      >
                        {tx.tipo === 'egreso' ? 'Egreso' : 'Ingreso'}
                      </span>
                    </div>
                    <div className="space-y-2.5">
                      <div className="flex justify-between items-center">
                        <span className="text-xs" style={{ color: 'var(--ash)' }}>Fecha</span>
                        <span className="text-sm font-medium" style={{ color: 'var(--jet)' }}>{tx.fecha}</span>
                      </div>
                      <div className="flex justify-between items-center">
                        <span className="text-xs" style={{ color: 'var(--ash)' }}>Referencia</span>
                        <span className="text-sm font-mono" style={{ color: 'var(--jet)' }}>{tx.referencia}</span>
                      </div>
                      <div
                        className="flex justify-between items-center pt-1"
                        style={{ borderTop: '0.5px solid var(--border-md)' }}
                      >
                        <span className="text-xs font-medium" style={{ color: 'var(--ash)' }}>Monto</span>
                        <span className="text-lg font-bold" style={{ color: 'var(--pb)' }}>
                          Bs. {fmt(tx.monto)}
                        </span>
                      </div>
                      {tx.descripcion && (
                        <div className="flex justify-between items-start gap-4">
                          <span className="text-xs flex-shrink-0" style={{ color: 'var(--ash)' }}>Descripción</span>
                          <span className="text-xs text-right" style={{ color: 'var(--ash)' }}>{tx.descripcion}</span>
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div
                className="rounded-xl p-4"
                style={{ background: 'var(--red-light)', border: '1.5px solid var(--red)' }}
              >
                <div className="flex items-center gap-2">
                  <AlertCircle size={16} style={{ color: 'var(--red)' }} />
                  <span className="text-sm font-medium" style={{ color: 'var(--red)' }}>
                    No se encontró ninguna transacción con esa referencia.
                  </span>
                </div>
              </div>
            )
          )}
      </div>
    </Modal>
  );
}

// ─── Página principal ─────────────────────────────────────────────────────────
export default function Conciliador() {
  const {
    bank, selectBank,
    transactions, fileName,
    dragging, setDragging,
    loading,
    searchOpen, setSearchOpen,
    query, setQuery,
    results, setResults,
    showClearConfirm, setShowClearConfirm,
    page, setPage,
    banks, banksLoading, bankInfo, fileRef,
    handleDrop, handleFileInput,
    handleSearch, openSearch, clearFile, retorno,
  } = useConciliador();
  const institucion = useInstitucionPDF();
  const bancoNombre = bankInfo?.label || '';
  const semiauto = useConciliacionSemiauto({ banco: bank, bancoNombre, transactions, fileName });
  const masiva = useConciliacionMasiva({
    banco: bank, bancoNombre, transactions, fileName, onConciliado: semiauto.refrescarLote,
  });

  const rangoTx = useMemo(() => rangoFechas(transactions), [transactions]);

  const conciliadasExport = useMemo(
    () => [...(masiva.conciliadasDetalle || []), ...(semiauto.conciliadasSesion || [])],
    [masiva.conciliadasDetalle, semiauto.conciliadasSesion]
  );

  const construirDatosExportacion = useCallback(() => {
    const bancoActivoId = masiva.buscado ? masiva.bancoActivo : bank;
    const nombreBancoExport = banks.find(b => b.id === bancoActivoId)?.label || bancoNombre;
    return {
      institucion,
      bancoNombre: nombreBancoExport,
      desde: masiva.desde || rangoTx.desde,
      hasta: masiva.hasta || rangoTx.hasta,
      tolerancia: masiva.buscado ? masiva.tolerancia : semiauto.tolerancia,
      digitos: masiva.digitos,
      transactions,
      propuestas: masiva.efectivas,
      sinOperacion: masiva.sinOperacion,
      conciliadas: conciliadasExport,
      observaciones: masiva.observaciones,
      elecciones: masiva.elecciones,
      lote: semiauto.lote,
      filtroEstado: 'todas',
      archivo: fileName,
      archivoOrigen: fileName,
    };
  }, [
    institucion, banks, bank, bancoNombre, fileName, transactions, rangoTx,
    masiva.buscado, masiva.bancoActivo, masiva.desde, masiva.hasta, masiva.tolerancia,
    masiva.digitos, masiva.efectivas, masiva.sinOperacion, masiva.observaciones, masiva.elecciones,
    semiauto.tolerancia, semiauto.lote, conciliadasExport,
  ]);

  const handleExportarExcel = useCallback(async () => {
    if (transactions.length === 0) {
      toast.warning('Primero carga un estado de cuenta.');
      return;
    }
    try {
      await exportarConciliacionExcel(construirDatosExportacion());
    } catch (err) {
      toast.error(err?.message || 'No se pudo generar el archivo Excel.');
    }
  }, [transactions.length, construirDatosExportacion]);

  const handleExportarPdf = useCallback(async () => {
    if (transactions.length === 0) {
      toast.warning('Primero carga un estado de cuenta.');
      return;
    }
    try {
      await exportarConciliacionPDF(construirDatosExportacion());
    } catch (err) {
      toast.error(err?.message || 'No se pudo generar el archivo PDF.');
    }
  }, [transactions.length, construirDatosExportacion]);

  const resultadoReciente = useMemo(() => {
    const rMasiva = masiva.ultimoResultado;
    const rSemi = semiauto.ultimoResultado;
    if (rMasiva && rSemi) {
      return String(rMasiva.fecha || '') >= String(rSemi.fecha || '') ? rMasiva : rSemi;
    }
    return rMasiva || rSemi || null;
  }, [masiva.ultimoResultado, semiauto.ultimoResultado]);

  const resultadoPanel = useMemo(() => {
    if (!resultadoReciente) return null;
    const nombre = resultadoReciente.bancoNombre
      || banks.find(b => b.id === resultadoReciente.bancoId)?.label
      || bancoNombre;
    return {
      ...resultadoReciente,
      bancoNombre: nombre,
      totalFilasExportables: resultadoReciente.totalFilasExportables ?? transactions.length,
    };
  }, [resultadoReciente, banks, bancoNombre, transactions.length]);

  const limpiarResultadoReciente = useCallback(() => {
    if (resultadoReciente?.origen === 'masiva') masiva.limpiarUltimoResultado();
    else if (resultadoReciente?.origen === 'referencia') semiauto.limpiarUltimoResultado();
  }, [resultadoReciente, masiva, semiauto]);

  // Vuelta de caja tras procesar un comprobante del portal (?operacion=):
  // reabre la conciliación por referencia con esa operación preseleccionada.
  const location = useLocation();
  const navigate = useNavigate();
  const retornoAtendido = useRef(false);
  const { abrirConOperacion } = semiauto;
  useEffect(() => {
    const operacion = new URLSearchParams(location.search).get('operacion');
    if (!operacion || retornoAtendido.current) return;
    retornoAtendido.current = true;
    navigate(location.pathname, { replace: true });
    if (retorno?.referencia && transactions.length > 0) {
      abrirConOperacion({ referencia: retorno.referencia, operacion });
    } else {
      toast.info('Pago registrado. Carga el estado de cuenta y búscalo para conciliarlo.');
    }
  }, [location.search, location.pathname, navigate, retorno, transactions.length, abrirConOperacion]);

  return (
    <div className="p-3 sm:p-6 max-w-5xl mx-auto">
      <PageHeader
        titulo="Conciliador Bancario"
        descripcion="Carga tu estado de cuenta para verificar transacciones por los últimos 4 a 6 dígitos de referencia."
      />

      <LoteAbiertoBadge lote={semiauto.lote} />

      {/* Paso 1: selector de banco + zona de carga */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 mb-6">
        <BankSelector banks={banks} loading={banksLoading} bank={bank} onSelect={selectBank} />
        <DropZone
          dragging={dragging}
          loading={loading}
          fileName={fileName}
          transactions={transactions}
          bankInfo={bankInfo}
          fileRef={fileRef}
          onDrop={handleDrop}
          onDragOver={e => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onFileInput={handleFileInput}
          onClick={() => !loading && fileRef.current?.click()}
        />
      </div>

      {/* Resultado reciente persistente (conciliación masiva o por referencia) */}
      {resultadoPanel && (
        <div className="mb-4">
          <PanelResultadoConciliacion
            resultado={resultadoPanel}
            onExportarExcel={handleExportarExcel}
            onExportarPdf={handleExportarPdf}
            onLimpiar={limpiarResultadoReciente}
          />
        </div>
      )}

      {/* Barra de acciones */}
      {transactions.length > 0 && (
        <div className="flex flex-col gap-3 mb-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-3">
              <span className="text-sm" style={{ color: 'var(--ash)' }}>
                <span className="font-semibold" style={{ color: 'var(--jet)' }}>{transactions.length}</span> transacciones cargadas
              </span>
              <button
                type="button"
                onClick={() => setShowClearConfirm(true)}
                className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs"
                style={{ color: 'var(--ash)', border: '0.5px solid var(--border-md)' }}
              >
                <Trash2 size={12} />
                Limpiar
              </button>
            </div>
            <div className="flex flex-col gap-2 w-full sm:w-auto sm:flex-row sm:flex-wrap">
              <button
                type="button"
                onClick={handleExportarExcel}
                className="w-full sm:w-auto flex items-center justify-center gap-2 px-3.5 py-2 rounded-lg text-xs sm:text-sm font-semibold text-white"
                style={{ background: 'var(--green, #16a34a)' }}
              >
                <FileSpreadsheet size={14} />
                Exportar Excel
              </button>
              <button
                type="button"
                onClick={handleExportarPdf}
                className="w-full sm:w-auto flex items-center justify-center gap-2 px-3.5 py-2 rounded-lg text-xs sm:text-sm font-medium"
                style={{ border: '1.5px solid var(--border-md)', color: 'var(--jet)', background: 'var(--porcelain)' }}
              >
                <FileText size={14} />
                Exportar PDF
              </button>
            </div>
          </div>
          <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:justify-end sm:gap-3">
            <button
              type="button"
              onClick={semiauto.abrir}
              className="w-full sm:w-auto flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium"
              style={{ border: '1.5px solid var(--pb)', color: 'var(--pb)', background: 'transparent' }}
            >
              <Link2 size={14} />
              Conciliar referencia
            </button>
            <button
              type="button"
              onClick={masiva.abrir}
              className="w-full sm:w-auto flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium"
              style={{ border: '1.5px solid var(--pb)', color: 'var(--pb)', background: 'transparent' }}
            >
              <ListChecks size={14} />
              Conciliar todos
            </button>
            <button
              type="button"
              onClick={openSearch}
              className="w-full sm:w-auto flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white"
              style={{
                background:  'linear-gradient(135deg, var(--pb) 0%, var(--pb-mid) 100%)',
                boxShadow:   '0 4px 14px rgba(15,163,177,0.3)',
              }}
            >
              <Search size={14} />
              Buscar por referencia
            </button>
          </div>
        </div>
      )}

      {/* Tabla de transacciones */}
      {transactions.length > 0 && (
        <TransactionsTable transactions={transactions} page={page} setPage={setPage} />
      )}

      {/* Modal de búsqueda */}
      {searchOpen && (
        <SearchModal
          bankInfo={bankInfo}
          transactions={transactions}
          query={query}
          setQuery={setQuery}
          results={results}
          setResults={setResults}
          onSearch={handleSearch}
          onClose={() => setSearchOpen(false)}
        />
      )}

      <ModalConciliarReferencia c={semiauto} bankInfo={bankInfo} transactions={transactions} banks={banks} />
      <ModalConciliarTodos
        c={masiva}
        bankInfo={bankInfo}
        transactions={transactions}
        banks={banks}
        onExportarExcel={handleExportarExcel}
        onExportarPdf={handleExportarPdf}
      />

      {/* Confirmación de limpieza */}
      {showClearConfirm && (
        <ConfirmDeleteModal
          titulo="Limpiar archivo cargado"
          nombre="todas las transacciones cargadas"
          onConfirm={clearFile}
          onCancel={() => setShowClearConfirm(false)}
        />
      )}
    </div>
  );
}
