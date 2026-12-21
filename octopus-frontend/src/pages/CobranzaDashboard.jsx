import { useState, useEffect, useContext } from 'react';
import { useNavigate } from 'react-router-dom';
import { toast } from 'react-toastify';
import { format, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';
import {
  Search, Users, AlertCircle, CheckCircle2, DollarSign, ArrowUpRight,
  Download, Loader2, CreditCard, RefreshCw, AlertTriangle, ShieldCheck,
  GraduationCap, Inbox,
} from 'lucide-react';
import axiosInstance from '../api/apiClient';
import { TablaScroll } from '../components/ui/TablaScroll';
import { AuthContext } from '../context/AuthContext';
import { ROLES } from '../constants/roles';
import { fmt } from '../utils/format';

const formatearFechaHora = (valor) => {
  if (!valor) return null;
  try {
    const fecha = typeof valor === 'string' ? parseISO(valor) : new Date(valor);
    if (Number.isNaN(fecha.getTime())) return null;
    return format(fecha, "d 'de' MMM yyyy, h:mm a", { locale: es });
  } catch {
    return null;
  }
};

const formatearFechaCorta = (valor) => {
  if (!valor) return null;
  try {
    const fecha = typeof valor === 'string' ? parseISO(valor) : new Date(valor);
    if (Number.isNaN(fecha.getTime())) return String(valor);
    return format(fecha, "d 'de' MMM yyyy", { locale: es });
  } catch {
    return String(valor);
  }
};

const extraerMensajeError = (err, fallback) =>
  err?.response?.data?.detail || err?.response?.data?.error || fallback;

const CobranzaDashboard = () => {
  const navigate = useNavigate();
  const auth = useContext(AuthContext);
  const rol = (auth?.user?.rol || '').toLowerCase().trim();
  const puedeVerAuditoria = rol === ROLES.DIRECTOR;

  const [statsState, setStatsState] = useState({
    data: null,
    loading: true,
    retrying: false,
    error: null,
    stale: false,
  });
  const [statsVersion, setStatsVersion] = useState(0);

  const [searchTerm, setSearchTerm] = useState('');
  const [searchState, setSearchState] = useState({
    status: 'idle', // 'idle' | 'loading' | 'results' | 'empty' | 'error'
    data: null,
    error: null,
    lastQuery: '',
  });

  useEffect(() => {
    const controller = new AbortController();
    axiosInstance
      .get('cobranza/stats/', { signal: controller.signal })
      .then((res) => {
        setStatsState({
          data: res.data,
          loading: false,
          retrying: false,
          error: null,
          stale: false,
        });
      })
      .catch((err) => {
        if (err?.code === 'ERR_CANCELED' || err?.name === 'CanceledError') return;
        const msg = extraerMensajeError(err, 'No se pudieron cargar las estadísticas de cobranza.');
        setStatsState((prev) => ({
          data: prev.data,
          loading: false,
          retrying: false,
          error: msg,
          stale: Boolean(prev.data),
        }));
        toast.error(msg);
      });
    return () => controller.abort();
  }, [statsVersion]);

  const handleRecargarStats = () => {
    setStatsState((prev) => ({
      ...prev,
      loading: !prev.data,
      retrying: Boolean(prev.data),
      error: prev.data ? prev.error : null,
    }));
    setStatsVersion((v) => v + 1);
  };

  const ejecutarBusqueda = async (terminoRaw) => {
    const termino = terminoRaw.trim();
    if (!termino) return;
    setSearchState((prev) => ({
      ...prev,
      status: 'loading',
      error: null,
      lastQuery: termino,
    }));
    try {
      const res = await axiosInstance.get(`cobranza/buscar/${encodeURIComponent(termino)}/`);
      const alumnos = Array.isArray(res.data?.alumnos) ? res.data.alumnos : [];
      if (alumnos.length === 0) {
        setSearchState({ status: 'empty', data: null, error: null, lastQuery: termino });
        return;
      }
      setSearchState({ status: 'results', data: res.data, error: null, lastQuery: termino });
    } catch (err) {
      if (err?.response?.status === 404) {
        setSearchState({ status: 'empty', data: null, error: null, lastQuery: termino });
        return;
      }
      const msg = extraerMensajeError(err, 'No se pudo realizar la búsqueda. Verifica tu conexión e intenta de nuevo.');
      setSearchState({ status: 'error', data: null, error: msg, lastQuery: termino });
      toast.error(msg);
    }
  };

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    ejecutarBusqueda(searchTerm);
  };

  const stats = statsState.data;
  const solventes = stats ? Number(stats.solventes ?? 0) : null;
  const morosos = stats ? Number(stats.morosos ?? 0) : null;
  const totalCobrables = stats
    ? Number(stats.total_cobrables ?? ((stats.solventes ?? 0) + (stats.morosos ?? 0)))
    : null;
  const totalBecados = stats ? Number(stats.total_becados ?? stats.becados ?? 0) : 0;
  const totalActivos = stats
    ? Number(stats.total_activos ?? (totalCobrables + totalBecados))
    : null;
  const tasaBcvValida = stats?.tasa_bcv !== null && stats?.tasa_bcv !== undefined && Number(stats.tasa_bcv) > 0;
  const tasaBcvFecha = formatearFechaCorta(stats?.tasa_bcv_fecha);
  const calculadoEn = formatearFechaHora(stats?.calculado_en || stats?.meta?.calculado_en);
  const meta = stats?.meta || null;
  const esVacio = Boolean(stats) && totalCobrables === 0;
  const searchResult = searchState.status === 'results' ? searchState.data : null;

  return (
    <div className="min-h-dvh space-y-5" style={{ background: 'var(--bg)' }}>
      <header className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div className="min-w-0">
          <h1 className="text-xl sm:text-2xl font-semibold tracking-tight" style={{ color: 'var(--jet)' }}>
            Octopus Finance
          </h1>
          <p className="text-sm mt-1" style={{ color: 'var(--ash)' }}>
            Control de cobranza y mensualidades
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 sm:gap-3">
          {statsState.loading ? (
            <div className="skeleton h-11 w-40 rounded-xl" aria-hidden="true" />
          ) : (
            <div
              className="flex items-center gap-2 px-3.5 py-2 rounded-xl min-h-[44px]"
              style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)' }}
            >
              <DollarSign className="w-4 h-4 shrink-0 text-emerald-600" aria-hidden="true" />
              <div className="min-w-0">
                <div className="flex items-baseline gap-1.5">
                  <span className="text-[11px] uppercase tracking-widest" style={{ color: 'var(--ash)' }}>
                    BCV:
                  </span>
                  <span className="text-sm font-semibold tabular-nums" style={{ color: 'var(--jet)' }}>
                    {tasaBcvValida ? `${fmt(stats.tasa_bcv, 2)} VES` : '—'}
                  </span>
                </div>
                {tasaBcvValida && tasaBcvFecha && (
                  <p className="text-[11px] leading-tight" style={{ color: 'var(--ash)' }}>
                    Act. {tasaBcvFecha}
                  </p>
                )}
              </div>
            </div>
          )}

          <button
            type="button"
            onClick={handleRecargarStats}
            disabled={statsState.loading || statsState.retrying}
            className="inline-flex items-center justify-center gap-2 px-3.5 py-2 rounded-xl text-sm font-medium min-h-[44px] transition-colors"
            style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)', color: 'var(--jet)' }}
          >
            <RefreshCw size={15} className={statsState.retrying ? 'animate-spin' : ''} aria-hidden="true" />
            <span>Actualizar</span>
          </button>
        </div>
      </header>

      {stats && (calculadoEn || meta) && (
        <div
          className="flex flex-wrap items-center gap-x-4 gap-y-1 px-3.5 py-2 rounded-xl text-xs"
          style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)', color: 'var(--ash)' }}
        >
          {calculadoEn && <span>Actualizado: <strong style={{ color: 'var(--jet)' }}>{calculadoEn}</strong></span>}
          {meta?.sede && <span>Sede: <strong style={{ color: 'var(--jet)' }}>{meta.sede}</strong></span>}
          {meta?.periodo && <span>Período: <strong style={{ color: 'var(--jet)' }}>{meta.periodo}</strong></span>}
          {meta?.universo && <span>Universo: <strong style={{ color: 'var(--jet)' }}>{meta.universo}</strong></span>}
        </div>
      )}

      {statsState.stale && stats && (
        <div
          role="status"
          className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between rounded-xl p-3.5 text-sm"
          style={{ background: 'var(--yellow-light, #fef9c3)', border: '1px solid var(--yellow, #eab308)', color: 'var(--jet)' }}
        >
          <div className="flex items-start gap-2.5 min-w-0">
            <AlertTriangle size={18} className="shrink-0 mt-0.5" style={{ color: 'var(--amber-ink, #92400e)' }} aria-hidden="true" />
            <p className="min-w-0">
              Datos posiblemente desactualizados. Mostrando la última información válida recibida.
            </p>
          </div>
          <button
            type="button"
            onClick={handleRecargarStats}
            disabled={statsState.retrying}
            className="btn btn-secondary w-full sm:w-auto !min-h-[44px] shrink-0"
          >
            {statsState.retrying ? <Loader2 size={15} className="animate-spin" /> : <RefreshCw size={15} />}
            Reintentar
          </button>
        </div>
      )}

      {statsState.loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4" aria-label="Cargando estadísticas">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="skeleton h-28 rounded-xl" aria-hidden="true" />
          ))}
        </div>
      ) : statsState.error && !stats ? (
        <div
          role="alert"
          className="rounded-xl p-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"
          style={{ background: 'var(--red-light)', border: '1px solid var(--red)', color: 'var(--jet)' }}
        >
          <div className="flex items-start gap-3 min-w-0">
            <AlertCircle size={20} className="shrink-0 mt-0.5" style={{ color: 'var(--red)' }} aria-hidden="true" />
            <div className="min-w-0">
              <p className="text-sm font-semibold">No se pudieron cargar las métricas de cobranza</p>
              <p className="text-xs mt-1" style={{ color: 'var(--jet-mid)' }}>{statsState.error}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleRecargarStats}
            className="btn btn-primary w-full sm:w-auto !min-h-[44px] shrink-0"
          >
            <RefreshCw size={15} aria-hidden="true" />
            Reintentar
          </button>
        </div>
      ) : stats ? (
        <>
          {esVacio && (
            <div
              role="status"
              className="rounded-xl p-4 flex items-center gap-3 text-sm"
              style={{ background: 'var(--porcelain)', border: '0.5px solid var(--border-md)', color: 'var(--ash)' }}
            >
              <Inbox size={18} className="shrink-0" aria-hidden="true" />
              <span>
                No hay alumnos cobrables registrados en este universo.
                {totalBecados > 0 ? ` Hay ${totalBecados} alumno(s) becado(s) activo(s).` : ''}
              </span>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <StatCard
              title="Solventes"
              value={solventes}
              subtitle={totalCobrables > 0 ? `${Math.round((solventes / totalCobrables) * 100)}% de ${totalCobrables} cobrables` : 'Sin cobrables'}
              icon={<CheckCircle2 size={16} />}
              color="var(--pb)"
            />
            <StatCard
              title="En Mora"
              value={morosos}
              subtitle={totalCobrables > 0 ? `${Math.round((morosos / totalCobrables) * 100)}% de ${totalCobrables} cobrables` : 'Sin cobrables'}
              icon={<AlertCircle size={16} />}
              color="var(--red)"
            />
            <StatCard
              title="Total cobrable"
              value={totalCobrables}
              subtitle="Sin becados (solventes + morosos)"
              icon={<Users size={16} />}
              color="var(--jet)"
            />
            <StatCard
              title="Total activos"
              value={totalActivos}
              subtitle={
                totalBecados > 0
                  ? `Incluye ${totalBecados} becado${totalBecados === 1 ? '' : 's'}`
                  : 'Sin becados registrados'
              }
              icon={<GraduationCap size={16} />}
              color="var(--violet, #6d28d9)"
            />
          </div>
        </>
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-6">
          <form
            onSubmit={handleSearchSubmit}
            className="rounded-xl p-3 sm:p-4 space-y-2"
            style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}
          >
            <label
              htmlFor="buscar-cedula-cobranza"
              className="block text-xs font-medium"
              style={{ color: 'var(--ash)' }}
            >
              Buscar por cédula del representante o alumno
            </label>
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <div className="relative flex-1 min-w-0">
                <Search
                  className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  style={{ color: 'var(--ash)' }}
                  size={16}
                  aria-hidden="true"
                />
                <input
                  id="buscar-cedula-cobranza"
                  type="text"
                  placeholder="Ej. V12345678..."
                  className="w-full min-h-[44px] px-3 py-2 pl-9 rounded-lg outline-none"
                  style={{
                    color: 'var(--jet)',
                    fontSize: '16px',
                    background: 'var(--bg)',
                    border: '0.5px solid var(--border-md)',
                  }}
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                />
              </div>
              <button
                type="submit"
                disabled={searchState.status === 'loading' || !searchTerm.trim()}
                className="btn btn-primary w-full sm:w-auto !min-h-[44px] whitespace-nowrap"
              >
                {searchState.status === 'loading' ? (
                  <Loader2 size={16} className="animate-spin" aria-hidden="true" />
                ) : (
                  <Search size={16} aria-hidden="true" />
                )}
                Buscar
              </button>
            </div>
          </form>

          {searchState.status === 'empty' && (
            <div
              role="status"
              className="rounded-xl p-5 text-center space-y-1"
              style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}
            >
              <p className="text-sm font-medium" style={{ color: 'var(--jet)' }}>
                Sin resultados para «{searchState.lastQuery}»
              </p>
              <p className="text-xs" style={{ color: 'var(--ash)' }}>
                No se encontraron alumnos asociados a esa cédula. Verifica el número e intenta nuevamente.
              </p>
            </div>
          )}

          {searchState.status === 'error' && (
            <div
              role="alert"
              className="rounded-xl p-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"
              style={{ background: 'var(--red-light)', border: '1px solid var(--red)', color: 'var(--jet)' }}
            >
              <div className="flex items-start gap-2.5 min-w-0">
                <AlertCircle size={18} className="shrink-0 mt-0.5" style={{ color: 'var(--red)' }} aria-hidden="true" />
                <div className="min-w-0">
                  <p className="text-sm font-semibold">Error al consultar la cédula</p>
                  <p className="text-xs mt-0.5" style={{ color: 'var(--jet-mid)' }}>{searchState.error}</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => ejecutarBusqueda(searchState.lastQuery || searchTerm)}
                className="btn btn-secondary w-full sm:w-auto !min-h-[44px] shrink-0"
              >
                Reintentar
              </button>
            </div>
          )}

          {searchResult && searchResult.alumnos.map((alu) => (
            <div
              key={alu.id}
              className="rounded-xl overflow-hidden"
              style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}
            >
              <div
                className="px-4 sm:px-5 py-4 flex flex-wrap justify-between items-center gap-2"
                style={{ borderBottom: '0.5px solid var(--border)' }}
              >
                <div className="min-w-0">
                  <h2 className="text-sm font-medium truncate" style={{ color: 'var(--jet)' }}>
                    {alu.nombre_completo}
                  </h2>
                  <p className="text-xs" style={{ color: 'var(--ash)' }}>{alu.grado}</p>
                </div>
                <span
                  className="px-2.5 py-1 text-[10px] font-bold rounded-full uppercase tracking-wider"
                  style={{
                    background: alu.estatus === 'solvente' ? '#dcfce7' : 'var(--red-light)',
                    color: alu.estatus === 'solvente' ? '#16a34a' : 'var(--red)',
                  }}
                >
                  {alu.estatus}
                </span>
              </div>

              <TablaScroll>
                <table className="w-full min-w-[420px] text-left">
                  <thead>
                    <tr style={{ background: 'var(--porcelain)', borderBottom: '0.5px solid var(--border-md)' }}>
                      {['Mes / Año', 'Monto USD', 'Status'].map((h) => (
                        <th
                          key={h}
                          className="px-4 sm:px-5 py-3 text-[11px] uppercase tracking-widest"
                          style={{ color: 'var(--ash)' }}
                        >
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {alu.mensualidades_pendientes?.length ? (
                      alu.mensualidades_pendientes.map((m) => (
                        <tr
                          key={m.id}
                          style={{ borderBottom: '0.5px solid var(--border)', background: 'var(--porcelain)' }}
                        >
                          <td className="px-4 sm:px-5 py-3 text-sm font-medium" style={{ color: 'var(--jet)' }}>
                            {m.mes} {m.anio}
                          </td>
                          <td className="px-4 sm:px-5 py-3 text-sm font-mono tabular-nums" style={{ color: 'var(--jet)' }}>
                            ${(Number(m.monto_usd) || 0).toFixed(2)}
                          </td>
                          <td className="px-4 sm:px-5 py-3">
                            <span className="text-[10px] font-bold uppercase flex items-center gap-1" style={{ color: 'var(--red)' }}>
                              <AlertCircle size={12} aria-hidden="true" /> Pendiente
                            </span>
                          </td>
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td colSpan={3} className="px-4 sm:px-5 py-4 text-sm text-center" style={{ color: 'var(--ash)' }}>
                          Sin mensualidades pendientes.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </TablaScroll>
            </div>
          ))}
        </div>

        <div className="space-y-4">
          {searchResult && (
            <div className="rounded-xl p-5 text-white" style={{ background: 'var(--pb)' }}>
              <p className="text-[10px] uppercase tracking-widest opacity-80">Total Deuda</p>
              <p className="text-3xl font-bold mt-1 tabular-nums">
                ${(Number(searchResult.monto_total_deuda) || 0).toFixed(2)}
              </p>
              <button
                type="button"
                onClick={() => navigate(`/cobranza?cedula=${encodeURIComponent(searchState.lastQuery || searchTerm.trim())}`)}
                className="w-full min-h-[44px] py-2.5 bg-white rounded-lg text-sm font-medium mt-6 flex items-center justify-center gap-2"
                style={{ color: 'var(--pb)' }}
              >
                Registrar Pago <CreditCard size={15} aria-hidden="true" />
              </button>
            </div>
          )}

          <div className="rounded-xl p-5" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
            <h2 className="text-[11px] uppercase tracking-widest mb-4" style={{ color: 'var(--ash)' }}>
              Acciones
            </h2>
            <div className="space-y-2">
              <ActionButton
                label="Corte de Caja Diaria"
                icon={<Download size={15} aria-hidden="true" />}
                onClick={() => navigate('/reportes')}
              />
              {puedeVerAuditoria && (
                <ActionButton
                  label="Consultar Auditoría"
                  icon={<ShieldCheck size={15} aria-hidden="true" />}
                  onClick={() => navigate('/auditoria')}
                />
              )}
              <ActionButton
                label="Conciliador Bancario"
                icon={<CreditCard size={15} aria-hidden="true" />}
                onClick={() => navigate('/conciliador')}
              />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

const StatCard = ({ title, value, subtitle, icon, color }) => (
  <div className="p-4 rounded-xl" style={{ border: '0.5px solid var(--border-md)', background: 'var(--porcelain)' }}>
    <div className="flex justify-between items-center mb-2">
      <div className="p-2 rounded-lg" style={{ background: 'var(--bg)', color }} aria-hidden="true">
        {icon}
      </div>
      <ArrowUpRight className="w-4 h-4" style={{ color: 'var(--ash)' }} aria-hidden="true" />
    </div>
    <p className="text-[11px] uppercase tracking-widest" style={{ color: 'var(--ash)' }}>{title}</p>
    <p className="text-2xl font-bold tabular-nums mt-0.5" style={{ color: 'var(--jet)' }}>{value}</p>
    {subtitle && (
      <p className="text-xs mt-1" style={{ color: 'var(--ash)' }}>{subtitle}</p>
    )}
  </div>
);

const ActionButton = ({ label, icon, onClick }) => (
  <button
    type="button"
    onClick={onClick}
    className="w-full min-h-[44px] flex items-center gap-3 px-4 py-2.5 rounded-lg text-sm font-medium transition-all"
    style={{ border: '0.5px solid var(--border-md)', color: 'var(--jet)', background: '#fff' }}
  >
    {icon}
    <span>{label}</span>
  </button>
);

export default CobranzaDashboard;
