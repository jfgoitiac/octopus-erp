import { format, isValid, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';

/**
 * Extrae el timestamp real de cálculo del backend desde una respuesta Axios:
 * - en dicts: `res.data.calculado_en` o `res.data.meta.calculado_en`
 * - en listas: header `X-Calculado-En`
 */
export function extraerCalculadoEn(res) {
  if (!res) return null;
  const data = res.data;
  if (data && typeof data === 'object' && !Array.isArray(data)) {
    if (data.calculado_en) return data.calculado_en;
    if (data.meta?.calculado_en) return data.meta.calculado_en;
  }
  const headers = res.headers;
  if (headers) {
    if (typeof headers.get === 'function') {
      return headers.get('x-calculado-en') || headers.get('X-Calculado-En') || null;
    }
    return headers['x-calculado-en'] || headers['X-Calculado-En'] || null;
  }
  return null;
}

export function formatSyncFecha(iso) {
  if (!iso) return null;
  const parsed = typeof iso === 'string' ? parseISO(iso) : iso;
  return isValid(parsed) ? format(parsed, 'd MMM, HH:mm', { locale: es }) : null;
}
