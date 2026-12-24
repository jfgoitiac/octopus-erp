import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook, act, waitFor } from '@testing-library/react';
import { toast } from 'react-toastify';
import { useCalificacionesWorkspace } from './useCalificacionesWorkspace';
import * as service from '../api/calificaciones.service';

vi.mock('react-toastify', () => ({
  toast: {
    success: vi.fn(),
    error: vi.fn(),
    warning: vi.fn(),
    info: vi.fn(),
  },
}));

vi.mock('../api/calificaciones.service', () => ({
  getCalificaciones: vi.fn(),
  guardarCalificaciones: vi.fn(),
  getHistorialCalificaciones: vi.fn(),
}));

const RESPUESTA_PLAN = {
  motor_activo: 'plan',
  version: 2,
  contexto: {
    materia: { id: 12, nombre: 'Matemática', tipo_evaluacion: 'numerica', docente: { id: 8, nombre: 'Ana Pérez' } },
    lapso: { id: 4, nombre: '1er Lapso', activo: true },
    motor_activo: 'plan',
    puede_editar: true,
    requiere_motivo_asistencia: true,
    origen_sugerido: 'panel_administrativo',
    version: 2,
    estructura: {
      tipo: 'plan',
      bloques: [{ id: 1, nombre: 'Contenido', total_puntos: 20, modo: 'puntos', items: [{ id: 101, nombre: 'Examen 1', valor_maximo: 10 }] }],
    },
    inconsistencias: [],
  },
  alumnos: [
    {
      alumno_id: 30,
      alumno_nombre: 'Sofía Alumna',
      valores: { '101': '8.00' },
      resultado: { estado: 'en_progreso', valor_provisional: '8.00', definitiva: null, aprobado: null },
    },
  ],
};

describe('useCalificacionesWorkspace', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('carga el contexto y marca la fila como pendiente de recálculo al editar', async () => {
    service.getCalificaciones.mockResolvedValue({ data: RESPUESTA_PLAN });

    const { result } = renderHook(() =>
      useCalificacionesWorkspace({ materiaId: 12, lapsoId: 4 }),
    );

    await waitFor(() => expect(result.current.filas).toHaveLength(1));
    expect(result.current.loading).toBe(false);
    expect(result.current.dirty).toBe(false);

    act(() => {
      result.current.editarCeldaPlan(30, 101, '9.5');
    });

    expect(result.current.dirty).toBe(true);
    expect(result.current.filas[0].valores['101']).toBe('9.5');
    expect(result.current.filas[0].pendiente_recalculo).toBe(true);
    expect(result.current.filas[0].definitiva).toBeNull();
  });

  it('expone conflicto 409 sin perder silenciosamente el trabajo y permite recargar', async () => {
    service.getCalificaciones.mockResolvedValue({ data: RESPUESTA_PLAN });
    service.guardarCalificaciones.mockRejectedValue({
      response: {
        status: 409,
        data: {
          codigo: 'VERSION_CONFLICT',
          error: 'Las calificaciones cambiaron desde que se cargó la pantalla.',
          version_actual: 3,
          motor_actual: 'plan',
        },
      },
    });

    const { result } = renderHook(() =>
      useCalificacionesWorkspace({ materiaId: 12, lapsoId: 4 }),
    );
    await waitFor(() => expect(result.current.loading).toBe(false));

    act(() => {
      result.current.editarCeldaPlan(30, 101, '9');
    });

    await act(async () => {
      await result.current.guardar({ motivoAsistencia: 'Corrección solicitada' });
    });

    expect(result.current.conflicto?.codigo).toBe('VERSION_CONFLICT');
    expect(result.current.dirty).toBe(true);
    expect(toast.warning).toHaveBeenCalled();

    await act(async () => {
      await result.current.recargarTrasConflicto();
    });
    expect(result.current.conflicto).toBeNull();
    expect(service.getCalificaciones).toHaveBeenCalledTimes(2);
  });
});
