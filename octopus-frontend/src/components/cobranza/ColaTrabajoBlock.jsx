import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  FileCheck2,
  Search,
  AlertCircle,
  ArrowRight,
  CreditCard,
  Loader2,
  RefreshCw,
  X,
  CheckCircle2,
  Sparkles,
} from 'lucide-react';
import { Card } from '../ui/Card';
import { TablaScroll } from '../ui/TablaScroll';
import { fmt } from '../../utils/format';

const SkeletonList = () => (
  <div className="space-y-2.5 animate-pulse" aria-label="Cargando cola de trabajo">
    {[1, 2, 3, 4].map((i) => (
      <div key={i} className="h-14 rounded-xl" style={{ background: 'var(--border)' }} />
    ))}
  </div>
);

export function ColaTrabajoBlock({
  pendientesOperativos,
  ciActiva,
  bandeja = [],
  morososFallback = [],
  loading,
  error,
  onReintentar,
  busqueda,
  sedeId,
}) {
  const navigate = useNavigate();
  const [termino, setTermino] = useState('');

  const comprobantesPorRevisar = Number(pendientesOperativos?.comprobantes_por_revisar ?? 0);
  const comprobantesMonto = Number(pendientesOperativos?.comprobantes_monto_usd ?? 0);
  const comprobantesAntiguoDias = pendientesOperativos?.comprobantes_mas_antiguo_dias;
  const pagosEnRevision = Number(pendientesOperativos?.pagos_en_revision ?? 0);

  const sedeQuery = sedeId ? `?sede=${sedeId}` : '';

  const handleSubmit = (e) => {
    e.preventDefault();
    busqueda?.buscar?.(termino);
  };

  const handleLimpiar = () => {
    setTermino('');
    busqueda?.limpiar?.();
  };

  const alumnosResultado = Array.isArray(busqueda?.resultado?.alumnos)
    ? busqueda.resultado.alumnos
    : [];

  return (
    <div className="space-y-5">
      {/* 1. Pendientes operativos: Comprobantes por revisar */}
      <Card
        titulo="Pendientes operativos"
        subtitulo="Comprobantes y pagos que requieren revisión manual"
      >
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <div
              className="w-10 h-10 rounded-xl flex items-center justify-center flex-shrink-0"
              style={{
                background: comprobantesPorRevisar > 0 ? 'var(--yellow-light)' : 'var(--green-light)',
                color: comprobantesPorRevisar > 0 ? 'var(--amber-ink)' : 'var(--green)',
              }}
            >
              <FileCheck2 size={18} aria-hidden="true" />
            </div>
            <div>
              <p className="text-sm font-semibold tabular-nums" style={{ color: 'var(--jet)' }}>
                {comprobantesPorRevisar > 0
                  ? `${fmt(comprobantesPorRevisar)} comprobante${comprobantesPorRevisar === 1 ? '' : 's'} por revisar`
                  : 'Sin comprobantes pendientes'}
              </p>
              <p className="text-xs mt-0.5 tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                {comprobantesPorRevisar > 0 ? (
                  <>
                    Monto acumulado: <strong>${fmt(comprobantesMonto, 2)}</strong>
                    {comprobantesAntiguoDias != null && (
                      <> · Más antiguo: {fmt(comprobantesAntiguoDias)} d</>
                    )}
                    {pagosEnRevision > 0 && (
                      <> · {fmt(pagosEnRevision)} pagos en revisión</>
                    )}
                  </>
                ) : (
                  pagosEnRevision > 0
                    ? `${fmt(pagosEnRevision)} pago${pagosEnRevision === 1 ? '' : 's'} en revisión`
                    : 'Todos los comprobantes reportados están al día.'
                )}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => navigate(`/comprobantes/revision${sedeQuery}`)}
            className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-4 py-2 min-h-[44px] rounded-lg text-sm font-medium cursor-pointer transition-colors"
            style={{
              background: comprobantesPorRevisar > 0 ? 'var(--pb)' : 'var(--porcelain)',
              color: comprobantesPorRevisar > 0 ? '#ffffff' : 'var(--jet)',
              border: comprobantesPorRevisar > 0 ? '1px solid var(--pb)' : '1px solid var(--border-md)',
            }}
          >
            Revisar comprobantes
            <ArrowRight size={14} aria-hidden="true" />
          </button>
        </div>
      </Card>

      {/* 2. Cola priorizada (Cobranza Inteligente ON vs Fallback Morosos) */}
      <Card
        titulo={ciActiva ? 'Cola priorizada de gestión' : 'Alumnos con mayor atraso'}
        subtitulo={
          ciActiva
            ? 'Casos priorizados por Cobranza Inteligente'
            : 'Cobranza Inteligente inactiva — mostrando morosos prioritarios'
        }
        accion={
          <button
            type="button"
            onClick={() => navigate(ciActiva ? `/cobranza/inteligente/gestion${sedeQuery}` : `/morosos${sedeQuery}`)}
            className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-2 min-h-[44px] rounded-lg text-xs font-medium cursor-pointer"
            style={{
              background: 'var(--pb-light)',
              color: 'var(--pb-mid)',
            }}
          >
            {ciActiva ? 'Abrir gestión' : 'Ver todos los morosos'}
            <ArrowRight size={13} aria-hidden="true" />
          </button>
        }
      >
        {loading ? (
          <SkeletonList />
        ) : error ? (
          <div
            className="rounded-xl p-6 text-center flex flex-col items-center gap-3"
            style={{ background: 'var(--bg)', border: '1px solid var(--border)' }}
          >
            <AlertCircle size={22} style={{ color: 'var(--red)' }} aria-hidden="true" />
            <p className="text-sm" style={{ color: 'var(--jet)' }}>
              No se pudo cargar la cola de trabajo.
            </p>
            <button
              type="button"
              onClick={onReintentar}
              className="inline-flex items-center gap-1.5 px-4 py-2 min-h-[44px] rounded-lg text-sm font-medium cursor-pointer"
              style={{
                background: 'var(--porcelain)',
                border: '1px solid var(--border-md)',
                color: 'var(--jet)',
              }}
            >
              <RefreshCw size={14} aria-hidden="true" />
              Reintentar
            </button>
          </div>
        ) : ciActiva ? (
          bandeja.length === 0 ? (
            <div className="rounded-xl p-6 text-center flex flex-col items-center gap-2" style={{ background: 'var(--bg)' }}>
              <CheckCircle2 size={24} style={{ color: 'var(--green)' }} aria-hidden="true" />
              <p className="text-sm font-medium" style={{ color: 'var(--jet)' }}>
                Sin casos pendientes en bandeja
              </p>
            </div>
          ) : (
            <ul className="divide-y" style={{ borderColor: 'var(--border)' }}>
              {bandeja.map((caso, idx) => {
                const rep = caso.representante ?? {};
                const repId = rep.id ?? caso.representante_id;
                const nombre = rep.nombre || caso.nombre || 'Representante';
                const saldo = Number(caso.saldo_total_usd ?? caso.deuda_usd ?? 0);
                const dias = Number(caso.dias_mora_max ?? caso.dias_atraso ?? 0);
                const accionTxt = caso.accion_sugerida?.texto;
                return (
                  <li
                    key={repId ?? idx}
                    className="py-3 first:pt-0 last:pb-0 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-sm font-semibold truncate" style={{ color: 'var(--jet)' }}>
                          {nombre}
                        </span>
                        {caso.puntaje != null && (
                          <span
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium tabular-nums"
                            style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)' }}
                          >
                            <Sparkles size={10} aria-hidden="true" />
                            {fmt(caso.puntaje)} pts
                          </span>
                        )}
                      </div>
                      <p className="text-xs mt-0.5 tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                        Deuda: <strong style={{ color: 'var(--red)' }}>${fmt(saldo, 2)}</strong>
                        {dias > 0 && <> · {fmt(dias)} días mora</>}
                        {accionTxt && <> · {accionTxt}</>}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        navigate(
                          repId
                            ? `/cobranza/inteligente/representantes/${repId}`
                            : `/cobranza/inteligente/gestion${sedeQuery}`
                        )
                      }
                      className="w-full sm:w-auto inline-flex items-center justify-center gap-1 px-3 py-2 min-h-[44px] rounded-lg text-xs font-medium cursor-pointer flex-shrink-0"
                      style={{
                        background: 'var(--porcelain)',
                        border: '1px solid var(--border-md)',
                        color: 'var(--jet)',
                      }}
                    >
                      Gestionar
                      <ArrowRight size={12} aria-hidden="true" />
                    </button>
                  </li>
                );
              })}
            </ul>
          )
        ) : morososFallback.length === 0 ? (
          <div className="rounded-xl p-6 text-center flex flex-col items-center gap-2" style={{ background: 'var(--bg)' }}>
            <CheckCircle2 size={24} style={{ color: 'var(--green)' }} aria-hidden="true" />
            <p className="text-sm font-medium" style={{ color: 'var(--jet)' }}>
              Sin alumnos en mora
            </p>
          </div>
        ) : (
          <ul className="divide-y" style={{ borderColor: 'var(--border)' }}>
            {morososFallback.map((alu, idx) => {
              const nombre =
                alu.nombre_completo ||
                [alu.nombre, alu.apellido].filter(Boolean).join(' ') ||
                'Alumno';
              const deuda = Number(alu.deuda_total_usd ?? alu.deuda_usd ?? 0);
              const dias = Number(alu.dias_atraso ?? 0);
              const cedula = alu.representante_cedula || alu.cedula_escolar || alu.cedula || '';
              return (
                <li
                  key={alu.id ?? cedula ?? idx}
                  className="py-3 first:pt-0 last:pb-0 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0">
                    <p className="text-sm font-semibold truncate" style={{ color: 'var(--jet)' }}>
                      {nombre}
                    </p>
                    <p className="text-xs mt-0.5 tabular-nums" style={{ color: 'var(--jet-mid)' }}>
                      {alu.grado_seccion || alu.grado ? `${alu.grado_seccion || alu.grado} · ` : ''}
                      Deuda: <strong style={{ color: 'var(--red)' }}>${fmt(deuda, 2)}</strong>
                      {dias > 0 && <> · {fmt(dias)} d atraso</>}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      navigate(
                        cedula
                          ? `/cobranza?cedula=${encodeURIComponent(cedula)}`
                          : `/morosos${sedeQuery}`
                      )
                    }
                    className="w-full sm:w-auto inline-flex items-center justify-center gap-1 px-3 py-2 min-h-[44px] rounded-lg text-xs font-medium cursor-pointer flex-shrink-0"
                    style={{
                      background: 'var(--porcelain)',
                      border: '1px solid var(--border-md)',
                      color: 'var(--jet)',
                    }}
                  >
                    <CreditCard size={12} aria-hidden="true" />
                    Cobrar
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </Card>

      {/* 3. Buscador rápido con botón explícito */}
      <Card
        titulo="Buscador rápido"
        subtitulo="Consulta deuda por cédula de representante o alumno"
      >
        <form onSubmit={handleSubmit} className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-3">
          <div className="relative flex-1">
            <Search
              size={16}
              className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
              style={{ color: 'var(--jet-mid)' }}
              aria-hidden="true"
            />
            <input
              type="text"
              value={termino}
              onChange={(e) => setTermino(e.target.value)}
              placeholder="Cédula de representante o alumno..."
              aria-label="Buscar cédula de representante o alumno"
              className="w-full pl-9 pr-9 py-2.5 min-h-[44px] rounded-lg text-sm outline-none"
              style={{
                background: 'var(--bg)',
                border: '1px solid var(--border-md)',
                color: 'var(--jet)',
              }}
            />
            {termino && (
              <button
                type="button"
                onClick={handleLimpiar}
                aria-label="Limpiar búsqueda"
                className="absolute right-2 top-1/2 -translate-y-1/2 p-1.5 rounded-md cursor-pointer"
                style={{ color: 'var(--jet-mid)' }}
              >
                <X size={14} aria-hidden="true" />
              </button>
            )}
          </div>

          <button
            type="submit"
            disabled={busqueda?.loading || !termino.trim()}
            className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-5 py-2.5 min-h-[44px] rounded-lg text-sm font-medium cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
            style={{ background: 'var(--pb)', color: '#ffffff' }}
          >
            {busqueda?.loading ? (
              <Loader2 size={15} className="animate-spin" aria-hidden="true" />
            ) : (
              <Search size={15} aria-hidden="true" />
            )}
            Buscar
          </button>
        </form>

        {/* Resultados de búsqueda */}
        <div className="mt-4">
          {busqueda?.loading && (
            <div className="py-6 flex items-center justify-center gap-2 text-sm" style={{ color: 'var(--jet-mid)' }}>
              <Loader2 size={16} className="animate-spin" aria-hidden="true" />
              Buscando estado de cuenta...
            </div>
          )}

          {!busqueda?.loading && busqueda?.error && (
            <div
              className="rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
              style={{ background: 'var(--red-light)', color: 'var(--red)' }}
              role="alert"
            >
              <div className="flex items-center gap-2 text-sm">
                <AlertCircle size={16} aria-hidden="true" />
                <span>Error de conexión al buscar «{busqueda.ultimaConsulta}».</span>
              </div>
              <button
                type="button"
                onClick={() => busqueda.buscar(busqueda.ultimaConsulta)}
                className="px-3 py-1.5 min-h-[44px] rounded-lg text-xs font-semibold cursor-pointer"
                style={{ background: 'var(--porcelain)', color: 'var(--jet)', border: '1px solid var(--border-md)' }}
              >
                Reintentar
              </button>
            </div>
          )}

          {!busqueda?.loading && !busqueda?.error && busqueda?.realizada && alumnosResultado.length === 0 && (
            <p className="text-sm py-4 text-center" style={{ color: 'var(--jet-mid)' }}>
              No se encontraron alumnos para «{busqueda.ultimaConsulta}».
            </p>
          )}

          {!busqueda?.loading && !busqueda?.error && alumnosResultado.length > 0 && (
            <div className="space-y-4">
              <div
                className="rounded-xl p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3"
                style={{ background: 'var(--pb-light)', border: '1px solid var(--border)' }}
              >
                <div>
                  <p className="text-xs font-medium uppercase tracking-wider" style={{ color: 'var(--pb-mid)' }}>
                    Deuda total encontrada
                  </p>
                  <p className="text-2xl font-bold tabular-nums mt-0.5" style={{ color: 'var(--jet)' }}>
                    ${fmt(busqueda.resultado?.monto_total_deuda, 2)}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() =>
                    navigate(`/cobranza?cedula=${encodeURIComponent(busqueda.ultimaConsulta)}`)
                  }
                  className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2 min-h-[44px] rounded-lg text-sm font-medium cursor-pointer"
                  style={{ background: 'var(--pb)', color: '#ffffff' }}
                >
                  <CreditCard size={15} aria-hidden="true" />
                  Registrar pago
                </button>
              </div>

              {alumnosResultado.map((alu) => {
                const pendientes = Array.isArray(alu.mensualidades_pendientes)
                  ? alu.mensualidades_pendientes
                  : [];
                const esSolvente = String(alu.estatus).toLowerCase() === 'solvente';
                return (
                  <div
                    key={alu.id}
                    className="rounded-xl overflow-hidden"
                    style={{ border: '1px solid var(--border-md)', background: 'var(--porcelain)' }}
                  >
                    <div
                      className="px-4 py-3 flex items-center justify-between gap-2"
                      style={{ borderBottom: '1px solid var(--border)' }}
                    >
                      <div className="min-w-0">
                        <h4 className="text-sm font-semibold truncate" style={{ color: 'var(--jet)' }}>
                          {alu.nombre_completo}
                        </h4>
                        {alu.grado && (
                          <p className="text-xs" style={{ color: 'var(--jet-mid)' }}>
                            {alu.grado}
                          </p>
                        )}
                      </div>
                      <span
                        className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold uppercase"
                        style={{
                          background: esSolvente ? 'var(--green-light)' : 'var(--red-light)',
                          color: esSolvente ? 'var(--green)' : 'var(--red)',
                        }}
                      >
                        {alu.estatus || '—'}
                      </span>
                    </div>

                    {pendientes.length === 0 ? (
                      <p className="px-4 py-3 text-xs" style={{ color: 'var(--jet-mid)' }}>
                        Sin mensualidades pendientes.
                      </p>
                    ) : (
                      <TablaScroll>
                        <table className="w-full min-w-[420px] text-left text-sm">
                          <thead>
                            <tr style={{ borderBottom: '1px solid var(--border)' }}>
                              <th className="px-4 py-2 text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--jet-mid)' }}>
                                Mes / Año
                              </th>
                              <th className="px-4 py-2 text-xs font-semibold uppercase tracking-wider text-right" style={{ color: 'var(--jet-mid)' }}>
                                Monto USD
                              </th>
                              <th className="px-4 py-2 text-xs font-semibold uppercase tracking-wider text-right" style={{ color: 'var(--jet-mid)' }}>
                                Estado
                              </th>
                            </tr>
                          </thead>
                          <tbody>
                            {pendientes.map((m) => (
                              <tr key={m.id} style={{ borderBottom: '1px solid var(--border)' }}>
                                <td className="px-4 py-2.5 font-medium" style={{ color: 'var(--jet)' }}>
                                  {m.mes} {m.anio}
                                </td>
                                <td className="px-4 py-2.5 text-right font-semibold tabular-nums" style={{ color: 'var(--jet)' }}>
                                  ${fmt(m.monto_usd, 2)}
                                </td>
                                <td className="px-4 py-2.5 text-right">
                                  <span className="text-xs font-semibold" style={{ color: 'var(--red)' }}>
                                    Pendiente
                                  </span>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </TablaScroll>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}

export default ColaTrabajoBlock;
