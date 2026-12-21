import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { AuthContext } from '../context/AuthContext';
import CobranzaDashboard from './CobranzaDashboard';

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  navigate: vi.fn(),
  toastError: vi.fn(),
  toastSuccess: vi.fn(),
}));

vi.mock('../api/apiClient', () => ({
  default: {
    get: (...args) => mocks.get(...args),
  },
}));

vi.mock('react-router-dom', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    useNavigate: () => mocks.navigate,
  };
});

vi.mock('react-toastify', () => ({
  toast: {
    error: (...args) => mocks.toastError(...args),
    success: (...args) => mocks.toastSuccess(...args),
  },
}));

const STATS_OK = {
  total_activos: 120,
  total_cobrables: 100,
  total_becados: 20,
  inactivos: 5,
  solventes: 75,
  morosos: 25,
  becados: 20,
  tasa_bcv: 36.5,
  tasa_bcv_fecha: '2026-10-28',
  calculado_en: '2026-10-28T14:30:00Z',
  meta: {
    calculado_en: '2026-10-28T14:30:00Z',
    timezone: 'America/Caracas',
    periodo: '2026-2027',
    sede: 'Sede Principal',
    universo: 'Alumnos activos',
    fuentes: ['cobranza'],
    calidad: 'completa',
  },
};

const montar = (rol = 'director') =>
  render(
    <MemoryRouter>
      <AuthContext.Provider value={{ user: { rol } }}>
        <CobranzaDashboard />
      </AuthContext.Provider>
    </MemoryRouter>,
  );

describe('CobranzaDashboard', () => {
  beforeEach(() => {
    mocks.get.mockReset();
    mocks.navigate.mockReset();
    mocks.toastError.mockReset();
    mocks.toastSuccess.mockReset();
  });

  it('cuando falla /stats/ no muestra ceros sino error, botón Reintentar y toast.error', async () => {
    mocks.get.mockRejectedValueOnce({
      response: { status: 500, data: { detail: 'Error interno de cobranza' } },
    });

    montar('director');

    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.getByText('No se pudieron cargar las métricas de cobranza')).toBeInTheDocument();
    expect(screen.getByText('Error interno de cobranza')).toBeInTheDocument();
    expect(mocks.toastError).toHaveBeenCalledWith('Error interno de cobranza');
    expect(screen.queryByText('Total cobrable')).not.toBeInTheDocument();
    expect(screen.queryByText(/0 VES/)).not.toBeInTheDocument();
    expect(screen.getByText('—')).toBeInTheDocument();

    // Al reintentar y responder bien, renderiza los datos reales
    mocks.get.mockResolvedValueOnce({ data: STATS_OK });
    await userEvent.click(screen.getByRole('button', { name: /Reintentar/i }));

    expect(await screen.findByText('Total cobrable')).toBeInTheDocument();
    expect(screen.getByText('100')).toBeInTheDocument();
  });

  it('mantiene los datos válidos visibles con aviso stale cuando falla una recarga', async () => {
    mocks.get.mockResolvedValueOnce({ data: STATS_OK });
    montar('director');

    expect(await screen.findByText('Total cobrable')).toBeInTheDocument();
    expect(screen.getByText('100')).toBeInTheDocument();

    mocks.get.mockRejectedValueOnce({
      response: { status: 503, data: { detail: 'Servicio temporalmente no disponible' } },
    });
    await userEvent.click(screen.getByRole('button', { name: /Actualizar/i }));

    expect(await screen.findByText(/Datos posiblemente desactualizados/i)).toBeInTheDocument();
    expect(screen.getByText('100')).toBeInTheDocument();
    expect(screen.getByText('120')).toBeInTheDocument();
    expect(mocks.toastError).toHaveBeenCalledWith('Servicio temporalmente no disponible');
  });

  it('diferencia Total cobrable de Total activos y muestra Becados, tasa BCV y trazabilidad', async () => {
    mocks.get.mockResolvedValueOnce({ data: STATS_OK });
    montar('director');

    expect(await screen.findByText('Total cobrable')).toBeInTheDocument();
    expect(screen.getByText('100')).toBeInTheDocument();
    expect(screen.getByText('Sin becados (solventes + morosos)')).toBeInTheDocument();

    expect(screen.getByText('Total activos')).toBeInTheDocument();
    expect(screen.getByText('120')).toBeInTheDocument();
    expect(screen.getByText('Incluye 20 becados')).toBeInTheDocument();

    expect(screen.getByText('36,50 VES')).toBeInTheDocument();
    expect(screen.getByText(/Sede Principal/)).toBeInTheDocument();
    expect(screen.getByText(/2026-2027/)).toBeInTheDocument();
    expect(screen.getByText(/Alumnos activos/)).toBeInTheDocument();
  });

  it('la búsqueda con formulario, label y botón distingue sin resultados de error de servidor', async () => {
    mocks.get.mockResolvedValueOnce({ data: STATS_OK });
    montar('cobranza');

    const input = await screen.findByLabelText(/Buscar por cédula/i);
    const submitBtn = screen.getByRole('button', { name: /^Buscar$/i });

    // Caso 1: 404 -> sin resultados (sin toast.error)
    mocks.get.mockRejectedValueOnce({ response: { status: 404 } });
    await userEvent.type(input, 'V99999999');
    await userEvent.click(submitBtn);

    expect(await screen.findByText(/Sin resultados para «V99999999»/i)).toBeInTheDocument();
    expect(mocks.toastError).not.toHaveBeenCalled();

    // Caso 2: 500 -> alerta de error + toast.error
    mocks.get.mockRejectedValueOnce({
      response: { status: 500, data: { detail: 'Error de conexión con el servidor' } },
    });
    await userEvent.clear(input);
    await userEvent.type(input, 'V12345678');
    await userEvent.click(submitBtn);

    expect(await screen.findByText('Error al consultar la cédula')).toBeInTheDocument();
    expect(screen.getByText('Error de conexión con el servidor')).toBeInTheDocument();
    expect(mocks.toastError).toHaveBeenCalledWith('Error de conexión con el servidor');
  });

  it('los botones de acción tienen navegación real y respetan el rol del usuario', async () => {
    mocks.get.mockResolvedValueOnce({ data: STATS_OK });
    const { unmount } = montar('director');

    await screen.findByText('Total cobrable');

    await userEvent.click(screen.getByRole('button', { name: /Corte de Caja Diaria/i }));
    expect(mocks.navigate).toHaveBeenCalledWith('/reportes');

    await userEvent.click(screen.getByRole('button', { name: /Consultar Auditoría/i }));
    expect(mocks.navigate).toHaveBeenCalledWith('/auditoria');

    await userEvent.click(screen.getByRole('button', { name: /Conciliador Bancario/i }));
    expect(mocks.navigate).toHaveBeenCalledWith('/conciliador');

    unmount();

    // Rol cobranza no tiene acceso a /auditoria -> el botón no se renderiza
    mocks.get.mockResolvedValueOnce({ data: STATS_OK });
    montar('cobranza');
    await waitFor(() => expect(screen.getByRole('button', { name: /Corte de Caja Diaria/i })).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: /Consultar Auditoría/i })).not.toBeInTheDocument();
  });
});
