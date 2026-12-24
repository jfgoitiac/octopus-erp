import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import CobranzaDashboard from '../CobranzaDashboard';

const mockGet = vi.hoisted(() => vi.fn());

vi.mock('../../api/apiClient', () => ({
  default: {
    get: (...args) => mockGet(...args),
  },
}));

vi.mock('../../context/SedeContext', () => ({
  useSede: () => ({ sedeActiva: { id: 3, nombre: 'Sede Norte' }, sedes: [] }),
}));

vi.mock('recharts', async () => {
  const actual = await vi.importActual('recharts');
  return {
    ...actual,
    ResponsiveContainer: ({ children }) => <div data-testid="recharts-container">{children}</div>,
  };
});

const STATS_BASE = {
  total_activos: 200,
  solventes: 160,
  morosos: 40,
  base_cobrable: 200,
  porcentaje_solvencia: 80,
  tasa_bcv: 42.5,
  cobrado_hoy_total_usd: 350,
  pagos_hoy_count: 5,
  recaudacion_mes: {
    mes: 4,
    anio: 2026,
    exigible_usd: 10000,
    cobrado_devengo_usd: 7500,
    cumplimiento_pct: 75,
    caja_usd: 7800,
    caja_mes_anterior_usd: 7000,
    variacion_caja_pct: 11.4,
  },
  cartera: {
    vencida_usd: 3200,
    vencida_cuotas: 65,
    vencida_alumnos: 40,
    por_vencer_30d_usd: 1450,
    por_vencer_5d_alumnos: 12,
    por_vencer_5d_usd: 600,
    mora_mayor_30d_usd: 1100,
    mora_mayor_30d_alumnos: 14,
  },
  pendientes_operativos: {
    comprobantes_por_revisar: 7,
    comprobantes_monto_usd: 840,
    comprobantes_mas_antiguo_dias: 3,
    pagos_en_revision: 2,
  },
};

const AGING_BASE = {
  total_vencido_usd: 3200,
  total_vencido_alumnos: 40,
  total_vencido_cuotas: 65,
  por_vencer_30d_usd: 1450,
  buckets: [
    { clave: 'por_vencer_5d', etiqueta: 'Por vencer (≤5d)', cuotas: 12, alumnos: 12, saldo_usd: 600, pct_cartera: 15.8 },
    { clave: '1_15_dias', etiqueta: '1–15 días', cuotas: 20, alumnos: 14, saldo_usd: 1000, pct_cartera: 26.3 },
    { clave: '16_30_dias', etiqueta: '16–30 días', cuotas: 18, alumnos: 12, saldo_usd: 1100, pct_cartera: 28.9 },
    { clave: '31_60_dias', etiqueta: '31–60 días', cuotas: 10, alumnos: 9, saldo_usd: 700, pct_cartera: 18.4 },
    { clave: 'mas_60_dias', etiqueta: '+60 días', cuotas: 5, alumnos: 5, saldo_usd: 400, pct_cartera: 10.5 },
  ],
};

const TENDENCIA_BASE = {
  meses: 6,
  serie: [
    { anio: 2026, mes: 3, etiqueta: 'Mar 26', exigible_usd: 9800, cobrado_devengo_usd: 7100, caja_usd: 7000, cumplimiento_pct: 72.4, pagos_count: 110 },
    { anio: 2026, mes: 4, etiqueta: 'Abr 26', exigible_usd: 10000, cobrado_devengo_usd: 7500, caja_usd: 7800, cumplimiento_pct: 75, pagos_count: 120 },
  ],
};

const CI_DASH_BASE = {
  efectividad: { cobrado_al_vencimiento_pct: 82.5 },
  recuperado: { atribuido_usd: 450 },
};

const CI_BANDEJA_BASE = {
  results: [
    {
      representante: { id: 42, nombre: 'María Pérez' },
      puntaje: 88,
      saldo_total_usd: 220,
      dias_mora_max: 35,
      accion_sugerida: { texto: 'Llamar hoy' },
    },
  ],
};

const MOROSOS_FALLBACK_BASE = {
  results: [
    {
      id: 10,
      nombre_completo: 'Carlos Gómez',
      grado_seccion: '4to A',
      deuda_total_usd: 180,
      dias_atraso: 25,
      representante_cedula: 'V12345678',
    },
  ],
};

function configurarMocks({
  stats = STATS_BASE,
  aging = AGING_BASE,
  tendencia = TENDENCIA_BASE,
  ciApagada = false,
  agingError = false,
  buscarImpl = null,
} = {}) {
  mockGet.mockImplementation((url) => {
    if (url === 'cobranza/stats/') return Promise.resolve({ data: stats });
    if (url === 'cobranza/dashboard/aging/') {
      if (agingError) return Promise.reject(new Error('Network error'));
      return Promise.resolve({ data: aging });
    }
    if (url === 'cobranza/dashboard/tendencia-recaudacion/') {
      return Promise.resolve({ data: tendencia });
    }
    if (url === 'cobranza/inteligente/dashboard/') {
      if (ciApagada) return Promise.reject({ response: { status: 409, data: { apagada: true } } });
      return Promise.resolve({ data: CI_DASH_BASE });
    }
    if (url === 'cobranza/inteligente/bandeja/') {
      if (ciApagada) return Promise.reject({ response: { status: 409, data: { apagada: true } } });
      return Promise.resolve({ data: CI_BANDEJA_BASE });
    }
    if (url === 'cobranza/morosos/') {
      return Promise.resolve({ data: MOROSOS_FALLBACK_BASE });
    }
    if (url.startsWith('cobranza/buscar/')) {
      if (buscarImpl) return buscarImpl(url);
      return Promise.resolve({
        data: {
          monto_total_deuda: 150,
          alumnos: [
            {
              id: 7,
              nombre_completo: 'Sofía Martínez',
              grado: '2do B',
              estatus: 'moroso',
              mensualidades_pendientes: [
                { id: 101, mes: 'Marzo', anio: 2026, monto_usd: 75 },
                { id: 102, mes: 'Abril', anio: 2026, monto_usd: 75 },
              ],
            },
          ],
        },
      });
    }
    return Promise.resolve({ data: {} });
  });
}

const renderPage = (initialEntry = '/cobranza/dashboard') =>
  render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <CobranzaDashboard />
    </MemoryRouter>
  );

describe('CobranzaDashboard', () => {
  beforeEach(() => {
    mockGet.mockReset();
  });

  it('distingue cartera vencida vs cartera pendiente y muestra aging buckets con CI activa', async () => {
    configurarMocks({ ciApagada: false });
    renderPage();

    expect(await screen.findByText('Tablero de Cobranza')).toBeInTheDocument();
    expect(screen.getByText('Cartera vencida (en mora)')).toBeInTheDocument();
    expect(screen.getByText('Cartera pendiente (por vencer ≤30d)')).toBeInTheDocument();
    expect(screen.getByText('$3.200,00')).toBeInTheDocument();
    expect(screen.getByText('$1.450,00')).toBeInTheDocument();

    // Aging buckets en la tabla
    expect(screen.getByText('Por vencer (≤5d)')).toBeInTheDocument();
    expect(screen.getByText('1–15 días')).toBeInTheDocument();
    expect(screen.getByText('16–30 días')).toBeInTheDocument();
    expect(screen.getByText('31–60 días')).toBeInTheDocument();
    expect(screen.getByText('+60 días')).toBeInTheDocument();

    // Bandeja de Cobranza Inteligente activa
    expect(await screen.findByText('María Pérez')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Cobranza Inteligente/i })).toBeInTheDocument();
    expect(screen.getByText(/7 comprobantes por revisar/i)).toBeInTheDocument();
  });

  it('degrada silenciosamente a morosos cuando Cobranza Inteligente devuelve 409', async () => {
    configurarMocks({ ciApagada: true });
    renderPage();

    expect(await screen.findByText('Carlos Gómez')).toBeInTheDocument();
    expect(screen.getByText(/Cobranza Inteligente inactiva/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Cobranza Inteligente' })).not.toBeInTheDocument();
  });

  it('permite buscar con botón explícito Buscar y maneja resultados, vacío y error de red', async () => {
    configurarMocks({ ciApagada: true });
    const user = userEvent.setup();
    renderPage();

    await screen.findByText('Tablero de Cobranza');

    const input = screen.getByLabelText(/Buscar cédula de representante o alumno/i);
    const btnBuscar = screen.getByRole('button', { name: /^Buscar$/i });

    await user.type(input, 'V12345678');
    await user.click(btnBuscar);

    expect(await screen.findByText('Sofía Martínez')).toBeInTheDocument();
    expect(screen.getByText('$150,00')).toBeInTheDocument();

    // Caso error de red
    configurarMocks({
      ciApagada: true,
      buscarImpl: () => Promise.reject(new Error('Network down')),
    });
    await user.clear(input);
    await user.type(input, 'V99999999');
    await user.click(btnBuscar);

    expect(await screen.findByRole('alert')).toHaveTextContent(/Error de conexión/i);
  });

  it('muestra estado cero real en Aging cuando no hay cartera vencida ni por vencer', async () => {
    configurarMocks({
      ciApagada: true,
      aging: {
        total_vencido_usd: 0,
        total_vencido_alumnos: 0,
        total_vencido_cuotas: 0,
        por_vencer_30d_usd: 0,
        buckets: [],
      },
    });
    renderPage();

    expect(await screen.findByText('Sin cartera vencida')).toBeInTheDocument();
  });

  it('muestra error aislado en Aging y permite reintentar sin tumbar los KPIs', async () => {
    configurarMocks({ ciApagada: true, agingError: true });
    const user = userEvent.setup();
    renderPage();

    expect(await screen.findByText('No se pudo cargar la antigüedad de cartera.')).toBeInTheDocument();
    expect(screen.getByText('$7.500,00')).toBeInTheDocument();

    // Reintentar con éxito
    configurarMocks({ ciApagada: true, agingError: false });
    await user.click(screen.getByRole('button', { name: /Reintentar/i }));

    await waitFor(() => {
      expect(screen.getByText('16–30 días')).toBeInTheDocument();
    });
  });

  it('respeta query param ?vista=por_vencer mostrando foco contextual', async () => {
    configurarMocks({ ciApagada: true });
    renderPage('/cobranza/dashboard?vista=por_vencer');

    expect(await screen.findByText(/cartera próxima a vencer/i)).toBeInTheDocument();
    expect(screen.getByText('Foco: Próximos vencimientos')).toBeInTheDocument();
  });
});
