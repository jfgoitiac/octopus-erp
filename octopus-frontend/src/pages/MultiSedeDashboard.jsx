import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { format, isValid, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';
import {
  Building2, Users, AlertTriangle, DollarSign, TrendingUp,
  RefreshCw, Percent, Wallet, ArrowUpDown, LayoutGrid, Table2, Clock,
} from 'lucide-react';
import { fmt } from '../utils/format';
import { useMultiSedeDashboard } from '../hooks/useMultiSedeDashboard';
import { TablaScroll } from '../components/ui/TablaScroll';
import SedeCard from '../components/multisede/SedeCard';

const fmtFechaCorte = (iso, patron = "d 'de' MMMM yyyy, HH:mm") => {
  if (!iso) return null;
  const parsed = typeof iso === 'string' ? parseISO(iso) : iso;
  return isValid(parsed) ? format(parsed, patron, { locale: es }) : null;
};

const fmtVariacion = (valor) => {
  if (valor === null || valor === undefined || Number.isNaN(Number(valor))) {
    return { texto: '—', color: 'var(--ash)' };
  }
  const n = Number(valor);
  const signo = n > 0 ? '+' : '';
  const color = n > 0 ? '#16a34a' : n < 0 ? 'var(--red)' : 'var(--ash)';
  return { texto: `${signo}${fmt(n, 1)}%`, color };
};

const OPCIONES_ORDEN = [
  { value: 'nombre', label: 'Nombre' },
  { value: 'alumnos_activos', label: 'Matrícula' },
  { value: 'porcentaje_morosidad', label: '% Morosidad' },
  { value: 'recaudacion_por_alumno_usd', label: 'Recaudación / alumno' },
  { value: 'deuda_total_usd', label: 'Deuda total' },
  { value: 'pagos_mes_actual', label: 'Pagos del mes' },
];

// ── Skeletons ─────────────────────────────────────────────────────────────────
const SkeletonSummary = () => (
  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4 mb-8">
    {[1, 2, 3, 4, 5].map(i => (
      <div
        key={i}
        className="rounded-xl p-4 animate-pulse"
        style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
      >
        <div className="h-3 w-20 rounded mb-2" style={{ background: 'var(--border-md)' }} />
        <div className="h-7 w-28 rounded"      style={{ background: 'var(--border-md)' }} />
      </div>
    ))}
  </div>
);

const SkeletonGrid = () => (
  <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4">
    {[1, 2, 3, 4, 5, 6].map(i => (
      <div
        key={i}
        className="rounded-xl p-4 animate-pulse"
        style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
      >
        <div className="flex items-center justify-between mb-3">
          <div className="h-4 w-32 rounded" style={{ background: 'var(--border-md)' }} />
          <div className="h-5 w-14 rounded-full" style={{ background: 'var(--border-md)' }} />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {[1, 2, 3, 4].map(j => (
            <div key={j}>
              <div className="h-3 w-16 rounded mb-1" style={{ background: 'var(--border-md)' }} />
              <div className="h-5 w-20 rounded"      style={{ background: 'var(--border-md)' }} />
            </div>
          ))}
        </div>
        <div className="mt-3 h-1.5 rounded-full" style={{ background: 'var(--border-md)' }} />
      </div>
    ))}
  </div>
);

// ── Estado vacío / error ──────────────────────────────────────────────────────
const EmptyState = ({ onReintentar, esError }) => (
  <div
    role={esError ? 'alert' : 'status'}
    className="rounded-xl p-10 text-center"
    style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
  >
    {esError
      ? <AlertTriangle size={32} className="mx-auto mb-3" style={{ color: 'var(--red)' }} aria-hidden="true" />
      : <Building2    size={32} className="mx-auto mb-3" style={{ color: 'var(--ash)' }} aria-hidden="true" />
    }
    <p className="text-sm" style={{ color: 'var(--ash)' }}>
      {esError ? 'No se pudo cargar la información consolidada de las sedes.' : 'No hay sedes registradas.'}
    </p>
    {esError && (
      <button
        type="button"
        onClick={onReintentar}
        className="mt-4 text-sm underline cursor-pointer px-4 py-2 min-h-[44px]"
        style={{ color: 'var(--pb)' }}
      >
        Reintentar
      </button>
    )}
  </div>
);

// ── Tarjetas de resumen global ────────────────────────────────────────────────
const ResumenGlobal = ({ totales }) => {
  if (!totales) return null;
  const variacion = fmtVariacion(totales.variacion_pagos_pct);
  const cobrables = totales.alumnos_cobrables ?? totales.alumnos_activos ?? 0;
  const becados = totales.alumnos_becados ?? 0;
  const morosidad = totales.porcentaje_morosidad ?? 0;

  const tarjetas = [
    {
      icon: Users,
      label: 'Matrícula total',
      valor: fmt(totales.alumnos_activos),
      sub: totales.alumnos_cobrables !== undefined
        ? `${fmt(cobrables)} cobrables${becados > 0 ? ` · ${fmt(becados)} becados` : ''}`
        : null,
      color: 'var(--pb)',
      accent: 'var(--pb-light)',
    },
    {
      icon: Percent,
      label: '% Morosidad',
      valor: `${fmt(morosidad, 1)}%`,
      sub: `${fmt(totales.morosos)} sobre alumnos cobrables`,
      color: Number(morosidad) > 15 ? 'var(--red)' : '#d97706',
      accent: Number(morosidad) > 15 ? 'var(--red-light)' : '#fef3c7',
    },
    {
      icon: Wallet,
      label: 'Recaud. / alumno',
      valor: `$${fmt(totales.recaudacion_por_alumno_usd, 2)}`,
      sub: 'Promedio consolidado',
      color: 'var(--pb-mid)',
      accent: 'var(--pb-light)',
    },
    {
      icon: DollarSign,
      label: 'Deuda total USD',
      valor: `$${fmt(totales.deuda_total_usd, 2)}`,
      sub: 'Saldo pendiente acumulado',
      color: 'var(--red)',
      accent: 'var(--red-light)',
    },
    {
      icon: TrendingUp,
      label: 'Pagos este mes',
      valor: `$${fmt(totales.pagos_mes_actual, 2)}`,
      sub: `vs mes anterior: ${variacion.texto}`,
      subColor: variacion.color,
      color: '#16a34a',
      accent: '#dcfce7',
    },
  ];

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4 mb-6">
      {tarjetas.map(({ icon: Icon, label, valor, sub, subColor, color, accent }) => (
        <div
          key={label}
          className="rounded-xl p-4 flex items-start gap-3"
          style={{
            background: 'var(--porcelain)',
            border:     '0.5px solid var(--border-md)',
            borderLeft: `3px solid ${color}`,
          }}
        >
          <div
            className="w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0"
            style={{ background: accent }}
          >
            <Icon size={17} style={{ color }} aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <p className="text-[11px] uppercase tracking-wide" style={{ color: 'var(--ash)' }}>
              {label}
            </p>
            <p className="text-xl font-bold mt-0.5 truncate" style={{ color: 'var(--jet)' }}>
              {valor}
            </p>
            {sub && (
              <p className="text-[11px] mt-0.5 leading-snug" style={{ color: subColor || 'var(--ash)' }}>
                {sub}
              </p>
            )}
          </div>
        </div>
      ))}
    </div>
  );
};

// ── Tabla comparativa de sedes ────────────────────────────────────────────────
const TablaComparativaSedes = ({ sedes, onVerDetalle }) => (
  <div
    className="rounded-[var(--radius-card)] overflow-hidden"
    style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
  >
    <TablaScroll>
      <table className="w-full min-w-[720px] text-left border-collapse text-sm">
        <thead>
          <tr className="border-b text-[11px] uppercase tracking-wide" style={{ borderColor: 'var(--border-md)', color: 'var(--ash)' }}>
            <th className="py-3 px-4 font-semibold">Sede</th>
            <th className="py-3 px-3 font-semibold text-right">Matrícula</th>
            <th className="py-3 px-3 font-semibold text-right">% Morosidad (s/ cobrables)</th>
            <th className="py-3 px-3 font-semibold text-right">Recaud. / alumno</th>
            <th className="py-3 px-3 font-semibold text-right">Pagos mes</th>
            <th className="py-3 px-3 font-semibold text-right">Var. mes ant.</th>
            <th className="py-3 px-3 font-semibold text-right">Deuda USD</th>
            <th className="py-3 px-4 font-semibold text-right">Acción</th>
          </tr>
        </thead>
        <tbody className="divide-y" style={{ borderColor: 'var(--border-md)' }}>
          {sedes.map((sede) => {
            const variacion = fmtVariacion(sede.variacion_pagos_pct);
            const morosidad = Number(sede.porcentaje_morosidad ?? 0);
            return (
              <tr key={sede.id} className="hover:bg-[var(--ash-light)]/40 transition-colors">
                <td className="py-3 px-4 font-semibold" style={{ color: 'var(--jet)' }}>
                  {sede.nombre}
                </td>
                <td className="py-3 px-3 text-right" style={{ color: 'var(--jet)' }}>
                  <div>{fmt(sede.alumnos_activos)}</div>
                  {sede.alumnos_cobrables !== undefined && (
                    <div className="text-[11px]" style={{ color: 'var(--ash)' }}>
                      {fmt(sede.alumnos_cobrables)} cobr.
                      {sede.alumnos_becados > 0 ? ` · ${fmt(sede.alumnos_becados)} bec.` : ''}
                    </div>
                  )}
                </td>
                <td className="py-3 px-3 text-right font-semibold" style={{ color: morosidad > 15 ? 'var(--red)' : 'var(--jet)' }}>
                  {fmt(morosidad, 1)}%
                  <span className="block text-[11px] font-normal" style={{ color: 'var(--ash)' }}>
                    {fmt(sede.morosos)} morosos
                  </span>
                </td>
                <td className="py-3 px-3 text-right font-semibold" style={{ color: 'var(--pb-mid)' }}>
                  ${fmt(sede.recaudacion_por_alumno_usd, 2)}
                </td>
                <td className="py-3 px-3 text-right font-semibold" style={{ color: '#16a34a' }}>
                  ${fmt(sede.pagos_mes_actual, 2)}
                </td>
                <td className="py-3 px-3 text-right font-medium" style={{ color: variacion.color }}>
                  {variacion.texto}
                </td>
                <td className="py-3 px-3 text-right font-semibold" style={{ color: 'var(--red)' }}>
                  ${fmt(sede.deuda_total_usd, 2)}
                </td>
                <td className="py-3 px-4 text-right">
                  <button
                    type="button"
                    onClick={() => onVerDetalle(sede.id)}
                    className="inline-flex min-h-[44px] items-center px-3 rounded-lg text-xs font-medium bg-[var(--pb-light)] text-[var(--pb-mid)] hover:bg-[var(--pb)] hover:text-white transition-colors"
                  >
                    Ver detalle
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </TablaScroll>
  </div>
);

// ── Página ────────────────────────────────────────────────────────────────────
const MultiSedeDashboard = () => {
  const navigate = useNavigate();
  const {
    loading, refrescando, error, stale, hasData,
    cargar, totales, sedes, fechaCorte, calculadoEn, meta,
  } = useMultiSedeDashboard();

  const [ordenPor, setOrdenPor] = useState('porcentaje_morosidad');
  const [direccion, setDireccion] = useState('desc');
  const [vista, setVista] = useState('tarjetas');

  const sedesOrdenadas = useMemo(() => {
    const copia = [...sedes];
    const factor = direccion === 'asc' ? 1 : -1;
    copia.sort((a, b) => {
      if (ordenPor === 'nombre') {
        return String(a.nombre || '').localeCompare(String(b.nombre || ''), 'es') * factor;
      }
      const va = Number(a[ordenPor] ?? -Infinity);
      const vb = Number(b[ordenPor] ?? -Infinity);
      return (va - vb) * factor;
    });
    return copia;
  }, [sedes, ordenPor, direccion]);

  const mostrarErrorInicial = !loading && error && !hasData;
  const mostrarVacio        = !loading && !mostrarErrorInicial && sedes.length === 0;
  const mostrarContenido    = !loading && hasData && sedes.length > 0;

  const textoFechaCorte = fmtFechaCorte(fechaCorte || calculadoEn);
  const textoCalculado = calculadoEn && calculadoEn !== fechaCorte ? fmtFechaCorte(calculadoEn) : null;

  return (
    <div className="p-4 sm:p-6 max-w-6xl mx-auto">
      {/* Encabezado */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between mb-4">
        <div>
          <h1 className="text-xl font-bold" style={{ color: 'var(--jet)' }}>
            Dashboard Multi-Sede
          </h1>
          <p className="text-sm mt-0.5" style={{ color: 'var(--ash)' }}>
            Vista consolidada y comparativa de todas las sedes
          </p>
        </div>

        <button
          type="button"
          onClick={cargar}
          disabled={loading || refrescando}
          aria-label="Actualizar datos"
          className={`flex items-center justify-center gap-2 px-3.5 py-2 rounded-lg text-sm transition-colors duration-150 min-h-[44px] w-full sm:w-auto
            ${loading || refrescando
              ? 'opacity-50 cursor-not-allowed'
              : 'cursor-pointer hover:bg-[var(--ash-light)]'
            }`}
          style={{
            background: 'var(--porcelain)',
            border:     '0.5px solid var(--border-md)',
            color:      'var(--ash)',
          }}
        >
          <RefreshCw size={14} className={loading || refrescando ? 'animate-spin' : ''} aria-hidden="true" />
          {refrescando ? 'Actualizando…' : 'Actualizar'}
        </button>
      </div>

      {/* Trazabilidad: fecha de corte común y metadatos */}
      {(textoFechaCorte || meta) && !mostrarErrorInicial && (
        <div
          className="mb-5 flex flex-wrap items-center gap-x-4 gap-y-1.5 rounded-xl px-3.5 py-2.5 text-xs"
          style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)', color: 'var(--ash)' }}
        >
          {textoFechaCorte && (
            <span className="inline-flex items-center gap-1.5 font-medium" style={{ color: 'var(--jet)' }}>
              <Clock size={13} aria-hidden="true" />
              Fecha de corte común: {textoFechaCorte}
            </span>
          )}
          {textoCalculado && <span>Calculado: {textoCalculado}</span>}
          {meta?.periodo && <span>Período: {meta.periodo}</span>}
          {meta?.universo && <span>Universo: {meta.universo}</span>}
          {meta?.timezone && <span>Zona: {meta.timezone}</span>}
        </div>
      )}

      {/* Aviso de datos desactualizados (stale) cuando falla una recarga */}
      {stale && hasData && (
        <div
          role="status"
          className="mb-5 flex flex-col gap-2 rounded-xl border border-amber-400/50 bg-amber-50 px-4 py-3 text-xs text-amber-900 sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="flex items-center gap-2">
            <AlertTriangle size={15} className="shrink-0 text-amber-600" aria-hidden="true" />
            <span>No se pudo actualizar el consolidado. Mostrando los últimos datos disponibles.</span>
          </div>
          <button
            type="button"
            onClick={cargar}
            className="inline-flex min-h-[44px] shrink-0 items-center justify-center gap-1.5 rounded-lg border border-amber-400 bg-white px-3 font-semibold text-amber-900"
          >
            <RefreshCw size={12} aria-hidden="true" /> Reintentar
          </button>
        </div>
      )}

      {/* Resumen global */}
      {loading
        ? <SkeletonSummary />
        : hasData && <ResumenGlobal totales={totales} />
      }

      {/* Controles de ordenamiento y vista comparativa */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between mb-4">
        <h2 className="text-sm font-semibold uppercase tracking-wide" style={{ color: 'var(--ash)' }}>
          Sedes {!loading && hasData && `(${sedes.length})`}
        </h2>

        {mostrarContenido && (
          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor="orden-sedes" className="text-xs font-medium" style={{ color: 'var(--ash)' }}>
              Ordenar por
            </label>
            <select
              id="orden-sedes"
              value={ordenPor}
              onChange={(e) => setOrdenPor(e.target.value)}
              className="min-h-[44px] rounded-lg px-3 text-xs font-medium"
              style={{
                background: 'var(--porcelain)',
                border:     '0.5px solid var(--border-md)',
                color:      'var(--jet)',
              }}
            >
              {OPCIONES_ORDEN.map(op => (
                <option key={op.value} value={op.value}>{op.label}</option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => setDireccion(d => (d === 'asc' ? 'desc' : 'asc'))}
              aria-label={`Cambiar orden a ${direccion === 'asc' ? 'descendente' : 'ascendente'}`}
              className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-3 text-xs font-medium cursor-pointer"
              style={{
                background: 'var(--porcelain)',
                border:     '0.5px solid var(--border-md)',
                color:      'var(--jet)',
              }}
            >
              <ArrowUpDown size={13} aria-hidden="true" />
              {direccion === 'asc' ? 'Asc' : 'Desc'}
            </button>

            <div
              className="inline-flex rounded-lg p-0.5"
              style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
              role="group"
              aria-label="Modo de visualización de sedes"
            >
              <button
                type="button"
                onClick={() => setVista('tarjetas')}
                aria-pressed={vista === 'tarjetas'}
                className="inline-flex min-h-[44px] items-center gap-1.5 rounded-md px-3 text-xs font-medium cursor-pointer"
                style={{
                  background: vista === 'tarjetas' ? 'var(--pb-light)' : 'transparent',
                  color:      vista === 'tarjetas' ? 'var(--pb-mid)'   : 'var(--ash)',
                }}
              >
                <LayoutGrid size={13} aria-hidden="true" /> Tarjetas
              </button>
              <button
                type="button"
                onClick={() => setVista('tabla')}
                aria-pressed={vista === 'tabla'}
                className="inline-flex min-h-[44px] items-center gap-1.5 rounded-md px-3 text-xs font-medium cursor-pointer"
                style={{
                  background: vista === 'tabla' ? 'var(--pb-light)' : 'transparent',
                  color:      vista === 'tabla' ? 'var(--pb-mid)'   : 'var(--ash)',
                }}
              >
                <Table2 size={13} aria-hidden="true" /> Tabla
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Grid o tabla comparativa de sedes */}
      {loading && <SkeletonGrid />}

      {(mostrarErrorInicial || mostrarVacio) && (
        <EmptyState esError={mostrarErrorInicial} onReintentar={cargar} />
      )}

      {mostrarContenido && (
        vista === 'tabla' ? (
          <TablaComparativaSedes
            sedes={sedesOrdenadas}
            onVerDetalle={(id) => navigate(`/multisede/${id}`)}
          />
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4">
            {sedesOrdenadas.map(sede => (
              <SedeCard
                key={sede.id}
                sede={sede}
                onVerDetalle={(id) => navigate(`/multisede/${id}`)}
              />
            ))}
          </div>
        )
      )}
    </div>
  );
};

export default MultiSedeDashboard;
