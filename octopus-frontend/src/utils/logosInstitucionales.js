import axiosInstance from '../api/apiClient';

// Los logos e imágenes institucionales viven en el backend (ConfiguracionSistema).
// Se cachean en memoria por sede durante la sesión de pestaña para no repetir el
// GET/descarga en cada recibo/impresión; se invalida al guardar cambios desde Configuración.
const cachePorSede = new Map();
const inflightPorSede = new Map();

const VACIO = {
    nombre: '',
    rif: '',
    direccion: '',
    telefono: '',
    correo: '',
    municipioEstado: '',
    logoColegio: null,
    afiliacionNombre: '',
    encabezadoPersonalizado: null,
    piePaginaPersonalizado: null,
};

const claveSede = (sedeId) => (sedeId ? String(sedeId) : 'default');

const urlToDataUri = async (url) => {
    if (!url) return null;
    try {
        const res = await axiosInstance.get(url, { responseType: 'blob' });
        return await new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(reader.result);
            reader.onerror = reject;
            reader.readAsDataURL(res.data);
        });
    } catch {
        return null;
    }
};

export async function getLogosInstitucionales(sedeId = null) {
    const key = claveSede(sedeId);
    if (cachePorSede.has(key)) return cachePorSede.get(key);
    if (inflightPorSede.has(key)) return inflightPorSede.get(key);

    const params = sedeId ? { sede: sedeId } : undefined;
    const req = axiosInstance.get('secretaria/configuracion/', params ? { params } : undefined)
        .then(async (res) => {
            const d = res.data || {};
            const [logoColegio, encabezadoPersonalizado, piePaginaPersonalizado] = await Promise.all([
                urlToDataUri(d.logo_colegio),
                urlToDataUri(d.encabezado_personalizado),
                urlToDataUri(d.pie_pagina_personalizado),
            ]);
            const resultado = {
                nombre: d.nombre_colegio || '',
                rif: d.rif || '',
                direccion: d.direccion_colegio || d.direccion || '',
                telefono: d.telefono_colegio || '',
                correo: d.correo_colegio || '',
                municipioEstado: [d.municipio, d.estado_colegio].filter(Boolean).join(', '),
                logoColegio,
                afiliacionNombre: d.afiliacion_nombre || '',
                encabezadoPersonalizado,
                piePaginaPersonalizado,
            };
            cachePorSede.set(key, resultado);
            return resultado;
        })
        .catch(() => ({ ...VACIO }))
        .finally(() => { inflightPorSede.delete(key); });

    inflightPorSede.set(key, req);
    return req;
}

export function invalidateLogosInstitucionalesCache(sedeId = null) {
    if (sedeId) {
        cachePorSede.delete(claveSede(sedeId));
    } else {
        cachePorSede.clear();
    }
}
