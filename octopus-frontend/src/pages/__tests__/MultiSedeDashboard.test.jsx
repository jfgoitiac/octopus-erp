import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import MultiSedeDashboard from '../MultiSedeDashboard';
import SedeDetalle from '../SedeDetalle';

const mockConsolidado = vi.hoisted(() => vi.fn());
const mockDetalle = vi.hoisted(() => vi.fn());
const mockSetSedes = vi.hoisted(() => vi.fn());
const mockCambiarSede = vi.hoisted(() => vi.fn());

vi.mock('../../api/multisede.service', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    getDashboardConsolidado: (...args) => mockConsolidado(...args),
    getDashboardSede: (...args) => mockDetalle(...args),
  };
});

vi.mock('../../context/SedeContext', () => ({
  useSede: () => ({
    sedeActiva: null,
    sedes: [],
    setSedes: mockSetSedes,
    cambiarSede: mockCambiarSede,
  }),
}));

vi.mock('react-toastify', () => ({
  toast: { error: vi.fn(), success: vi.fn() },
}));

const DATOS_CONSOLIDADO = {
  mes: 4,
  anio: 2026,
  totales: {
    alumnos_activos: 500,
    becados: 20,
    base_cobrable: 480,
    deuda_total_usd: 6000,
    pagos_mes_actual: 22000,
    morosos: 60,
    tasa_morosidad_pct: 12.5,
    tasa_solvencia_pct: 87.5,
    deuda_por_alumno_usd: 12.5,
    recaudacion_por_alumno_usd: 45.83,
    exigible_mes_usd: 26000,
    cumplimiento_mes_pct: 84.6,
    comprobantes_pendientes: 9,
  },
  sedes: [
    {
      id: 1,
      nombre: 'Sede Centro',
      activa: true,
      alumnos_activos: 400,
      becados: 10,
      base_cobrable: 390,
      deuda_total_usd: 3900,
      pagos_mes_actual: 19500,
      morosos: 39,
      tasa_morosidad_pct: 10.0,
      deuda_por_alumno_usd: 10.0,
      recaudacion_por_alumno_usd: 50.0,
      exigible_mes_usd: 21000,
      cumplimiento_mes_pct: 92.9,
      comprobantes_pendientes: 3,
    },
    {
      id: 2,
      nombre: 'Sede Este',
      activa: true,
      alumnos_activos: 100,
      becados: 10,
      base_cobrable: 90,
      deuda_total_usd: 2100,
      pagos_mes_actual: 2500,
      morosos: 21,
      tasa_morosidad_pct: 23.3,
      deuda_por_alumno_usd: 23.33,
      recaudacion_por_alumno_usd: 27.78,
      exigible_mes_usd: 5000,
      cumplimiento_mes_pct: 50.0,
      comprobantes_pendientes: 6,
    },
  ],
};

const DATOS_SEDE_DETALLE = {
  mes: 4,
  anio: 2026,
  sede: { id: 2, nombre: 'Sede Este', municipio: 'Chacao', estado: 'Miranda' },
  metricas: {
    alumnos_activos: 100,
    becados: 10,
    base_cobrable: 90,
    morosos: 21,
    tasa_morosidad_pct: 23.3,
    deuda_total_usd: 2100,
    deuda_por_alumno_usd: 23.33,
    pagos_mes_actual: 2500,
    recaudacion_por_alumno_usd: 27.78,
    cumplimiento_mes_pct: 50.0,
  },
  ultimos_pagos: [
    { id: 1, fecha_pago: '2026-04-10', alumno: 'Ana Silva', monto_usd: 80, metodo_pago: 'Zelle', estado: 'pagado' },
  ],
  alumnos_por_grado: [{ grado_seccion: '1er Grado A', total: 25 }],
  morosos_detalle: [{ cedula: 'E123', nombre: 'Luis', apellido: 'Paz', deuda_usd: 120, grado_seccion: '1er Grado A' }],
};

const LocationProbe = () => {
  const loc = useLocation();
  return <div data-testid="location">{`${loc.pathname}${loc.search}`}</div>;
};

describe('MultiSedeDashboard', () => {
  beforeEach(() => {
    mockConsolidado.mockReset();
    mockDetalle.mockReset();
    mockSetSedes.mockReset();
    mockCambiarSede.mockReset();
  });

  it('muestra métricas normalizadas por tamaño y permite alternar entre Tarjetas y Tabla', async () => {
    mockConsolidado.mockResolvedValue(DATOS_CONSOLIDADO);
    const user = userEvent.setup();

    render(
      <MemoryRouter>
        <MultiSedeDashboard />
      </MemoryRouter>
    );

    expect(await screen.findByText('Dashboard Multi-Sede')).toBeInTheDocument();
    expect(screen.getByText('Sede Este')).toBeInTheDocument();
    expect(screen.getByText('Sede Centro')).toBeInTheDocument();

    // Métricas normalizadas en tarjetas
    expect(screen.getByText('23,3%')).toBeInTheDocument();
    expect(screen.getByText('$23,33')).toBeInTheDocument();
    expect(screen.getByText('$50,00')).toBeInTheDocument();

    // Cambiar a vista Tabla
    await user.click(screen.getByRole('button', { name: /Tabla/i }));
    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByText('Deuda / alumno')).toBeInTheDocument();
    expect(screen.getByText('Recaud. / alumno')).toBeInTheDocument();
  });

  it('envía mes y año seleccionados al endpoint consolidado', async () => {
    mockConsolidado.mockResolvedValue(DATOS_CONSOLIDADO);
    const user = userEvent.setup();

    render(
      <MemoryRouter>
        <MultiSedeDashboard />
      </MemoryRouter>
    );

    await screen.findByText('Sede Centro');

    await user.selectOptions(screen.getByLabelText('Seleccionar mes'), '2');

    await waitFor(() => {
      expect(mockConsolidado).toHaveBeenLastCalledWith(
        expect.objectContaining({ mes: 2 }),
        expect.anything()
      );
    });
  });

  it('muestra estado vacío y estado de error con reintentar', async () => {
    mockConsolidado.mockResolvedValueOnce({ mes: 4, anio: 2026, totales: {}, sedes: [] });

    const { unmount } = render(
      <MemoryRouter>
        <MultiSedeDashboard />
      </MemoryRouter>
    );
    expect(await screen.findByText('No hay sedes registradas.')).toBeInTheDocument();
    unmount();

    mockConsolidado.mockRejectedValueOnce(new Error('500'));
    render(
      <MemoryRouter>
        <MultiSedeDashboard />
      </MemoryRouter>
    );
    expect(await screen.findByText(/No se pudo cargar la información de sedes/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Reintentar/i })).toBeInTheDocument();
  });
});

describe('SedeDetalle — preservación de contexto de sede', () => {
  beforeEach(() => {
    mockDetalle.mockReset();
    mockCambiarSede.mockReset();
  });

  it('sincroniza cambiarSede al abrir la sede y pasa ?sede=<id> al navegar a cobranza', async () => {
    mockDetalle.mockResolvedValue(DATOS_SEDE_DETALLE);
    const user = userEvent.setup();

    render(
      <MemoryRouter initialEntries={['/multisede/2?mes=4&anio=2026']}>
        <Routes>
          <Route path="/multisede/:sedeId" element={<SedeDetalle />} />
          <Route path="/cobranza/dashboard" element={<LocationProbe />} />
          <Route path="/morosos" element={<LocationProbe />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText('Sede Este')).toBeInTheDocument();
    expect(screen.getByText('$23,33 / alumno')).toBeInTheDocument();
    expect(mockCambiarSede).toHaveBeenCalledWith({ id: 2, nombre: 'Sede Este' });

    await user.click(screen.getByRole('button', { name: /Ver cobranza/i }));

    expect(await screen.findByTestId('location')).toHaveTextContent('/cobranza/dashboard?sede=2');
  });
});
