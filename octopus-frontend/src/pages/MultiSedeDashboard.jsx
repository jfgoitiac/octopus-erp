import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import {
  Building2,
  Users,
  AlertTriangle,
  DollarSign,
  TrendingUp,
  RefreshCw,
  FileCheck2,
  LayoutGrid,
  Table2,
  ArrowRight,
  ArrowUpDown,
} from 'lucide-react';
import { fmt } from '../utils/format';
import { useMultiSedeDashboard } from '../hooks/useMultiSedeDashboard';
import { PageHeader } from '../components/ui/PageHeader';
import { TablaScroll } from '../components/ui/TablaScroll';
import { calcularMetricasSede } from '../api/multisede.service';
import SedeCard from '../components/multisede/SedeCard';

const UMBRAL_ALERTA_MOROSIDAD = 15;

const MESES_OPCIONES = Array.from({ length: 12 }, (_, idx) => {
  const mesNum = idx + 1;
  const nombre = format(new Date(2026, idx, 1), 'MMMM', { locale: es });
  return {
    value: mesNum,
    label: nombre.charAt(0).toUpperCase() + nombre.slice(1),
  };
});

const ORDEN_OPCIONES = [
  { key: 'tasaMorosidad', label: '% Morosidad' },
  { key: 'deudaPorAlumno', label: 'Deuda / alumno' },
  { key: 'recaudPorAlumno', label: 'Recaudación / alumno' },
  { key: 'cumplimiento', label: 'Cumplimiento %' },
  { key: 'nombre', label: 'Nombre' },
];

// ── Skeletons ─────────────────────────────────────────────────────────────────
const SkeletonSummary = () => (
  <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4 mb-6">
    {[1, 2, 3, 4].map((i) => (
      <div
        key={i}
        className="rounded-[var(--radius-card)] p-4 animate-pulse"
        style={{ background: 'var(--porcelain)', border: '1px solid var(--border)' }}
      >
        <div className="h-3 w-24 rounded mb-3" style={{ background: 'var(--border-md)' }} />
        <div className="h-7 w-28 rounded mb-2" style={{ background: 'var(--border-md)' }} />
        <div className="h-3 w-32 rounded" style={{ background: 'var(--border)' }} />
      </div>
    ))}
  </div>
);

const SkeletonGrid = () => (
  <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4">
    {[1, 2, 3, 4, 5, 6].map((i) => (
      <div
        key={i}
        className="rounded-[var(--radius-card)] p-4 animate-pulse"
        style={{ background: 'var(--porcelain)', border: '1px solid var(--border)' }}
      >
        <div className="flex items-center justify-between mb-3">
          <div className="h-4 w-32 rounded" style={{ background: 'var(--border-md)' }} />
          <div className="h-5 w-14 rounded-full" style={{ background: 'var(--border-md)' }} />
        </div>
        <div className="grid grid-cols-2 gap-3">
          {[1, 2, 3, 4].map((j) => (
            <div key={j}>
              <div className="h-3 w-16 rounded mb-1" style={{ background: 'var(--border-md)' }} />
              <div className="h-5 w-20 rounded" style={{ background: 'var(--border-md)' }} />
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
    className="rounded-[var(--radius-card)] p-10 text-center"
    style={{ background: 'var(--porcelain)', border: '1px solid var(--border-md)' }}
  >
    {esError
      ? <AlertTriangle size={32} className="mx-auto mb-3" style={{ color: 'var(--red)' }} aria-hidden="true" />
      : <Building2 size={32} className="mx-auto mb-3" style={{ color: 'var(--jet-mid)' }} aria-hidden="true" />
    }
    <p className="text-sm" style={{ color: 'var(--jet)' }}>
      {esError ? 'No se pudo cargar la información de sedes.' : 'No hay sedes registradas.'}
    </p>
    {esError && (
      <button
        type="button"
        onClick={onReintentar}
        className="mt-4 text-sm font-medium underline cursor-pointer px-4 py-2 min-h-[44px]"
        style={{ color: 'var(--pb-mid)' }}
      >
        Reintentar
      </button>
    )}
  </div>
);

// ── KPI Card global ───────────────────────────────────────────────────────────
const GlobalKpiCard = ({ icon: Icon, label, value, detail, color, accent }) => (
  <div
    className="rounded-[var(--radius-card)] p-4 flex flex-col justify-between gap-2"
    style={{
      background: 'var(--porcelain)',
      border: '1px solid var(--border)',
    }}
  >
    <div className="flex items-start justify-between gap-2">
      <p className="text-xs font-medium" style={{ color: 'var(--jet-mid)' }}>
        {label}
      </p>
      <div
        className="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0"
        style={{ background: accent, color }}
      >
        <Icon size={16} aria-hidden="true" />
      </div>
    </div>
    <p className="text-xl sm:text-2xl font-bold tabular-nums tracking-tight" style={{ color: 'var(--jet)' }}>
      {value}
    </p>
    {detail && (
      <p className="text-xs tabular-nums" style={{ color: 'var(--jet-mid)' }}>
        {detail}
      </p>
    )}
  </div>
);

// ── Página ────────────────────────────────────────────────────────────────────
const MultiSedeDashboard = () => {
  const navigate = useNavigate();
  const [mesSel, setMesSel] = useState(() => new Date().getMonth() + 1);
  const [anioSel, setAnioSel] = useState(() => new Date().getFullYear());
  const [ordenPor, setOrdenPor] = useState('tasaMorosidad');
  const [ordenAsc, setOrdenAsc] = useState(false);
  const [vista, setVista] = useState('tarjetas'); // 'tarjetas' | 'tabla'

  const {
    loading,
    refreshing,
    error,
    consultadoEn,
    cargar,
    totales,
    sedes,
  } = useMultiSedeDashboard({ mes: mesSel, anio: anioSel });

  const aniosOpciones = useMemo(() => {
    const actual = new Date().getFullYear();
    return [actual - 2, actual - 1, actual, actual + 1];
  }, []);

  const sedesEnriquecidas = useMemo(
    () =>
      sedes.map((s) => ({
        sede: s,
        m: calcularMetricasSede(s),
      })),
    [sedes]
  );

  const sedesOrdenadas = useMemo(() => {
    const copia = [...sedesEnriquecidas];
    copia.sort((a, b) => {
      if (ordenPor === 'nombre') {
        const cmp = String(a.sede.nombre || '').localeCompare(String(b.sede.nombre || ''), 'es');
        return ordenAsc ? cmp : -cmp;
      }
      const va = a.m[ordenPor] ?? -1;
      const vb = b.m[ordenPor] ?? -1;
      return ordenAsc ? va - vb : vb - va;
    });
    return copia;
  }, [sedesEnriquecidas, ordenPor, ordenAsc]);

  const sedesConAlerta = useMemo(
    () => sedesEnriquecidas.filter(({ m }) => m.tasaMorosidad > UMBRAL_ALERTA_MOROSIDAD).length,
    [sedesEnriquecidas]
  );

  const totalAlumnos = Number(totales.alumnos_activos ?? 0);
  const totalBaseCobrable = Number(totales.base_cobrable ?? totalAlumnos);
  const totalMorosos = Number(totales.morosos ?? 0);
  const totalDeuda = Number(totales.deuda_total_usd ?? 0);
  const totalPagos = Number(totales.pagos_mes_actual ?? 0);
  const totalExigible = Number(totales.exigible_mes_usd ?? 0);
  const totalCumplimiento =
    totales.cumplimiento_mes_pct != null
      ? Number(totales.cumplimiento_mes_pct)
      : totalExigible > 0
        ? (totalPagos / totalExigible) * 100
        : null;
  const totalMorosidadPct =
    totales.tasa_morosidad_pct != null
      ? Number(totales.tasa_morosidad_pct)
      : totalBaseCobrable > 0
        ? (totalMorosos / totalBaseCobrable) * 100
        : 0;
  const totalComprobantes = Number(totales.comprobantes_pendientes ?? 0);

  const periodoTexto = format(new Date(anioSel, mesSel - 1, 1), 'MMMM yyyy', { locale: es });
  const horaConsulta = consultadoEn ? format(consultadoEn, 'HH:mm', { locale: es }) : null;
  const descripcion = [
    'Vista consolidada de la red',
    periodoTexto.charAt(0).toUpperCase() + periodoTexto.slice(1),
    horaConsulta ? `Consultado ${horaConsulta}` : null,
  ]
    .filter(Boolean)
    .join(' · ');

  const handleVerDetalle = (id) => {
    navigate(`/multisede/${id}?mes=${mesSel}&anio=${anioSel}`);
  };

  const handleCambiarOrden = (nuevoKey) => {
    if (nuevoKey === ordenPor) {
      setOrdenAsc((prev) => !prev);
    } else {
      setOrdenPor(nuevoKey);
      setOrdenAsc(nuevoKey === 'nombre');
    }
  };

  const mostrarError = !loading && error;
  const mostrarVacio = !loading && !error && sedes.length === 0;
  const mostrarContenido = !loading && !error && sedes.length > 0;

  return (
    <div className="min-h-[calc(100dvh-var(--topbar-h))] pb-8 max-w-6xl mx-auto">
      <PageHeader
        titulo="Dashboard Multi-Sede"
        descripcion={descripcion}
        acciones={
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <div className="flex items-center gap-2">
              <select
                aria-label="Seleccionar mes"
                value={mesSel}
                onChange={(e) => setMesSel(Number(e.target.value))}
                className="flex-1 sm:flex-none px-3 py-2 min-h-[44px] rounded-lg text-sm cursor-pointer"
                style={{
                  background: 'var(--porcelain)',
                  border: '1px solid var(--border-md)',
                  color: 'var(--jet)',
                }}
              >
                {MESES_OPCIONES.map((m) => (
                  <option key={m.value} value={m.value}>
                    {m.label}
                  </option>
                ))}
              </select>

              <select
                aria-label="Seleccionar año"
                value={anioSel}
                onChange={(e) => setAnioSel(Number(e.target.value))}
                className="px-3 py-2 min-h-[44px] rounded-lg text-sm tabular-nums cursor-pointer"
                style={{
                  background: 'var(--porcelain)',
                  border: '1px solid var(--border-md)',
                  color: 'var(--jet)',
                }}
              >
                {aniosOpciones.map((a) => (
                  <option key={a} value={a}>
                    {a}
                  </option>
                ))}
              </select>
            </div>

            <button
              type="button"
              onClick={cargar}
              disabled={loading || refreshing}
              aria-label="Actualizar datos"
              className="w-full sm:w-auto flex items-center justify-center gap-2 px-3 py-2 rounded-lg text-sm font-medium transition-colors duration-150 min-h-[44px] cursor-pointer disabled:opacity-50"
              style={{
                background: 'var(--porcelain)',
                border: '1px solid var(--border-md)',
                color: 'var(--jet)',
              }}
            >
              <RefreshCw size={14} className={refreshing ? 'animate-spin' : ''} aria-hidden="true" />
              Actualizar
            </button>
          </div>
        }
      />

      {/* 4 KPIs globales de red */}
      {loading ? (
        <SkeletonSummary />
      ) : (
        !error && (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4 mb-6">
            <GlobalKpiCard
              icon={Users}
              label="Matrícula activa"
              value={fmt(totalAlumnos)}
              detail={
                totales.becados != null
                  ? `Base cobrable: ${fmt(totalBaseCobrable)} · Becados: ${fmt(totales.becados)}`
                  : `${fmt(sedes.length)} sedes activas`
              }
              color="var(--pb-mid)"
              accent="var(--pb-light)"
            />

            <GlobalKpiCard
              icon={TrendingUp}
              label="Recaudado del mes"
              value={`$${fmt(totalPagos, 2)}`}
              detail={
                totalCumplimiento != null
                  ? `Cumplimiento: ${fmt(totalCumplimiento, 1)}%`
                  : `Recaud. / alumno: $${fmt(totales.recaudacion_por_alumno_usd ?? (totalBaseCobrable > 0 ? totalPagos / totalBaseCobrable : 0), 2)}`
              }
              color="var(--green)"
              accent="var(--green-light)"
            />

            <GlobalKpiCard
              icon={DollarSign}
              label="Cartera vencida"
              value={`$${fmt(totalDeuda, 2)}`}
              detail={`Morosidad ponderada: ${fmt(totalMorosidadPct, 1)}% (${fmt(totalMorosos)} al.)`}
              color="var(--red)"
              accent="var(--red-light)"
            />

            <GlobalKpiCard
              icon={FileCheck2}
              label="Comprobantes y alertas"
              value={fmt(totalComprobantes)}
              detail={`${fmt(sedesConAlerta)} sede${sedesConAlerta === 1 ? '' : 's'} con morosidad >${UMBRAL_ALERTA_MOROSIDAD}%`}
              color={sedesConAlerta > 0 || totalComprobantes > 0 ? 'var(--amber-ink)' : 'var(--teal)'}
              accent={sedesConAlerta > 0 || totalComprobantes > 0 ? 'var(--yellow-light)' : 'var(--teal-light)'}
            />
          </div>
        )
      )}

      {/* Barra de comparativa normalizada: Ordenamiento + Toggle Tabla/Tarjetas */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between mb-4">
        <div>
          <h2 className="text-sm font-semibold uppercase tracking-wide" style={{ color: 'var(--jet)' }}>
            Comparativa normalizada por tamaño {!loading && `(${sedes.length})`}
          </h2>
          <p className="text-xs mt-0.5" style={{ color: 'var(--jet-mid)' }}>
            Métricas ponderadas por matrícula cobrable para comparar sedes equitativamente
          </p>
        </div>

        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          {/* Selector de orden */}
          <div className="flex items-center gap-2">
            <select
              aria-label="Ordenar sedes por"
              value={ordenPor}
              onChange={(e) => handleCambiarOrden(e.target.value)}
              className="flex-1 sm:flex-none px-3 py-2 min-h-[44px] rounded-lg text-xs font-medium cursor-pointer"
              style={{
                background: 'var(--porcelain)',
                border: '1px solid var(--border-md)',
                color: 'var(--jet)',
              }}
            >
              {ORDEN_OPCIONES.map((opt) => (
                <option key={opt.key} value={opt.key}>
                  Ordenar: {opt.label}
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => setOrdenAsc((prev) => !prev)}
              aria-label={ordenAsc ? 'Cambiar a orden descendente' : 'Cambiar a orden ascendente'}
              title={ordenAsc ? 'Orden ascendente' : 'Orden descendente'}
              className="px-3 py-2 min-h-[44px] rounded-lg text-xs font-medium inline-flex items-center gap-1 cursor-pointer"
              style={{
                background: 'var(--porcelain)',
                border: '1px solid var(--border-md)',
                color: 'var(--jet)',
              }}
            >
              <ArrowUpDown size={14} aria-hidden="true" />
              {ordenAsc ? 'Asc' : 'Desc'}
            </button>
          </div>

          {/* Toggle Tarjetas / Tabla */}
          <div
            className="inline-flex rounded-lg p-0.5 self-start sm:self-auto"
            style={{ background: 'var(--porcelain)', border: '1px solid var(--border-md)' }}
            role="group"
            aria-label="Modo de visualización"
          >
            <button
              type="button"
              aria-pressed={vista === 'tarjetas'}
              onClick={() => setVista('tarjetas')}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 min-h-[40px] rounded-md text-xs font-medium cursor-pointer transition-colors"
              style={{
                background: vista === 'tarjetas' ? 'var(--pb)' : 'transparent',
                color: vista === 'tarjetas' ? '#ffffff' : 'var(--jet)',
              }}
            >
              <LayoutGrid size={14} aria-hidden="true" />
              Tarjetas
            </button>
            <button
              type="button"
              aria-pressed={vista === 'tabla'}
              onClick={() => setVista('tabla')}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 min-h-[40px] rounded-md text-xs font-medium cursor-pointer transition-colors"
              style={{
                background: vista === 'tabla' ? 'var(--pb)' : 'transparent',
                color: vista === 'tabla' ? '#ffffff' : 'var(--jet)',
              }}
            >
              <Table2 size={14} aria-hidden="true" />
              Tabla
            </button>
          </div>
        </div>
      </div>

      {/* Contenido */}
      {loading && <SkeletonGrid />}

      {(mostrarError || mostrarVacio) && (
        <EmptyState esError={mostrarError} onReintentar={cargar} />
      )}

      {mostrarContenido && vista === 'tarjetas' && (
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4">
          {sedesOrdenadas.map(({ sede }) => (
            <SedeCard
              key={sede.id}
              sede={sede}
              onVerDetalle={handleVerDetalle}
            />
          ))}
        </div>
      )}

      {mostrarContenido && vista === 'tabla' && (
        <div
          className="rounded-[var(--radius-card)] p-4"
          style={{ background: 'var(--porcelain)', border: '1px solid var(--border-md)' }}
        >
          <TablaScroll>
            <table className="w-full min-w-[760px] text-left text-sm border-collapse">
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border-md)' }}>
                  <th className="py-2.5 pr-3 text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--jet-mid)' }}>
                    Sede
                  </th>
                  <th className="py-2.5 px-3 text-xs font-semibold uppercase tracking-wider text-right" style={{ color: 'var(--jet-mid)' }}>
                    Alumnos
                  </th>
                  <th className="py-2.5 px-3 text-xs font-semibold uppercase tracking-wider text-right" style={{ color: 'var(--jet-mid)' }}>
                    % Morosidad
                  </th>
                  <th className="py-2.5 px-3 text-xs font-semibold uppercase tracking-wider text-right" style={{ color: 'var(--jet-mid)' }}>
                    Deuda / alumno
                  </th>
                  <th className="py-2.5 px-3 text-xs font-semibold uppercase tracking-wider text-right" style={{ color: 'var(--jet-mid)' }}>
                    Recaud. / alumno
                  </th>
                  <th className="py-2.5 px-3 text-xs font-semibold uppercase tracking-wider text-right" style={{ color: 'var(--jet-mid)' }}>
                    Cumplimiento
                  </th>
                  <th className="py-2.5 px-3 text-xs font-semibold uppercase tracking-wider text-right" style={{ color: 'var(--jet-mid)' }}>
                    Comprob.
                  </th>
                  <th className="py-2.5 pl-3 text-xs font-semibold uppercase tracking-wider text-right" style={{ color: 'var(--jet-mid)' }}>
                    Acción
                  </th>
                </tr>
              </thead>
              <tbody>
                {sedesOrdenadas.map(({ sede, m }) => {
                  const alerta = m.tasaMorosidad > UMBRAL_ALERTA_MOROSIDAD;
                  return (
                    <tr key={sede.id} style={{ borderBottom: '1px solid var(--border)' }}>
                      <td className="py-3 pr-3">
                        <div className="font-semibold" style={{ color: 'var(--jet)' }}>
                          {sede.nombre}
                        </div>
                        <div className="text-xs tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                          Deuda total: ${fmt(m.deudaTotal, 2)} · Mes: ${fmt(m.pagosMes, 2)}
                        </div>
                      </td>
                      <td className="py-3 px-3 text-right tabular-nums" style={{ color: 'var(--jet)' }}>
                        {fmt(m.alumnos)}
                      </td>
                      <td
                        className="py-3 px-3 text-right font-semibold tabular-nums"
                        style={{ color: alerta ? 'var(--red)' : 'var(--jet)' }}
                      >
                        {fmt(m.tasaMorosidad, 1)}%
                      </td>
                      <td className="py-3 px-3 text-right font-semibold tabular-nums" style={{ color: 'var(--red)' }}>
                        ${fmt(m.deudaPorAlumno, 2)}
                      </td>
                      <td className="py-3 px-3 text-right font-semibold tabular-nums" style={{ color: 'var(--green)' }}>
                        ${fmt(m.recaudPorAlumno, 2)}
                      </td>
                      <td className="py-3 px-3 text-right tabular-nums" style={{ color: 'var(--jet)' }}>
                        {m.cumplimiento != null ? `${fmt(m.cumplimiento, 1)}%` : '—'}
                      </td>
                      <td className="py-3 px-3 text-right tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                        {fmt(m.comprobantesPendientes)}
                      </td>
                      <td className="py-3 pl-3 text-right">
                        <button
                          type="button"
                          onClick={() => handleVerDetalle(sede.id)}
                          className="inline-flex items-center gap-1 px-3 py-1.5 min-h-[40px] rounded-lg text-xs font-semibold cursor-pointer"
                          style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)' }}
                        >
                          Ver detalle
                          <ArrowRight size={12} aria-hidden="true" />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </TablaScroll>
        </div>
      )}
    </div>
  );
};

export default MultiSedeDashboard;
