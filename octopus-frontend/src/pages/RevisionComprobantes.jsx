import { useCallback, useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  CheckCircle2, ChevronDown, Clock, FileSearch, RefreshCw, Search, X, XCircle,
} from 'lucide-react';
import { toast } from 'react-toastify';
import { PageHeader } from '../components/ui/PageHeader';
import { Card } from '../components/ui/Card';
import { TablaScroll } from '../components/ui/TablaScroll';
import { TableRowSkeleton } from '../components/shared/Skeleton';
import { listarComprobantesConMeta } from '../services/comprobantesRevisionService';
import {
  ESTATUS_COMPROBANTE, ESTILO_ESTATUS, formatearFechaHora, formatearMonto,
  formatearTiempoEspera, nombresCortosAlumnos,
} from '../components/comprobantes/comprobantesUtils';

const ICONOS_ESTATUS = { pendiente: Clock, aprobado: CheckCircle2, rechazado: XCircle };
const VACIO = {
  pendiente: 'No hay reportes pendientes por revisar con los filtros actuales.',
  aprobado: 'No hay reportes aprobados con los filtros actuales.',
  rechazado: 'No hay reportes rechazados con los filtros actuales.',
};

const RevisionComprobantes = () => {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const estatusParam = searchParams.get('estatus');
  const estatus = ESTATUS_COMPROBANTE.some((e) => e.value === estatusParam) ? estatusParam : 'pendiente';

  const [q, setQ] = useState(searchParams.get('q') || '');
  const [fechaDesde, setFechaDesde] = useState(searchParams.get('fecha_desde') || '');
  const [fechaHasta, setFechaHasta] = useState(searchParams.get('fecha_hasta') || '');
  const [periodo, setPeriodo] = useState(searchParams.get('periodo') || '');

  const [items, setItems] = useState([]);
  const [conteos, setConteos] = useState({ pendiente: null, aprobado: null, rechazado: null });
  const [filtrosActivos, setFiltrosActivos] = useState(false);
  const [loading, setLoading] = useState(true);
  const [errorCarga, setErrorCarga] = useState(false);

  const cargar = useCallback(async (signal) => {
    setLoading(true);
    setErrorCarga(false);
    try {
      const params = { estatus };
      if (q.trim()) params.q = q.trim();
      if (fechaDesde) params.fecha_desde = fechaDesde;
      if (fechaHasta) params.fecha_hasta = fechaHasta;
      if (periodo) params.periodo = periodo;

      const { data } = await listarComprobantesConMeta(params, signal);
      if (Array.isArray(data)) {
        setItems(data);
        setFiltrosActivos(Boolean(q.trim() || fechaDesde || fechaHasta || periodo));
      } else {
        setItems(data?.results || []);
        setConteos(data?.conteos || { pendiente: 0, aprobado: 0, rechazado: 0 });
        setFiltrosActivos(Boolean(data?.filtros_activos));
      }
    } catch (error) {
      if (error?.code === 'ERR_CANCELED') return;
      setErrorCarga(true);
      toast.error('No se pudieron cargar los reportes de pago.');
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [estatus, q, fechaDesde, fechaHasta, periodo]);

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => cargar(controller.signal), q ? 250 : 0);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [cargar, q]);

  const cambiarEstatus = (valor) => {
    const next = new URLSearchParams(searchParams);
    if (valor === 'pendiente') next.delete('estatus');
    else next.set('estatus', valor);
    setSearchParams(next, { replace: true });
  };

  const limpiarFiltros = () => {
    setQ('');
    setFechaDesde('');
    setFechaHasta('');
    setPeriodo('');
  };

  const esPendiente = estatus === 'pendiente';
  const hayFiltros = Boolean(q.trim() || fechaDesde || fechaHasta || periodo || filtrosActivos);

  return (
    <div className="space-y-4 sm:space-y-5">
      <PageHeader
        titulo="Revisión de pagos"
        descripcion="Revisa los reportes del portal: procésalos en Caja, vincúlalos a un pago ya registrado o recházalos indicando el motivo."
        acciones={
          <button
            type="button"
            onClick={() => cargar()}
            disabled={loading}
            className="inline-flex w-full sm:w-auto items-center justify-center gap-2 rounded-xl px-4 min-h-[40px] text-sm font-medium disabled:opacity-60"
            style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)', background: 'var(--surface)' }}
          >
            <RefreshCw size={15} className={loading ? 'animate-spin' : ''} aria-hidden="true" /> Actualizar
          </button>
        }
      />

      <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
        <div
          role="tablist"
          aria-label="Estatus del reporte de pago"
          className="flex flex-wrap gap-1 p-1 rounded-2xl w-full sm:w-auto sm:inline-grid sm:grid-cols-3"
          style={{ background: 'var(--surface-sunken)', border: '0.5px solid var(--border)' }}
        >
          {ESTATUS_COMPROBANTE.map((opcion) => {
            const activa = opcion.value === estatus;
            const Icono = ICONOS_ESTATUS[opcion.value];
            const total = conteos[opcion.value];
            return (
              <button
                key={opcion.value}
                type="button"
                role="tab"
                aria-selected={activa}
                onClick={() => cambiarEstatus(opcion.value)}
                className="inline-flex items-center justify-center gap-1.5 min-h-[44px] px-2 sm:px-4 rounded-xl text-xs sm:text-sm font-medium transition-colors"
                style={activa
                  ? { background: '#fff', color: 'var(--pb-mid)', boxShadow: '0 1px 3px rgba(43,48,58,0.10)' }
                  : { color: 'var(--jet-mid)' }}
              >
                <Icono size={15} aria-hidden="true" className="shrink-0" />
                <span className="truncate">{opcion.label}</span>
                {total !== null && (
                  <span
                    className="rounded-full px-1.5 py-0.5 text-[11px] font-semibold tabular-nums"
                    style={activa
                      ? { background: 'var(--pb-light)', color: 'var(--pb-mid)' }
                      : { background: 'var(--border)', color: 'var(--jet-mid)' }}
                  >
                    {total}
                  </span>
                )}
              </button>
            );
          })}
        </div>
        <p className="text-xs" style={{ color: 'var(--ash)' }}>
          {esPendiente ? 'Ordenados del más antiguo al más reciente.' : 'Ordenados del más reciente al más antiguo.'}
          {hayFiltros ? ' Los conteos reflejan los filtros aplicados.' : ''}
        </p>
      </div>

      {/* Filtros */}
      <Card>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <div className="sm:col-span-2 lg:col-span-2">
            <label className="block text-[11px] uppercase tracking-wide mb-1" style={{ color: 'var(--ash)' }}>
              Buscar alumno, representante o cédula
            </label>
            <div className="relative">
              <Search size={15} aria-hidden="true" className="absolute left-3 top-1/2 -translate-y-1/2" style={{ color: 'var(--ash)' }} />
              <input
                type="search"
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="Nombre, cédula o referencia…"
                aria-label="Buscar por alumno, representante, cédula o referencia"
                className="w-full min-h-[40px] rounded-xl pl-9 pr-3 text-sm outline-none"
                style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)', color: 'var(--jet)' }}
              />
            </div>
          </div>

          <div>
            <label className="block text-[11px] uppercase tracking-wide mb-1" style={{ color: 'var(--ash)' }}>
              Enviado desde
            </label>
            <input
              type="date"
              value={fechaDesde}
              onChange={(e) => setFechaDesde(e.target.value)}
              aria-label="Enviado desde"
              className="w-full min-h-[40px] rounded-xl px-3 text-sm outline-none"
              style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)', color: 'var(--jet)' }}
            />
          </div>

          <div>
            <label className="block text-[11px] uppercase tracking-wide mb-1" style={{ color: 'var(--ash)' }}>
              Enviado hasta
            </label>
            <input
              type="date"
              value={fechaHasta}
              onChange={(e) => setFechaHasta(e.target.value)}
              aria-label="Enviado hasta"
              className="w-full min-h-[40px] rounded-xl px-3 text-sm outline-none"
              style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)', color: 'var(--jet)' }}
            />
          </div>

          <div>
            <label className="block text-[11px] uppercase tracking-wide mb-1" style={{ color: 'var(--ash)' }}>
              Período (mes)
            </label>
            <input
              type="month"
              value={periodo}
              onChange={(e) => setPeriodo(e.target.value)}
              aria-label="Filtrar por período"
              className="w-full min-h-[40px] rounded-xl px-3 text-sm outline-none"
              style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)', color: 'var(--jet)' }}
            />
          </div>
        </div>

        {(q || fechaDesde || fechaHasta || periodo) && (
          <div className="mt-3 flex justify-end">
            <button
              type="button"
              onClick={limpiarFiltros}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 min-h-[36px] text-xs font-medium"
              style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet-mid)', background: 'var(--surface)' }}
            >
              <X size={13} aria-hidden="true" /> Limpiar filtros
            </button>
          </div>
        )}
      </Card>

      {errorCarga && !loading ? (
        <Card>
          <div className="flex flex-col items-center gap-2 p-4 sm:p-6 text-center">
            <p className="text-sm text-red-700">No se pudo cargar el listado. Intenta nuevamente.</p>
            <button
              type="button"
              onClick={() => cargar()}
              className="inline-flex items-center gap-2 rounded-xl px-4 min-h-[40px] text-sm font-semibold text-white"
              style={{ background: 'var(--pb)' }}
            >
              Reintentar
            </button>
          </div>
        </Card>
      ) : !loading && items.length === 0 ? (
        <Card>
          <div className="flex flex-col items-center gap-2 p-4 sm:p-6 text-center">
            <FileSearch size={28} style={{ color: 'var(--ash)' }} aria-hidden="true" />
            <p className="text-sm" style={{ color: 'var(--ash)' }}>{VACIO[estatus]}</p>
          </div>
        </Card>
      ) : (
        <TablaScroll>
          <div className="min-w-[880px] rounded-2xl overflow-hidden" style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}>
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs uppercase tracking-wide" style={{ color: 'var(--ash)', borderBottom: '0.5px solid var(--border-md)' }}>
                  <th className="px-4 py-3 font-medium">Alumno(s)</th>
                  <th className="px-4 py-3 font-medium">Representante</th>
                  <th className="px-4 py-3 font-medium">Períodos</th>
                  <th className="px-4 py-3 font-medium">Monto</th>
                  <th className="px-4 py-3 font-medium">Enviado</th>
                  <th className="px-4 py-3 font-medium">{esPendiente ? 'Referencia / Banco' : 'Resolución'}</th>
                  <th className="px-4 py-3 font-medium text-right">Acción</th>
                </tr>
              </thead>
              <tbody>
                {loading ? <TableRowSkeleton cols={7} rows={5} /> : items.map((item) => {
                  const variosAlumnos = (item.alumno_ids?.length || 0) > 1;
                  const variasCuotas = (item.mensualidades?.length || 0) > 1;
                  const nombresAlumnos = item.alumnos?.length
                    ? item.alumnos.map((a) => a.nombre).join(', ')
                    : [...new Set((item.mensualidades || []).map((m) => m.alumno).filter(Boolean))].join(', ');
                  return (
                    <tr key={item.id} style={{ borderBottom: '0.5px solid var(--border)', color: 'var(--jet)' }}>
                      <td className="px-4 py-3 align-top">
                        <p className="font-semibold">{variosAlumnos ? nombresCortosAlumnos(item) : item.alumno}</p>
                        {variosAlumnos ? (
                          nombresAlumnos && (
                            <p className="text-xs" style={{ color: 'var(--ash)' }}>{nombresAlumnos}</p>
                          )
                        ) : (
                          <p className="text-xs" style={{ color: 'var(--ash)' }}>{item.grado || '—'}</p>
                        )}
                      </td>
                      <td className="px-4 py-3 align-top">
                        <p>{item.representante}</p>
                        <p className="text-xs" style={{ color: 'var(--ash)' }}>{item.representante_cedula}</p>
                      </td>
                      <td className="px-4 py-3 align-top">
                        {variasCuotas ? (
                          <details className="group">
                            <summary className="inline-flex cursor-pointer list-none items-center gap-1 font-medium text-xs sm:text-sm" style={{ color: 'var(--pb-mid)' }}>
                              <span>{item.mensualidad}</span>
                              <ChevronDown size={14} aria-hidden="true" className="transition-transform group-open:rotate-180" />
                            </summary>
                            <ul className="mt-1.5 space-y-1 text-xs" style={{ color: 'var(--jet-mid)' }}>
                              {item.mensualidades.map((m) => (
                                <li key={m.id}>
                                  {m.mes_nombre} {m.anio}
                                  {variosAlumnos ? ` · ${m.alumno}` : ''}
                                  {` (${formatearMonto(m.monto_usd)})`}
                                </li>
                              ))}
                            </ul>
                          </details>
                        ) : (
                          <span>{item.mensualidad}</span>
                        )}
                      </td>
                      <td className="px-4 py-3 align-top font-medium tabular-nums">{formatearMonto(item.monto_usd)}</td>
                      <td className="px-4 py-3 align-top whitespace-nowrap">
                        <p>{formatearFechaHora(item.fecha_subida)}</p>
                        {esPendiente && (
                          <p className="text-xs font-medium text-amber-700">{formatearTiempoEspera(item.fecha_subida)}</p>
                        )}
                      </td>
                      <td className="px-4 py-3 align-top">
                        {esPendiente ? (
                          <div className="space-y-0.5 text-xs">
                            <p style={{ color: item.referencia_bancaria ? 'var(--jet)' : 'var(--ash)' }}>
                              {item.referencia_bancaria ? `Ref. ${item.referencia_bancaria}` : 'Sin referencia capturada'}
                            </p>
                            {item.banco_receptor_nombre && (
                              <p style={{ color: 'var(--ash)' }}>{item.banco_receptor_nombre}</p>
                            )}
                          </div>
                        ) : (
                          <div className="space-y-1">
                            <span className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold capitalize ${ESTILO_ESTATUS[item.estatus] || 'bg-gray-100 text-gray-600'}`}>
                              {item.estatus}
                            </span>
                            {item.etiqueta_origen && item.estatus === 'aprobado' && (
                              <p className="text-[11px]" style={{ color: 'var(--ash)' }}>{item.etiqueta_origen}</p>
                            )}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3 align-top text-right">
                        <button
                          type="button"
                          onClick={() => navigate(`/comprobantes/revision/${item.id}`)}
                          className="inline-flex items-center justify-center gap-1.5 rounded-xl px-3 min-h-[38px] text-xs sm:text-sm font-semibold text-white whitespace-nowrap"
                          style={{ background: 'var(--pb)' }}
                        >
                          <FileSearch size={15} aria-hidden="true" />
                          {esPendiente ? 'Revisar comprobante' : 'Ver detalle'}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </TablaScroll>
      )}
    </div>
  );
};

export default RevisionComprobantes;
