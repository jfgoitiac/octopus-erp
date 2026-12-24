import '@testing-library/jest-dom/vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { toast } from 'react-toastify';
import { AuthContext } from '../../context/AuthContext';
import LotesBoletines from './LotesBoletines';
import * as boletinesService from '../../api/boletines.service';
import * as academicoService from '../../api/academico.service';
import * as contextoHook from '../../hooks/useContextoAcademico';
import * as boletinPdfUtils from '../../utils/boletinPdf';

vi.mock('react-toastify', () => ({
  toast: {
    success: vi.fn(),
    error: vi.fn(),
    info: vi.fn(),
  },
}));

vi.mock('../../api/boletines.service', () => ({
  getLotesBoletin: vi.fn(),
  createLoteBoletin: vi.fn(),
  getLoteBoletinDetalle: vi.fn(),
  updateLoteBoletinEstudiantes: vi.fn(),
  getLoteBoletinDatosPdf: vi.fn(),
  aprobarLoteBoletin: vi.fn(),
  publicarLoteBoletin: vi.fn(),
  reabrirLoteBoletin: vi.fn(),
  getVersionesLoteBoletin: vi.fn(),
  registrarDescargaInternaLote: vi.fn(),
}));

vi.mock('../../api/academico.service', () => ({
  getGradosSecciones: vi.fn(),
  getLapsos: vi.fn(),
}));

vi.mock('../../hooks/useContextoAcademico', () => ({
  useContextoAcademico: vi.fn(),
}));

const LOTE_DETALLE_MOCK = {
  id: 50,
  periodo_id: 5,
  periodo_nombre: '2026-2027',
  grado_id: 12,
  grado_nombre: '3er Año A',
  lapso_id: 101,
  lapso_nombre: '1er Lapso',
  nivel: 'media_general',
  estado: 'incompleto',
  version_actual: 1,
  total_estudiantes: 2,
  incluidos_count: 2,
  excluidos_count: 0,
  estudiantes: [
    {
      id: 1,
      alumno_id: 20,
      alumno_nombre: 'Mateo Silva',
      cedula: 'V-31.111.222',
      cedula_escolar: '11231111222',
      incluido: true,
      motivo_exclusion: '',
      excluido_por_nombre: null,
      excluido_en: null,
    },
    {
      id: 2,
      alumno_id: 21,
      alumno_nombre: 'Camila León',
      cedula: 'V-31.333.444',
      cedula_escolar: '11231333444',
      incluido: true,
      motivo_exclusion: '',
      excluido_por_nombre: null,
      excluido_en: null,
    },
  ],
  checklist: {
    listo_para_boletin: false,
    notas: {
      total_requeridas: 6,
      completas: 5,
      con_excepcion_ne: 1,
      faltantes_count: 1,
      faltantes: [
        {
          alumno_id: 20,
          alumno_nombre: 'Mateo Silva',
          materia_id: 41,
          materia_nombre: 'Matemática',
          estado_calificacion: 'Sin calificación',
        },
      ],
    },
    observaciones: {
      total_estudiantes: 2,
      listas: 1,
      en_borrador: 1,
      faltantes_count: 0,
      faltantes: [],
    },
    excepciones_activas_count: 1,
  },
};

const DATOS_PDF_MOCK = {
  lote: {
    id: 50,
    periodo_nombre: '2026-2027',
    grado_nombre: '3er Año A',
    lapso_nombre: '1er Lapso',
  },
  colegio: {
    nombre_colegio: 'U.E. Colegio Octopus',
    rif: 'J-12345678-9',
    direccion_colegio: 'Av. Principal, Caracas',
  },
  configuracion: {
    titulo_encabezado: 'BOLETÍN INFORMATIVO DE RENDIMIENTO ACADÉMICO',
    subtitulo_encabezado: 'Educación Media General',
    pie_pagina: 'Documento oficial sin enmendaduras.',
    firmante: {
      cargo: 'Director(a)',
      nombres: 'María Elena',
      apellidos: 'Pérez Gómez',
      cedula: 'V-12.345.678',
    },
    indicadores: {
      mostrar_inasistencias: true,
      mostrar_retardos: false,
      mostrar_observaciones: true,
      mostrar_posicion_seccion: true,
      mostrar_promedio_seccion: true,
    },
  },
  lapsos: [
    { numero: 1, id: 101, nombre: '1er Lapso', futuro: false },
    { numero: 2, id: 102, nombre: '2do Lapso', futuro: true },
    { numero: 3, id: 103, nombre: '3er Lapso', futuro: true },
  ],
  resumen_seccion: {
    total_incluidos: 2,
    promedio_seccion: 16.5,
  },
  checklist: LOTE_DETALLE_MOCK.checklist,
  estudiantes: [
    {
      alumno_id: 20,
      nombre_completo: 'Mateo Silva',
      cedula: 'V-31.111.222',
      cedula_escolar: '11231111222',
      grado_nombre: '3er Año A',
      promedio_estudiante: 17.25,
      posicion: 1,
      asistencia: { inasistencias: 1, retardos: 0, dias_presentes: 44, total_dias: 45 },
      observacion: 'Excelente rendimiento en el primer lapso.',
      materias: [
        {
          materia_id: 41,
          codigo: 'MAT-3A',
          nombre: 'Matemática',
          tipo_evaluacion: 'numerica',
          cuenta_para_promedio: true,
          lapso_1: '18',
          lapso_2: null,
          lapso_3: null,
          definitiva: '18',
          es_no_evaluado: false,
        },
        {
          materia_id: 42,
          codigo: 'FIS-3A',
          nombre: 'Física',
          tipo_evaluacion: 'numerica',
          cuenta_para_promedio: true,
          lapso_1: 'N/E',
          lapso_2: null,
          lapso_3: null,
          definitiva: 'N/E',
          es_no_evaluado: true,
        },
      ],
    },
  ],
};

const renderPage = (user = { username: 'dir', rol: 'director', nombre: 'María Pérez' }) =>
  render(
    <AuthContext.Provider value={{ user, isAuthenticated: true, loading: false }}>
      <MemoryRouter>
        <LotesBoletines />
      </MemoryRouter>
    </AuthContext.Provider>,
  );

describe('LotesBoletines', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    contextoHook.useContextoAcademico.mockReturnValue({
      sedeId: 1,
      periodos: [{ id: 5, nombre: '2026-2027', estado: 'activo' }],
      periodoId: '5',
      setPeriodoId: vi.fn(),
      loadingPeriodos: false,
    });
    academicoService.getLapsos.mockResolvedValue({
      data: [{ id: 101, nombre: '1er Lapso', activo: true }],
    });
    academicoService.getGradosSecciones.mockResolvedValue({
      data: [{ id: 12, nombre: '3er Año A', grado_seccion: '3er Año A' }],
    });
    boletinesService.getLotesBoletin.mockResolvedValue({ data: { lotes: [] } });
    boletinesService.createLoteBoletin.mockResolvedValue({ data: LOTE_DETALLE_MOCK });
    boletinesService.getLoteBoletinDetalle.mockResolvedValue({ data: LOTE_DETALLE_MOCK });
    boletinesService.getLoteBoletinDatosPdf.mockResolvedValue({ data: DATOS_PDF_MOCK });
    boletinesService.getVersionesLoteBoletin.mockResolvedValue({
      data: { lote_id: 50, estado: 'incompleto', version_actual: 0, versiones: [], auditoria: [] },
    });
    boletinesService.registrarDescargaInternaLote.mockResolvedValue({ data: { ok: true } });
  });

  afterEach(() => {
    cleanup();
  });

  it('consulta los lapsos por el ID del período académico', async () => {
    renderPage();

    await waitFor(() => {
      expect(academicoService.getLapsos).toHaveBeenCalledWith(
        { periodo_id: '5', sede: 1 },
        expect.anything(),
      );
    });
  });

  it('abre automáticamente el lote existente con toast.info cuando createLoteBoletin responde 409', async () => {
    boletinesService.createLoteBoletin.mockRejectedValue({
      response: {
        status: 409,
        data: {
          error: 'Ya existe un lote para esta sección y lapso.',
          codigo: 'LOTE_DUPLICADO',
          lote_id: 50,
        },
      },
    });

    renderPage();
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /crear o abrir lote/i })).not.toBeDisabled();
    });

    fireEvent.click(screen.getByRole('button', { name: /crear o abrir lote/i }));

    await waitFor(() => {
      expect(boletinesService.getLoteBoletinDetalle).toHaveBeenCalledWith(50);
    });
    expect(toast.info).toHaveBeenCalled();
    expect(await screen.findByText('Mateo Silva')).toBeInTheDocument();
  });

  it('permite buscar, excluir exigiendo motivo en Modal y re-incluir a un estudiante', async () => {
    const detalleTrasExclusion = {
      ...LOTE_DETALLE_MOCK,
      incluidos_count: 1,
      excluidos_count: 1,
      estudiantes: [
        {
          ...LOTE_DETALLE_MOCK.estudiantes[0],
          incluido: false,
          motivo_exclusion: 'Estudiante retirado antes del cierre del lapso.',
          excluido_por_nombre: 'María Pérez',
          excluido_en: '2026-12-04T15:30:00-04:00',
        },
        LOTE_DETALLE_MOCK.estudiantes[1],
      ],
    };

    boletinesService.updateLoteBoletinEstudiantes
      .mockResolvedValueOnce({ data: detalleTrasExclusion })
      .mockResolvedValueOnce({ data: LOTE_DETALLE_MOCK });

    renderPage();
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /crear o abrir lote/i })).not.toBeDisabled();
    });
    fireEvent.click(screen.getByRole('button', { name: /crear o abrir lote/i }));

    expect(await screen.findByText('Mateo Silva')).toBeInTheDocument();
    expect(screen.getByText('Camila León')).toBeInTheDocument();

    // Filtrar por nombre
    fireEvent.change(screen.getByPlaceholderText(/buscar por nombre o cédula/i), {
      target: { value: 'Mateo' },
    });
    expect(screen.getByText('Mateo Silva')).toBeInTheDocument();
    expect(screen.queryByText('Camila León')).not.toBeInTheDocument();

    // Abrir modal de exclusión
    fireEvent.click(screen.getByRole('button', { name: /^excluir$/i }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/no afecta su matrícula/i)).toBeInTheDocument();

    const btnConfirmar = within(dialog).getByRole('button', { name: /confirmar exclusión/i });
    expect(btnConfirmar).toBeDisabled();

    // Escribir motivo válido (>= 5 chars)
    fireEvent.change(within(dialog).getByLabelText(/motivo de exclusión/i), {
      target: { value: 'Estudiante retirado antes del cierre del lapso.' },
    });
    expect(btnConfirmar).not.toBeDisabled();
    fireEvent.click(btnConfirmar);

    await waitFor(() => {
      expect(boletinesService.updateLoteBoletinEstudiantes).toHaveBeenCalledWith(50, [
        {
          alumno_id: 20,
          incluido: false,
          motivo_exclusion: 'Estudiante retirado antes del cierre del lapso.',
        },
      ]);
    });

    expect(await screen.findByText('Estudiante retirado antes del cierre del lapso.')).toBeInTheDocument();

    // Re-incluir estudiante
    fireEvent.click(screen.getByRole('button', { name: /re-incluir/i }));
    await waitFor(() => {
      expect(boletinesService.updateLoteBoletinEstudiantes).toHaveBeenLastCalledWith(50, [
        {
          alumno_id: 20,
          incluido: true,
          motivo_exclusion: '',
        },
      ]);
    });
  });

  it('muestra el checklist con faltantes y permite ver la vista previa y descargar el PDF del lote', async () => {
    const spyPdf = vi.spyOn(boletinPdfUtils, 'generarLoteBoletinesPDF').mockReturnValue({});

    renderPage();
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /crear o abrir lote/i })).not.toBeDisabled();
    });
    fireEvent.click(screen.getByRole('button', { name: /crear o abrir lote/i }));
    await screen.findByText('Mateo Silva');

    // Cambiar a pestaña Validación / Checklist
    fireEvent.click(screen.getByRole('tab', { name: /validación \/ checklist/i }));
    expect(await screen.findByText(/lote incompleto — bloqueado para aprobación/i)).toBeInTheDocument();
    expect(screen.getByText('Matemática')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /autorizar n\/e en configuración/i })).toHaveAttribute(
      'href',
      '/boletines/configuracion?tab=excepciones&grado_id=12&lapso_id=101',
    );

    // Cambiar a pestaña Vista previa y PDF
    fireEvent.click(screen.getByRole('tab', { name: /vista previa y pdf/i }));
    await waitFor(() => {
      expect(boletinesService.getLoteBoletinDatosPdf).toHaveBeenCalledWith(50, expect.any(AbortSignal));
    });

    expect(await screen.findByText('17.25')).toBeInTheDocument();
    expect(screen.getByText('16.50')).toBeInTheDocument();
    expect(screen.getByText('1°')).toBeInTheDocument();
    expect(screen.getAllByText('N/E').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('María Elena Pérez Gómez')).toBeInTheDocument();

    // Descargar PDF
    fireEvent.click(screen.getByRole('button', { name: /descargar pdf del lote/i }));
    expect(spyPdf).toHaveBeenCalledWith(
      DATOS_PDF_MOCK,
      expect.objectContaining({ descargar: true, institucion: expect.any(Object) }),
    );
    expect(boletinesService.registrarDescargaInternaLote).toHaveBeenCalledWith(50, {
      version: 1,
      origen: 'vista_previa',
    });
    spyPdf.mockRestore();
  });

  // --- Pruebas Fase 4 ---

  it('Secretaría y Coordinador NO ven botones de Aprobar, Publicar ni Reabrir, pero SÍ ven Versiones y pueden descargar PDF interno', async () => {
    const spyPdf = vi.spyOn(boletinPdfUtils, 'generarLoteBoletinesPDF').mockReturnValue({});
    const loteListo = {
      ...LOTE_DETALLE_MOCK,
      estado: 'listo',
      version_actual: 0,
      checklist: { ...LOTE_DETALLE_MOCK.checklist, listo_para_boletin: true },
    };
    boletinesService.createLoteBoletin.mockResolvedValue({ data: loteListo });

    renderPage({ username: 'sec1', rol: 'secretaria', nombre: 'Ana Secretaría' });
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /crear o abrir lote/i })).not.toBeDisabled();
    });
    fireEvent.click(screen.getByRole('button', { name: /crear o abrir lote/i }));
    await screen.findByText('Mateo Silva');

    // No deben existir botones de ciclo de vida
    expect(screen.queryByRole('button', { name: /aprobar lote/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /publicar para representantes/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /reabrir lote/i })).not.toBeInTheDocument();
    expect(screen.getByText(/aprobación, publicación y reapertura exclusivas de dirección/i)).toBeInTheDocument();

    // Sí puede abrir pestaña Versiones y auditoría
    const tabVersiones = screen.getByRole('tab', { name: /versiones y auditoría/i });
    expect(tabVersiones).toBeInTheDocument();
    fireEvent.click(tabVersiones);
    await waitFor(() => {
      expect(boletinesService.getVersionesLoteBoletin).toHaveBeenCalledWith(50, expect.any(AbortSignal));
    });

    // Sí puede ir a Vista previa y descargar PDF interno
    fireEvent.click(screen.getByRole('tab', { name: /vista previa y pdf/i }));
    await screen.findByText('17.25');
    fireEvent.click(screen.getByRole('button', { name: /descargar pdf del lote/i }));
    expect(spyPdf).toHaveBeenCalledWith(
      DATOS_PDF_MOCK,
      expect.objectContaining({ descargar: true, institucion: expect.any(Object) }),
    );
    expect(boletinesService.registrarDescargaInternaLote).toHaveBeenCalled();
    spyPdf.mockRestore();
  });

  it('Director puede Aprobar, Publicar y Reabrir lote con modales de confirmación explícita y bloqueo de edición', async () => {
    const loteListo = {
      ...LOTE_DETALLE_MOCK,
      estado: 'listo',
      version_actual: 0,
      checklist: { ...LOTE_DETALLE_MOCK.checklist, listo_para_boletin: true },
    };
    const loteAprobado = {
      ...loteListo,
      estado: 'aprobado',
      version_actual: 1,
    };
    const lotePublicado = {
      ...loteAprobado,
      estado: 'publicado',
    };
    const loteReabierto = {
      ...loteListo,
      estado: 'reabierto',
      version_actual: 1,
    };

    boletinesService.createLoteBoletin.mockResolvedValue({ data: loteListo });
    boletinesService.aprobarLoteBoletin.mockResolvedValue({ data: loteAprobado });
    boletinesService.publicarLoteBoletin.mockResolvedValue({ data: lotePublicado });
    boletinesService.reabrirLoteBoletin.mockResolvedValue({ data: loteReabierto });

    renderPage({ username: 'dir1', rol: 'director', nombre: 'Carlos Director' });
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /crear o abrir lote/i })).not.toBeDisabled();
    });
    fireEvent.click(screen.getByRole('button', { name: /crear o abrir lote/i }));
    await screen.findByText('Mateo Silva');

    // 1. Aprobar lote
    fireEvent.click(screen.getByRole('button', { name: /aprobar lote/i }));
    const dialogAprobar = await screen.findByRole('dialog');
    expect(within(dialogAprobar).getByText(/snapshot inmutable \(versión v1\)/i)).toBeInTheDocument();
    expect(within(dialogAprobar).getByText(/bloqueará la edición/i)).toBeInTheDocument();
    fireEvent.click(within(dialogAprobar).getByRole('button', { name: /confirmar aprobación/i }));

    await waitFor(() => {
      expect(boletinesService.aprobarLoteBoletin).toHaveBeenCalledWith(50);
    });

    // En estado aprobado se bloquea edición de estudiantes
    expect(await screen.findByText(/este lote está congelado en estado/i)).toBeInTheDocument();
    const botonesExcluir = screen.getAllByRole('button', { name: /^excluir$/i });
    botonesExcluir.forEach((btn) => expect(btn).toBeDisabled());

    // 2. Publicar para representantes
    fireEvent.click(screen.getByRole('button', { name: /publicar para representantes/i }));
    const dialogPublicar = await screen.findByRole('dialog');
    expect(
      within(dialogPublicar).getByText(/representantes vinculados podrán ver y descargar el boletín inmediatamente/i),
    ).toBeInTheDocument();
    fireEvent.click(within(dialogPublicar).getByRole('button', { name: /confirmar publicación/i }));

    await waitFor(() => {
      expect(boletinesService.publicarLoteBoletin).toHaveBeenCalledWith(50);
    });

    // 3. Reabrir lote (exige motivo >= 5 chars y advierte suspensión inmediata)
    fireEvent.click(await screen.findByRole('button', { name: /reabrir lote/i }));
    const dialogReabrir = await screen.findByRole('dialog');
    expect(
      within(dialogReabrir).getByText(/suspenderá de inmediato el acceso y descarga de los representantes/i),
    ).toBeInTheDocument();
    const btnConfirmarReabrir = within(dialogReabrir).getByRole('button', { name: /confirmar reapertura/i });
    expect(btnConfirmarReabrir).toBeDisabled();

    fireEvent.change(within(dialogReabrir).getByLabelText(/motivo de reapertura/i), {
      target: { value: 'Corrección de nota en Física' },
    });
    expect(btnConfirmarReabrir).not.toBeDisabled();
    fireEvent.click(btnConfirmarReabrir);

    await waitFor(() => {
      expect(boletinesService.reabrirLoteBoletin).toHaveBeenCalledWith(50, 'Corrección de nota en Física');
    });
  });

  it('muestra historial de versiones y bitácora de auditoría y permite descargar PDF de una versión histórica', async () => {
    const spyPdf = vi.spyOn(boletinPdfUtils, 'generarLoteBoletinesPDF').mockReturnValue({});
    boletinesService.getVersionesLoteBoletin.mockResolvedValue({
      data: {
        lote_id: 50,
        estado: 'publicado',
        version_actual: 2,
        versiones: [
          {
            id: 202,
            numero_version: 2,
            publicada: true,
            aprobado_por_nombre: 'Carlos Director',
            aprobado_en: '2026-12-04T16:00:00-04:00',
            publicada_por_nombre: 'Carlos Director',
            publicada_en: '2026-12-04T16:10:00-04:00',
            suspendida_por_nombre: null,
            suspendida_en: null,
            motivo_reapertura: '',
            total_estudiantes: 2,
          },
          {
            id: 201,
            numero_version: 1,
            publicada: false,
            aprobado_por_nombre: 'Carlos Director',
            aprobado_en: '2026-12-03T10:00:00-04:00',
            publicada_por_nombre: 'Carlos Director',
            publicada_en: '2026-12-03T10:05:00-04:00',
            suspendida_por_nombre: 'Carlos Director',
            suspendida_en: '2026-12-04T14:00:00-04:00',
            motivo_reapertura: 'Ajuste en observación del profesor guía',
            total_estudiantes: 2,
          },
        ],
        auditoria: [
          {
            id: 1,
            accion: 'publicacion',
            usuario_nombre: 'Carlos Director',
            motivo: '',
            version_numero: 2,
            detalle: {},
            creado_en: '2026-12-04T16:10:00-04:00',
          },
          {
            id: 2,
            accion: 'reapertura',
            usuario_nombre: 'Carlos Director',
            motivo: 'Ajuste en observación del profesor guía',
            version_numero: 1,
            detalle: {},
            creado_en: '2026-12-04T14:00:00-04:00',
          },
        ],
      },
    });

    renderPage({ username: 'coord', rol: 'coordinador', nombre: 'Luis Coordinador' });
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /crear o abrir lote/i })).not.toBeDisabled();
    });
    fireEvent.click(screen.getByRole('button', { name: /crear o abrir lote/i }));
    await screen.findByText('Mateo Silva');

    fireEvent.click(screen.getByRole('tab', { name: /versiones y auditoría/i }));

    expect((await screen.findAllByText('v2')).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('v1').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Publicada')).toBeInTheDocument();
    expect(screen.getByText('Suspendida')).toBeInTheDocument();
    expect(screen.getAllByText(/ajuste en observación del profesor guía/i).length).toBeGreaterThanOrEqual(1);

    // Descargar versión histórica v1
    fireEvent.click(screen.getByRole('button', { name: /descargar pdf versión v1/i }));
    await waitFor(() => {
      expect(boletinesService.getLoteBoletinDatosPdf).toHaveBeenCalledWith(50, { version: 1 });
    });
    expect(spyPdf).toHaveBeenCalledWith(
      DATOS_PDF_MOCK,
      expect.objectContaining({ descargar: true, institucion: expect.any(Object) }),
    );
    expect(boletinesService.registrarDescargaInternaLote).toHaveBeenCalledWith(50, {
      version: 1,
      origen: 'historial_versiones',
    });
    spyPdf.mockRestore();
  });

  it('filtra la lista de lotes existentes por estado', async () => {
    boletinesService.getLotesBoletin.mockResolvedValue({
      data: {
        lotes: [
          {
            id: 50,
            grado_nombre: '3er Año A',
            lapso_nombre: '1er Lapso',
            periodo_nombre: '2026-2027',
            estado: 'publicado',
            incluidos_count: 25,
            total_estudiantes: 25,
          },
          {
            id: 51,
            grado_nombre: '4to Año B',
            lapso_nombre: '1er Lapso',
            periodo_nombre: '2026-2027',
            estado: 'incompleto',
            incluidos_count: 20,
            total_estudiantes: 22,
          },
        ],
      },
    });

    renderPage();
    expect(await screen.findByRole('button', { name: /3er año a/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /4to año b/i })).toBeInTheDocument();

    const filtros = screen.getByRole('group', { name: /filtrar lotes por estado/i });
    fireEvent.click(within(filtros).getByRole('button', { name: /^publicado$/i }));

    expect(screen.getByRole('button', { name: /3er año a/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /4to año b/i })).not.toBeInTheDocument();
  });
});
