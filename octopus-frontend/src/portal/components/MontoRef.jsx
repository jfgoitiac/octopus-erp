import { format, isValid, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';
import { fmtMonto, montoEnBs } from '../utils/montos';

// Montos del portal: el monto de referencia en dólares (REF.) y debajo su
// equivalente en bolívares a la tasa BCV vigente que envía el backend
// (resumen_financiero.tasa_bcv = { valor, fecha } o tasa_bcv + tasa_bcv_fecha),
// la misma que usa caja.

const TAMANOS = {
  sm: { ref: 'text-sm font-semibold', bs: 'text-xs' },
  lg: { ref: 'text-2xl font-bold', bs: 'text-sm font-medium' },
};

const formatearFechaTasa = (fechaRaw) => {
  if (!fechaRaw) return null;
  const parsed = typeof fechaRaw === 'string' ? parseISO(fechaRaw) : fechaRaw;
  return isValid(parsed) ? format(parsed, 'dd/MM/yyyy', { locale: es }) : null;
};

const MontoRef = ({
  usd, tasaBcv, ves = null, size = 'sm', align = 'right', className = '',
  colorRef = 'text-[var(--jet)]', colorBs = 'text-[var(--ash)]',
}) => {
  const t = TAMANOS[size] || TAMANOS.sm;
  const bs = ves !== null && ves !== undefined ? Number(ves) : montoEnBs(usd, tasaBcv);
  return (
    <div className={`${align === 'right' ? 'text-right' : 'text-left'} ${className}`}>
      <p className={`${t.ref} ${colorRef} leading-tight whitespace-nowrap`}>REF. {fmtMonto(usd)}</p>
      {bs !== null && Number.isFinite(bs) && (
        <p className={`${t.bs} ${colorBs} leading-tight whitespace-nowrap`}>Bs. {fmtMonto(bs)}</p>
      )}
    </div>
  );
};

export const NotaTasaBcv = ({ tasaBcv, className = '' }) => {
  const valor = tasaBcv && typeof tasaBcv === 'object' ? tasaBcv.valor : tasaBcv;
  if (valor === null || valor === undefined || valor === '') {
    return (
      <p className={`text-xs text-[var(--ash)] ${className}`}>
        Montos en dólares de referencia (REF.). Aún no hay tasa BCV registrada para
        calcular el equivalente en bolívares.
      </p>
    );
  }
  const fecha = formatearFechaTasa(typeof tasaBcv === 'object' ? tasaBcv.fecha : null);
  return (
    <p className={`text-xs text-[var(--ash)] ${className}`}>
      {fecha
        ? `El monto en bolívares corresponde a la tasa del dólar BCV del día ${fecha} (Bs. ${fmtMonto(valor)} por dólar).`
        : `Equivalente en bolívares calculado a tasa BCV vigente (Bs. ${fmtMonto(valor)} por dólar).`}
    </p>
  );
};

export default MontoRef;
