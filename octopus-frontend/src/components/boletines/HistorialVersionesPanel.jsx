import { useCallback, useEffect, useState } from 'react';
import { format, isValid, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';
import {
  Clock,
  Download,
  FileCheck2,
  History,
  Loader2,
  RefreshCw,
} from 'lucide-react';
import { toast } from 'react-toastify';
import { Card } from '../ui/Card';
import { TablaScroll } from '../ui/TablaScroll';
import {
  getLoteBoletinDatosPdf,
  getVersionesLoteBoletin,
  registrarDescargaInternaLote,
} from '../../api/boletines.service';
import { generarLoteBoletinesPDF } from '../../utils/boletinPdf';

const ETIQUETA_ACCION = {
  creado: 'Lote creado',
  creacion: 'Lote creado',
  lote_creado: 'Lote creado',
  aprobado: 'Lote aprobado',
  aprobacion: 'Lote aprobado',
  lote_aprobado: 'Lote aprobado',
  publicado: 'Publicado para representantes',
  publicacion: 'Publicado para representantes',
  lote_publicado: 'Publicado para representantes',
  reabierto: 'Lote reabierto',
  reapertura: 'Lote reabierto',
  lote_reabierto: 'Lote reabierto',
  descarga_interna: 'Descarga interna de PDF',
  descarga_pdf: 'Descarga interna de PDF',
  exclusion_estudiante: 'Estudiante excluido',
  inclusion_estudiante: 'Estudiante re-incluido',
  estudiantes_actualizados: 'Estudiantes actualizados',
};

const formatearAccion = (accion) => {
  if (!accion) return 'Evento';
  const clave = String(accion).toLowerCase().trim();
  if (ETIQUETA_ACCION[clave]) return ETIQUETA_ACCION[clave];
  const limpio = clave.replace(/_/g, ' ');
  return limpio.charAt(0).toUpperCase() + limpio.slice(1);
};

const formatearFecha = (iso) => {
  if (!iso) return '—';
  const parsed = typeof iso === 'string' ? parseISO(iso) : new Date(iso);
  if (!isValid(parsed)) return '—';
  return format(parsed, "dd 'de' MMM yyyy, HH:mm", { locale: es });
};

const extraerMensajeError = (error, fallback) => {
  const data = error?.response?.data;
  if (!data) return fallback;
  if (typeof data.error === 'string' && data.error.trim()) return data.error;
  if (typeof data.detail === 'string' && data.detail.trim()) return data.detail;
  return fallback;
};

const estadoVersion = (v) => {
  if (v.publicada) {
    return { label: 'Publicada', bg: '#f0fdf4', color: '#166534', border: '#86efac' };
  }
  if (v.suspendida_en) {
    return { label: 'Suspendida', bg: '#fffbeb', color: '#92400e', border: '#fde68a' };
  }
  return { label: 'Aprobada', bg: '#eff6ff', color: '#1e40af', border: '#bfdbfe' };
};

export function HistorialVersionesPanel({ loteId, refreshKey = 0, institucion = {} }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [descargandoVersion, setDescargandoVersion] = useState(null);

  const cargarHistorial = useCallback(
    async (signal) => {
      if (!loteId) {
        setData(null);
        return;
      }
      setLoading(true);
      try {
        const res = await getVersionesLoteBoletin(loteId, signal);
        if (signal?.aborted) return;
        setData(res.data || { versiones: [], auditoria: [] });
      } catch (error) {
        if (error.code !== 'ERR_CANCELED' && !signal?.aborted) {
          toast.error(extraerMensajeError(error, 'No se pudo cargar el historial de versiones y auditoría.'));
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [loteId],
  );

  useEffect(() => {
    const controller = new AbortController();
    cargarHistorial(controller.signal);
    return () => controller.abort();
  }, [cargarHistorial, refreshKey]);

  const handleDescargarVersion = async (numeroVersion) => {
    if (!loteId || !numeroVersion) return;
    setDescargandoVersion(numeroVersion);
    try {
      const res = await getLoteBoletinDatosPdf(loteId, { version: numeroVersion });
      const datos = res.data;
      if (!datos?.estudiantes?.length) {
        toast.error('Esta versión no contiene estudiantes para generar el PDF.');
        return;
      }
      generarLoteBoletinesPDF(datos, { descargar: true, institucion });
      Promise.resolve(
        registrarDescargaInternaLote(loteId, {
          version: numeroVersion,
          origen: 'historial_versiones',
        }),
      ).catch(() => {});
      toast.success(`PDF de la versión v${numeroVersion} generado correctamente.`);
    } catch (error) {
      toast.error(
        extraerMensajeError(error, `No se pudo descargar el PDF de la versión v${numeroVersion}.`),
      );
    } finally {
      setDescargandoVersion(null);
    }
  };

  const versiones = data?.versiones || [];
  const auditoria = data?.auditoria || [];

  return (
    <div className="space-y-4">
      {/* Tabla de versiones aprobadas */}
      <Card>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between mb-4">
          <div className="flex items-center gap-2">
            <FileCheck2 size={18} style={{ color: 'var(--pb)' }} aria-hidden="true" />
            <h3 className="text-sm sm:text-base font-semibold" style={{ color: 'var(--jet)' }}>
              Versiones aprobadas ({versiones.length})
            </h3>
          </div>
          <button
            type="button"
            onClick={() => cargarHistorial()}
            disabled={loading}
            className="w-full sm:w-auto min-h-[38px] inline-flex items-center justify-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-lg"
            style={{ color: 'var(--pb)', background: 'var(--surface)', border: '1px solid var(--border)' }}
          >
            <RefreshCw size={13} className={loading ? 'animate-spin' : ''} aria-hidden="true" />
            Actualizar historial
          </button>
        </div>

        {loading && !data ? (
          <div className="space-y-2 animate-pulse" aria-busy="true" aria-label="Cargando versiones">
            <div className="h-10 rounded-lg" style={{ background: 'var(--border)' }} />
            <div className="h-10 rounded-lg" style={{ background: 'var(--border)' }} />
          </div>
        ) : versiones.length === 0 ? (
          <p className="text-sm py-3" style={{ color: 'var(--ash)' }}>
            Este lote aún no tiene versiones aprobadas. Cuando Dirección apruebe el lote se generará el primer snapshot inmutable (v1).
          </p>
        ) : (
          <TablaScroll>
            <table className="w-full min-w-[720px] border-collapse text-sm">
              <thead>
                <tr
                  style={{
                    background: 'var(--surface)',
                    borderBottom: '1px solid var(--border-md)',
                  }}
                >
                  <th className="px-3 py-2.5 text-left text-xs uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
                    Versión
                  </th>
                  <th className="px-3 py-2.5 text-left text-xs uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
                    Estado
                  </th>
                  <th className="px-3 py-2.5 text-left text-xs uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
                    Aprobación
                  </th>
                  <th className="px-3 py-2.5 text-left text-xs uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
                    Publicación / Suspensión
                  </th>
                  <th className="px-3 py-2.5 text-right text-xs uppercase tracking-wider font-semibold" style={{ color: 'var(--ash)' }}>
                    PDF
                  </th>
                </tr>
              </thead>
              <tbody>
                {versiones.map((v) => {
                  const badge = estadoVersion(v);
                  const descargandoEsta = descargandoVersion === v.numero_version;
                  return (
                    <tr
                      key={v.id ?? v.numero_version}
                      style={{ borderBottom: '0.5px solid var(--border)' }}
                    >
                      <td className="px-3 py-3 align-top">
                        <span className="font-bold tabular-nums" style={{ color: 'var(--jet)' }}>
                          v{v.numero_version}
                        </span>
                        {v.total_estudiantes !== undefined && v.total_estudiantes !== null && (
                          <p className="text-xs mt-0.5" style={{ color: 'var(--ash)' }}>
                            {v.total_estudiantes} estudiante(s)
                          </p>
                        )}
                      </td>
                      <td className="px-3 py-3 align-top">
                        <span
                          className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold"
                          style={{
                            background: badge.bg,
                            color: badge.color,
                            border: `1px solid ${badge.border}`,
                          }}
                        >
                          {badge.label}
                        </span>
                      </td>
                      <td className="px-3 py-3 align-top">
                        <p className="text-xs sm:text-sm font-medium" style={{ color: 'var(--jet)' }}>
                          {v.aprobado_por_nombre || 'Dirección'}
                        </p>
                        <p className="text-xs mt-0.5" style={{ color: 'var(--ash)' }}>
                          {formatearFecha(v.aprobado_en)}
                        </p>
                      </td>
                      <td className="px-3 py-3 align-top space-y-1">
                        {v.publicada_en && (
                          <p className="text-xs" style={{ color: '#166534' }}>
                            <strong>Publicada:</strong>{' '}
                            {v.publicada_por_nombre ? `${v.publicada_por_nombre} · ` : ''}
                            {formatearFecha(v.publicada_en)}
                          </p>
                        )}
                        {v.suspendida_en && (
                          <div className="text-xs" style={{ color: '#92400e' }}>
                            <p>
                              <strong>Suspendida:</strong>{' '}
                              {v.suspendida_por_nombre ? `${v.suspendida_por_nombre} · ` : ''}
                              {formatearFecha(v.suspendida_en)}
                            </p>
                            {v.motivo_reapertura && (
                              <p className="mt-0.5 italic" style={{ color: '#78350f' }}>
                                Motivo: {v.motivo_reapertura}
                              </p>
                            )}
                          </div>
                        )}
                        {!v.publicada_en && !v.suspendida_en && (
                          <span className="text-xs" style={{ color: 'var(--ash)' }}>
                            Pendiente de publicación
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-3 align-top text-right">
                        <button
                          type="button"
                          onClick={() => handleDescargarVersion(v.numero_version)}
                          disabled={descargandoVersion !== null}
                          aria-label={`Descargar PDF versión v${v.numero_version}`}
                          className="min-h-[38px] inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors disabled:opacity-50"
                          style={{
                            background: 'var(--surface)',
                            border: '1px solid var(--border-md)',
                            color: 'var(--pb)',
                          }}
                        >
                          {descargandoEsta ? (
                            <Loader2 size={14} className="animate-spin" aria-hidden="true" />
                          ) : (
                            <Download size={14} aria-hidden="true" />
                          )}
                          {descargandoEsta ? 'Generando...' : 'Descargar PDF'}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </TablaScroll>
        )}
      </Card>

      {/* Bitácora de auditoría */}
      <Card>
        <div className="flex items-center gap-2 mb-4">
          <History size={18} style={{ color: 'var(--pb)' }} aria-hidden="true" />
          <h3 className="text-sm sm:text-base font-semibold" style={{ color: 'var(--jet)' }}>
            Bitácora de auditoría ({auditoria.length})
          </h3>
        </div>

        {loading && !data ? (
          <div className="space-y-2 animate-pulse" aria-busy="true" aria-label="Cargando auditoría">
            <div className="h-12 rounded-lg" style={{ background: 'var(--border)' }} />
            <div className="h-12 rounded-lg" style={{ background: 'var(--border)' }} />
          </div>
        ) : auditoria.length === 0 ? (
          <p className="text-sm py-2" style={{ color: 'var(--ash)' }}>
            Aún no hay eventos registrados en la bitácora de auditoría de este lote.
          </p>
        ) : (
          <ol className="space-y-2.5">
            {auditoria.map((item) => (
              <li
                key={item.id ?? `${item.accion}-${item.creado_en}`}
                className="rounded-xl p-3 flex flex-col gap-1 sm:flex-row sm:items-start sm:justify-between"
                style={{ background: 'var(--surface)', border: '0.5px solid var(--border)' }}
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs sm:text-sm font-semibold" style={{ color: 'var(--jet)' }}>
                      {formatearAccion(item.accion)}
                    </span>
                    {item.version_numero !== undefined && item.version_numero !== null && (
                      <span
                        className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold tabular-nums"
                        style={{ background: '#eff6ff', color: '#1e40af', border: '1px solid #bfdbfe' }}
                      >
                        v{item.version_numero}
                      </span>
                    )}
                  </div>
                  <p className="text-xs" style={{ color: 'var(--jet-mid)' }}>
                    Usuario: <strong>{item.usuario_nombre || 'Sistema'}</strong>
                  </p>
                  {item.motivo && (
                    <p className="text-xs" style={{ color: '#92400e' }}>
                      Motivo: {item.motivo}
                    </p>
                  )}
                </div>

                <div className="inline-flex items-center gap-1 text-xs shrink-0" style={{ color: 'var(--ash)' }}>
                  <Clock size={12} aria-hidden="true" />
                  <span>{formatearFecha(item.creado_en)}</span>
                </div>
              </li>
            ))}
          </ol>
        )}
      </Card>
    </div>
  );
}
