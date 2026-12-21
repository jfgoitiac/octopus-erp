import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const mockState = vi.hoisted(() => ({
  esModoMock: false,
  getPanel: vi.fn(),
}));

vi.mock('react-toastify', () => ({
  toast: { error: vi.fn(), success: vi.fn() },
}));

vi.mock('../api/auditoriaApi', () => ({
  get ES_MODO_MOCK() {
    return mockState.esModoMock;
  },
  getPanel: (...args) => mockState.getPanel(...args),
}));

import AuditoriaPanel from './AuditoriaPanel';

const panelFixture = {
  calculado_en: '2026-10-20T16:45:00Z',
  ventas: {
    hoy: { total_usd: '120.00', cantidad: 15, variacion_pct: 5 },
    semana: { total_usd: '840.00', cantidad: 110, variacion_pct: 2 },
    mes: { total_usd: '3200.00', cantidad: 420, variacion_pct: -1 },
  },
  rendicion: { total_esperado_usd: '120.00', total_rendido_usd: '120.00', diferencia_usd: '0.00' },
  caja_hoy: { abiertas: 1, cerradas: 0, total_usd: '120.00' },
  diferencias_pendientes: { cantidad: 0, total_usd: '0.00', items: [] },
  top_productos: [],
  bajo_inventario: [],
  alertas: { pendientes: 0, criticas: 0, items: [] },
};

describe('AuditoriaPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockState.esModoMock = false;
  });
  afterEach(cleanup);

  it('muestra banner visible de "Datos simulados" cuando ES_MODO_MOCK es true y fecha calculado_en', async () => {
    mockState.esModoMock = true;
    mockState.getPanel.mockResolvedValueOnce({ data: panelFixture });

    render(
      <MemoryRouter>
        <AuditoriaPanel />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Calculado el/i)).toBeTruthy();
    });

    const banner = screen.getByRole('status');
    expect(banner.textContent).toContain('Datos simulados');
    expect(banner.textContent).toContain('Modo desarrollo activo');
  });

  it('no muestra el banner de datos simulados cuando ES_MODO_MOCK es false', async () => {
    mockState.esModoMock = false;
    mockState.getPanel.mockResolvedValueOnce({ data: panelFixture });

    render(
      <MemoryRouter>
        <AuditoriaPanel />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Calculado el/i)).toBeTruthy();
    });

    expect(screen.queryByText(/Datos simulados/i)).toBeNull();
  });

  it('maneja error limpiamente sin mostrar ceros falsos y permite reintentar', async () => {
    mockState.getPanel
      .mockRejectedValueOnce(new Error('Sin conexión'))
      .mockResolvedValueOnce({ data: panelFixture });

    render(
      <MemoryRouter>
        <AuditoriaPanel />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByRole('alert')).toBeTruthy();
    });
    expect(screen.queryByText(/Ventas de hoy/i)).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /Reintentar/i }));

    await waitFor(() => {
      expect(screen.getByText(/Ventas de hoy/i)).toBeTruthy();
    });
  });
});
