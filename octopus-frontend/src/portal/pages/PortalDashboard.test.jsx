import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Outlet, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import PortalDashboard from './PortalDashboard';
import { PortalAuthContext } from '../context/PortalAuthContext';
import { AlumnoActivoContext } from '../context/AlumnoActivoContext';

vi.mock('../hooks/usePortalHeroExtra', () => ({
  usePortalHeroExtra: () => ({
    avisosSinLeer: 0,
    alertaRendimiento: [],
    loadingAvisos: false,
    loadingRendimiento: false,
  }),
}));

vi.mock('../hooks/useComprobantesPortal', () => ({
  useComprobantesPortal: () => ({
    comprobantes: [],
    ultimoPorMensualidad: {},
    loading: false,
    recargar: vi.fn(),
  }),
}));

const dashboardFixture = {
  alumnos: [{ id: 1, nombre: 'Ana', apellido: 'Pérez' }],
  tasa_bcv: 40.5,
  tasa_bcv_fecha: '2026-10-20',
  saldo_familiar_ves: 4860.0,
  calculado_en: '2026-10-20T14:30:00Z',
  meta: { calculado_en: '2026-10-20T14:30:00Z', timezone: 'America/Caracas' },
  composicion_saldo_familiar: {
    deuda_vencida_usd: 80.0,
    deuda_por_vencer_usd: 30.0,
    cuotas_especiales_usd: 10.0,
    cuotas_especiales_detalle: [{ concepto: 'Seguro escolar', monto_usd: 10.0 }],
    total_saldo_familiar_usd: 120.0,
  },
  comprobantes_pendientes_resumen: {
    cantidad: 2,
    monto_total_usd: 50.0,
    afecta_saldo: false,
    nota: 'Estos comprobantes están en revisión y no se descuentan del saldo hasta aprobarse.',
  },
  resumen_financiero: {
    total_deuda_usd: 120.0,
    tasa_bcv: { valor: 40.5, fecha: '2026-10-20' },
    mensualidades_vencidas: [
      {
        id: 101,
        alumno_id: 1,
        alumno_nombre: 'Ana Pérez',
        mes_nombre: 'Septiembre',
        anio: 2026,
        monto_usd: 80.0,
        monto_total: 80.0,
        dias_mora: 15,
        fecha_vencimiento: '2026-10-05',
      },
    ],
    proximos_vencimientos: [],
    otros_conceptos_pendientes: [],
    penalidades_convenio: [],
  },
  ultimos_pagos: [],
};

function renderPortalDashboard(outletContext) {
  const sincronizarConLista = vi.fn();
  return render(
    <PortalAuthContext.Provider value={{ user: { nombre: 'María' } }}>
      <AlumnoActivoContext.Provider value={{ alumnoActivo: null, sincronizarConLista }}>
        <MemoryRouter initialEntries={['/portal']}>
          <Routes>
            <Route element={<Outlet context={outletContext} />}>
              <Route path="/portal" element={<PortalDashboard />} />
            </Route>
          </Routes>
        </MemoryRouter>
      </AlumnoActivoContext.Provider>
    </PortalAuthContext.Provider>,
  );
}

describe('PortalDashboard', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });
  afterEach(cleanup);

  it('muestra tasa BCV con fecha, equivalente en bolívares, composición del saldo y comprobantes en revisión', () => {
    renderPortalDashboard({
      dashboardData: dashboardFixture,
      loadingDashboard: false,
      recargarResumen: vi.fn().mockResolvedValue(dashboardFixture),
    });

    // Tasa BCV + fecha + equivalente en Bs.
    expect(screen.getAllByText(/40,50/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/20\/10\/2026/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Bs\. 4\.860,00/).length).toBeGreaterThan(0);

    // Composición del saldo familiar con deuda vencida priorizada
    expect(screen.getByText(/Composición del saldo familiar/i)).toBeTruthy();
    expect(screen.getByText(/Deuda vencida prioritaria: REF\. 80,00/)).toBeTruthy();
    expect(screen.getByText(/Por vencer/i)).toBeTruthy();
    expect(screen.getByText(/Cuotas especiales/i)).toBeTruthy();

    // Aviso de comprobantes pendientes en revisión
    const status = screen.getByRole('status');
    expect(status.textContent).toContain('2 comprobantes en revisión');
    expect(status.textContent).toContain('50,00');
    expect(status.textContent).toContain('no se descuentan del saldo hasta aprobarse');

    // Fecha real de cálculo del backend
    expect(screen.getByText(/Calculado el/i)).toBeTruthy();
  });

  it('muestra estado de error con reintento y sin ceros falsos cuando falla la carga inicial', async () => {
    const recargarResumen = vi.fn().mockResolvedValue(null);
    renderPortalDashboard({
      dashboardData: null,
      loadingDashboard: false,
      recargarResumen,
    });

    expect(screen.getByText(/No pudimos cargar tu saldo/i)).toBeTruthy();
    expect(screen.getByText(/No se pudo cargar tu estado financiero/i)).toBeTruthy();
    expect(screen.queryByText(/Todo está al día/i)).toBeNull();

    const botonesReintentar = screen.getAllByRole('button', { name: /Reintentar/i });
    fireEvent.click(botonesReintentar[0]);
    await waitFor(() => {
      expect(recargarResumen).toHaveBeenCalled();
    });
  });

  it('muestra aviso stale conservando los datos previos cuando falla una recarga manual', async () => {
    const recargarResumen = vi.fn().mockResolvedValue(null);
    renderPortalDashboard({
      dashboardData: dashboardFixture,
      loadingDashboard: false,
      recargarResumen,
    });

    const btnActualizar = screen.getByRole('button', { name: /Actualizar estado de cuenta/i });
    fireEvent.click(btnActualizar);

    await waitFor(() => {
      expect(screen.getByText(/Mostrando los últimos datos guardados/i)).toBeTruthy();
    });
    // Conserva los datos previos visibles
    expect(screen.getByText(/Composición del saldo familiar/i)).toBeTruthy();
  });
});
