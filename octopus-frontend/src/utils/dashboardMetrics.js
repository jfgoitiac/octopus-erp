import { format, isValid, parseISO } from 'date-fns';
import { es } from 'date-fns/locale';

/**
 * Parsea una cadena ISO-8601 o instancia Date y devuelve un Date válido o null.
 */
function parsearFechaValida(valor) {
    if (!valor) return null;
    if (valor instanceof Date) {
        return isValid(valor) ? valor : null;
    }
    if (typeof valor !== 'string') return null;
    const trimmed = valor.trim();
    if (!trimmed) return null;
    const parsed = parseISO(trimmed);
    return isValid(parsed) ? parsed : null;
}

/**
 * Formatea un timestamp ISO-8601 de cálculo del backend usando date-fns en español.
 * Ej: "21 dic 2026, 10:22 a. m."
 * Devuelve null si no existe un timestamp válido (NUNCA inventa new Date()).
 */
export function formatearFechaCalculo(isoString) {
    const fecha = parsearFechaValida(isoString);
    if (!fecha) return null;
    return format(fecha, 'd MMM yyyy, h:mm a', { locale: es });
}

/**
 * Formatea una fecha corta (YYYY-MM-DD o ISO-8601) con date-fns en español.
 * Ej: "21 dic 2026". Devuelve null si no es válida.
 */
export function formatearFechaCorta(isoString) {
    const fecha = parsearFechaValida(isoString);
    if (!fecha) return null;
    return format(fecha, 'd MMM yyyy', { locale: es });
}

/**
 * Determina si un timestamp ISO-8601 está desactualizado respecto al límite en minutos.
 * Devuelve false si no hay timestamp válido.
 */
export function esDatoDesactualizado(isoString, maxMinutos = 15, ahoraMs = Date.now()) {
    const fecha = parsearFechaValida(isoString);
    if (!fecha) return false;
    const limiteMs = Math.max(0, Number(maxMinutos) || 0) * 60 * 1000;
    return ahoraMs - fecha.getTime() > limiteMs;
}

function normalizarPeriodoEtiqueta(periodo) {
    if (!periodo) return null;
    if (typeof periodo === 'string') {
        return /^\d{4}-\d{2}-\d{2}/.test(periodo)
            ? formatearFechaCorta(periodo) ?? periodo
            : periodo;
    }
    if (typeof periodo === 'object') {
        const raw = periodo.etiqueta ?? periodo.label ?? null;
        if (typeof raw === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(raw.trim())) {
            return formatearFechaCorta(raw.trim()) ?? raw;
        }
        if (raw) return String(raw);
        if (periodo.desde && periodo.hasta) {
            const desde = formatearFechaCorta(periodo.desde) ?? periodo.desde;
            const hasta = formatearFechaCorta(periodo.hasta) ?? periodo.hasta;
            return desde === hasta ? desde : `${desde} – ${hasta}`;
        }
    }
    return null;
}

function normalizarSede(sede) {
    if (!sede) {
        return {
            sede: null,
            sedeId: null,
            sedeNombre: null,
            sedeAlcance: null,
            sedesIncluidas: null,
        };
    }
    if (typeof sede === 'string') {
        return {
            sede: { nombre: sede },
            sedeId: null,
            sedeNombre: sede,
            sedeAlcance: null,
            sedesIncluidas: null,
        };
    }
    const alcance = sede.alcance ?? null;
    let nombre = sede.nombre ?? null;
    if (!nombre && alcance === 'todas') {
        nombre = sede.sedes_incluidas
            ? `Todas las sedes (${sede.sedes_incluidas})`
            : 'Todas las sedes';
    }
    return {
        sede,
        sedeId: sede.id ?? null,
        sedeNombre: nombre,
        sedeAlcance: alcance,
        sedesIncluidas: sede.sedes_incluidas ?? null,
    };
}

function normalizarFuentes(fuentes) {
    if (!fuentes) return [];
    if (Array.isArray(fuentes)) {
        return fuentes.filter(Boolean).map(String);
    }
    return [String(fuentes)];
}

function normalizarCalidad(calidad) {
    if (!calidad) {
        return { estado: null, advertencias: [] };
    }
    if (typeof calidad === 'string') {
        return { estado: calidad, advertencias: [] };
    }
    return {
        estado: calidad.estado ?? null,
        advertencias: Array.isArray(calidad.advertencias)
            ? calidad.advertencias.filter(Boolean).map(String)
            : [],
    };
}

/**
 * Normaliza `meta` y `calculado_en` desde cualquier respuesta de dashboard del backend.
 */
export function extraerMetaDashboard(payload) {
    const rawMeta = payload && typeof payload === 'object' ? (payload.meta ?? {}) : {};
    const calculadoEn = rawMeta.calculado_en ?? payload?.calculado_en ?? null;
    const sedeNorm = normalizarSede(rawMeta.sede ?? payload?.sede ?? null);
    const periodo = rawMeta.periodo ?? payload?.periodo ?? null;

    return {
        calculadoEn,
        calculadoEnFormateado: formatearFechaCalculo(calculadoEn),
        timezone: rawMeta.timezone ?? null,
        periodo,
        periodoEtiqueta: normalizarPeriodoEtiqueta(periodo),
        ...sedeNorm,
        universo: rawMeta.universo ?? null,
        fuentes: normalizarFuentes(rawMeta.fuentes ?? rawMeta.fuente ?? null),
        calidad: normalizarCalidad(rawMeta.calidad ?? null),
    };
}
