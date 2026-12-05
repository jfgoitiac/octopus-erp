import '@testing-library/jest-dom/vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { toast } from 'react-toastify';
import ConfiguracionBoletines from './ConfiguracionBoletines';
import * as boletinesService from '../../api/boletines.service';
import * as academicoService from '../../api/academico.service';
import * as contextoHook from '../../hooks/useContextoAcademico';

vi.mock('react-toastify', () => ({
  toast: {
    success: vi.fn(),
    error: vi.fn(),
  },
}));

vi.mock('../../api/boletines.service', () => ({
  getConfiguracionBoletin: vi.fn(),
  updateConfiguracionBoletin: vi.fn(),
  getOrdenMateriasBoletin: vi.fn(),
  saveOrdenMateriasBoletin: vi.fn(),
  getProfesoresGuiaBoletin: vi.fn(),
  saveProfesoresGuiaBoletin: vi.fn(),
}));

vi.mock('../../api/academico.service', () => ({
  getGradosSecciones: vi.fn(),
  listarDocentes: vi.fn(),
}));

vi.mock('../../hooks/useContextoAcademico', () => ({
  useContextoAcademico: vi.fn(),
}));

const CONFIG_MOCK = {
  id: 1,
  persistida: true,
  sede_id: 1,
  nivel: 'media_general',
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
  actualizado_por_nombre: 'María Pérez',
  actualizado_en: '2026-12-04T20:00:00-04:00',
};

const MATERIAS_MOCK = {
  periodo_id: 5,
  grado_id: 12,
  grado_nombre: '1er Año A',
  materias: [
    {
      materia_id: 41,
      codigo: 'MAT-1A',
      nombre: 'Matemática',
      tipo_evaluacion: 'numerica',
      cuenta_para_promedio: true,
      docente_nombre: 'Prof. Ana Ruiz',
      orden: 1,
      visible: true,
      configurada: true,
    },
    {
      materia_id: 42,
      codigo: 'FIS-1A',
      nombre: 'Física',
      tipo_evaluacion: 'numerica',
      cuenta_para_promedio: true,
      docente_nombre: 'Prof. Carlos Gil',
      orden: 2,
      visible: true,
      configurada: true,
    },
    {
      materia_id: 43,
      codigo: 'ORI-1A',
      nombre: 'Orientación y Convivencia',
      tipo_evaluacion: 'literal',
      cuenta_para_promedio: false,
      docente_nombre: 'Prof. Luis Soto',
      orden: 3,
      visible: true,
      configurada: true,
    },
    {
      materia_id: 44,
      codigo: 'ART-1A',
      nombre: 'Arte y Patrimonio',
      tipo_evaluacion: 'literal',
      cuenta_para_promedio: false,
      docente_nombre: 'Prof. Marta Paz',
      orden: 4,
      visible: false,
      configurada: true,
    },
  ],
};

const DOCENTES_MOCK = [
  { id: 3, nombre_completo: 'Ana Ruiz', especialidad: 'Matemática', activo: true },
  { id: 7, nombre_completo: 'Luis Soto', especialidad: 'Orientación', activo: true },
  { id: 9, nombre_completo: 'Carlos Gil', especialidad: 'Física', activo: true },
];

const GUIAS_MOCK = {
  periodo_id: 5,
  grado_id: 12,
  guias: [
    {
      id: 9,
      docente_id: 3,
      user_id: 18,
      nombre_completo: 'Ana Ruiz',
      especialidad: 'Matemática',
      es_principal: true,
      activo: true,
    },
  ],
};

const renderPage = () =>
  render(
    <MemoryRouter>
      <ConfiguracionBoletines />
    </MemoryRouter>,
  );

describe('ConfiguracionBoletines', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    contextoHook.useContextoAcademico.mockReturnValue({
      sedeId: 1,
      periodos: [{ id: 5, nombre: '2026-2027', estado: 'activo' }],
      periodoId: '5',
      setPeriodoId: vi.fn(),
      loadingPeriodos: false,
    });
    academicoService.getGradosSecciones.mockResolvedValue({
      data: [{ id: 12, nombre: '1er Año A', grado_seccion: '1er Año A' }],
    });
    academicoService.listarDocentes.mockResolvedValue({
      data: DOCENTES_MOCK,
    });
    boletinesService.getConfiguracionBoletin.mockResolvedValue({ data: CONFIG_MOCK });
    boletinesService.updateConfiguracionBoletin.mockResolvedValue({ data: CONFIG_MOCK });
    boletinesService.getOrdenMateriasBoletin.mockResolvedValue({ data: MATERIAS_MOCK });
    boletinesService.saveOrdenMateriasBoletin.mockResolvedValue({ data: MATERIAS_MOCK });
    boletinesService.getProfesoresGuiaBoletin.mockResolvedValue({ data: GUIAS_MOCK });
    boletinesService.saveProfesoresGuiaBoletin.mockResolvedValue({ data: GUIAS_MOCK });
  });

  afterEach(() => {
    cleanup();
  });

  it('muestra skeleton durante la carga inicial y luego renderiza los datos de configuración', async () => {
    let resolverConfig;
    boletinesService.getConfiguracionBoletin.mockReturnValue(
      new Promise((resolve) => {
        resolverConfig = resolve;
      }),
    );

    renderPage();
    expect(screen.getByLabelText(/cargando configuración global/i)).toHaveAttribute('aria-busy', 'true');

    resolverConfig({ data: CONFIG_MOCK });

    expect(await screen.findByDisplayValue('María Elena')).toBeInTheDocument();
    expect(screen.getByDisplayValue('BOLETÍN INFORMATIVO DE RENDIMIENTO ACADÉMICO')).toBeInTheDocument();
    expect(screen.getByDisplayValue('Pérez Gómez')).toBeInTheDocument();
    expect(screen.getByDisplayValue('V-12.345.678')).toBeInTheDocument();
  });

  it('permite editar y guardar la configuración global y datos del Director con confirmación en Modal', async () => {
    const respuestaActualizada = {
      ...CONFIG_MOCK,
      titulo_encabezado: 'BOLETÍN OFICIAL DE CALIFICACIONES',
      firmante: {
        cargo: 'Director',
        nombres: 'Carlos',
        apellidos: 'Mendoza',
        cedula: 'V-10.111.222',
      },
      indicadores: {
        ...CONFIG_MOCK.indicadores,
        mostrar_retardos: true,
      },
    };
    boletinesService.updateConfiguracionBoletin.mockResolvedValue({ data: respuestaActualizada });

    renderPage();
    const inputTitulo = await screen.findByLabelText(/^título del encabezado$/i);
    fireEvent.change(inputTitulo, { target: { value: 'BOLETÍN OFICIAL DE CALIFICACIONES' } });
    fireEvent.change(screen.getByLabelText(/cargo del firmante/i), { target: { value: 'Director' } });
    fireEvent.change(screen.getByLabelText(/nombres del firmante/i), { target: { value: 'Carlos' } });
    fireEvent.change(screen.getByLabelText(/apellidos del firmante/i), { target: { value: 'Mendoza' } });
    fireEvent.change(screen.getByLabelText(/cédula del firmante/i), { target: { value: 'V-10.111.222' } });
    fireEvent.click(screen.getByLabelText(/mostrar retardos/i));

    fireEvent.click(screen.getByRole('button', { name: /guardar configuración/i }));

    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: /confirmar y guardar/i }));

    await waitFor(() => {
      expect(boletinesService.updateConfiguracionBoletin).toHaveBeenCalledTimes(1);
    });
    expect(boletinesService.updateConfiguracionBoletin).toHaveBeenCalledWith(
      expect.objectContaining({
        sede_id: 1,
        nivel: 'media_general',
        titulo_encabezado: 'BOLETÍN OFICIAL DE CALIFICACIONES',
        firmante: {
          cargo: 'Director',
          nombres: 'Carlos',
          apellidos: 'Mendoza',
          cedula: 'V-10.111.222',
        },
        indicadores: expect.objectContaining({
          mostrar_retardos: true,
        }),
      }),
    );
    expect(toast.success).toHaveBeenCalled();
  });

  it('mueve varias materias (subir/bajar/ocultar) y guarda en un solo PUT conservando el orden exacto', async () => {
    renderPage();
    await screen.findByDisplayValue('María Elena');

    fireEvent.click(screen.getByRole('tab', { name: /orden de materias/i }));

    await screen.findByText('Matemática');
    expect(screen.getByText('Física')).toBeInTheDocument();
    expect(screen.getByText('Orientación y Convivencia')).toBeInTheDocument();

    // Subir Física al primer lugar: [Física, Matemática, Orientación]
    fireEvent.click(screen.getByRole('button', { name: /subir física/i }));
    // Bajar Matemática al tercer lugar: [Física, Orientación, Matemática]
    fireEvent.click(screen.getByRole('button', { name: /bajar matemática/i }));
    // Ocultar Orientación: Visibles = [Física, Matemática], Ocultas = [Arte, Orientación]
    fireEvent.click(screen.getByRole('button', { name: /ocultar orientación y convivencia del boletín/i }));

    // Verificar que aún no se hizo ningún PUT
    expect(boletinesService.saveOrdenMateriasBoletin).not.toHaveBeenCalled();

    // Guardar todo en un solo PUT
    fireEvent.click(screen.getByRole('button', { name: /guardar orden/i }));

    await waitFor(() => {
      expect(boletinesService.saveOrdenMateriasBoletin).toHaveBeenCalledTimes(1);
    });
    expect(boletinesService.saveOrdenMateriasBoletin).toHaveBeenCalledWith({
      periodo_id: 5,
      grado_id: 12,
      materias: [
        { materia_id: 42, orden: 1, visible: true },
        { materia_id: 41, orden: 2, visible: true },
        { materia_id: 44, orden: 3, visible: false },
        { materia_id: 43, orden: 4, visible: false },
      ],
    });
  });

  it('soporta reordenamiento con teclado (ArrowUp / ArrowDown) en materias visibles', async () => {
    renderPage();
    await screen.findByDisplayValue('María Elena');

    fireEvent.click(screen.getByRole('tab', { name: /orden de materias/i }));
    await screen.findByText('Matemática');

    const listaVisibles = screen.getByRole('list', { name: /materias visibles en el boletín/i });
    const itemsIniciales = within(listaVisibles).getAllByRole('listitem');
    expect(itemsIniciales[0]).toHaveTextContent('Matemática');
    expect(itemsIniciales[1]).toHaveTextContent('Física');

    // Presionar ArrowDown en Matemática -> pasa al índice 1
    fireEvent.keyDown(itemsIniciales[0], { key: 'ArrowDown' });

    const itemsTrasBajar = within(listaVisibles).getAllByRole('listitem');
    expect(itemsTrasBajar[0]).toHaveTextContent('Física');
    expect(itemsTrasBajar[1]).toHaveTextContent('Matemática');

    // Presionar ArrowUp en Orientación (índice 2) -> pasa al índice 1
    fireEvent.keyDown(itemsTrasBajar[2], { key: 'ArrowUp' });

    const itemsFinales = within(listaVisibles).getAllByRole('listitem');
    expect(itemsFinales[0]).toHaveTextContent('Física');
    expect(itemsFinales[1]).toHaveTextContent('Orientación y Convivencia');
    expect(itemsFinales[2]).toHaveTextContent('Matemática');
  });

  it('permite asignar profesor guía principal y adicionales sin repetir el principal', async () => {
    renderPage();
    await screen.findByDisplayValue('María Elena');

    fireEvent.click(screen.getByRole('tab', { name: /profesores guía/i }));

    const selectPrincipal = await screen.findByLabelText(/profesor guía principal/i);
    expect(selectPrincipal).toHaveValue('3');

    // Ana Ruiz (id 3) es principal, no debe aparecer como adicional
    expect(screen.queryByLabelText(/guía adicional: ana ruiz/i)).not.toBeInTheDocument();

    // Seleccionar Luis Soto (id 7) y Carlos Gil (id 9) como adicionales
    fireEvent.click(screen.getByLabelText(/guía adicional: luis soto/i));
    fireEvent.click(screen.getByLabelText(/guía adicional: carlos gil/i));

    fireEvent.click(screen.getByRole('button', { name: /guardar profesores guía/i }));

    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: /confirmar y guardar/i }));

    await waitFor(() => {
      expect(boletinesService.saveProfesoresGuiaBoletin).toHaveBeenCalledTimes(1);
    });
    expect(boletinesService.saveProfesoresGuiaBoletin).toHaveBeenCalledWith({
      periodo_id: 5,
      grado_id: 12,
      principal_docente_id: 3,
      adicionales_docente_ids: [7, 9],
    });
    expect(toast.success).toHaveBeenCalled();
  });

  it('muestra toast.error ante un fallo Axios sin perder los datos editados', async () => {
    boletinesService.updateConfiguracionBoletin.mockRejectedValue({
      response: {
        data: { error: 'Conflicto de versión al guardar.' },
      },
    });

    renderPage();
    const inputTitulo = await screen.findByLabelText(/^título del encabezado$/i);
    fireEvent.change(inputTitulo, { target: { value: 'TÍTULO EDITADO SIN PERDER' } });

    fireEvent.click(screen.getByRole('button', { name: /guardar configuración/i }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: /confirmar y guardar/i }));

    await waitFor(() => {
      expect(toast.error).toHaveBeenCalledWith('Conflicto de versión al guardar.');
    });

    // El texto editado por el usuario debe permanecer intacto
    expect(screen.getByLabelText(/^título del encabezado$/i)).toHaveValue('TÍTULO EDITADO SIN PERDER');
  });
});
