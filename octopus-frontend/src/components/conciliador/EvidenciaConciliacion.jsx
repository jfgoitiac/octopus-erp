import { CheckCircle2, AlertCircle, HelpCircle, SlidersHorizontal, Sparkles } from 'lucide-react';

const ESTADO_MATCH_INFO = {
  exacta: { label: 'Match exacto', color: 'var(--green, #16a34a)', bg: 'var(--green-light, #dcfce7)' },
  conciliada: { label: 'Conciliada', color: 'var(--green, #16a34a)', bg: 'var(--green-light, #dcfce7)' },
  dentro_tolerancia: { label: 'Dentro de tolerancia', color: 'var(--amber-ink, #b45309)', bg: 'var(--yellow-light, #fef3c7)' },
  fuera_tolerancia: { label: 'Fuera de tolerancia', color: 'var(--red, #9e2b25)', bg: 'var(--red-light, #faebea)' },
  ambigua: { label: 'Ambigua · Revisión', color: 'var(--orange, #c2410c)', bg: 'var(--orange-light, #ffedd5)' },
  requiere_caja: { label: 'Pendiente en caja', color: 'var(--amber-ink, #b45309)', bg: 'var(--yellow-light, #fef3c7)' },
  sin_banco: { label: 'Sin banco', color: 'var(--ash, #9a8c98)', bg: 'var(--ash-light, #f3f1f3)' },
  sin_operacion: { label: 'Sin operación', color: 'var(--ash, #9a8c98)', bg: 'var(--ash-light, #f3f1f3)' },
  sin_conciliar: { label: 'Sin conciliar', color: 'var(--ash, #9a8c98)', bg: 'var(--ash-light, #f3f1f3)' },
};

const CONFIANZA_INFO = {
  alta: { label: 'Alta', color: 'var(--green, #16a34a)', bg: 'var(--green-light, #dcfce7)' },
  media: { label: 'Media', color: 'var(--amber-ink, #b45309)', bg: 'var(--yellow-light, #fef3c7)' },
  baja: { label: 'Baja', color: 'var(--red, #9e2b25)', bg: 'var(--red-light, #faebea)' },
};

const esNumero = (v) => v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v));

const fmtBs = (v) =>
  Number(v).toLocaleString('es-VE', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const textoEvidencia = (ev) => {
  if (!ev) return '';
  if (typeof ev === 'string') return ev.trim();
  if (typeof ev === 'object') {
    return String(ev.descripcion || ev.texto || ev.detalle || ev.tipo || '').trim();
  }
  return String(ev).trim();
};

export function EvidenciaConciliacion({
  estadoMatch,
  confianzaConcepto,
  montoBanco,
  montoSistema,
  diferencia,
  tolerancia,
  digitos,
  evidenciasMatch = [],
  evidenciasConcepto = [],
  compacto = false,
}) {
  const claveMatch = String(estadoMatch || '').trim().toLowerCase();
  const infoMatch = ESTADO_MATCH_INFO[claveMatch] || (estadoMatch
    ? { label: String(estadoMatch), color: 'var(--jet)', bg: 'var(--jet-light, #f0f2f4)' }
    : null);

  const claveConf = String(confianzaConcepto || '').trim().toLowerCase();
  const infoConf = CONFIANZA_INFO[claveConf] || null;

  const listaMatch = (Array.isArray(evidenciasMatch) ? evidenciasMatch : [])
    .map(textoEvidencia)
    .filter(Boolean);
  const listaConcepto = (Array.isArray(evidenciasConcepto) ? evidenciasConcepto : [])
    .map(textoEvidencia)
    .filter(Boolean);

  const tieneMontos = esNumero(montoBanco) || esNumero(montoSistema) || esNumero(diferencia);
  const tieneConfig = esNumero(tolerancia) || esNumero(digitos);
  const difNum = esNumero(diferencia) ? Number(diferencia) : null;
  const difFuera = difNum !== null && esNumero(tolerancia) && Math.abs(difNum) > Number(tolerancia);

  return (
    <div
      className={`min-w-0 max-w-full rounded-xl border ${compacto ? 'p-2.5 space-y-2' : 'p-3 sm:p-3.5 space-y-2.5'}`}
      style={{
        background: 'var(--porcelain)',
        borderColor: 'var(--border-md)',
      }}
    >
      {/* Separación visual: Estado del Match vs Confianza del Concepto */}
      <div className="flex flex-wrap items-center gap-2">
        {infoMatch && (
          <div className="inline-flex items-center gap-1.5 min-w-0">
            <span className="text-[10px] uppercase tracking-wider font-medium" style={{ color: 'var(--ash)' }}>
              Match:
            </span>
            <span
              className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold"
              style={{ background: infoMatch.bg, color: infoMatch.color }}
            >
              {claveMatch === 'exacta' || claveMatch === 'conciliada' ? (
                <CheckCircle2 size={11} className="shrink-0" />
              ) : (
                <AlertCircle size={11} className="shrink-0" />
              )}
              {infoMatch.label}
            </span>
          </div>
        )}

        {infoMatch && infoConf && (
          <span className="hidden sm:inline text-xs" style={{ color: 'var(--border-md)' }}>|</span>
        )}

        {infoConf && (
          <div className="inline-flex items-center gap-1.5 min-w-0">
            <span className="text-[10px] uppercase tracking-wider font-medium" style={{ color: 'var(--ash)' }}>
              Concepto:
            </span>
            <span
              className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold"
              style={{ background: infoConf.bg, color: infoConf.color }}
            >
              <Sparkles size={11} className="shrink-0" />
              Confianza {infoConf.label}
            </span>
          </div>
        )}
      </div>

      {/* Montos y diferencia */}
      {tieneMontos && (
        <div
          className="grid grid-cols-1 xs:grid-cols-3 sm:grid-cols-3 gap-2 rounded-lg px-2.5 py-2 text-xs"
          style={{ background: 'var(--surface-sunken, #f3f3ee)' }}
        >
          <div className="min-w-0">
            <p className="text-[10px] uppercase tracking-wider" style={{ color: 'var(--ash)' }}>Banco</p>
            <p className="font-semibold tabular-nums" style={{ color: 'var(--jet)' }}>
              {esNumero(montoBanco) ? `Bs. ${fmtBs(montoBanco)}` : '—'}
            </p>
          </div>
          <div className="min-w-0">
            <p className="text-[10px] uppercase tracking-wider" style={{ color: 'var(--ash)' }}>Sistema</p>
            <p className="font-semibold tabular-nums" style={{ color: 'var(--jet)' }}>
              {esNumero(montoSistema) ? `Bs. ${fmtBs(montoSistema)}` : '—'}
            </p>
          </div>
          <div className="min-w-0">
            <p className="text-[10px] uppercase tracking-wider" style={{ color: 'var(--ash)' }}>Diferencia</p>
            <p
              className="font-semibold tabular-nums"
              style={{
                color: difNum === null
                  ? 'var(--ash)'
                  : difFuera || claveMatch === 'fuera_tolerancia'
                    ? 'var(--red)'
                    : 'var(--green, #16a34a)',
              }}
            >
              {difNum === null ? '—' : `${difNum > 0 ? '+' : ''}Bs. ${fmtBs(difNum)}`}
            </p>
          </div>
        </div>
      )}

      {/* Parámetros de tolerancia y dígitos */}
      {tieneConfig && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px]" style={{ color: 'var(--ash)' }}>
          <span className="inline-flex items-center gap-1 font-medium" style={{ color: 'var(--pb-mid)' }}>
            <SlidersHorizontal size={11} className="shrink-0" />
            Reglas aplicadas:
          </span>
          {esNumero(tolerancia) && (
            <span className="tabular-nums">
              Tolerancia: <strong style={{ color: 'var(--jet)' }}>Bs. {fmtBs(tolerancia)}</strong>
            </span>
          )}
          {esNumero(digitos) && (
            <span className="tabular-nums">
              Dígitos comparados: <strong style={{ color: 'var(--jet)' }}>{Number(digitos)}</strong>
            </span>
          )}
        </div>
      )}

      {/* Listas de evidencias */}
      {(listaMatch.length > 0 || listaConcepto.length > 0) && (
        <div className={`space-y-1.5 ${compacto ? 'pt-0.5' : 'pt-1'}`}>
          {listaMatch.length > 0 && (
            <div className="min-w-0">
              <p className="text-[10px] uppercase tracking-wider font-medium mb-1" style={{ color: 'var(--ash)' }}>
                Evidencias del match
              </p>
              <div className="flex flex-wrap gap-1">
                {listaMatch.map((ev, idx) => (
                  <span
                    key={`m-${idx}`}
                    className="inline-flex max-w-full items-center gap-1 rounded-md px-2 py-0.5 text-[11px] break-words"
                    style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)' }}
                  >
                    {ev}
                  </span>
                ))}
              </div>
            </div>
          )}

          {listaConcepto.length > 0 && (
            <div className="min-w-0">
              <p className="text-[10px] uppercase tracking-wider font-medium mb-1" style={{ color: 'var(--ash)' }}>
                Evidencias del concepto
              </p>
              <div className="flex flex-wrap gap-1">
                {listaConcepto.map((ev, idx) => (
                  <span
                    key={`c-${idx}`}
                    className="inline-flex max-w-full items-center gap-1 rounded-md px-2 py-0.5 text-[11px] break-words"
                    style={{ background: 'var(--jet-light, #f0f2f4)', color: 'var(--jet)' }}
                  >
                    <HelpCircle size={10} className="shrink-0 opacity-70" />
                    <span className="break-words">{ev}</span>
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default EvidenciaConciliacion;
