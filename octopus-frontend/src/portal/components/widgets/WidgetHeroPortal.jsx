import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import { AlertTriangle, CheckCircle2, ChevronRight, CircleDollarSign, Clock, RefreshCw } from 'lucide-react';
import MontoRef from '../MontoRef';
import { fmtMonto } from '../../utils/montos';
import { fmtFecha, textoVencimiento } from '../../utils/fechas';

/** Saludo + estado de cuenta de la familia, con el siguiente paso a la vista. */
const WidgetHeroPortal = ({
  nombre, resumen, logoColegio, variosAlumnos = false, loadingResumen = false,
  montoEnRevision = 0, onPagar = null,
  tasaBcv = null, saldoFamiliarVes = null, composicionSaldo = null,
  errorResumen = false, onReintentar = null,
}) => {
  // Solo la primera letra en mayúscula: "Miércoles 21 de octubre" (la clase
  // `capitalize` producía "21 De Octubre").
  const fecha = format(new Date(), "EEEE d 'de' MMMM", { locale: es });
  const hoy = fecha.charAt(0).toUpperCase() + fecha.slice(1);
  const tasaEfectiva = tasaBcv || resumen?.tasa_bcv || null;
  const deuda = Number(composicionSaldo?.total_saldo_familiar_usd ?? resumen?.total_deuda_usd ?? 0);
  const deudaVencida = Number(composicionSaldo?.deuda_vencida_usd ?? 0);
  const enRevision = Math.min(Math.max(0, Number(montoEnRevision || 0)), deuda);
  const porReportar = Math.max(0, Number((deuda - enRevision).toFixed(2)));
  const pendiente = resumen?.mensualidades_vencidas?.[0];
  const fechaTasaTexto = tasaEfectiva?.fecha ? fmtFecha(tasaEfectiva.fecha, 'dd/MM/yyyy') : null;

  const contenidoDeuda = (
    <>
      <span className="flex items-center gap-1.5 text-sm font-medium text-[var(--portal-muted)]">
        <CircleDollarSign size={15} aria-hidden="true" />
        {variosAlumnos ? 'Deuda de la familia' : 'Tienes pendiente'}
      </span>
      {deudaVencida > 0 && (
        <span className="mt-2 inline-flex items-center gap-1.5 rounded-xl bg-[var(--red-light)] px-2.5 py-1 text-xs font-semibold text-[var(--red)]">
          <AlertTriangle size={13} className="shrink-0" aria-hidden="true" />
          Deuda vencida prioritaria: REF. {fmtMonto(deudaVencida)}
        </span>
      )}
      <MontoRef
        usd={deuda}
        tasaBcv={tasaEfectiva}
        ves={saldoFamiliarVes}
        size="lg"
        align="left"
        colorRef="text-[var(--portal-ink)] sm:!text-3xl"
        colorBs="text-[var(--portal-muted)]"
        className="mt-2"
      />
      {tasaEfectiva?.valor != null && (
        <span className="mt-1 block text-xs text-[var(--portal-muted)]">
          Tasa BCV: Bs. {fmtMonto(tasaEfectiva.valor)}
          {fechaTasaTexto ? ` · Act. ${fechaTasaTexto}` : ''}
        </span>
      )}
      {enRevision > 0 && (
        <span className="mt-2 inline-flex flex-wrap items-center gap-1.5 rounded-xl bg-[var(--yellow-light)] px-2.5 py-1 text-xs font-medium text-[var(--jet-mid)]">
          <Clock size={13} className="shrink-0 text-[var(--yellow)]" aria-hidden="true" />
          <span>
            En revisión: REF. {fmtMonto(enRevision)}
            {porReportar > 0 ? ` · Por reportar: REF. ${fmtMonto(porReportar)}` : ''}
          </span>
        </span>
      )}
      {pendiente && (
        <span className="mt-2 block text-sm text-[var(--red)]">
          {pendiente.mes_nombre} {pendiente.anio} · {textoVencimiento(pendiente)}
        </span>
      )}
      {onPagar && (
        <span className="mt-4 inline-flex min-h-[44px] items-center gap-1 rounded-full bg-[var(--portal-hero)] px-4 py-2 text-sm font-semibold text-white">
          Reportar un pago <ChevronRight size={15} className="transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
        </span>
      )}
    </>
  );

  const tarjeta = 'portal-hero-card w-full p-5 sm:p-6 lg:max-w-sm';

  return (
    <section className="portal-hero">
      {logoColegio && <img src={logoColegio} alt="" aria-hidden="true" className="pointer-events-none absolute -right-8 -top-8 h-44 w-44 object-contain opacity-10" />}
      <div className="relative flex flex-col gap-6 p-6 sm:p-8 lg:flex-row lg:items-center lg:justify-between lg:p-10">
        <div>
          <p className="text-sm text-white/80 lg:hidden">{hoy}</p>
          <h1 className="mt-1 text-2xl font-bold tracking-tight text-white sm:text-3xl lg:mt-0 lg:text-4xl">Hola, {nombre || 'familia'}</h1>
          <p className="mt-2 max-w-md text-sm text-white/85 sm:text-base">Aquí tienes lo importante de tu familia en el colegio.</p>
        </div>
        {loadingResumen ? (
          <div className="h-36 w-full animate-pulse rounded-[20px] bg-white/15 lg:max-w-sm" aria-hidden="true" />
        ) : errorResumen && !resumen ? (
          <div className={tarjeta} role="alert">
            <span className="flex items-center gap-1.5 text-sm font-semibold text-[var(--red)]">
              <AlertTriangle size={15} aria-hidden="true" /> No pudimos cargar tu saldo
            </span>
            <p className="mt-1.5 text-xs text-[var(--portal-muted)]">
              Verifica tu conexión e intenta nuevamente para consultar tu estado de cuenta.
            </p>
            {onReintentar && (
              <button
                type="button"
                onClick={onReintentar}
                className="mt-3 inline-flex min-h-[44px] items-center gap-1.5 rounded-full bg-[var(--portal-hero)] px-4 py-2 text-sm font-semibold text-white"
              >
                <RefreshCw size={14} aria-hidden="true" /> Reintentar
              </button>
            )}
          </div>
        ) : deuda > 0 ? (
          onPagar ? (
            <button type="button" onClick={onPagar} className={`group text-left transition-transform hover:-translate-y-0.5 ${tarjeta}`}>
              {contenidoDeuda}
            </button>
          ) : (
            <div className={tarjeta}>
              {contenidoDeuda}
              <span className="mt-3 block text-sm text-[var(--portal-muted)]">
                {(resumen?.penalidades_convenio?.length || resumen?.otros_conceptos_pendientes?.length)
                  ? 'Consulta el detalle y coordina estos conceptos con administración.'
                  : 'Tus comprobantes están en revisión.'}
              </span>
            </div>
          )
        ) : (
          <div className={tarjeta}>
            <span className="flex items-center gap-1.5 text-sm font-medium text-[var(--green)]"><CheckCircle2 size={15} aria-hidden="true" /> Estado de pagos</span>
            <strong className="mt-2 block text-xl font-semibold text-[var(--portal-ink)]">Todo está al día</strong>
            <span className="mt-1 block text-sm text-[var(--portal-muted)]">{variosAlumnos ? 'Tus hijos están solventes.' : 'No tienes pagos pendientes.'}</span>
            {tasaEfectiva?.valor != null && (
              <span className="mt-2 block text-xs text-[var(--portal-muted)]">
                Tasa BCV: Bs. {fmtMonto(tasaEfectiva.valor)}
                {fechaTasaTexto ? ` (${fechaTasaTexto})` : ''}
              </span>
            )}
          </div>
        )}
      </div>
    </section>
  );
};

export default WidgetHeroPortal;
