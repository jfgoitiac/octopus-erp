import '@testing-library/jest-dom/vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { toast } from 'react-toastify';
import DocenteObservacionesBoletin from './DocenteObservacionesBoletin';
import * as boletinesService from '../../api/boletines.service';
import { solicitarNavegacionDocente } from '../utils/navigationGuard';

vi.mock('react-toastify', () => ({
  toast: {
    success: vi.fn(),
    error: vi.fn(),
    info: vi.fn(),
  },
}));

vi.mock('../../api/boletines.service', () => ({
  getMisSeccionesGuia: vi.fn(),
  getObservacionesBoletin: vi.fn(),
  saveObservacionesBoletin: vi.fn(),
}));

const SECCIONES_MOCK = {
  secciones: [
    {
      periodo_id: 5,
      periodo_nombre: '2026-2027',
      grado_id: 12,
      grado_nombre: '1er Año A',
      es_principal: true,
      lapsos: [
        { id: 101, nombre: '1er Lapso', activo: true },
        { id: 102, nombre: '2do Lapso', activo: false },
      ],
    },
  ],
};

const OBSERVACIONES_MOCK = {
  periodo_id: 5,
  grado_id: 12,
  grado_nombre: '1er Año A',
  lapso_id: 101,
  lapso_nombre: '1er Lapso',
  puede_editar: true,
  resumen: {
    total_estudiantes: 2,
    con_observacion: 1,
    en_borrador: 0,
    listas: 1,
    faltantes: 1,
    porcentaje_listo: 50,
  },
  observaciones: [
    {
      id: 1,
      alumno_id: 10,
      alumno_nombre: 'Sofía Martínez',
      cedula_escolar: 'V-11223344',
      texto: 'Excelente rendimiento y participación constante.',
      estado: 'listo',
      version: 2,
      actualizado_por_nombre: 'Ana Ruiz',
      actualizado_en: '2026-12-04T14:30:00-04:00',
    },
    {
      id: null,
      alumno_id: 11,
      alumno_nombre: 'Diego Rojas',
      cedula_escolar: 'V-55667788',
      texto: '',
      estado: 'borrador',
      version: 0,
      actualizado_por_nombre: '',
      actualizado_en: null,
    },
  ],
};

const renderPage = () =>
  render(
    <MemoryRouter>
      <DocenteObservacionesBoletin />
    </MemoryRouter>,
  );

describe('DocenteObservacionesBoletin', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    boletinesService.getMisSeccionesGuia.mockResolvedValue({ data: SECCIONES_MOCK });
    boletinesService.getObservacionesBoletin.mockResolvedValue({ data: OBSERVACIONES_MOCK });
    boletinesService.saveObservacionesBoletin.mockResolvedValue({ data: OBSERVACIONES_MOCK });
  });

  afterEach(() => {
    cleanup();
  });

  it('muestra estado vacío informativo cuando el docente no tiene secciones guía asignadas', async () => {
    boletinesService.getMisSeccionesGuia.mockResolvedValue({ data: { secciones: [] } });

    renderPage();

    expect(await screen.findByText(/no tienes secciones guía asignadas/i)).toBeInTheDocument();
    expect(boletinesService.getObservacionesBoletin).not.toHaveBeenCalled();
    expect(toast.error).not.toHaveBeenCalled();
  });

  it('carga la lista completa de estudiantes en una sola pantalla con barra de progreso y contadores', async () => {
    renderPage();

    expect(await screen.findByLabelText(/sofía martínez/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/diego rojas/i)).toBeInTheDocument();
    expect(screen.getByText(/1 de 2 listas \(50%\)/i)).toBeInTheDocument();

    const progressbar = screen.getByRole('progressbar', { name: /porcentaje de observaciones listas/i });
    expect(progressbar).toHaveAttribute('aria-valuenow', '50');
    expect(screen.getByText('Listo')).toBeInTheDocument();
    expect(screen.getByText('Sin observación')).toBeInTheDocument();
  });

  it('guarda borrador distinguiendo estados Borrador, Guardado y luego Listo tras confirmar en Modal', async () => {
    boletinesService.saveObservacionesBoletin
      .mockResolvedValueOnce({
        data: {
          ...OBSERVACIONES_MOCK,
          observaciones: [
            OBSERVACIONES_MOCK.observaciones[0],
            {
              ...OBSERVACIONES_MOCK.observaciones[1],
              id: 2,
              texto: 'Muestra progreso constante en Matemática.',
              estado: 'borrador',
              version: 1,
              actualizado_por_nombre: 'Ana Ruiz',
              actualizado_en: '2026-12-04T15:00:00-04:00',
            },
          ],
        },
      })
      .mockResolvedValueOnce({
        data: {
          ...OBSERVACIONES_MOCK,
          observaciones: [
            { ...OBSERVACIONES_MOCK.observaciones[0], estado: 'listo', version: 3 },
            {
              ...OBSERVACIONES_MOCK.observaciones[1],
              id: 2,
              texto: 'Muestra progreso constante en Matemática.',
              estado: 'listo',
              version: 2,
            },
          ],
        },
      });

    renderPage();
    const textareaDiego = await screen.findByLabelText(/diego rojas/i);

    fireEvent.change(textareaDiego, {
      target: { value: 'Muestra progreso constante en Matemática.' },
    });

    // Al editar localmente pasa a estado Borrador
    expect(screen.getByText('Borrador')).toBeInTheDocument();

    // Guardar borrador
    fireEvent.click(screen.getByRole('button', { name: /guardar borrador/i }));

    await waitFor(() => {
      expect(boletinesService.saveObservacionesBoletin).toHaveBeenCalledTimes(1);
    });
    expect(boletinesService.saveObservacionesBoletin).toHaveBeenCalledWith({
      periodo_id: 5,
      grado_id: 12,
      lapso_id: 101,
      marcar_listo: false,
      observaciones: [
        {
          alumno_id: 11,
          texto: 'Muestra progreso constante en Matemática.',
          estado: 'borrador',
          version: 0,
        },
      ],
    });

    // Tras guardar, el badge pasa a Guardado
    expect(await screen.findByText('Guardado')).toBeInTheDocument();

    // Marcar conjunto como listo (abre modal de confirmación)
    fireEvent.click(screen.getByRole('button', { name: /marcar conjunto como listo/i }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: /confirmar y marcar listas/i }));

    await waitFor(() => {
      expect(boletinesService.saveObservacionesBoletin).toHaveBeenCalledTimes(2);
    });
    expect(boletinesService.saveObservacionesBoletin).toHaveBeenLastCalledWith(
      expect.objectContaining({
        marcar_listo: true,
        observaciones: expect.arrayContaining([
          expect.objectContaining({ alumno_id: 10, estado: 'listo', version: 2 }),
          expect.objectContaining({ alumno_id: 11, estado: 'listo', version: 1 }),
        ]),
      }),
    );

    // Ambas filas quedan en estado Listo
    expect(await screen.findAllByText('Listo')).toHaveLength(2);
  });

  it('maneja 409 VERSION_CONFLICT mostrando el texto del otro guía y permitiendo resolver sin perder el texto propio', async () => {
    boletinesService.saveObservacionesBoletin
      .mockRejectedValueOnce({
        response: {
          status: 409,
          data: {
            error: 'Conflicto de versión en observaciones.',
            codigo: 'VERSION_CONFLICT',
            conflictos: [
              {
                alumno_id: 10,
                alumno_nombre: 'Sofía Martínez',
                version_enviada: 2,
                version_actual: 3,
                texto_actual: 'Texto actualizado por el profesor guía adicional.',
                estado_actual: 'borrador',
                actualizado_por_nombre: 'Luis Soto',
                actualizado_en: '2026-12-04T15:10:00-04:00',
              },
            ],
          },
        },
      })
      .mockResolvedValueOnce({
        data: {
          ...OBSERVACIONES_MOCK,
          observaciones: [
            {
              ...OBSERVACIONES_MOCK.observaciones[0],
              texto: 'Mi observación editada que no quiero perder.',
              estado: 'borrador',
              version: 4,
            },
            OBSERVACIONES_MOCK.observaciones[1],
          ],
        },
      });

    renderPage();
    const textareaSofia = await screen.findByLabelText(/sofía martínez/i);
    fireEvent.change(textareaSofia, {
      target: { value: 'Mi observación editada que no quiero perder.' },
    });

    fireEvent.click(screen.getByRole('button', { name: /guardar borrador/i }));

    // Muestra badge de conflicto, quién guardó y el texto del servidor
    expect(await screen.findByText('Conflicto')).toBeInTheDocument();
    expect(screen.getByText(/texto actualizado por el profesor guía adicional\./i)).toBeInTheDocument();
    expect(screen.getByText(/luis soto/i)).toBeInTheDocument();

    // El texto del docente permanece intacto en el textarea
    expect(textareaSofia).toHaveValue('Mi observación editada que no quiero perder.');

    // Resolver eligiendo mantener el texto propio sobre la versión 3
    fireEvent.click(screen.getByRole('button', { name: /mantener mi texto sobre la nueva versión/i }));

    // Reintentar guardar: ahora debe enviar version: 3
    fireEvent.click(screen.getByRole('button', { name: /guardar borrador/i }));

    await waitFor(() => {
      expect(boletinesService.saveObservacionesBoletin).toHaveBeenCalledTimes(2);
    });
    expect(boletinesService.saveObservacionesBoletin).toHaveBeenLastCalledWith({
      periodo_id: 5,
      grado_id: 12,
      lapso_id: 101,
      marcar_listo: false,
      observaciones: [
        {
          alumno_id: 10,
          texto: 'Mi observación editada que no quiero perder.',
          estado: 'borrador',
          version: 3,
        },
      ],
    });
    expect(await screen.findByText('Guardado')).toBeInTheDocument();
  });

  it('protege cambios sin guardar al cambiar de lapso y al navegar desde el layout', async () => {
    renderPage();
    const textareaDiego = await screen.findByLabelText(/diego rojas/i);
    fireEvent.change(textareaDiego, {
      target: { value: 'Borrador todavía sin guardar.' },
    });

    // 1. Cambiar de lapso abre confirmación y no cambia hasta confirmar
    const selectLapso = screen.getByLabelText(/lapso/i);
    fireEvent.change(selectLapso, { target: { value: '102' } });
    expect(await screen.findByText(/cambios sin guardar/i)).toBeInTheDocument();
    expect(selectLapso).toHaveValue('101');

    fireEvent.click(screen.getByRole('button', { name: /seguir editando/i }));
    await waitFor(() => {
      expect(screen.queryByText(/cambios sin guardar/i)).not.toBeInTheDocument();
    });
    expect(selectLapso).toHaveValue('101');

    // 2. Navegación global del layout queda bloqueada y abre el modal
    const clickEvent = { preventDefault: vi.fn() };
    let permitido = true;
    act(() => {
      permitido = solicitarNavegacionDocente(clickEvent, {
        type: 'to',
        to: '/portal-docente/materias',
      });
    });
    expect(permitido).toBe(false);
    expect(clickEvent.preventDefault).toHaveBeenCalledTimes(1);
    expect(await screen.findByText(/cambios sin guardar/i)).toBeInTheDocument();

    // 3. Descartar cambios cierra el modal y limpia el estado sucio
    fireEvent.click(screen.getByRole('button', { name: /descartar cambios/i }));
    await waitFor(() => {
      expect(screen.queryByText(/cambios sin guardar/i)).not.toBeInTheDocument();
    });
  });
});
