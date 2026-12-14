import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import {
  EncabezadoInstitucionalPreview,
  PieInstitucionalPreview,
} from '../components/documentos/EncabezadoInstitucionalPreview';

const mockUseInstitucionPDF = vi.fn();
const mockUseBoletin = vi.fn();
const mockGenerarBoletinPDF = vi.fn();

vi.mock('../hooks/useInstitucionPDF', () => ({
  useInstitucionPDF: () => mockUseInstitucionPDF(),
}));

vi.mock('../hooks/useBoletin', () => ({
  useBoletin: () => mockUseBoletin(),
}));

vi.mock('../hooks/useContextoAcademico', () => ({
  useContextoAcademico: () => ({
    periodos: [],
    periodoId: '',
    setPeriodoId: vi.fn(),
    loadingPeriodos: false,
    sedeId: '',
  }),
}));

vi.mock('../utils/boletinPdf', () => ({
  generarBoletinPDF: (...args) => mockGenerarBoletinPDF(...args),
}));

import Boletin from './Boletin';

const PNG_1X1 =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';

const BOLETIN_MOCK = {
  alumno: {
    id: 1,
    nombre: 'Sofía',
    apellido: 'Martínez',
    cedula_escolar: '1123456789',
    grado_seccion: '3er Año A',
  },
  lapso: {
    id: 1,
    nombre: '1er Lapso',
    periodo_escolar: '2026-2027',
    activo: true,
  },
  materias: [
    {
      materia_id: 10,
      materia_nombre: 'Matemática',
      resultado: {
        fuente: 'plan',
        modalidad: 'numerica',
        estado: 'cerrado',
        definitiva: '18.00',
        aprobado: true,
        progreso: { evaluados: 4, esperados: 4, porcentaje: 100 },
      },
    },
  ],
  promedio_general: '18.00',
  asistencia: { dias_presentes: 40, total_dias: 42, ausencias: 2 },
  colegio: {
    nombre_colegio: 'U.E. Colegio Ejemplo',
    rif: 'J-12345678-9',
    direccion_colegio: 'Av. Principal #10',
    direccion: 'Av. Principal #10',
    telefono: '0212-5551122',
    correo: 'info@ejemplo.edu.ve',
  },
};

describe('EncabezadoInstitucionalPreview y PieInstitucionalPreview', () => {
  it('muestra el encabezado personalizado cuando existe y cae a estructurado si la imagen falla', () => {
    render(
      <EncabezadoInstitucionalPreview
        institucion={{
          nombre: 'U.E. Colegio Aurora',
          rif: 'J-99999999-1',
          direccion: 'Av. Este 20',
          encabezadoPersonalizado: PNG_1X1,
        }}
      />,
    );

    const img = screen.getByRole('img', { name: /Encabezado institucional de U\.E\. Colegio Aurora/i });
    expect(img).toBeInTheDocument();
    expect(screen.queryByText('U.E. Colegio Aurora')).not.toBeInTheDocument();

    // Simular fallo de carga de la imagen -> debe caer al encabezado estructurado
    fireEvent.error(img);
    expect(screen.getByText('U.E. Colegio Aurora')).toBeInTheDocument();
    expect(screen.getByText(/RIF: J-99999999-1/)).toBeInTheDocument();
  });

  it('usa fallback neutro sin datos hardcodeados cuando no hay configuración', () => {
    render(<EncabezadoInstitucionalPreview institucion={{}} colegio={{}} />);
    expect(screen.getByText('Institución Educativa')).toBeInTheDocument();
    expect(screen.queryByText(/MARÍA AUXILIADORA/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/YARACAL/i)).not.toBeInTheDocument();
  });

  it('renderiza pie personalizado y cae a texto si falla la imagen', () => {
    render(
      <PieInstitucionalPreview
        institucion={{
          direccion: 'Calle 5, Valencia',
          telefono: '0241-5550000',
          piePaginaPersonalizado: PNG_1X1,
        }}
      />,
    );

    const img = screen.getByRole('img', { name: /Pie de página institucional/i });
    expect(img).toBeInTheDocument();
    fireEvent.error(img);
    expect(screen.getByText(/Calle 5, Valencia/)).toBeInTheDocument();
  });
});

describe('Boletin page — integración institucional', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockUseBoletin.mockReturnValue({
      busqueda: 'Sofía Martínez',
      alumnos: [],
      busquedaLoading: false,
      alumnoSeleccionado: BOLETIN_MOCK.alumno,
      lapsos: [BOLETIN_MOCK.lapso],
      lapsoId: '1',
      boletin: BOLETIN_MOCK,
      loading: false,
      showDropdown: false,
      promedioGeneral: '18.00',
      setShowDropdown: vi.fn(),
      handleChangeBusqueda: vi.fn(),
      handleChangeLapso: vi.fn(),
      handleSelectAlumno: vi.fn(),
      handleVistaPrev: vi.fn(),
    });
  });

  it('bloquea la descarga de PDF y muestra skeleton mientras carga la configuración institucional', () => {
    mockUseInstitucionPDF.mockReturnValue({
      nombre: '',
      rif: '',
      direccion: '',
      municipioEstado: '',
      telefono: '',
      correo: '',
      logoColegio: null,
      afiliacionNombre: '',
      encabezadoPersonalizado: null,
      piePaginaPersonalizado: null,
      loading: true,
    });

    render(
      <MemoryRouter>
        <Boletin />
      </MemoryRouter>,
    );

    const boton = screen.getByRole('button', { name: /Preparando configuración/i });
    expect(boton).toBeDisabled();
    expect(screen.getByLabelText(/Cargando encabezado institucional/i)).toBeInTheDocument();
  });

  it('usa la configuración institucional en vista previa y la pasa a generarBoletinPDF', () => {
    const institucion = {
      nombre: 'U.E. Colegio Bolívar',
      rif: 'J-88888888-8',
      direccion: 'Av. Las Américas, Mérida',
      municipioEstado: 'Libertador, Mérida',
      telefono: '0274-5551234',
      correo: 'direccion@bolivar.edu.ve',
      logoColegio: PNG_1X1,
      afiliacionNombre: '',
      encabezadoPersonalizado: PNG_1X1,
      piePaginaPersonalizado: PNG_1X1,
      loading: false,
    };
    mockUseInstitucionPDF.mockReturnValue(institucion);

    render(
      <MemoryRouter>
        <Boletin />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole('img', { name: /Encabezado institucional de U\.E\. Colegio Bolívar/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('img', { name: /Pie de página institucional/i }),
    ).toBeInTheDocument();

    const boton = screen.getByRole('button', { name: /Descargar PDF/i });
    expect(boton).toBeEnabled();
    fireEvent.click(boton);

    expect(mockGenerarBoletinPDF).toHaveBeenCalledTimes(1);
    expect(mockGenerarBoletinPDF).toHaveBeenCalledWith(BOLETIN_MOCK, institucion);
  });
});
