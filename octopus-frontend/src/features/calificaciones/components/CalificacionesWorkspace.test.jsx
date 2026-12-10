import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { CalificacionesWorkspace } from './CalificacionesWorkspace';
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

vi.mock('../../../portal-docente/components/planEvaluacion/PlanEvaluacionPanel', () => ({
  default: ({ tipoEvaluacion }) => (
    <div data-testid="plan-evaluacion-inline" data-tipo={tipoEvaluacion}>
      Configurar plan ({tipoEvaluacion})
    </div>
  ),
}));

const makePlanResponse = ({ requiereMotivo = true } = {}) => ({
  motor_activo: 'plan',
  version: 3,
  contexto: {
    materia: {
      id: 12,
      nombre: 'Matemática',
      tipo_evaluacion: 'numerica',
      docente: { id: 8, nombre: 'Ana Pérez' },
      seccion: { id: 5, nombre: '1ro A' },
    },
    lapso: { id: 4, nombre: '1er Lapso', activo: true },
    motor_activo: 'plan',
    puede_consultar: true,
    puede_editar: true,
    requiere_motivo_asistencia: requiereMotivo,
    origen_sugerido: requiereMotivo ? 'panel_administrativo' : 'portal_docente',
    version: 3,
    estructura: {
      tipo: 'plan',
      bloques: [
        {
          id: 1,
          nombre: 'Contenido',
          total_puntos: 20,
          modo: 'puntos',
          items: [{ id: 101, nombre: 'Examen 1', valor_maximo: 10 }],
        },
      ],
    },
    inconsistencias: [],
    ultima_intervencion: null,
  },
  alumnos: [
    {
      alumno_id: 30,
      alumno_nombre: 'Sofía Alumna',
      valores: { '101': '8.00' },
      resultado: {
        estado: 'en_progreso',
        valor_provisional: '8.00',
        definitiva: null,
        aprobado: null,
      },
    },
  ],
});

const makeLegacyResponse = () => ({
  motor_activo: 'legacy',
  version: 1,
  contexto: {
    materia: {
      id: 15,
      nombre: 'Historia',
      tipo_evaluacion: 'numerica',
      docente: { id: 8, nombre: 'Ana Pérez' },
      seccion: { id: 5, nombre: '1ro A' },
    },
    lapso: { id: 4, nombre: '1er Lapso', activo: true },
    motor_activo: 'legacy',
    puede_consultar: true,
    puede_editar: true,
    requiere_motivo_asistencia: false,
    origen_sugerido: 'portal_docente',
    version: 1,
    estructura: { tipo: 'legacy', evaluaciones_esperadas: 4 },
    inconsistencias: [],
    ultima_intervencion: null,
  },
  alumnos: [
    {
      id: 1,
      alumno_id: 30,
      alumno_nombre: 'Sofía Alumna',
      evaluacion_1: '15.00',
      evaluacion_2: null,
      evaluacion_3: null,
      evaluacion_4: null,
      resultado: {
        estado: 'en_progreso',
        valor_provisional: '15.00',
        definitiva: null,
        aprobado: null,
      },
    },
  ],
});

describe('CalificacionesWorkspace', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('elige la grilla de plan cuando motor_activo es plan y muestra docente responsable', async () => {
    service.getCalificaciones.mockResolvedValue({ data: makePlanResponse({ requiereMotivo: true }) });

    render(<CalificacionesWorkspace materiaId={12} lapsoId={4} origen="panel_administrativo" />);

    await waitFor(() => expect(screen.getAllByText('Ana Pérez').length).toBeGreaterThanOrEqual(1));
    expect(screen.getByText(/Motor: Plan de evaluación/i)).toBeInTheDocument();
    expect(screen.getByLabelText('Examen 1 (Contenido) de Sofía Alumna')).toBeInTheDocument();
  });

  it('elige la grilla legacy cuando motor_activo es legacy', async () => {
    service.getCalificaciones.mockResolvedValue({ data: makeLegacyResponse() });

    render(<CalificacionesWorkspace materiaId={15} lapsoId={4} origen="portal_docente" />);

    await waitFor(() => expect(screen.getByText(/Motor: Clásico/i)).toBeInTheDocument());
    expect(screen.getByLabelText('Evaluación 1 de Sofía Alumna')).toBeInTheDocument();
  });

  it('solicita motivo de asistencia en panel administrativo al guardar', async () => {
    const resp = makePlanResponse({ requiereMotivo: true });
    service.getCalificaciones.mockResolvedValue({ data: resp });
    service.guardarCalificaciones.mockResolvedValue({ data: resp });

    render(<CalificacionesWorkspace materiaId={12} lapsoId={4} origen="panel_administrativo" />);

    const input = await screen.findByLabelText('Examen 1 (Contenido) de Sofía Alumna');
    fireEvent.change(input, { target: { value: '9' } });

    const btnGuardar = screen.getAllByRole('button', { name: /Guardar calificaciones/i })[0];
    fireEvent.click(btnGuardar);

    expect(await screen.findByText(/Motivo de asistencia administrativa/i)).toBeInTheDocument();

    const textarea = screen.getByLabelText(/Motivo del cambio/i);
    fireEvent.change(textarea, { target: { value: 'Carga asistida solicitada por el docente' } });
    fireEvent.click(screen.getByRole('button', { name: /Confirmar y guardar/i }));

    await waitFor(() => expect(service.guardarCalificaciones).toHaveBeenCalledTimes(1));
    expect(service.guardarCalificaciones).toHaveBeenCalledWith(
      expect.objectContaining({
        motivoAsistencia: 'Carga asistida solicitada por el docente',
        motorEsperado: 'plan',
        versionEsperada: 3,
      }),
    );
  });

  it('no muestra el modal de asistencia administrativa al docente dueño', async () => {
    const resp = makePlanResponse({ requiereMotivo: false });
    service.getCalificaciones.mockResolvedValue({ data: resp });
    service.guardarCalificaciones.mockResolvedValue({ data: resp });

    render(<CalificacionesWorkspace materiaId={12} lapsoId={4} origen="portal_docente" />);

    const input = await screen.findByLabelText('Examen 1 (Contenido) de Sofía Alumna');
    fireEvent.change(input, { target: { value: '9.5' } });

    const btnGuardar = screen.getAllByRole('button', { name: /Guardar calificaciones/i })[0];
    fireEvent.click(btnGuardar);

    await waitFor(() => expect(service.guardarCalificaciones).toHaveBeenCalledTimes(1));
    expect(screen.queryByText(/Motivo de asistencia administrativa/i)).not.toBeInTheDocument();
  });

  it('muestra PlanEvaluacionPanel inline en panel admin cuando materia literal aún no tiene ítems', async () => {
    service.getCalificaciones.mockResolvedValue({
      data: {
        motor_activo: 'plan',
        version: 0,
        contexto: {
          materia: {
            id: 21,
            nombre: 'Educación Física',
            tipo_evaluacion: 'literal',
            docente: { id: 8, nombre: 'Ana Pérez' },
            seccion: { id: 5, nombre: '1ro A' },
          },
          lapso: { id: 4, nombre: '1er Lapso', activo: true, fecha_inicio: '2026-09-15', fecha_fin: '2026-12-15' },
          motor_activo: 'plan',
          puede_consultar: true,
          puede_editar: false,
          puede_editar_plan: true,
          requiere_motivo_asistencia: true,
          origen_sugerido: 'panel_administrativo',
          version: 0,
          estructura: { tipo: 'plan', bloques: [] },
          inconsistencias: [],
          ultima_intervencion: null,
        },
        alumnos: [],
      },
    });

    render(<CalificacionesWorkspace materiaId={21} lapsoId={4} origen="panel_administrativo" />);

    const panel = await screen.findByTestId('plan-evaluacion-inline');
    expect(panel).toHaveAttribute('data-tipo', 'literal');
  });
});
