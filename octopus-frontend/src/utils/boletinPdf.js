import jsPDF from 'jspdf';
import autoTable from 'jspdf-autotable';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import { mostrarCedula } from './cedulaEscolar';
import { esResultadoProvisional, normalizarCalificacion, resumenProgresoCalificacion, usaEvaluacionesLegacy, valorVisibleCalificacion } from './calificaciones';

const BRAND = '#003366';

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

export function generarBoletinPDF(boletin) {
  const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'letter' });
  const pageW = doc.internal.pageSize.getWidth();
  const pageH = doc.internal.pageSize.getHeight();

  // ── Header ──
  doc.setFillColor(BRAND);
  doc.rect(0, 0, pageW, 28, 'F');

  doc.setTextColor(255, 255, 255);
  doc.setFontSize(14);
  doc.setFont('helvetica', 'bold');
  doc.text(boletin.colegio?.nombre_colegio || 'Institución Educativa', pageW / 2, 10, { align: 'center' });

  doc.setFontSize(10);
  doc.setFont('helvetica', 'normal');
  doc.text('BOLETÍN DE CALIFICACIONES', pageW / 2, 17, { align: 'center' });

  if (boletin.colegio?.direccion_colegio) {
    doc.setFontSize(7);
    doc.text(boletin.colegio.direccion_colegio, pageW / 2, 23, { align: 'center' });
  }

  // ── Datos del alumno ──
  doc.setTextColor(30, 30, 30);
  doc.setFontSize(9);
  const infoY = 36;
  const col1 = 14;
  const col2 = pageW / 2 + 4;

  doc.setFont('helvetica', 'bold');
  doc.text('Alumno:', col1, infoY);
  doc.setFont('helvetica', 'normal');
  doc.text(`${boletin.alumno?.nombre} ${boletin.alumno?.apellido}`, col1 + 18, infoY);

  doc.setFont('helvetica', 'bold');
  doc.text('Cédula:', col2, infoY);
  doc.setFont('helvetica', 'normal');
  doc.text(mostrarCedula(boletin.alumno?.cedula_escolar, 'N/A'), col2 + 16, infoY);

  doc.setFont('helvetica', 'bold');
  doc.text('Grado:', col1, infoY + 6);
  doc.setFont('helvetica', 'normal');
  doc.text(boletin.alumno?.grado_seccion || 'N/A', col1 + 15, infoY + 6);

  doc.setFont('helvetica', 'bold');
  doc.text('Lapso:', col2, infoY + 6);
  doc.setFont('helvetica', 'normal');
  doc.text(`${boletin.lapso?.nombre} — ${boletin.lapso?.periodo_escolar}`, col2 + 14, infoY + 6);

  doc.setDrawColor(BRAND);
  doc.setLineWidth(0.5);
  doc.line(14, infoY + 10, pageW - 14, infoY + 10);

  // ── Aviso de boletín provisional (lapso aún en curso) ──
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

  // ── Tabla de materias ──
  const promedio = boletin.promedio_general ?? boletin.resumen?.promedio_general ?? null;
  const tabla = construirTablaBoletin(boletin.materias || [], promedio);

  autoTable(doc, {
    startY: tablaStartY,
    head: [tabla.head],
    body: tabla.body,
    styles: { fontSize: 8, cellPadding: 2.5 },
    headStyles: { fillColor: BRAND, textColor: [255, 255, 255], fontStyle: 'bold', fontSize: 8 },
    alternateRowStyles: { fillColor: [245, 245, 245] },
    columnStyles: {
      0: { cellWidth: 55 },
      1: { halign: 'center' },
      2: { halign: 'center' },
      3: { halign: 'center' },
      4: { halign: 'center' },
      [tabla.incluyeLegacy ? 5 : 2]: { halign: 'center', fontStyle: 'bold' },
      [tabla.incluyeLegacy ? 6 : 3]: { halign: 'center' },
    },
    margin: { left: 14, right: 14 },
  });

  // ── Asistencia ──
  const afterTableY = doc.lastAutoTable.finalY + 8;
  const ast = boletin.asistencia || {};

  doc.setFontSize(9);
  doc.setFont('helvetica', 'bold');
  doc.setTextColor(0, 51, 102);
  doc.text('Resumen de Asistencia', 14, afterTableY);

  doc.setTextColor(30, 30, 30);
  doc.setFont('helvetica', 'normal');
  const astY = afterTableY + 5;
  doc.text(`Días presentes: ${ast.dias_presentes ?? '—'}`, 14, astY);
  doc.text(`Total de días: ${ast.total_dias ?? '—'}`, 70, astY);
  doc.text(`Ausencias: ${ast.ausencias ?? '—'}`, 126, astY);

  // ── Firmas ──
  const sigY = astY + 18;
  doc.setDrawColor(100, 100, 100);
  doc.setLineWidth(0.3);
  doc.line(14, sigY, 80, sigY);
  doc.line(pageW - 80, sigY, pageW - 14, sigY);

  doc.setFontSize(8);
  doc.setTextColor(100, 100, 100);
  doc.text('Firma del Representante', 47, sigY + 4, { align: 'center' });
  doc.text('Director(a)', pageW - 47, sigY + 4, { align: 'center' });

  // ── Footer en TODAS las páginas ──
  const totalPages = doc.internal.getNumberOfPages();
  const fechaGenerado = format(new Date(), "dd 'de' MMMM yyyy", { locale: es });
  for (let i = 1; i <= totalPages; i++) {
    doc.setPage(i);
    doc.setFontSize(7);
    doc.setTextColor(160, 160, 160);
    doc.text(
      `Página ${i} de ${totalPages} — Generado el ${fechaGenerado} — Octopus ERP`,
      pageW / 2,
      pageH - 6,
      { align: 'center' }
    );
  }

  const nombreArchivo = `boletin_${boletin.alumno?.apellido || 'alumno'}_${boletin.lapso?.nombre || 'lapso'}.pdf`
    .replace(/\s+/g, '_').toLowerCase();
  doc.save(nombreArchivo);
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
      cellPadding: 2.5,
      headerH: 28,
      cardH: 21,
      gap: 5,
      obsFontSize: 8.5,
      obsLineH: 4.1,
    };
  }
  if (cantidadMaterias <= 13) {
    return {
      fontSize: 7.8,
      headFontSize: 7.8,
      cellPadding: 1.85,
      headerH: 25,
      cardH: 19,
      gap: 4,
      obsFontSize: 8,
      obsLineH: 3.7,
    };
  }
  return {
    fontSize: 7.0,
    headFontSize: 7.2,
    cellPadding: 1.25,
    headerH: 23,
    cardH: 18,
    gap: 3,
    obsFontSize: 7.5,
    obsLineH: 3.4,
  };
};

export function generarLoteBoletinesPDF(datosLote = {}, { descargar = true } = {}) {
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

  const nombreColegio = colegio.nombre_colegio || 'Institución Educativa';
  const rifColegio = colegio.rif ? `RIF: ${colegio.rif}` : '';
  const direccionColegio = colegio.direccion_colegio || colegio.direccion || '';
  const lineaMetaColegio = [rifColegio, direccionColegio].filter(Boolean).join(' · ');
  const tituloEncabezado =
    configuracion.titulo_encabezado || 'BOLETÍN INFORMATIVO DE RENDIMIENTO ACADÉMICO';
  const subtituloEncabezado =
    configuracion.subtitulo_encabezado || 'Educación Media General';
  const piePagina = configuracion.pie_pagina || '';

  const fechaGenerado = format(new Date(), "dd 'de' MMMM yyyy", { locale: es });

  estudiantes.forEach((est, idx) => {
    if (idx > 0) {
      doc.addPage('a4', 'portrait');
    }

    const materias = Array.isArray(est?.materias) ? est.materias : [];
    const densidad = perfilDensidadMediaGeneral(materias.length);

    // ── 1. Membrete institucional ──
    doc.setFillColor(BRAND);
    doc.rect(0, 0, pageW, densidad.headerH, 'F');

    doc.setTextColor(255, 255, 255);
    doc.setFont('helvetica', 'bold');
    doc.setFontSize(12);
    doc.text(nombreColegio, pageW / 2, 7.5, { align: 'center', maxWidth: contentW });

    if (lineaMetaColegio) {
      doc.setFont('helvetica', 'normal');
      doc.setFontSize(7);
      doc.text(lineaMetaColegio, pageW / 2, 12, { align: 'center', maxWidth: contentW });
    }

    doc.setFont('helvetica', 'bold');
    doc.setFontSize(9.5);
    doc.text(tituloEncabezado, pageW / 2, densidad.headerH - 6.5, {
      align: 'center',
      maxWidth: contentW,
    });

    if (subtituloEncabezado) {
      doc.setFont('helvetica', 'normal');
      doc.setFontSize(8);
      doc.text(subtituloEncabezado, pageW / 2, densidad.headerH - 2.3, {
        align: 'center',
        maxWidth: contentW,
      });
    }

    // ── 2. Tarjeta de datos del estudiante ──
    let cursorY = densidad.headerH + densidad.gap;
    doc.setDrawColor(210, 218, 226);
    doc.setFillColor(248, 250, 252);
    doc.roundedRect(marginX, cursorY, contentW, densidad.cardH, 2, 2, 'FD');

    const cedulaTexto = est?.cedula || mostrarCedula(est?.cedula_escolar, 'N/A');
    const gradoTexto = est?.grado_nombre || lote.grado_nombre || 'N/A';
    const periodoTexto = lote.periodo_nombre || 'N/A';
    const lapsoTexto = lote.lapso_nombre || 'N/A';

    const col1X = marginX + 4;
    const col2X = marginX + contentW * 0.56;
    const fila1Y = cursorY + 5.5;
    const fila2Y = cursorY + 11.2;
    const fila3Y = cursorY + 16.5;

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
    doc.text(est?.nombre_completo || 'Sin nombre', col1X + 20, fila1Y, { maxWidth: 74 });
    doc.text(String(cedulaTexto), col2X + 14, fila1Y, { maxWidth: 60 });
    doc.text(String(gradoTexto), col1X + 25, fila2Y, { maxWidth: 68 });
    doc.text(String(periodoTexto), col2X + 25, fila2Y, { maxWidth: 50 });
    doc.text(String(lapsoTexto), col1X + 25, fila3Y, { maxWidth: 140 });

    cursorY += densidad.cardH + densidad.gap;

    // ── 3. Tabla de 3 lapsos + Definitiva ──
    const tabla = construirFilasBoletinMediaGeneral(materias, lapsos);
    autoTable(doc, {
      startY: cursorY,
      head: [tabla.head],
      body: tabla.body,
      theme: 'grid',
      rowPageBreak: 'avoid',
      pageBreak: 'avoid',
      styles: {
        fontSize: densidad.fontSize,
        cellPadding: densidad.cellPadding,
        textColor: [30, 35, 42],
        lineColor: [215, 222, 230],
        lineWidth: 0.2,
        overflow: 'ellipsize',
      },
      headStyles: {
        fillColor: BRAND,
        textColor: [255, 255, 255],
        fontStyle: 'bold',
        fontSize: densidad.headFontSize,
        halign: 'center',
      },
      alternateRowStyles: { fillColor: [247, 249, 252] },
      columnStyles: {
        0: { cellWidth: 102, halign: 'left' },
        1: { cellWidth: 20, halign: 'center' },
        2: { cellWidth: 20, halign: 'center' },
        3: { cellWidth: 20, halign: 'center' },
        4: { cellWidth: 20, halign: 'center', fontStyle: 'bold' },
      },
      margin: { left: marginX, right: marginX, bottom: 10 },
    });

    cursorY = (doc.lastAutoTable?.finalY || cursorY) + densidad.gap;

    // ── 4. Tarjetas de resumen condicionales ──
    const tarjetas = [
      {
        label: 'Promedio Estudiante',
        valor: formatearDecimal2(est?.promedio_estudiante),
      },
    ];
    if (indicadores.mostrar_promedio_seccion !== false) {
      tarjetas.push({
        label: 'Promedio Sección',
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
        valor: posTexto,
      });
    }
    if (indicadores.mostrar_inasistencias !== false) {
      tarjetas.push({
        label: 'Inasistencias',
        valor: est?.asistencia?.inasistencias ?? '—',
      });
    }
    if (indicadores.mostrar_retardos === true) {
      tarjetas.push({
        label: 'Retardos',
        valor: est?.asistencia?.retardos ?? '—',
      });
    }

    const cardGap = 2.5;
    const totalCards = tarjetas.length;
    const cardW = (contentW - cardGap * (totalCards - 1)) / totalCards;
    const kpiH = 14;

    const sigTopY = pageH - 35;

    if (cursorY + kpiH <= sigTopY - 4) {
      tarjetas.forEach((tarjeta, tIdx) => {
        const x = marginX + tIdx * (cardW + cardGap);
        doc.setDrawColor(210, 218, 226);
        doc.setFillColor(248, 250, 252);
        doc.roundedRect(x, cursorY, cardW, kpiH, 1.5, 1.5, 'FD');

        doc.setFont('helvetica', 'bold');
        doc.setFontSize(6.8);
        doc.setTextColor(95, 105, 118);
        doc.text(tarjeta.label.toUpperCase(), x + cardW / 2, cursorY + 4.8, {
          align: 'center',
          maxWidth: cardW - 2,
        });

        doc.setFont('helvetica', 'bold');
        doc.setFontSize(10);
        doc.setTextColor(0, 51, 102);
        doc.text(String(tarjeta.valor), x + cardW / 2, cursorY + 11, {
          align: 'center',
          maxWidth: cardW - 2,
        });
      });

      cursorY += kpiH + densidad.gap;
    }

    // ── 5. Observaciones del profesor guía (con truncamiento seguro) ──
    if (indicadores.mostrar_observaciones !== false) {
      const espacioDisponible = sigTopY - 4 - cursorY;
      if (espacioDisponible >= 14) {
        const textoObs = (est?.observacion || '').trim() || 'Sin observaciones registradas.';
        doc.setFont('helvetica', 'normal');
        doc.setFontSize(densidad.obsFontSize);
        const lineas = doc.splitTextToSize(textoObs, contentW - 8);
        const maxLineas = Math.max(1, Math.floor((espacioDisponible - 8.5) / densidad.obsLineH));
        let lineasVisibles = lineas.slice(0, maxLineas);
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
        doc.text('OBSERVACIONES DEL PROFESOR GUÍA', marginX + 4, cursorY + 5);

        doc.setFont('helvetica', 'normal');
        doc.setFontSize(densidad.obsFontSize);
        doc.setTextColor(35, 40, 48);
        lineasVisibles.forEach((linea, lIdx) => {
          doc.text(linea, marginX + 4, cursorY + 9.5 + lIdx * densidad.obsLineH);
        });
      }
    }

    // ── 6. Bloque de firmas y sello físico ──
    const sigLineY = pageH - 23;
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
    doc.text(nombreFirmante || cargoFirmante, rightSigMid, sigLineY + 4, {
      align: 'center',
      maxWidth: 74,
    });

    doc.setFont('helvetica', 'normal');
    doc.setFontSize(7.2);
    doc.setTextColor(90, 100, 112);
    const detalleFirmante = [
      nombreFirmante ? cargoFirmante : '',
      firmante.cedula ? `C.I.: ${firmante.cedula}` : '',
    ]
      .filter(Boolean)
      .join(' · ');
    doc.text(detalleFirmante || 'Firma y Sello del Plantel', rightSigMid, sigLineY + 7.8, {
      align: 'center',
      maxWidth: 74,
    });

    // ── 7. Pie de página ──
    const footerTexto = piePagina
      ? `${piePagina} — Emitido el ${fechaGenerado}`
      : `Emitido el ${fechaGenerado} — Octopus ERP`;
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(6.8);
    doc.setTextColor(135, 145, 155);
    doc.text(footerTexto, pageW / 2, pageH - 7, { align: 'center', maxWidth: contentW });
  });

  if (descargar) {
    const slugGrado = (lote.grado_nombre || 'seccion').replace(/\s+/g, '_').toLowerCase();
    const slugLapso = (lote.lapso_nombre || 'lapso').replace(/\s+/g, '_').toLowerCase();
    doc.save(`boletines_${slugGrado}_${slugLapso}.pdf`);
  }

  return doc;
}
