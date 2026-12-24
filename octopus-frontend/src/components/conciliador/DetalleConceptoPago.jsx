import { AlertTriangle, Calendar, ShieldCheck, ShieldAlert, HelpCircle } from 'lucide-react';

const CONFIANZA_ESTILOS = {
  alta: {
    label: 'Confianza: Alta',
    color: 'var(--green, #16a34a)',
    bg: 'var(--green-light, #dcfce7)',
    Icon: ShieldCheck,
  },
  media: {
    label: 'Confianza: Media',
    color: 'var(--amber-ink, #b45309)',
    bg: 'var(--yellow-light, #fef3c7)',
    Icon: HelpCircle,
  },
  baja: {
    label: 'Confianza: Baja',
    color: 'var(--red, #9e2b25)',
    bg: 'var(--red-light, #faebea)',
    Icon: ShieldAlert,
  },
};

function normalizarConceptos(detalle, conceptoResumen) {
  const lista = [];
  if (Array.isArray(detalle?.conceptos) && detalle.conceptos.length > 0) {
    for (const c of detalle.conceptos) {
      if (!c) continue;
      if (typeof c === 'string') {
        if (c.trim()) lista.push({ texto: c.trim(), periodo: '', monto: null });
      } else if (typeof c === 'object') {
        const texto = String(c.concepto || c.descripcion || c.nombre || c.titulo || '').trim();
        const periodo = String(c.periodo || '').trim();
        const monto = c.monto_ves ?? c.monto ?? null;
        if (texto) lista.push({ texto, periodo, monto });
      }
    }
  }
  if (lista.length === 0 && conceptoResumen && String(conceptoResumen).trim()) {
    lista.push({ texto: String(conceptoResumen).trim(), periodo: '', monto: null });
  }
  return lista;
}

function normalizarPeriodos(periodos, detalle) {
  const fuente = periodos ?? detalle?.periodos ?? detalle?.periodo;
  if (!fuente) return [];
  if (typeof fuente === 'string') return fuente.trim() ? [fuente.trim()] : [];
  if (Array.isArray(fuente)) {
    return fuente
      .map((p) => (typeof p === 'object' && p ? String(p.nombre || p.periodo || p.etiqueta || '') : String(p || '')))
      .map((s) => s.trim())
      .filter(Boolean);
  }
  return [];
}

function normalizarAdvertencias(advertencias, detalle) {
  const lista = [
    ...(Array.isArray(advertencias) ? advertencias : []),
    ...(Array.isArray(detalle?.advertencias) ? detalle.advertencias : []),
  ]
    .map((a) => String(a || '').trim())
    .filter(Boolean);
  return [...new Set(lista)];
}

export function DetalleConceptoPago({
  detalle,
  conceptoResumen,
  periodos,
  confianza,
  requiereRevision = false,
  advertencias = [],
  compacto = false,
}) {
  const conceptos = normalizarConceptos(detalle, conceptoResumen);
  const listaPeriodos = normalizarPeriodos(periodos, detalle);
  const listaAdvertencias = normalizarAdvertencias(advertencias, detalle);

  const periodoNoIdentificado = Boolean(detalle?.periodo_no_identificado)
    || (listaPeriodos.length === 0 && conceptos.length > 0);

  const claveConfianza = String(confianza || detalle?.confianza || '').trim().toLowerCase();
  const infoConfianza = CONFIANZA_ESTILOS[claveConfianza] || null;
  const mostrarAlerta = Boolean(requiereRevision || detalle?.requiere_revision || listaAdvertencias.length > 0);

  if (conceptos.length === 0 && listaPeriodos.length === 0 && !infoConfianza && !mostrarAlerta) {
    return (
      <span className="text-xs" style={{ color: 'var(--ash)' }}>
        Sin detalle de concepto
      </span>
    );
  }

  return (
    <div className={`min-w-0 max-w-full ${compacto ? 'space-y-1' : 'space-y-1.5'}`}>
      {/* Lista de conceptos */}
      {conceptos.length > 0 ? (
        <ul className={compacto ? 'space-y-0.5' : 'space-y-1'}>
          {conceptos.map((item, idx) => (
            <li
              key={`${item.texto}-${idx}`}
              className={`min-w-0 break-words leading-snug ${compacto ? 'text-xs' : 'text-xs sm:text-sm'}`}
              style={{ color: 'var(--jet)' }}
            >
              <span className="font-medium">{item.texto}</span>
              {item.periodo && !listaPeriodos.includes(item.periodo) && (
                <span className="ml-1 text-[11px]" style={{ color: 'var(--ash)' }}>
                  ({item.periodo})
                </span>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs italic" style={{ color: 'var(--ash)' }}>
          Concepto no identificado
        </p>
      )}

      {/* Períodos y badge de confianza */}
      <div className="flex flex-wrap items-center gap-1.5">
        {listaPeriodos.length > 0 && listaPeriodos.map((p, idx) => (
          <span
            key={`${p}-${idx}`}
            className="inline-flex max-w-full items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium break-words"
            style={{ background: 'var(--pb-light)', color: 'var(--pb-mid)' }}
          >
            <Calendar size={11} className="shrink-0" />
            <span className="break-words">{p}</span>
          </span>
        ))}

        {periodoNoIdentificado && (
          <span
            className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium"
            style={{ background: 'var(--yellow-light, #fef3c7)', color: 'var(--amber-ink, #b45309)' }}
          >
            <Calendar size={11} className="shrink-0" />
            Período no identificado
          </span>
        )}

        {infoConfianza && (
          <span
            className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium"
            style={{ background: infoConfianza.bg, color: infoConfianza.color }}
          >
            <infoConfianza.Icon size={11} className="shrink-0" />
            {infoConfianza.label}
          </span>
        )}
      </div>

      {/* Advertencias / revisión requerida */}
      {mostrarAlerta && (
        <div
          className={`rounded-lg border px-2 py-1.5 text-[11px] leading-snug ${compacto ? 'mt-1' : 'mt-1.5'}`}
          style={{
            background: 'var(--orange-light, #ffedd5)',
            borderColor: 'rgba(194, 65, 12, 0.25)',
            color: 'var(--orange, #c2410c)',
          }}
        >
          <div className="flex items-start gap-1.5 min-w-0">
            <AlertTriangle size={12} className="mt-0.5 shrink-0" />
            <div className="min-w-0 space-y-0.5 break-words">
              {listaAdvertencias.length > 0 ? (
                listaAdvertencias.map((adv, idx) => (
                  <p key={idx} className="break-words">{adv}</p>
                ))
              ) : (
                <p className="font-medium">Requiere revisión manual del concepto o período.</p>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default DetalleConceptoPago;
