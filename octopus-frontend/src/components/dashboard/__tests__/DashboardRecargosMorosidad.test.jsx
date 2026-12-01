import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { AuthContext } from '../../../context/AuthContext';
import RecargosBlock from '../RecargosBlock';
import MorosidadChartBlock from '../MorosidadChartBlock';
import * as dashboardService from '../../../api/dashboardService';

vi.mock('../../../api/dashboardService', () => ({
    getDashboardStats: vi.fn(),
    getDashboardRecargos: vi.fn(),
    getDashboardMorosidad: vi.fn(),
}));

vi.mock('../../../hooks/useAutoRefresh', () => ({
    useAutoRefresh: vi.fn(),
}));

const renderWithProviders = (ui, rol = 'director') =>
    render(
        <MemoryRouter>
            <AuthContext.Provider value={{ user: { rol } }}>
                {ui}
            </AuthContext.Provider>
        </MemoryRouter>
    );

describe('RecargosBlock', () => {
    beforeEach(() => {
        vi.clearAllMocks();
    });

    it('no renderiza nada cuando los cobros por recargo no están activados', async () => {
        dashboardService.getDashboardRecargos.mockResolvedValue({ activo: false });
        const { container } = renderWithProviders(<RecargosBlock />);

        await waitFor(() => {
            expect(dashboardService.getDashboardRecargos).toHaveBeenCalledWith(
                { periodo: 'mes' },
                expect.any(AbortSignal),
            );
        });

        await waitFor(() => {
            expect(container.firstChild).toBeNull();
        });
    });

    it('muestra cuánto se ha recolectado de lo esperado cuando hay regla activa y permite cambiar período', async () => {
        dashboardService.getDashboardRecargos.mockResolvedValue({
            activo: true,
            periodo: 'mes',
            periodo_etiqueta: 'Noviembre 2026',
            regla: {
                id: 1,
                nombre: 'Mora estándar',
                modo_calculo: 'monto_fijo_usd',
                valor: 5,
                frecuencia_recargo: 'unico',
                vigente_desde: '2026-09-01',
            },
            resumen: {
                recolectado_usd: 150,
                pendiente_usd: 100,
                total_esperado_usd: 250,
                porcentaje_cobrado: 60,
                cantidad_cobrados: 30,
                cantidad_pendientes: 20,
                alumnos_cobrados: 30,
                alumnos_pendientes: 20,
                cobrado_hoy_usd: 25,
                cantidad_cobrados_hoy: 5,
            },
        });

        renderWithProviders(<RecargosBlock />);

        expect(await screen.findByText(/recolectados de/i)).toBeInTheDocument();
        expect(screen.getByText(/Cobro de recargos/i)).toBeInTheDocument();
        expect(screen.getByText(/60\.0% recaudado/i)).toBeInTheDocument();
        expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '60');

        fireEvent.click(screen.getByRole('button', { name: /Año escolar/i }));
        await waitFor(() => {
            expect(dashboardService.getDashboardRecargos).toHaveBeenCalledWith(
                { periodo: 'anio_escolar' },
                expect.any(AbortSignal),
            );
        });
    });
});

describe('MorosidadChartBlock', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        dashboardService.getDashboardMorosidad.mockResolvedValue({
            granularidad: 'mes',
            periodo_escolar: '2026-2027',
            indice_actual_pct: 22.5,
            variacion_pp: -3.2,
            en_mora_actual: 45,
            total_actual: 200,
            monto_vencido_actual_usd: 1800,
            serie: [
                {
                    clave: '2026-10',
                    etiqueta: 'Octubre 2026',
                    etiqueta_corta: 'Oct 26',
                    fecha: '2026-10-01',
                    indice_morosidad_pct: 25.7,
                    en_mora: 51,
                    al_dia: 149,
                    total: 200,
                    monto_vencido_usd: 2040,
                    monto_facturado_usd: 8000,
                },
                {
                    clave: '2026-11',
                    etiqueta: 'Noviembre 2026',
                    etiqueta_corta: 'Nov 26',
                    fecha: '2026-11-01',
                    indice_morosidad_pct: 22.5,
                    en_mora: 45,
                    al_dia: 155,
                    total: 200,
                    monto_vencido_usd: 1800,
                    monto_facturado_usd: 8000,
                },
            ],
        });
    });

    it('muestra el índice de morosidad y permite alternar por día, semana y mes', async () => {
        renderWithProviders(<MorosidadChartBlock />);

        expect(await screen.findByText('22.5%')).toBeInTheDocument();
        expect(screen.getByText('-3.2 pp')).toBeInTheDocument();

        fireEvent.click(screen.getByRole('button', { name: /Por día/i }));
        await waitFor(() => {
            expect(dashboardService.getDashboardMorosidad).toHaveBeenCalledWith(
                { granularidad: 'dia', dias: 30 },
                expect.any(AbortSignal),
            );
        });

        fireEvent.click(screen.getByRole('button', { name: /Por semana/i }));
        await waitFor(() => {
            expect(dashboardService.getDashboardMorosidad).toHaveBeenCalledWith(
                { granularidad: 'semana', semanas: 12 },
                expect.any(AbortSignal),
            );
        });
    });
});
