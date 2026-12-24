import { describe, it, expect, vi, beforeEach } from 'vitest';
import apiClient from '../../../api/apiClient';
import {
  getContextoCalificaciones,
  getCalificaciones,
  guardarCalificaciones,
  getHistorialCalificaciones,
} from './calificaciones.service';

vi.mock('../../../api/apiClient', () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
  },
}));

describe('calificaciones.service', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('consulta el contexto canónico con materia_id y lapso_id', async () => {
    apiClient.get.mockResolvedValue({ data: { motor_activo: 'plan' } });
    await getContextoCalificaciones(12, 4);
    expect(apiClient.get).toHaveBeenCalledWith(
      'academico/calificaciones/contexto/?materia_id=12&lapso_id=4',
      undefined,
    );
  });

  it('consulta las calificaciones canónicas con AbortSignal opcional', async () => {
    const controller = new AbortController();
    apiClient.get.mockResolvedValue({ data: { alumnos: [] } });
    await getCalificaciones(12, 4, controller.signal);
    expect(apiClient.get).toHaveBeenCalledWith(
      'academico/calificaciones/?materia_id=12&lapso_id=4',
      { signal: controller.signal },
    );
  });

  it('envía el payload canónico al guardar calificaciones sin actor_id', async () => {
    apiClient.post.mockResolvedValue({ data: { guardadas: [] } });
    await guardarCalificaciones({
      materiaId: '12',
      lapsoId: '4',
      motorEsperado: 'plan',
      versionEsperada: 3,
      motivoAsistencia: 'Carga asistida',
      origen: 'panel_administrativo',
      cambios: [{ item_id: 7, alumno_id: 30, valor_numerico: 9 }],
    });
    expect(apiClient.post).toHaveBeenCalledWith('academico/calificaciones/', {
      materia_id: 12,
      lapso_id: 4,
      motor_esperado: 'plan',
      version_esperada: 3,
      motivo_asistencia: 'Carga asistida',
      origen: 'panel_administrativo',
      cambios: [{ item_id: 7, alumno_id: 30, valor_numerico: 9 }],
    });
  });

  it('consulta el historial filtrando opcionalmente por alumno_id', async () => {
    apiClient.get.mockResolvedValue({ data: { intervenciones: [] } });
    await getHistorialCalificaciones(12, 4, 30);
    expect(apiClient.get).toHaveBeenCalledWith(
      'academico/calificaciones/historial/?materia_id=12&lapso_id=4&alumno_id=30',
      undefined,
    );
  });
});
