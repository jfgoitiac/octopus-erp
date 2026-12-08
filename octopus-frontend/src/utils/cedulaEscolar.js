// Las cédulas generadas automáticamente por el backend (cuando el alumno no
// tiene número real) tienen formato 99YYYYMMDDHHMMSSRRRR (20 dígitos) —
// ver generate_temporary_cedula_escolar en secretaria/services.py.
export const esCedulaTemporal = (cedula) => !!cedula && cedula.startsWith('99') && cedula.length >= 18;

// Para mostrar en listados/reportes: nunca exponer el número autogenerado.
export const mostrarCedula = (cedula, fallback = '—') =>
    (cedula && !esCedulaTemporal(cedula)) ? cedula : fallback;

// Formatea cédulas numéricas con separador de miles (ej. 25128547 -> 25.128.547, V-12345678 -> V-12.345.678)
export const formatearCedula = (cedula, fallback = '—') => {
    const base = mostrarCedula(cedula, '');
    if (!base) return fallback;
    const limpia = String(base).trim();
    const matchPrefijo = limpia.match(/^([VEJPvejp])[\s-]*([\d.]+)$/);
    if (matchPrefijo) {
        const prefijo = matchPrefijo[1].toUpperCase();
        const digitos = matchPrefijo[2].replace(/\D/g, '');
        if (!digitos) return fallback;
        return `${prefijo}-${digitos.replace(/\B(?=(\d{3})+(?!\d))/g, '.')}`;
    }
    if (/^[\d.\s]+$/.test(limpia)) {
        const digitos = limpia.replace(/\D/g, '');
        if (!digitos) return fallback;
        return digitos.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
    }
    return limpia;
};

// Para precargar en un input editable: si es autogenerada, se deja en blanco
// (el usuario puede escribir una real, o dejarla vacía y el sistema regenera otra).
export const cedulaParaEditar = (cedula) => esCedulaTemporal(cedula) ? '' : (cedula || '');
