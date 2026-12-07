/**
 * Normalización neutra del contrato institucional compartido entre
 * vista previa (EncabezadoInstitucionalPreview) y generador PDF (boletinPdf).
 *
 * Nunca introduce identidad hardcodeada de ningún colegio concreto.
 */

export const NOMBRE_INSTITUCION_NEUTRO = 'Institución Educativa';

const limpiarTexto = (valor) => {
  if (valor === undefined || valor === null) return '';
  return String(valor).trim();
};

export const esImagenValida = (valor) => {
  const texto = limpiarTexto(valor);
  if (!texto) return false;
  if (/^data:image\/(png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=\s]+$/i.test(texto)) {
    const [, base64 = ''] = texto.split(',');
    return base64.replace(/\s+/g, '').length >= 16;
  }
  if (/^(https?:\/\/|\/|blob:)/i.test(texto)) {
    return true;
  }
  return false;
};

export const formatearRif = (rif) => {
  const limpio = limpiarTexto(rif);
  if (!limpio) return '';
  return /^rif\b/i.test(limpio) ? limpio : `RIF: ${limpio}`;
};

export const combinarDireccion = (direccionBase, municipioEstado) => {
  const dir = limpiarTexto(direccionBase);
  const ubicacion = limpiarTexto(municipioEstado);
  if (dir && ubicacion) {
    if (dir.toLowerCase().includes(ubicacion.toLowerCase())) {
      return dir;
    }
    return `${dir}, ${ubicacion}`;
  }
  return dir || ubicacion || '';
};

/**
 * Normaliza los datos institucionales combinando la fuente principal (`institucion`,
 * típicamente proveniente de `useInstitucionPDF`) con un respaldo opcional
 * (`colegioBoletin`, proveniente de `boletin.colegio`).
 *
 * @param {object} institucion
 * @param {object} colegioBoletin
 */
export function normalizarInstitucionDocumento(institucion = {}, colegioBoletin = {}) {
  const inst = institucion && typeof institucion === 'object' ? institucion : {};
  const col = colegioBoletin && typeof colegioBoletin === 'object' ? colegioBoletin : {};

  const nombreConfigurado =
    limpiarTexto(inst.nombre) ||
    limpiarTexto(inst.nombre_colegio) ||
    limpiarTexto(col.nombre) ||
    limpiarTexto(col.nombre_colegio);

  const rif = limpiarTexto(inst.rif) || limpiarTexto(col.rif);

  const municipioEstadoColegio = [
    limpiarTexto(col.municipio),
    limpiarTexto(col.estado_colegio || col.estado),
  ]
    .filter(Boolean)
    .join(', ');

  const municipioEstado =
    limpiarTexto(inst.municipioEstado) ||
    [limpiarTexto(inst.municipio), limpiarTexto(inst.estado_colegio || inst.estado)]
      .filter(Boolean)
      .join(', ') ||
    municipioEstadoColegio;

  const direccionBase =
    limpiarTexto(inst.direccion) ||
    limpiarTexto(inst.direccion_colegio) ||
    limpiarTexto(col.direccion_colegio) ||
    limpiarTexto(col.direccion);

  const direccion = combinarDireccion(direccionBase, municipioEstado);

  const telefono =
    limpiarTexto(inst.telefono) ||
    limpiarTexto(inst.telefono_colegio) ||
    limpiarTexto(col.telefono_colegio) ||
    limpiarTexto(col.telefono);

  const correo =
    limpiarTexto(inst.correo) ||
    limpiarTexto(inst.correo_colegio) ||
    limpiarTexto(col.correo_colegio) ||
    limpiarTexto(col.correo);

  const afiliacionNombre =
    limpiarTexto(inst.afiliacionNombre) ||
    limpiarTexto(inst.afiliacion_nombre) ||
    limpiarTexto(col.afiliacion_nombre);

  const logoCandidato = inst.logoColegio ?? inst.logo_colegio ?? null;
  const encabezadoCandidato = inst.encabezadoPersonalizado ?? inst.encabezado_personalizado ?? null;
  const pieCandidato = inst.piePaginaPersonalizado ?? inst.pie_pagina_personalizado ?? null;

  return {
    nombre: nombreConfigurado || NOMBRE_INSTITUCION_NEUTRO,
    nombreConfigurado,
    rif,
    direccion,
    municipioEstado,
    telefono,
    correo,
    colorPrimario: limpiarTexto(inst.colorPrimario || inst.color_primario || col.color_primario),
    logoColegio: esImagenValida(logoCandidato) ? limpiarTexto(logoCandidato) : null,
    afiliacionNombre,
    encabezadoPersonalizado: esImagenValida(encabezadoCandidato) ? limpiarTexto(encabezadoCandidato) : null,
    piePaginaPersonalizado: esImagenValida(pieCandidato) ? limpiarTexto(pieCandidato) : null,
  };
}
