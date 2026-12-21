import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { toast } from 'react-toastify';
import MultiSedeDashboard from './MultiSedeDashboard';

const mockGetDashboardConsolidado = vi.fn();
const mockSetSedes = vi.fn();

vi.mock('react-toastify', () => ({
  toast: { error: vi.fn(), success: vi.fn() },
}));

vi.mock('../api/multisede.service', () => ({
  getDashboardConsolidado: (...args) => mockGetDashboardConsolidado(...args),
}));

vi.mock('../context/SedeContext', () => ({
  useSede: () => ({ setSedes: mockSetSedes }),
}));

const payloadConsolidado = {
  fecha_corte: '2026-10-20T18:00:00Z',
  calculado_en: '2026-10-20T18:00:00Z',
  meta: {
    calculado_en: '2026-10-20T18:00:00Z',
    timezone: 'America/Caracas',
    periodo: '2026-10',
    universo: 'Todas las sedes activas',
  },
  totales: {
    alumnos_activos: 300,
    alumnos_cobrables: 270,
    alumnos_becados: 30,
    morosos: 27,
    porcentaje_morosidad: 10.0,
    recaudacion_por_alumno_usd: 45.5,
    pagos_mes_actual: 12285.0,
    pagos_mes_anterior: 11000.0,
    variacion_pagos_pct: 11.7,
    deuda_total_usd: 3200.0,
  },
  sedes: [
    {
      id: 1,
      nombre: 'Sede Norte',
      activa: true,
      alumnos_activos: 200,
      alumnos_cobrables: 180,
      alumnos_becados: 20,
      morosos: 9,
      porcentaje_morosidad: 5.0,
      recaudacion_por_alumno_usd: 50.0,
      pagos_mes_actual: 9000.0,
      pagos_mes_anterior: 8000.0,
      variacion_pagos_pct: 12.5,
      deuda_total_usd: 1200.0,
    },
    {
      id: 2,
      nombre: 'Sede Sur',
      activa: true,
      alumnos_activos: 100,
      alumnos_cobrables: 90,
      alumnos_becados: 10,
      morosos: 18,
      porcentaje_morosidad: 20.0,
      recaudacion_por_alumno_usd: 36.5,
      pagos_mes_actual: 3285.0,
      pagos_mes_anterior: null,
      variacion_pagos_pct: null,
      deuda_total_usd: 2000.0,
    },
  ],
};

function renderMultiSede() {
  return render(
    <MemoryRouter>
      <MultiSedeDashboard />
    </MemoryRouter>,
  );
}

describe('MultiSedeDashboard', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });
  afterEach(cleanup);

  it('muestra fecha de corte, trazabilidad, métricas reales (morosidad sobre cobrables, variación null como —) y ordenamiento', async () => {
    mockGetDashboardConsolidado.mockResolvedValueOnce(payloadConsolidado);

    renderMultiSede();

    await waitFor(() => {
      expect(screen.getByText('Sede Norte')).toBeTruthy();
    });

    // Fecha de corte y metadatos
    expect(screen.getByText(/Fecha de corte común:/i)).toBeTruthy();
    expect(screen.getByText(/Período: 2026-10/i)).toBeTruthy();
    expect(screen.getByText(/Universo: Todas las sedes activas/i)).toBeTruthy();

    // Denominador explícito de morosidad y variación null como —
    expect(screen.getAllByText(/sobre alumnos cobrables/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/vs mes ant\.: \+12,5%/)).toBeTruthy();
    expect(screen.getByText(/vs mes ant\.: —/)).toBeTruthy();

    // Por defecto ordena por porcentaje_morosidad desc -> Sede Sur (20%) primero
    const cardsInicial = screen.getAllByRole('article');
    expect(cardsInicial[0].textContent).toContain('Sede Sur');

    // Cambiar ordenamiento a nombre (desc -> Sede Sur; cambiar dirección a asc -> Sede Norte)
    const selectOrden = screen.getByLabelText(/Ordenar por/i);
    fireEvent.change(selectOrden, { target: { value: 'alumnos_activos' } });
    const cardsPorMatricula = screen.getAllByRole('article');
    expect(cardsPorMatricula[0].textContent).toContain('Sede Norte');

    // Cambiar a vista tabla comparativa
    fireEvent.click(screen.getByRole('button', { name: /Tabla/i }));
    expect(screen.getByRole('table')).toBeTruthy();
  });

  it('muestra estado de error sin ceros falsos y dispara toast.error si falla la carga inicial', async () => {
    mockGetDashboardConsolidado.mockRejectedValueOnce(new Error('500'));

    renderMultiSede();

    await waitFor(() => {
      expect(screen.getByRole('alert')).toBeTruthy();
    });
    expect(toast.error).toHaveBeenCalled();
    expect(screen.queryByText(/Matrícula total/i)).toBeNull();
  });

  it('conserva datos previos y muestra banner stale cuando falla una recarga posterior', async () => {
    mockGetDashboardConsolidado
      .mockResolvedValueOnce(payloadConsolidado)
      .mockRejectedValueOnce(new Error('timeout'));

    renderMultiSede();

    await waitFor(() => {
      expect(screen.getByText('Sede Norte')).toBeTruthy();
    });

    fireEvent.click(screen.getByRole('button', { name: /Actualizar datos/i }));

    await waitFor(() => {
      expect(screen.getByRole('status').textContent).toContain('Mostrando los últimos datos disponibles');
    });
    expect(screen.getByText('Sede Norte')).toBeTruthy();
  });
});
