import jsPDF from 'jspdf';
import autoTable from 'jspdf-autotable';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import { formatearCedula } from './cedulaEscolar';
import { esResultadoProvisional, normalizarCalificacion, resumenProgresoCalificacion, usaEvaluacionesLegacy, valorVisibleCalificacion } from './calificaciones';
import { formatearRif, normalizarInstitucionDocumento } from './institucionDocumento';

const BRAND = '#0fa3b1';

function _crearWillDrawCellTablaRedondeada(
  doc,
  { marginX, contentW, brandRgb, bodyLength, lastColIdx, radius = 2.5 },
) {
  return (data) => {
    if (data.section === 'head') {
      if (data.column.index === 0) {
        const headY = data.cell.y;
        const headH = data.cell.height;
        const r = Math.min(radius, headH / 2);
        doc.setFillColor(...brandRgb);
        doc.roundedRect(marginX, headY, contentW, headH, r, r, 'F');
        doc.rect(marginX, headY + r, contentW, Math.max(0, headH - r), 'F');
      }
      return;
    }

    if (data.section === 'body' && bodyLength > 0 && data.row.index === bodyLength - 1) {
      data.cell.styles.lineWidth = 0;
      const fill = data.cell.styles.fillColor;
      const esColorValido = Array.isArray(fill) && fill.length === 3;
      const esEsquinaIzq = data.column.index === 0;
      const esEsquinaDer = data.column.index === lastColIdx;

      if (esColorValido && (esEsquinaIzq || esEsquinaDer)) {
        const { x, y, width: w, height: h } = data.cell;
        const r = Math.min(radius, h / 2, w / 2);
        doc.setFillColor(fill[0], fill[1], fill[2]);
        doc.roundedRect(x, y, w, h, r, r, 'F');
        doc.rect(x, y, w, Math.max(0, h - r), 'F');
        if (esEsquinaIzq) {
          doc.rect(x + r, y, Math.max(0, w - r), h, 'F');
        }
        if (esEsquinaDer) {
          doc.rect(x, y, Math.max(0, w - r), h, 'F');
        }
        data.cell.styles.fillColor = false;
      }
    }
  };
}

function _hexARgb(hex, fallback = [15, 163, 177]) {
  if (typeof hex !== 'string') return fallback;
  const limpio = hex.trim().replace(/^#/, '');
  if (!/^[0-9a-fA-F]{6}$/.test(limpio)) return fallback;
  return [
    parseInt(limpio.slice(0, 2), 16),
    parseInt(limpio.slice(2, 4), 16),
    parseInt(limpio.slice(4, 6), 16),
  ];
}

function _medirImagenProporcional(doc, dataUri, maxW, maxH) {
  if (typeof dataUri !== 'string' || !dataUri.trim().startsWith('data:image/')) {
    return null;
  }
  try {
    const props = doc.getImageProperties(dataUri);
    const naturalW = Number(props?.width);
    const naturalH = Number(props?.height);
    if (!Number.isFinite(naturalW) || naturalW <= 0 || !Number.isFinite(naturalH) || naturalH <= 0) {
      return null;
    }
    const ratio = naturalW / naturalH;
    let drawW = maxW;
    let drawH = drawW / ratio;
    if (drawH > maxH) {
      drawH = maxH;
      drawW = drawH * ratio;
    }
    const formatImg = props.fileType && props.fileType !== 'UNKNOWN' ? props.fileType : 'PNG';
    return { format: formatImg, drawW, drawH, naturalW, naturalH };
  } catch {
    return null;
  }
}

function _dibujarEncabezadoInstitucional(
  doc,
  inst,
  {
    pageW,
    marginX,
    contentW,
    titulo = 'BOLETÍN DE CALIFICACIONES',
    subtitulo = '',
  },
) {
  const topY = 8;
  const brandRgb = _hexARgb(inst.colorPrimario || BRAND);
  const subtituloLimpio = String(subtitulo || '').trim();

  if (inst.encabezadoPersonalizado) {
    const bannerInfo = _medirImagenProporcional(doc, inst.encabezadoPersonalizado, contentW, 34);
    if (bannerInfo) {
      try {
        const bannerX = marginX + (contentW - bannerInfo.drawW) / 2;
        doc.addImage(
          inst.encabezadoPersonalizado,
          bannerInfo.format,
          bannerX,
          topY,
          bannerInfo.drawW,
          bannerInfo.drawH,
        );
        let y = topY + bannerInfo.drawH + 2.5;
        doc.setDrawColor(226, 232, 240);
        doc.setLineWidth(0.35);
        doc.line(marginX, y, pageW - marginX, y);
        y += 5.2;
        doc.setTextColor(15, 23, 42);
        doc.setFont('helvetica', 'bold');
        doc.setFontSize(9.8);
        doc.text(titulo, pageW / 2, y, { align: 'center' });
        if (subtituloLimpio) {
          y += 3.8;
          doc.setFont('helvetica', 'normal');
          doc.setFontSize(7.8);
          doc.setTextColor(71, 85, 105);
          doc.text(subtituloLimpio, pageW / 2, y, { align: 'center' });
        }
        return { headerBottomY: y + 3, usaBannerPersonalizado: true, bannerDims: bannerInfo };
      } catch {
        // Fallback automático al encabezado estructurado si jsPDF no puede renderizar la imagen
      }
    }
  }

  // Encabezado estructurado sobre fondo blanco limpio
  const logoInfo = inst.logoColegio
    ? _medirImagenProporcional(doc, inst.logoColegio, 18, 18)
    : null;
  const tieneLogo = Boolean(logoInfo);
  const logoGap = tieneLogo ? 4 : 0;
  const textAreaX = tieneLogo ? marginX + logoInfo.drawW + logoGap : marginX;
  const textAreaW = tieneLogo ? contentW - logoInfo.drawW - logoGap : contentW;
  const textCenterX = textAreaX + textAreaW / 2;

  const bloques = [];
  let textH = 0;

  doc.setFont('helvetica', 'bold');
  doc.setFontSize(11.5);
  const lineasNombre = limitarLineas(doc, inst.nombre, textAreaW, 2);
  const nombreLineH = 4.5;
  bloques.push({ lineas: lineasNombre, lineH: nombreLineH, fontStyle: 'bold', fontSize: 11.5, color: brandRgb, offsetY: textH });
  textH += lineasNombre.length * nombreLineH;

  if (inst.afiliacionNombre) {
    textH += 0.6;
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(7.2);
    const lineasAfil = limitarLineas(doc, `AFILIADO A ${inst.afiliacionNombre.toUpperCase()}`, textAreaW, 1);
    bloques.push({ lineas: lineasAfil, lineH: 3.1, fontStyle: 'normal', fontSize: 7.2, color: [71, 85, 105], offsetY: textH });
    textH += lineasAfil.length * 3.1;
  }

  const lineaMeta1 = [formatearRif(inst.rif), inst.direccion].filter(Boolean).join(' · ');
  if (lineaMeta1) {
    textH += 0.6;
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(7);
    const lineasMeta1 = limitarLineas(doc, lineaMeta1, textAreaW, 2);
    bloques.push({ lineas: lineasMeta1, lineH: 3.0, fontStyle: 'normal', fontSize: 7, color: [100, 116, 139], offsetY: textH });
    textH += lineasMeta1.length * 3.0;
  }

  const lineaMeta2 = [inst.telefono ? `Tel: ${inst.telefono}` : '', inst.correo].filter(Boolean).join(' · ');
  if (lineaMeta2) {
    textH += 0.5;
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(7);
    const lineasMeta2 = limitarLineas(doc, lineaMeta2, textAreaW, 1);
    bloques.push({ lineas: lineasMeta2, lineH: 3.0, fontStyle: 'normal', fontSize: 7, color: [100, 116, 139], offsetY: textH });
    textH += lineasMeta2.length * 3.0;
  }

  const accentH = 2.5;
  const minBandH = tieneLogo ? logoInfo.drawH + 6 : 15;
  const bandH = Math.max(minBandH, textH + 6);
  const bandBottomY = accentH + bandH;

  doc.setFillColor(...brandRgb);
  doc.rect(0, 0, pageW, accentH, 'F');

  doc.setDrawColor(226, 232, 240);
  doc.setLineWidth(0.35);
  doc.line(marginX, bandBottomY, pageW - marginX, bandBottomY);

  if (tieneLogo) {
    try {
      const logoY = accentH + (bandH - logoInfo.drawH) / 2;
      doc.addImage(inst.logoColegio, logoInfo.format, marginX, logoY, logoInfo.drawW, logoInfo.drawH);
    } catch {
      // Si el logo falla al insertarse, el texto estructurado permanece intacto
    }
  }

  const textStartY = accentH + (bandH - textH) / 2 + 3.2;
  bloques.forEach((bloque) => {
    doc.setFont('helvetica', bloque.fontStyle);
    doc.setFontSize(bloque.fontSize);
    doc.setTextColor(...bloque.color);
    bloque.lineas.forEach((linea, idx) => {
      doc.text(linea, textCenterX, textStartY + bloque.offsetY + idx * bloque.lineH, { align: 'center' });
    });
  });

  let tituloY = bandBottomY + 5.2;
  doc.setTextColor(15, 23, 42);
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(9.8);
  doc.text(titulo, pageW / 2, tituloY, { align: 'center' });

  if (subtituloLimpio) {
    tituloY += 3.8;
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(7.8);
    doc.setTextColor(71, 85, 105);
    doc.text(subtituloLimpio, pageW / 2, tituloY, { align: 'center' });
  }

  return { headerBottomY: tituloY + 3, usaBannerPersonalizado: false, bannerDims: null };
}

function _prepararPieInstitucional(doc, inst, { contentW }) {
  const footerImgInfo = inst.piePaginaPersonalizado
    ? _medirImagenProporcional(doc, inst.piePaginaPersonalizado, contentW, 18)
    : null;
  if (footerImgInfo) {
    return {
      footerReservedH: footerImgInfo.drawH + 9.5,
      footerImgInfo,
    };
  }
  const tieneContacto = Boolean(inst.direccion || inst.telefono || inst.correo);
  return {
    footerReservedH: tieneContacto ? 16 : 11,
    footerImgInfo: null,
  };
}

function _dibujarPieInstitucional(
  doc,
  inst,
  { pageW, pageH, marginX, contentW, pageNum, totalPages, fechaGenerado, footerImgInfo },
) {
  const textoPaginacion = `Página ${pageNum} de ${totalPages} — Generado el ${fechaGenerado}`;

  if (footerImgInfo && inst.piePaginaPersonalizado) {
    try {
      const imgX = marginX + (contentW - footerImgInfo.drawW) / 2;
      const imgY = pageH - 8.5 - footerImgInfo.drawH;
      doc.addImage(
        inst.piePaginaPersonalizado,
        footerImgInfo.format,
        imgX,
        imgY,
        footerImgInfo.drawW,
        footerImgInfo.drawH,
      );
      doc.setFont('helvetica', 'normal');
      doc.setFontSize(6.5);
      doc.setTextColor(148, 163, 184);
      doc.text(textoPaginacion, pageW / 2, pageH - 4, { align: 'center' });
      return;
    } catch {
      // Fallback automático al pie estructurado si la imagen personalizada falla
    }
  }

  const lineaContacto = [
    inst.direccion,
    inst.telefono ? `Tel: ${inst.telefono}` : '',
    inst.correo,
  ]
    .filter(Boolean)
    .join(' · ');

  const dividerY = lineaContacto ? pageH - 13.5 : pageH - 9;
  doc.setDrawColor(203, 213, 225);
  doc.setLineWidth(0.3);
  doc.line(marginX, dividerY, pageW - marginX, dividerY);

  if (lineaContacto) {
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(6.5);
    doc.setTextColor(100, 116, 139);
    doc.text(truncarUnaLinea(doc, lineaContacto, contentW), pageW / 2, pageH - 9.2, { align: 'center' });
  }

  doc.setFont('helvetica', 'normal');
  doc.setFontSize(6.5);
  doc.setTextColor(148, 163, 184);
  doc.text(textoPaginacion, pageW / 2, pageH - 4.8, { align: 'center' });
}

export function construirTablaBoletin(materias = [], promedio = null) {
  const normalizadas = materias.map(normalizarCalificacion);
  const incluyeLegacy = normalizadas.some(usaEvaluacionesLegacy);
  const head = incluyeLegacy
    ? ['Materia', 'Eval 1', 'Eval 2', 'Eval 3', 'Eval 4', 'Resultado', 'Estado']
    : ['Materia', 'Progreso', 'Resultado', 'Estado'];
  const body = normalizadas.map((m) => {
    const valor = valorVisibleCalificacion(m);
    const resultado = valor == null ? '—' : `${valor}${esResultadoProvisional(m) ? ' (provisional)' : ''}`;
    const estado = m.aprobado === true ? 'Aprobado' : m.aprobado === false ? 'Reprobado' : 'Pendiente';
    return incluyeLegacy
      ? [m.materia_nombre, ...[m.evaluacion_1, m.evaluacion_2, m.evaluacion_3, m.evaluacion_4]
        .map(v => usaEvaluacionesLegacy(m) ? (v ?? '—') : 'No aplica'), resultado, estado]
      : [m.materia_nombre, resumenProgresoCalificacion(m), resultado, estado];
  });
  if (promedio != null) {
    body.push(incluyeLegacy
      ? [{ content: 'Promedio General', styles: { fontStyle: 'bold' } }, '', '', '', '', { content: promedio, styles: { fontStyle: 'bold' } }, '']
      : [{ content: 'Promedio General', styles: { fontStyle: 'bold' } }, '', { content: promedio, styles: { fontStyle: 'bold' } }, '']);
  }
  return { head, body, incluyeLegacy };
}

export function generarBoletinPDF(boletin = {}, institucion = {}, { descargar = true } = {}) {
  const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4' });
  const pageW = doc.internal.pageSize.getWidth();
  const pageH = doc.internal.pageSize.getHeight();
  const marginX = 14;
  const contentW = pageW - marginX * 2;

  const inst = normalizarInstitucionDocumento(institucion, boletin?.colegio);
  const cfgBoletin = boletin?.configuracion || {};
  const firmante = cfgBoletin.firmante || {};
  const tituloDoc = cfgBoletin.titulo_encabezado || 'BOLETÍN DE CALIFICACIONES';
  const subtituloDoc = cfgBoletin.subtitulo_encabezado || '';

  // ── 1. Encabezado institucional en página 1 ──
  const { headerBottomY } = _dibujarEncabezadoInstitucional(doc, inst, {
    pageW,
    marginX,
    contentW,
    titulo: tituloDoc,
    subtitulo: subtituloDoc,
  });
  const { footerReservedH, footerImgInfo } = _prepararPieInstitucional(doc, inst, { contentW });

  const repeatHeaderMarginTop = headerBottomY + 4;
  const safeBottomLimit = pageH - footerReservedH - 4;

  // ── 2. Datos del alumno (posicionamiento dinámico bajo el encabezado) ──
  doc.setTextColor(30, 30, 30);
  doc.setFontSize(9);
  const infoY = headerBottomY + 5;
  const col1 = marginX;
  const col2 = pageW / 2 + 4;

  doc.setFont('helvetica', 'bold');
  doc.text('Alumno:', col1, infoY);
  doc.setFont('helvetica', 'normal');
  doc.text(
    truncarUnaLinea(doc, `${boletin.alumno?.nombre || ''} ${boletin.alumno?.apellido || ''}`.trim() || 'N/A', col2 - (col1 + 18) - 3),
    col1 + 18,
    infoY,
  );

  doc.setFont('helvetica', 'bold');
  doc.text('Cédula:', col2, infoY);
  doc.setFont('helvetica', 'normal');
  doc.text(
    truncarUnaLinea(doc, formatearCedula(boletin.alumno?.cedula_escolar, 'N/A'), pageW - marginX - (col2 + 16)),
    col2 + 16,
    infoY,
  );

  doc.setFont('helvetica', 'bold');
  doc.text('Grado:', col1, infoY + 6);
  doc.setFont('helvetica', 'normal');
  doc.text(
    truncarUnaLinea(doc, boletin.alumno?.grado_seccion || 'N/A', col2 - (col1 + 15) - 3),
    col1 + 15,
    infoY + 6,
  );

  doc.setFont('helvetica', 'bold');
  doc.text('Lapso:', col2, infoY + 6);
  doc.setFont('helvetica', 'normal');
  doc.text(
    truncarUnaLinea(
      doc,
      `${boletin.lapso?.nombre || 'N/A'}${boletin.lapso?.periodo_escolar ? ` — ${boletin.lapso.periodo_escolar}` : ''}`,
      pageW - marginX - (col2 + 14),
    ),
    col2 + 14,
    infoY + 6,
  );

  doc.setDrawColor(BRAND);
  doc.setLineWidth(0.5);
  doc.line(marginX, infoY + 10, pageW - marginX, infoY + 10);

  // ── 3. Aviso de boletín provisional (lapso aún en curso) ──
  let tablaStartY = infoY + 14;
  if (boletin.lapso?.activo) {
    doc.setFontSize(7.5);
    doc.setFont('helvetica', 'italic');
    doc.setTextColor(150, 100, 0);
    doc.text(
      'Boletín provisional — el lapso está en curso, las notas pueden cambiar.',
      pageW / 2,
      tablaStartY,
      { align: 'center' }
    );
    doc.setTextColor(30, 30, 30);
    doc.setFont('helvetica', 'normal');
    tablaStartY += 5;
  }

  // ── 4. Tabla de materias (con reserva de encabezado y pie en todas las páginas) ──
  const promedio = boletin.promedio_general ?? boletin.resumen?.promedio_general ?? null;
  const tabla = construirTablaBoletin(boletin.materias || [], promedio);

  const tableStartY = tablaStartY;
  const brandRgb = _hexARgb(inst.colorPrimario || BRAND);
  const pageBeforeTable = doc.internal.getNumberOfPages();
  autoTable(doc, {
    startY: tableStartY,
    head: [tabla.head],
    body: tabla.body,
    theme: 'plain',
    styles: {
      fontSize: 8,
      cellPadding: 2.6,
      textColor: [30, 41, 59],
      lineColor: [226, 232, 240],
      lineWidth: 0.2,
    },
    headStyles: {
      fillColor: false,
      textColor: [255, 255, 255],
      fontStyle: 'bold',
      fontSize: 7.8,
      lineWidth: 0,
    },
    bodyStyles: {
      fillColor: [255, 255, 255],
      lineWidth: { bottom: 0.18 },
    },
    alternateRowStyles: { fillColor: [248, 250, 252] },
    columnStyles: {
      0: { cellWidth: 55 },
      1: { halign: 'center' },
      2: { halign: 'center' },
      3: { halign: 'center' },
      4: { halign: 'center' },
      [tabla.incluyeLegacy ? 5 : 2]: { halign: 'center', fontStyle: 'bold' },
      [tabla.incluyeLegacy ? 6 : 3]: { halign: 'center' },
    },
    willDrawCell: _crearWillDrawCellTablaRedondeada(doc, {
      marginX,
      contentW,
      brandRgb,
      bodyLength: tabla.body.length,
      lastColIdx: tabla.head.length - 1,
      radius: 2.5,
    }),
    margin: {
      left: marginX,
      right: marginX,
      top: repeatHeaderMarginTop,
      bottom: footerReservedH + 4,
    },
  });

  if (doc.internal.getNumberOfPages() === pageBeforeTable && doc.lastAutoTable?.finalY > tableStartY) {
    doc.setDrawColor(203, 213, 225);
    doc.setLineWidth(0.35);
    doc.roundedRect(marginX, tableStartY, contentW, doc.lastAutoTable.finalY - tableStartY, 2.5, 2.5, 'S');
  }

  // ── 5. Asistencia y Firmas (evitando superposición con el pie) ──
  let afterTableY = (doc.lastAutoTable?.finalY ?? tablaStartY) + 8;
  const bloqueCierreH = 38; // asistencia (~12mm) + espacio (18mm) + firmas (~8mm)
  if (afterTableY + bloqueCierreH > safeBottomLimit) {
    doc.addPage('letter', 'portrait');
    afterTableY = repeatHeaderMarginTop + 2;
  }

  const ast = boletin.asistencia || {};

  doc.setFontSize(9);
  doc.setFont('helvetica', 'bold');
  doc.setTextColor(0, 51, 102);
  doc.text('Resumen de Asistencia', marginX, afterTableY);

  doc.setTextColor(30, 30, 30);
  doc.setFont('helvetica', 'normal');
  const astY = afterTableY + 5;
  doc.text(`Días presentes: ${ast.dias_presentes ?? '—'}`, marginX, astY);
  doc.text(`Total de días: ${ast.total_dias ?? '—'}`, 70, astY);
  doc.text(`Ausencias: ${ast.ausencias ?? '—'}`, 126, astY);

  // ── 6. Firmas (usando firmante unificado de ConfiguracionBoletin si existe) ──
  const sigY = astY + 18;
  doc.setDrawColor(100, 100, 100);
  doc.setLineWidth(0.3);
  doc.line(marginX, sigY, 80, sigY);
  doc.line(pageW - 80, sigY, pageW - marginX, sigY);

  const nombreFirmante = [firmante.nombres, firmante.apellidos].filter(Boolean).join(' ').trim();
  const cargoFirmante = firmante.cargo || 'Director(a)';

  doc.setFontSize(8);
  doc.setTextColor(71, 85, 105);
  doc.text('Firma del Representante', 47, sigY + 4, { align: 'center' });
  doc.setFont('helvetica', 'bold');
  doc.setTextColor(30, 41, 59);
  doc.text(truncarUnaLinea(doc, nombreFirmante || cargoFirmante, 66), pageW - 47, sigY + 4, { align: 'center' });
  if (nombreFirmante || firmante.cedula) {
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(7.2);
    doc.setTextColor(100, 116, 139);
    const detalleFirmante = [
      nombreFirmante ? cargoFirmante : '',
      firmante.cedula ? `C.I.: ${formatearCedula(firmante.cedula, firmante.cedula)}` : '',
    ].filter(Boolean).join(' · ');
    doc.text(truncarUnaLinea(doc, detalleFirmante, 66), pageW - 47, sigY + 7.8, { align: 'center' });
  }

  // ── 7. Encabezado en páginas 2+ y pie en TODAS las páginas ──
  const totalPages = doc.internal.getNumberOfPages();
  const fechaGenerado = format(new Date(), "dd 'de' MMMM 'de' yyyy", { locale: es });
  for (let i = 1; i <= totalPages; i++) {
    doc.setPage(i);
    if (i > 1) {
      _dibujarEncabezadoInstitucional(doc, inst, {
        pageW,
        marginX,
        contentW,
        titulo: tituloDoc,
        subtitulo: subtituloDoc,
      });
    }
    _dibujarPieInstitucional(doc, inst, {
      pageW,
      pageH,
      marginX,
      contentW,
      pageNum: i,
      totalPages,
      fechaGenerado,
      footerImgInfo,
    });
  }

  if (descargar) {
    const nombreArchivo = `boletin_${boletin.alumno?.apellido || 'alumno'}_${boletin.lapso?.nombre || 'lapso'}.pdf`
      .replace(/\s+/g, '_').toLowerCase();
    doc.save(nombreArchivo);
  }

  return doc;
}

// ── Generador moderno Media General (Fase 3) ──────────────────────────────────

const HEAD_MEDIA_GENERAL = [
  'Área de Formación / Materia',
  '1er Lapso',
  '2do Lapso',
  '3er Lapso',
  'Def.',
];

const normalizarCeldaNota = (valor, { esFuturo = false, esNoEvaluado = false } = {}) => {
  if (esFuturo) return '';
  if (valor !== undefined && valor !== null && String(valor).trim() !== '') {
    const texto = String(valor).trim();
    if (texto.toUpperCase() === 'N/E') return 'N/E';
    return texto;
  }
  if (esNoEvaluado) return 'N/E';
  return '—';
};

export function construirFilasBoletinMediaGeneral(materias = [], lapsos = []) {
  const futurosPorNumero = new Set(
    (Array.isArray(lapsos) ? lapsos : [])
      .filter((l) => Boolean(l?.futuro))
      .map((l) => Number(l.numero)),
  );

  const body = (Array.isArray(materias) ? materias : []).map((m) => {
    const nombre = m?.nombre || m?.materia_nombre || 'Materia';
    const esNE = Boolean(m?.es_no_evaluado);
    const l1 = normalizarCeldaNota(m?.lapso_1, { esFuturo: futurosPorNumero.has(1) });
    const l2 = normalizarCeldaNota(m?.lapso_2, { esFuturo: futurosPorNumero.has(2) });
    const l3 = normalizarCeldaNota(m?.lapso_3, { esFuturo: futurosPorNumero.has(3) });
    const def = normalizarCeldaNota(m?.definitiva, { esFuturo: false, esNoEvaluado: esNE });
    return [nombre, l1, l2, l3, def];
  });

  return { head: [...HEAD_MEDIA_GENERAL], body };
}

const formatearDecimal2 = (valor) => {
  if (valor === undefined || valor === null || valor === '') return '—';
  const num = Number(valor);
  return Number.isFinite(num) ? num.toFixed(2) : String(valor);
};

const perfilDensidadMediaGeneral = (cantidadMaterias) => {
  if (cantidadMaterias <= 8) {
    return {
      fontSize: 8.5,
      headFontSize: 8.5,
      cellPadding: 2.4,
      cardH: 21,
      gap: 5,
      obsFontSize: 8.5,
      obsLineH: 4.1,
      schoolFontSize: 12,
      titleFontSize: 9.5,
    };
  }
  if (cantidadMaterias <= 13) {
    return {
      fontSize: 7.8,
      headFontSize: 7.8,
      cellPadding: 1.85,
      cardH: 19,
      gap: 4,
      obsFontSize: 8,
      obsLineH: 3.7,
      schoolFontSize: 11.5,
      titleFontSize: 9.0,
    };
  }
  if (cantidadMaterias <= 18) {
    return {
      fontSize: 7.0,
      headFontSize: 7.2,
      cellPadding: 1.3,
      cardH: 18,
      gap: 3.2,
      obsFontSize: 7.5,
      obsLineH: 3.4,
      schoolFontSize: 11,
      titleFontSize: 8.8,
    };
  }
  return {
    fontSize: 6.4,
    headFontSize: 6.6,
    cellPadding: 0.95,
    cardH: 17,
    gap: 2.8,
    obsFontSize: 7.2,
    obsLineH: 3.2,
    schoolFontSize: 10.5,
    titleFontSize: 8.5,
  };
};

const truncarUnaLinea = (doc, texto, maxWidth) => {
  const limpio = String(texto ?? '').replace(/\s+/g, ' ').trim();
  if (!limpio) return '';
  if (doc.getTextWidth(limpio) <= maxWidth) return limpio;
  const elipsis = '…';
  let lo = 0;
  let hi = limpio.length;
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2);
    const candidato = `${limpio.slice(0, mid).trimEnd()}${elipsis}`;
    if (doc.getTextWidth(candidato) <= maxWidth) {
      lo = mid;
    } else {
      hi = mid - 1;
    }
  }
  return lo > 0 ? `${limpio.slice(0, lo).trimEnd()}${elipsis}` : elipsis;
};

const limitarLineas = (doc, texto, maxWidth, maxLineas) => {
  const limpio = String(texto ?? '').replace(/\s+/g, ' ').trim();
  if (!limpio) return [];
  const lineas = doc.splitTextToSize(limpio, maxWidth);
  if (lineas.length <= maxLineas) return lineas;
  const visibles = lineas.slice(0, maxLineas);
  const ultimaOriginal = visibles[maxLineas - 1] || '';
  visibles[maxLineas - 1] = truncarUnaLinea(doc, `${ultimaOriginal}…`, maxWidth);
  return visibles;
};

const slugArchivo = (texto, fallback) =>
  String(texto || fallback)
    .trim()
    .replace(/\s+/g, '_')
    .toLowerCase();

export function construirNombreArchivoBoletin(datosLote = {}) {
  const estudiantes = Array.isArray(datosLote?.estudiantes) ? datosLote.estudiantes : [];
  const lote = datosLote?.lote || {};
  const slugLapso = slugArchivo(lote.lapso_nombre, 'lapso');
  if (estudiantes.length === 1) {
    const nombreUnico =
      estudiantes[0]?.nombre_completo || estudiantes[0]?.alumno_nombre || 'estudiante';
    return `boletin_${slugArchivo(nombreUnico, 'estudiante')}_${slugLapso}.pdf`;
  }
  const slugGrado = slugArchivo(lote.grado_nombre, 'seccion');
  return `boletines_${slugGrado}_${slugLapso}.pdf`;
}

export function generarLoteBoletinesPDF(
  datosLote = {},
  { descargar = true, institucion = {} } = {},
) {
  const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4' });
  const estudiantes = Array.isArray(datosLote?.estudiantes) ? datosLote.estudiantes : [];

  if (estudiantes.length === 0) {
    return doc;
  }

  const pageW = doc.internal.pageSize.getWidth();
  const pageH = doc.internal.pageSize.getHeight();
  const marginX = 14;
  const contentW = pageW - marginX * 2;

  const colegio = datosLote?.colegio || {};
  const configuracion = datosLote?.configuracion || {};
  const indicadores = configuracion.indicadores || {};
  const firmante = configuracion.firmante || {};
  const lote = datosLote?.lote || {};
  const lapsos = Array.isArray(datosLote?.lapsos) ? datosLote.lapsos : [];
  const resumenSeccion = datosLote?.resumen_seccion || {};

  const inst = normalizarInstitucionDocumento(institucion, colegio);
  const nombreColegio = inst.nombre;
  const lineaMetaColegio = [formatearRif(inst.rif), inst.direccion].filter(Boolean).join(' · ');
  const tituloEncabezado =
    configuracion.titulo_encabezado || 'BOLETÍN INFORMATIVO DE RENDIMIENTO ACADÉMICO';
  const subtituloEncabezado =
    configuracion.subtitulo_encabezado ?? 'Educación Media General';
  const piePagina = (configuracion.pie_pagina || '').trim();

  const bannerMediaInfo = inst.encabezadoPersonalizado
    ? _medirImagenProporcional(doc, inst.encabezadoPersonalizado, contentW, 28)
    : null;
  const logoMediaInfo = !bannerMediaInfo && inst.logoColegio
    ? _medirImagenProporcional(doc, inst.logoColegio, 16, 16)
    : null;
  const pieMediaInfo = inst.piePaginaPersonalizado
    ? _medirImagenProporcional(doc, inst.piePaginaPersonalizado, contentW, 15)
    : null;

  const footerDateY = pageH - 4;
  const pieBottomY = pageH - 7.5;
  const pieTopY = pieMediaInfo ? pieBottomY - pieMediaInfo.drawH : pageH - 11;
  // Garantizar al menos 7 mm libres entre el texto bajo la línea de firma y el borde superior del pie
  const sigLineY = Math.min(pageH - 25, pieTopY - 14.8);
  const sigTopY = sigLineY - 10;
  const tableBottomMargin = Math.max(42, Math.ceil(pageH - sigTopY + 8));

  const fechaGenerado = format(new Date(), "dd 'de' MMMM yyyy", { locale: es });

  estudiantes.forEach((est, idx) => {
    if (idx > 0) {
      doc.addPage('a4', 'portrait');
    }

    const materias = Array.isArray(est?.materias) ? est.materias : [];
    const densidad = perfilDensidadMediaGeneral(materias.length);

    // ── 1. Membrete editorial moderno sobre fondo blanco (banner personalizado o estructurado) ──
    let headerH = 0;
    let usoBanner = false;
    if (bannerMediaInfo && inst.encabezadoPersonalizado) {
      try {
        const bannerTop = 6;
        const bannerX = marginX + (contentW - bannerMediaInfo.drawW) / 2;
        doc.addImage(
          inst.encabezadoPersonalizado,
          bannerMediaInfo.format,
          bannerX,
          bannerTop,
          bannerMediaInfo.drawW,
          bannerMediaInfo.drawH,
        );
        let yTitulo = bannerTop + bannerMediaInfo.drawH + 3.2;
        doc.setFont('helvetica', 'bold');
        doc.setFontSize(densidad.titleFontSize);
        doc.setTextColor(15, 23, 42);
        const lineasTitulo = limitarLineas(doc, tituloEncabezado, contentW, 2);
        const titleLineH = densidad.titleFontSize * 0.39;
        lineasTitulo.forEach((linea, lIdx) => {
          doc.text(linea, pageW / 2, yTitulo + lIdx * titleLineH, { align: 'center' });
        });
        yTitulo += lineasTitulo.length * titleLineH;

        const subtituloLimpio = String(subtituloEncabezado || '').trim();
        if (subtituloLimpio) {
          yTitulo += 0.4;
          doc.setFont('helvetica', 'normal');
          doc.setFontSize(7.6);
          doc.setTextColor(71, 85, 105);
          const lineasSub = limitarLineas(doc, subtituloLimpio, contentW, 1);
          doc.text(lineasSub[0], pageW / 2, yTitulo, { align: 'center' });
          yTitulo += 3.0;
        }
        headerH = yTitulo + 1.2;
        doc.setDrawColor(226, 232, 240);
        doc.setLineWidth(0.35);
        doc.line(marginX, headerH, pageW - marginX, headerH);
        usoBanner = true;
      } catch {
        usoBanner = false;
      }
    }

    if (!usoBanner) {
      const bloquesMembrete = [];
      let yMembrete = 2.5 + 4.8;
      const tieneLogo = Boolean(logoMediaInfo);
      const textAreaX = tieneLogo ? marginX + logoMediaInfo.drawW + 4 : marginX;
      const textAreaW = tieneLogo ? contentW - logoMediaInfo.drawW - 4 : contentW;
      const textCenterX = textAreaX + textAreaW / 2;

      doc.setFont('helvetica', 'bold');
      doc.setFontSize(densidad.schoolFontSize);
      const lineasColegio = limitarLineas(doc, nombreColegio, textAreaW, 2);
      const schoolLineH = densidad.schoolFontSize * 0.39;
      bloquesMembrete.push({
        lineas: lineasColegio,
        startY: yMembrete,
        lineH: schoolLineH,
        fontStyle: 'bold',
        fontSize: densidad.schoolFontSize,
        color: [0, 51, 102],
      });
      yMembrete += lineasColegio.length * schoolLineH;

      if (lineaMetaColegio) {
        yMembrete += 0.6;
        doc.setFont('helvetica', 'normal');
        doc.setFontSize(7);
        const lineasMeta = limitarLineas(doc, lineaMetaColegio, textAreaW, 2);
        const metaLineH = 3.0;
        bloquesMembrete.push({
          lineas: lineasMeta,
          startY: yMembrete,
          lineH: metaLineH,
          fontStyle: 'normal',
          fontSize: 7,
          color: [100, 116, 139],
        });
        yMembrete += lineasMeta.length * metaLineH;
      }

      yMembrete += 1.4;
      doc.setFont('helvetica', 'bold');
      doc.setFontSize(densidad.titleFontSize);
      const lineasTitulo = limitarLineas(doc, tituloEncabezado, textAreaW, 3);
      const titleLineH = densidad.titleFontSize * 0.4;
      bloquesMembrete.push({
        lineas: lineasTitulo,
        startY: yMembrete,
        lineH: titleLineH,
        fontStyle: 'bold',
        fontSize: densidad.titleFontSize,
        color: [15, 23, 42],
      });
      yMembrete += lineasTitulo.length * titleLineH;

      const subtituloLimpio = String(subtituloEncabezado || '').trim();
      if (subtituloLimpio) {
        yMembrete += 0.5;
        doc.setFont('helvetica', 'normal');
        doc.setFontSize(7.8);
        const lineasSub = limitarLineas(doc, subtituloLimpio, textAreaW, 2);
        const subLineH = 3.2;
        bloquesMembrete.push({
          lineas: lineasSub,
          startY: yMembrete,
          lineH: subLineH,
          fontStyle: 'normal',
          fontSize: 7.8,
          color: [71, 85, 105],
        });
        yMembrete += lineasSub.length * subLineH;
      }

      headerH = Math.max(yMembrete + 1.5, tieneLogo ? 2.5 + logoMediaInfo.drawH + 5 : 0);

      // Fondo blanco limpio + banda superior fina 2.5 mm en BRAND + borde inferior sutil
      doc.setFillColor(BRAND);
      doc.rect(0, 0, pageW, 2.5, 'F');

      doc.setDrawColor(226, 232, 240);
      doc.setLineWidth(0.35);
      doc.line(marginX, headerH, pageW - marginX, headerH);

      if (tieneLogo) {
        try {
          const logoY = 2.5 + (headerH - 2.5 - logoMediaInfo.drawH) / 2;
          doc.addImage(
            inst.logoColegio,
            logoMediaInfo.format,
            marginX,
            logoY,
            logoMediaInfo.drawW,
            logoMediaInfo.drawH,
          );
        } catch {
          // Continúa sin logo si falla la inserción
        }
      }

      bloquesMembrete.forEach((bloque) => {
        doc.setFont('helvetica', bloque.fontStyle);
        doc.setFontSize(bloque.fontSize);
        doc.setTextColor(...bloque.color);
        bloque.lineas.forEach((linea, lIdx) => {
          doc.text(linea, textCenterX, bloque.startY + lIdx * bloque.lineH, { align: 'center' });
        });
      });
    }

    // ── 2. Tarjeta de datos del estudiante ──
    let cursorY = headerH + densidad.gap;
    doc.setDrawColor(210, 218, 226);
    doc.setFillColor(248, 250, 252);
    doc.roundedRect(marginX, cursorY, contentW, densidad.cardH, 2, 2, 'FD');

    const cedulaTexto = formatearCedula(est?.cedula || est?.cedula_escolar, 'N/A');
    const gradoTexto = est?.grado_nombre || lote.grado_nombre || 'N/A';
    const periodoTexto = lote.periodo_nombre || 'N/A';
    const lapsoTexto = lote.lapso_nombre || 'N/A';

    const col1X = marginX + 4;
    const col2X = marginX + contentW * 0.56;
    const filaStep = densidad.cardH <= 17 ? 5.0 : densidad.cardH <= 19 ? 5.4 : 5.7;
    const fila1Y = cursorY + 5.0;
    const fila2Y = fila1Y + filaStep;
    const fila3Y = fila2Y + filaStep;

    doc.setTextColor(90, 100, 112);
    doc.setFont('helvetica', 'bold');
    doc.setFontSize(7.5);
    doc.text('Estudiante:', col1X, fila1Y);
    doc.text('Cédula:', col2X, fila1Y);
    doc.text('Grado / Sección:', col1X, fila2Y);
    doc.text('Período Escolar:', col2X, fila2Y);
    doc.text('Lapso Evaluado:', col1X, fila3Y);

    doc.setTextColor(25, 30, 38);
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(8.2);
    const maxWCol1Nombre = col2X - (col1X + 20) - 3;
    const maxWCol1Grado = col2X - (col1X + 25) - 3;
    const maxWCol2Cedula = marginX + contentW - (col2X + 14) - 3;
    const maxWCol2Periodo = marginX + contentW - (col2X + 25) - 3;
    const maxWLapso = marginX + contentW - (col1X + 25) - 3;

    doc.text(
      truncarUnaLinea(doc, est?.nombre_completo || est?.alumno_nombre || 'Sin nombre', maxWCol1Nombre),
      col1X + 20,
      fila1Y,
    );
    doc.text(truncarUnaLinea(doc, String(cedulaTexto), maxWCol2Cedula), col2X + 14, fila1Y);
    doc.text(truncarUnaLinea(doc, String(gradoTexto), maxWCol1Grado), col1X + 25, fila2Y);
    doc.text(truncarUnaLinea(doc, String(periodoTexto), maxWCol2Periodo), col2X + 25, fila2Y);
    doc.text(truncarUnaLinea(doc, String(lapsoTexto), maxWLapso), col1X + 25, fila3Y);

    cursorY += densidad.cardH + densidad.gap;

    // ── 3. Tabla de 3 lapsos + Definitiva (fondo blanco + cabecera brand + marco semi redondeado) ──
    const brandRgbLote = _hexARgb(inst.colorPrimario || BRAND);
    const tabla = construirFilasBoletinMediaGeneral(materias, lapsos);
    const tablaTopY = cursorY;
    autoTable(doc, {
      startY: tablaTopY,
      head: [tabla.head],
      body: tabla.body,
      theme: 'plain',
      rowPageBreak: 'avoid',
      pageBreak: 'avoid',
      styles: {
        fontSize: densidad.fontSize,
        cellPadding: densidad.cellPadding,
        textColor: [30, 41, 59],
        lineColor: [226, 232, 240],
        lineWidth: 0.2,
        overflow: 'ellipsize',
      },
      headStyles: {
        fillColor: false,
        textColor: [255, 255, 255],
        fontStyle: 'bold',
        fontSize: densidad.headFontSize,
        halign: 'center',
        lineWidth: 0,
      },
      bodyStyles: {
        fillColor: [255, 255, 255],
        lineWidth: { bottom: 0.18 },
      },
      alternateRowStyles: { fillColor: [248, 250, 252] },
      columnStyles: {
        0: { cellWidth: 102, halign: 'left' },
        1: { cellWidth: 20, halign: 'center' },
        2: { cellWidth: 20, halign: 'center' },
        3: { cellWidth: 20, halign: 'center' },
        4: { cellWidth: 20, halign: 'center', fontStyle: 'bold' },
      },
      didParseCell: (data) => {
        if (data.section !== 'body') return;
        const raw = String(data.cell.raw ?? '').trim();
        if (data.column.index === 4) {
          data.cell.styles.fillColor = [241, 245, 249];
          data.cell.styles.textColor = [0, 51, 102];
          data.cell.styles.fontStyle = 'bold';
        }
        if (raw === 'N/E') {
          data.cell.styles.textColor = [180, 83, 9];
          data.cell.styles.fontStyle = 'bold';
        } else if (raw === '—') {
          data.cell.styles.textColor = [148, 163, 184];
        }
      },
      willDrawCell: _crearWillDrawCellTablaRedondeada(doc, {
        marginX,
        contentW,
        brandRgb: brandRgbLote,
        bodyLength: tabla.body.length,
        lastColIdx: tabla.head.length - 1,
        radius: 2.5,
      }),
      margin: { left: marginX, right: marginX, bottom: tableBottomMargin },
    });

    const tablaBottomY = doc.lastAutoTable?.finalY || tablaTopY;
    if (tablaBottomY > tablaTopY) {
      doc.setDrawColor(203, 213, 225);
      doc.setLineWidth(0.35);
      doc.roundedRect(marginX, tablaTopY, contentW, tablaBottomY - tablaTopY, 2.5, 2.5, 'S');
    }

    cursorY = tablaBottomY + densidad.gap;

    // ── 4. Tarjetas de resumen condicionales ──
    const tarjetas = [
      {
        label: 'Promedio Estudiante',
        shortLabel: 'PROM. ESTUDIANTE',
        valor: formatearDecimal2(est?.promedio_estudiante),
      },
    ];
    if (indicadores.mostrar_promedio_seccion !== false) {
      tarjetas.push({
        label: 'Promedio Sección',
        shortLabel: 'PROM. SECCIÓN',
        valor: formatearDecimal2(resumenSeccion.promedio_seccion),
      });
    }
    if (indicadores.mostrar_posicion_seccion !== false) {
      const posTexto =
        est?.posicion != null && est?.posicion !== ''
          ? `${est.posicion}°`
          : '—';
      tarjetas.push({
        label: 'Posición',
        shortLabel: 'POSICIÓN',
        valor: posTexto,
      });
    }
    if (indicadores.mostrar_inasistencias !== false) {
      tarjetas.push({
        label: 'Inasistencias',
        shortLabel: 'INASISTENCIAS',
        valor: est?.asistencia?.inasistencias ?? '—',
      });
    }
    if (indicadores.mostrar_retardos === true) {
      tarjetas.push({
        label: 'Retardos',
        shortLabel: 'RETARDOS',
        valor: est?.asistencia?.retardos ?? '—',
      });
    }

    const cardGap = 2.5;
    const totalCards = tarjetas.length;
    const usaEtiquetaCorta = totalCards >= 5;
    const cardW = (contentW - cardGap * (totalCards - 1)) / totalCards;
    const kpiH = 15.5;

    if (cursorY + kpiH <= sigTopY - 3) {
      tarjetas.forEach((tarjeta, tIdx) => {
        const x = marginX + tIdx * (cardW + cardGap);
        doc.setDrawColor(210, 218, 226);
        doc.setFillColor(248, 250, 252);
        doc.roundedRect(x, cursorY, cardW, kpiH, 1.5, 1.5, 'FD');

        doc.setFont('helvetica', 'bold');
        doc.setFontSize(usaEtiquetaCorta ? 6 : 6.8);
        doc.setTextColor(95, 105, 118);
        const etiquetaKpi = usaEtiquetaCorta ? tarjeta.shortLabel : tarjeta.label.toUpperCase();
        doc.text(truncarUnaLinea(doc, etiquetaKpi, cardW - 2.5), x + cardW / 2, cursorY + 5.2, {
          align: 'center',
        });

        doc.setFont('helvetica', 'bold');
        doc.setFontSize(10);
        doc.setTextColor(0, 51, 102);
        doc.text(String(tarjeta.valor), x + cardW / 2, cursorY + 12.2, {
          align: 'center',
          maxWidth: cardW - 2,
        });
      });

      cursorY += kpiH + densidad.gap;
    }

    // ── 5. Observaciones (con truncamiento seguro) ──
    if (indicadores.mostrar_observaciones !== false) {
      const espacioDisponible = sigTopY - 3 - cursorY;
      if (espacioDisponible >= 14) {
        const textoObs = (est?.observacion || '').trim() || 'Sin observaciones registradas.';
        doc.setFont('helvetica', 'normal');
        doc.setFontSize(densidad.obsFontSize);
        const lineas = doc.splitTextToSize(textoObs, contentW - 8);
        const maxLineas = Math.max(1, Math.floor((espacioDisponible - 8.5) / densidad.obsLineH));
        const lineasVisibles = lineas.slice(0, maxLineas);
        if (lineas.length > maxLineas && lineasVisibles.length > 0) {
          const ultima = lineasVisibles[lineasVisibles.length - 1];
          lineasVisibles[lineasVisibles.length - 1] =
            ultima.length > 3 ? `${ultima.slice(0, -1).trimEnd()}…` : `${ultima}…`;
        }

        const boxH = Math.min(espacioDisponible, 8 + lineasVisibles.length * densidad.obsLineH + 2);
        doc.setDrawColor(210, 218, 226);
        doc.setFillColor(255, 255, 255);
        doc.roundedRect(marginX, cursorY, contentW, boxH, 1.5, 1.5, 'FD');

        doc.setFont('helvetica', 'bold');
        doc.setFontSize(7.5);
        doc.setTextColor(0, 51, 102);
        doc.text('OBSERVACIONES', marginX + 4, cursorY + 5);

        doc.setFont('helvetica', 'normal');
        doc.setFontSize(densidad.obsFontSize);
        doc.setTextColor(35, 40, 48);
        lineasVisibles.forEach((linea, lIdx) => {
          doc.text(linea, marginX + 4, cursorY + 9.5 + lIdx * densidad.obsLineH);
        });
      }
    }

    // ── 6. Bloque de firmas y sello físico ──
    doc.setDrawColor(100, 110, 120);
    doc.setLineWidth(0.3);

    // Firma del representante (izquierda)
    const leftSigX1 = marginX + 6;
    const leftSigX2 = marginX + 74;
    const leftSigMid = (leftSigX1 + leftSigX2) / 2;
    doc.line(leftSigX1, sigLineY, leftSigX2, sigLineY);
    doc.setFont('helvetica', 'bold');
    doc.setFontSize(7.8);
    doc.setTextColor(55, 65, 81);
    doc.text('Firma del Representante', leftSigMid, sigLineY + 4, { align: 'center' });

    // Firma del firmante institucional (derecha)
    const rightSigX1 = pageW - marginX - 78;
    const rightSigX2 = pageW - marginX - 6;
    const rightSigMid = (rightSigX1 + rightSigX2) / 2;
    doc.line(rightSigX1, sigLineY, rightSigX2, sigLineY);

    const nombreFirmante = [firmante.nombres, firmante.apellidos].filter(Boolean).join(' ').trim();
    const cargoFirmante = firmante.cargo || 'Director(a)';
    doc.setFont('helvetica', 'bold');
    doc.setFontSize(7.8);
    doc.setTextColor(35, 40, 48);
    doc.text(
      truncarUnaLinea(doc, nombreFirmante || cargoFirmante, 74),
      rightSigMid,
      sigLineY + 4,
      { align: 'center' },
    );

    doc.setFont('helvetica', 'normal');
    doc.setFontSize(7.2);
    doc.setTextColor(90, 100, 112);
    const detalleFirmante = [
      nombreFirmante ? cargoFirmante : '',
      firmante.cedula ? `C.I.: ${formatearCedula(firmante.cedula, firmante.cedula)}` : '',
    ]
      .filter(Boolean)
      .join(' · ');
    doc.text(
      truncarUnaLinea(doc, detalleFirmante || 'Firma y Sello del Plantel', 74),
      rightSigMid,
      sigLineY + 7.8,
      { align: 'center' },
    );

    // ── 7. Pie de página (banner personalizado si existe o texto institucional) ──
    let usoPieImagen = false;
    if (pieMediaInfo && inst.piePaginaPersonalizado) {
      try {
        const pieX = marginX + (contentW - pieMediaInfo.drawW) / 2;
        const pieY = pieTopY;
        doc.addImage(
          inst.piePaginaPersonalizado,
          pieMediaInfo.format,
          pieX,
          pieY,
          pieMediaInfo.drawW,
          pieMediaInfo.drawH,
        );
        doc.setFont('helvetica', 'normal');
        doc.setFontSize(6.4);
        doc.setTextColor(148, 163, 184);
        doc.text(`Emitido el ${fechaGenerado}`, pageW / 2, footerDateY, { align: 'center' });
        usoPieImagen = true;
      } catch {
        usoPieImagen = false;
      }
    }

    if (!usoPieImagen) {
      const footerTexto = piePagina
        ? `${piePagina} — Emitido el ${fechaGenerado}`
        : `Emitido el ${fechaGenerado}`;
      doc.setFont('helvetica', 'normal');
      doc.setFontSize(6.8);
      doc.setTextColor(135, 145, 155);
      const lineasFooter = limitarLineas(doc, footerTexto, contentW, 2);
      const footerLineH = 3.0;
      const footerStartY = pageH - 5 - (lineasFooter.length - 1) * footerLineH;
      lineasFooter.forEach((linea, fIdx) => {
        doc.text(linea, pageW / 2, footerStartY + fIdx * footerLineH, { align: 'center' });
      });
    }
  });

  if (descargar) {
    doc.save(construirNombreArchivoBoletin(datosLote));
  }

  return doc;
}
