import { useEffect, useMemo, useState } from 'react';
import { useConfiguracion } from './useConfiguracion';
import { getLogosInstitucionales } from '../utils/logosInstitucionales';
import { combinarDireccion } from '../utils/institucionDocumento';

/**
 * Devuelve un objeto `institucion` normalizado listo para pasar a generadores
 * de PDF y vistas previas institucionales (boletinPdf.js, nominaPDF.js, etc.).
 *
 * Campos:
 *   nombre                  — nombre_colegio de la configuración del sistema (neutro si falta)
 *   rif                     — rif del colegio
 *   direccion               — direccion_colegio + municipio/estado (si están configurados)
 *   municipioEstado         — municipio y estado del colegio
 *   telefono                — telefono_colegio
 *   correo                  — correo_colegio
 *   logoColegio             — base64 del escudo (subido en Configuración › Logos)
 *   afiliacionNombre        — nombre de la afiliación institucional, vacío si no aplica
 *   encabezadoPersonalizado — base64 del banner que reemplaza el bloque logo+texto
 *   piePaginaPersonalizado  — base64 del banner que reemplaza el pie de página
 *   loading                 — true mientras se resuelve configuración o recursos gráficos
 */
export function useInstitucionPDF(sedeId = null) {
    const { config, loading: configLoading } = useConfiguracion(sedeId);
    const [logosState, setLogosState] = useState({
        sedeKey: null,
        data: {
            logoColegio: null,
            encabezadoPersonalizado: null,
            piePaginaPersonalizado: null,
        },
    });
    const sedeKey = sedeId ? String(sedeId) : 'default';

    useEffect(() => {
        let activo = true;
        getLogosInstitucionales(sedeId)
            .then((data) => {
                if (activo) {
                    setLogosState({
                        sedeKey,
                        data: data || {
                            logoColegio: null,
                            encabezadoPersonalizado: null,
                            piePaginaPersonalizado: null,
                        },
                    });
                }
            })
            .catch(() => {
                if (activo) {
                    setLogosState({
                        sedeKey,
                        data: {
                            logoColegio: null,
                            encabezadoPersonalizado: null,
                            piePaginaPersonalizado: null,
                        },
                    });
                }
            });
        return () => {
            activo = false;
        };
    }, [sedeId, sedeKey]);

    const logosLoading = logosState.sedeKey !== sedeKey;
    const logos = logosState.sedeKey === sedeKey
        ? logosState.data
        : { logoColegio: null, encabezadoPersonalizado: null, piePaginaPersonalizado: null };

    return useMemo(() => {
        const direccionBase = config?.direccion_colegio?.trim() || config?.direccion?.trim() || '';
        const municipioEstado = [config?.municipio?.trim(), config?.estado_colegio?.trim()]
            .filter(Boolean)
            .join(', ');
        const direccion = combinarDireccion(direccionBase, municipioEstado);

        return {
            nombre: config?.nombre_colegio?.trim() || '',
            rif: config?.rif?.trim() || '',
            direccion,
            municipioEstado,
            telefono: config?.telefono_colegio?.trim() || '',
            correo: config?.correo_colegio?.trim() || '',
            colorPrimario: config?.color_primario?.trim() || '',
            logoColegio: logos.logoColegio || null,
            afiliacionNombre: config?.afiliacion_nombre?.trim() || '',
            encabezadoPersonalizado: logos.encabezadoPersonalizado || null,
            piePaginaPersonalizado: logos.piePaginaPersonalizado || null,
            loading: Boolean(configLoading || logosLoading),
        };
    }, [
        config?.nombre_colegio,
        config?.direccion_colegio,
        config?.direccion,
        config?.municipio,
        config?.estado_colegio,
        config?.telefono_colegio,
        config?.correo_colegio,
        config?.color_primario,
        config?.rif,
        config?.afiliacion_nombre,
        configLoading,
        logos,
        logosLoading,
    ]);
}
