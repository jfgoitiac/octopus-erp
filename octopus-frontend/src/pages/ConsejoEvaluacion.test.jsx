import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ConsejoEvaluacion from './ConsejoEvaluacion';

vi.mock('react-toastify', () => ({
  toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn() },
}));

vi.mock('../hooks/useContextoAcademico', () => ({
  useContextoAcademico: () => ({
    sedeId: 1,
    periodoId: '10',
    setPeriodoId: vi.fn(),
    periodos: [{ id: 10, nombre: '2025-2026', sede: 1 }],
    loadingPeriodos: false,
  }),
}));

vi.mock('../api/apiClient', () => ({
  default: {
    get: vi.fn((url) => {
      if (url === 'academico/secciones/') return Promise.resolve({ data: [{ id: 20, nombre: '5to Año A' }] });
      if (url === 'academico/lapsos/') return Promise.resolve({ data: [{ id: 30, nombre: '1er Lapso', periodo_escolar: '2025-2026' }] });
      return Promise.resolve({ data: [] });
    }),
  },
}));

const mockListarConsejos = vi.fn();
const mockListarConfigs = vi.fn();
const mockObtenerPrep = vi.fn();
const mockPreparar = vi.fn();

vi.mock('../services/consejoEvaluacionService', () => ({
  listarConsejos: (...args) => mockListarConsejos(...args),
  listarConfiguracionesConsejo: (...args) => mockListarConfigs(...args),
  obtenerPreparacionConsejo: (...args) => mockObtenerPrep(...args),
  prepararConsejo: (...args) => mockPreparar(...args),
  crearConsejo: vi.fn(),
  iniciarSesionConsejo: vi.fn(),
}));

describe('ConsejoEvaluacion — Panel de preparación (F2)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockListarConfigs.mockResolvedValue({
      data: [{ id: 5, nombre: 'Política 2025-2026', version: 1, sede: 1 }],
    });
  });

  it('muestra diagnóstico incompleto y deshabilita preparar cuando no se permite override', async () => {
    mockListarConsejos.mockResolvedValue({
      data: [{
        id: 100,
        grado_nombre: '5to Año A',
        lapso_nombre: '1er Lapso',
        estado: 'borrador',
        version: 1,
        configuracion_efectiva: {
          version: 1,
          escala_minima: '0.00',
          escala_maxima: '20.00',
          umbral_aprobatorio: '10.00',
          max_ajuste_por_materia: '2.00',
        },
      }],
    });
    mockObtenerPrep.mockResolvedValue({
      data: {
        listo_para_iniciar: false,
        puede_override: false,
        bloqueos: ['notas_faltantes'],
        resumen: {
          total_estudiantes: 2,
          total_materias: 1,
          aprobados: 1,
          reprobados: 1,
          notas_faltantes: 1,
          materias_incompletas: 1,
          inconsistencias: 0,
        },
        materias_incompletas: [{
          materia_id: 7,
          materia_nombre: 'Física',
          docente_nombre: 'Prof. Gómez',
          alumnos_incompletos: 1,
        }],
        estudiantes_preview: [{
          alumno_id: 1,
          alumno_nombre: 'Pérez, Ana',
          promedio_original: '14.50',
          materias_reprobadas: 0,
          asistencia_porcentaje: '95.00',
        }],
      },
    });

    render(<ConsejoEvaluacion />);

    await waitFor(() => expect(screen.getByText('Requisitos pendientes')).toBeInTheDocument());
    expect(screen.getByText('Física')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Preparar con excepción auditada/i })).toBeDisabled();
  });

  it('permite congelar snapshot cuando la preparación está completa', async () => {
    const user = userEvent.setup();
    mockListarConsejos.mockResolvedValue({
      data: [{
        id: 101,
        grado_nombre: '5to Año A',
        lapso_nombre: '1er Lapso',
        estado: 'borrador',
        version: 1,
        configuracion_efectiva: {
          version: 1,
          escala_minima: '0.00',
          escala_maxima: '20.00',
          umbral_aprobatorio: '10.00',
          max_ajuste_por_materia: '2.00',
        },
      }],
    });
    mockObtenerPrep.mockResolvedValue({
      data: {
        listo_para_iniciar: true,
        puede_override: false,
        bloqueos: [],
        resumen: {
          total_estudiantes: 1,
          total_materias: 1,
          aprobados: 1,
          reprobados: 0,
          notas_faltantes: 0,
          materias_incompletas: 0,
          inconsistencias: 0,
        },
        materias_incompletas: [],
        estudiantes_preview: [{
          alumno_id: 1,
          alumno_nombre: 'Pérez, Ana',
          promedio_original: '16.00',
          materias_reprobadas: 0,
          asistencia_porcentaje: '100.00',
        }],
      },
    });
    mockPreparar.mockResolvedValue({
      data: {
        council: { id: 101, estado: 'preparado', version: 2, grado_nombre: '5to Año A', lapso_nombre: '1er Lapso', configuracion_efectiva: { version: 1 } },
        preparacion: {
          listo_para_iniciar: true,
          puede_override: false,
          bloqueos: [],
          resumen: { total_estudiantes: 1, total_materias: 1, aprobados: 1, reprobados: 0, notas_faltantes: 0, materias_incompletas: 0, inconsistencias: 0 },
          materias_incompletas: [],
          estudiantes_preview: [],
        },
      },
    });

    render(<ConsejoEvaluacion />);
    const btn = await screen.findByRole('button', { name: /Congelar snapshot y preparar/i });
    expect(btn).toBeEnabled();
    await user.click(btn);

    await waitFor(() => expect(mockPreparar).toHaveBeenCalledWith(101, {
      expected_version: 1,
      override: false,
      justificacion: '',
    }));
  });

  it('habilita preparar con excepción auditada cuando faltan notas y puede_override es true', async () => {
    const user = userEvent.setup();
    mockListarConsejos.mockResolvedValue({
      data: [{
        id: 102,
        grado_nombre: '5to Año A',
        lapso_nombre: '1er Lapso',
        estado: 'borrador',
        version: 1,
        configuracion_efectiva: {
          version: 1,
          escala_minima: '0.00',
          escala_maxima: '20.00',
          umbral_aprobatorio: '10.00',
          max_ajuste_por_materia: '2.00',
          permitir_inicio_incompleto: true,
        },
      }],
    });
    mockObtenerPrep.mockResolvedValue({
      data: {
        listo_para_iniciar: false,
        puede_override: true,
        bloqueos: ['notas_faltantes'],
        resumen: {
          total_estudiantes: 2,
          total_materias: 2,
          aprobados: 1,
          reprobados: 0,
          notas_faltantes: 2,
          materias_incompletas: 1,
          inconsistencias: 0,
        },
        materias_incompletas: [{
          materia_id: 7,
          materia_nombre: 'Física',
          docente_nombre: 'Prof. Gómez',
          alumnos_incompletos: 2,
        }],
        estudiantes_preview: [],
      },
    });
    mockPreparar.mockResolvedValue({
      data: {
        council: {
          id: 102,
          estado: 'preparado',
          version: 2,
          notas_faltantes_override: true,
          grado_nombre: '5to Año A',
          lapso_nombre: '1er Lapso',
          configuracion_efectiva: { version: 1 },
        },
        preparacion: {
          listo_para_iniciar: false,
          puede_override: true,
          bloqueos: ['notas_faltantes'],
          resumen: { total_estudiantes: 2, total_materias: 2, aprobados: 1, reprobados: 0, notas_faltantes: 2, materias_incompletas: 1, inconsistencias: 0 },
          materias_incompletas: [],
          estudiantes_preview: [],
        },
      },
    });

    render(<ConsejoEvaluacion />);

    await waitFor(() => expect(screen.getByText('Notas parciales (permite excepción)')).toBeInTheDocument());
    const btn = screen.getByRole('button', { name: /Preparar con excepción auditada/i });
    expect(btn).toBeEnabled();
    await user.click(btn);

    const textarea = await screen.findByLabelText(/Justificación institucional obligatoria/i);
    await user.type(textarea, 'Docente de Física aún cargando notas');
    await user.click(screen.getByRole('button', { name: /Confirmar excepción/i }));

    await waitFor(() => expect(mockPreparar).toHaveBeenCalledWith(102, {
      expected_version: 1,
      override: true,
      justificacion: 'Docente de Física aún cargando notas',
    }));
  });
});
