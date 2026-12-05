import '@testing-library/jest-dom/vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Outlet, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { toast } from 'react-toastify';
import PortalBoletines from './PortalBoletines';
import RepresentanteRail from '../components/RepresentanteRail';
import { AlumnoActivoProvider } from '../context/AlumnoActivoContext';
import * as academicoService from '../api/academico.service';
import * as boletinPdfUtils from '../../utils/boletinPdf';

vi.mock('react-toastify', () => ({
  toast: {
    success: vi.fn(),
    error: vi.fn(),
    info: vi.fn(),
  },
}));

vi.mock('../api/academico.service', () => ({
  getBoletinesPortal: vi.fn(),
  getBoletinDetallePortal: vi.fn(),
}));

vi.mock('../../utils/boletinPdf', () => ({
  generarLoteBoletinesPDF: vi.fn(),
}));

vi.mock('../../context/BrandingContext', () => ({
  useBranding: () => ({
    nombreColegio: 'U.E. Colegio Octopus',
    logoUrl: null,
  }),
}));

vi.mock('../context/PortalAuthContext', () => ({
  usePortalAuth: () => ({
    user: { nombre: 'Ana', apellido: 'Pérez' },
    logout: vi.fn(),
  }),
}));

const ALUMNOS_MOCK = [
  { id: 10, nombre: 'Mateo', apellido: 'Silva', grado_seccion: '3er Año A' },
  { id: 20, nombre: 'Lucía', apellido: 'Silva', grado_seccion: '1er Año B' },
];

const BOLETINES_MOCK = [
  {
    version_id: 101,
    numero_version: 1,
    lote_id: 50,
    alumno_id: 10,
    alumno_nombre: 'Mateo Silva',
    grado_nombre: '3er Año A',
    periodo_nombre: '2026-2027',
    lapso_id: 1,
    lapso_nombre: '1er Lapso',
    lapso_numero: 1,
    promedio_estudiante: '18.50',
    publicada_en: '2026-12-04T14:30:00-04:00',
    estado: 'publicado',
  },
  {
    version_id: 102,
    numero_version: 2,
    lote_id: 51,
    alumno_id: 20,
    alumno_nombre: 'Lucía Silva',
    grado_nombre: '1er Año B',
    periodo_nombre: '2026-2027',
    lapso_id: 2,
    lapso_nombre: '2do Lapso',
    lapso_numero: 2,
    promedio_estudiante: '19.25',
    publicada_en: '2026-12-05T10:00:00-04:00',
    estado: 'publicado',
  },
];

const DETALLE_PDF_MOCK = {
  lote: {
    id: 50,
    periodo_nombre: '2026-2027',
    grado_nombre: '3er Año A',
    lapso_nombre: '1er Lapso',
  },
  colegio: { nombre_colegio: 'U.E. Colegio Octopus' },
  configuracion: { titulo_encabezado: 'BOLETÍN OFICIAL' },
  lapsos: [{ id: 1, numero: 1, nombre: '1er Lapso' }],
  resumen_seccion: { total_estudiantes: 25, promedio_seccion: 16.4 },
  estudiantes: [{ alumno_id: 10, alumno_nombre: 'Mateo Silva', materias: [] }],
};

function renderConOutlet(outletContext) {
  return render(
    <MemoryRouter initialEntries={['/portal/boletines']}>
      <AlumnoActivoProvider>
        <Routes>
          <Route path="/portal" element={<Outlet context={outletContext} />}>
            <Route path="boletines" element={<PortalBoletines />} />
          </Route>
        </Routes>
      </AlumnoActivoProvider>
    </MemoryRouter>
  );
}

describe('PortalBoletines y navegación condicional', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
  });

  afterEach(() => {
    cleanup();
  });

  it('muestra skeletons durante la carga inicial y luego renderiza los boletines publicados', () => {
    const { rerender } = render(
      <MemoryRouter initialEntries={['/portal/boletines']}>
        <AlumnoActivoProvider>
          <Routes>
            <Route
              path="/portal"
              element={
                <Outlet
                  context={{
                    dashboardData: null,
                    loadingDashboard: true,
                    boletinesPortal: [],
                    loadingBoletinesPortal: true,
                    errorBoletinesPortal: false,
                    recargarBoletinesPortal: vi.fn(),
                  }}
                />
              }
            >
              <Route path="boletines" element={<PortalBoletines />} />
            </Route>
          </Routes>
        </AlumnoActivoProvider>
      </MemoryRouter>
    );

    expect(screen.getByTestId('boletines-skeleton')).toBeInTheDocument();
    expect(screen.queryByText('1er Lapso')).not.toBeInTheDocument();

    rerender(
      <MemoryRouter initialEntries={['/portal/boletines']}>
        <AlumnoActivoProvider>
          <Routes>
            <Route
              path="/portal"
              element={
                <Outlet
                  context={{
                    dashboardData: { alumnos: [ALUMNOS_MOCK[0]] },
                    loadingDashboard: false,
                    boletinesPortal: [BOLETINES_MOCK[0]],
                    loadingBoletinesPortal: false,
                    errorBoletinesPortal: false,
                    recargarBoletinesPortal: vi.fn(),
                  }}
                />
              }
            >
              <Route path="boletines" element={<PortalBoletines />} />
            </Route>
          </Routes>
        </AlumnoActivoProvider>
      </MemoryRouter>
    );

    expect(screen.queryByTestId('boletines-skeleton')).not.toBeInTheDocument();
    expect(screen.getByText('1er Lapso')).toBeInTheDocument();
    expect(screen.getByText('2026-2027')).toBeInTheDocument();
    expect(screen.getByText('v1')).toBeInTheDocument();
    expect(screen.getByText('Publicado')).toBeInTheDocument();
    expect(screen.getByText(/Promedio:\s*18\.50/i)).toBeInTheDocument();
    expect(screen.getByText(/Publicado el 4 de diciembre de 2026/i)).toBeInTheDocument();
  });

  it('permite cambiar entre varios hijos con EstudianteSelector y descargar el PDF del hijo seleccionado', async () => {
    academicoService.getBoletinDetallePortal.mockResolvedValueOnce({
      data: {
        ...DETALLE_PDF_MOCK,
        lote: { ...DETALLE_PDF_MOCK.lote, id: 51, grado_nombre: '1er Año B', lapso_nombre: '2do Lapso' },
        estudiantes: [{ alumno_id: 20, alumno_nombre: 'Lucía Silva', materias: [] }],
      },
    });

    renderConOutlet({
      dashboardData: { alumnos: ALUMNOS_MOCK },
      loadingDashboard: false,
      boletinesPortal: BOLETINES_MOCK,
      loadingBoletinesPortal: false,
      errorBoletinesPortal: false,
      recargarBoletinesPortal: vi.fn(),
    });

    // Inicialmente activo el primer hijo (Mateo)
    expect(screen.getByText('1er Lapso')).toBeInTheDocument();
    expect(screen.queryByText('2do Lapso')).not.toBeInTheDocument();

    // Cambiamos al segundo hijo (Lucía)
    fireEvent.click(screen.getByRole('button', { name: /Lucía Silva/i }));

    expect(screen.getByText('2do Lapso')).toBeInTheDocument();
    expect(screen.queryByText('1er Lapso')).not.toBeInTheDocument();

    // Descargamos el PDF de Lucía
    fireEvent.click(screen.getByRole('button', { name: /Descargar PDF/i }));

    await waitFor(() => {
      expect(academicoService.getBoletinDetallePortal).toHaveBeenCalledWith(102, 20);
    });
    expect(boletinPdfUtils.generarLoteBoletinesPDF).toHaveBeenCalledWith(
      expect.objectContaining({
        estudiantes: [expect.objectContaining({ alumno_id: 20 })],
      }),
      { descargar: true }
    );
    expect(toast.success).toHaveBeenCalledWith('Boletín descargado en PDF.');
  });

  it('muestra toast.error y recarga la lista si la descarga devuelve 404 (boletín reabierto)', async () => {
    const recargarMock = vi.fn();
    academicoService.getBoletinDetallePortal.mockRejectedValueOnce({
      response: { status: 404, data: { error: 'No disponible' } },
    });

    renderConOutlet({
      dashboardData: { alumnos: [ALUMNOS_MOCK[0]] },
      loadingDashboard: false,
      boletinesPortal: [BOLETINES_MOCK[0]],
      loadingBoletinesPortal: false,
      errorBoletinesPortal: false,
      recargarBoletinesPortal: recargarMock,
    });

    fireEvent.click(screen.getByRole('button', { name: /Descargar PDF/i }));

    await waitFor(() => {
      expect(toast.error).toHaveBeenCalledWith('Este boletín ya no está disponible para descarga.');
    });
    expect(recargarMock).toHaveBeenCalledTimes(1);
    expect(boletinPdfUtils.generarLoteBoletinesPDF).not.toHaveBeenCalled();
  });

  it('oculta Boletines en RepresentanteRail cuando tieneBoletines es false y lo muestra cuando es true', () => {
    const { rerender } = render(
      <MemoryRouter initialEntries={['/portal']}>
        <RepresentanteRail tieneBoletines={false} loadingResumen={false} />
      </MemoryRouter>
    );

    expect(screen.queryByRole('link', { name: 'Boletines' })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Rendimiento' })).toBeInTheDocument();

    rerender(
      <MemoryRouter initialEntries={['/portal']}>
        <RepresentanteRail tieneBoletines={true} loadingResumen={false} />
      </MemoryRouter>
    );

    const linkBoletines = screen.getByRole('link', { name: 'Boletines' });
    expect(linkBoletines).toBeInTheDocument();
    expect(linkBoletines).toHaveAttribute('href', '/portal/boletines');
  });
});
