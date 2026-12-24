import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { toast } from 'react-toastify';
import Dashboard from './Dashboard';
import * as dashboardService from '../api/dashboardService';
import {
    esDatoDesactualizado,
    extraerMetaDashboard,
    formatearFechaCalculo,
} from '../utils/dashboardMetrics';

vi.mock('../api/dashboardService', () => ({
    getDashboardStats: vi.fn(),
    getDashboardRecargos: vi.fn(),
    getDashboardMorosidad: vi.fn(),
    registrarFeedbackDashboard: vi.fn(),
}));

vi.mock('../hooks/useAutoRefresh', () => ({
    useAutoRefresh: vi.fn(),
}));

vi.mock('react-toastify', () => ({
    toast: {
        success: vi.fn(),
        error: vi.fn(),
        info: vi.fn(),
        warn: vi.fn(),
    },
}));

vi.mock('../components/dashboard/InscripcionesBlock', () => ({
    default: () => <div data-testid="inscripciones-block" />,
}));
vi.mock('../components/dashboard/SolvenciaGradoBlock', () => ({
    default: () => <div data-testid="solvencia-grado-block" />,
}));
vi.mock('../components/dashboard/RecargosBlock', () => ({
    default: () => <div data-testid="recargos-block" />,
}));
vi.mock('../components/dashboard/MorosidadChartBlock', () => ({
    default: () => <div data-testid="morosidad-chart-block" />,
}));

const MOCK_STATS = {
    total_activos: 250,
    total_cobrables: 220,
    total_becados: 30,
    inactivos: 12,
    solventes: 180,
    morosos: 40,
    becados: 30,
    masculino: 120,
    femenino: 130,
    cobrado_hoy_usd: 450.5,
    cobrado_hoy_ves: 18020,
    pagos_hoy_count: 0,
    tasa_bcv: 40.0,
    tasa_bcv_fecha: '2026-12-21',
    calculado_en: '2026-12-21T14:22:00Z',
    meta: {
        calculado_en: '2026-12-21T14:22:00Z',
        timezone: 'America/Caracas',
        periodo: {
            tipo: 'dia',
            etiqueta: '2026-12-21',
            desde: '2026-12-21',
            hasta: '2026-12-21',
        },
        sede: {
            alcance: 'filtrada',
            id: 7,
            nombre: 'Sede Norte',
            sedes_incluidas: 1,
        },
        universo: 'Alumnos activos en sede; solvencia/mora calculada sobre cobrables (excluye becados)',
        fuentes: ['secretaria.Alumno', 'cobranza.Mensualidad', 'cobranza.Pago'],
        calidad: {
            estado: 'ok',
            advertencias: [],
        },
    },
};

const renderDashboard = () =>
    render(
        <MemoryRouter>
            <Dashboard />
        </MemoryRouter>
    );

describe('dashboardMetrics', () => {
    it('formatearFechaCalculo devuelve null si el timestamp es inválido o vacío', () => {
        expect(formatearFechaCalculo(null)).toBeNull();
        expect(formatearFechaCalculo('')).toBeNull();
        expect(formatearFechaCalculo('no-es-fecha')).toBeNull();
    });

    it('formatearFechaCalculo formatea una fecha ISO válida en español', () => {
        const texto = formatearFechaCalculo('2026-12-21T10:22:00');
        expect(texto).toMatch(/21 dic 2026/i);
        expect(texto).toMatch(/10:22/);
    });

    it('esDatoDesactualizado detecta correctamente datos antiguos', () => {
        const ahora = new Date('2026-12-21T10:30:00Z').getTime();
        expect(esDatoDesactualizado('2026-12-21T10:00:00Z', 15, ahora)).toBe(true);
        expect(esDatoDesactualizado('2026-12-21T10:20:00Z', 15, ahora)).toBe(false);
        expect(esDatoDesactualizado(null, 15, ahora)).toBe(false);
    });

    it('extraerMetaDashboard normaliza meta y calculado_en', () => {
        const meta = extraerMetaDashboard(MOCK_STATS);
        expect(meta.calculadoEn).toBe('2026-12-21T14:22:00Z');
        expect(meta.sedeId).toBe(7);
        expect(meta.sedeNombre).toBe('Sede Norte');
        expect(meta.periodoEtiqueta).toMatch(/21 dic 2026/i);
        expect(meta.fuentes).toEqual(['secretaria.Alumno', 'cobranza.Mensualidad', 'cobranza.Pago']);
        expect(meta.calidad.estado).toBe('ok');
    });
});

describe('Dashboard', () => {
    beforeEach(() => {
        vi.clearAllMocks();
    });

    it('en error inicial no muestra ceros falsos sino estado de error con botón Reintentar', async () => {
        dashboardService.getDashboardStats
            .mockRejectedValueOnce(new Error('Network error'))
            .mockResolvedValueOnce(MOCK_STATS);

        renderDashboard();

        expect(await screen.findByRole('alert')).toBeInTheDocument();
        expect(screen.getByText(/No se pudieron cargar los datos del panel/i)).toBeInTheDocument();
        expect(screen.queryByText('Alumnos activos')).not.toBeInTheDocument();
        expect(screen.queryByText(/Probar consulta alternativa/i)).not.toBeInTheDocument();

        const btnReintentar = screen.getByRole('button', { name: /Reintentar/i });
        fireEvent.click(btnReintentar);

        expect(await screen.findByText('Panel de control')).toBeInTheDocument();
        expect(dashboardService.getDashboardStats).toHaveBeenCalledTimes(2);
    });

    it('muestra calculado_en real del backend, sede, período y universo', async () => {
        dashboardService.getDashboardStats.mockResolvedValueOnce(MOCK_STATS);
        const fechaEsperada = formatearFechaCalculo(MOCK_STATS.calculado_en);

        renderDashboard();

        expect(await screen.findByText('Panel de control')).toBeInTheDocument();

        const metaBar = screen.getByLabelText('Metadatos del panel');
        expect(metaBar).toHaveTextContent('Sede Norte');
        expect(metaBar).toHaveTextContent(/21 dic 2026/i);
        expect(metaBar).toHaveTextContent('250 activos');
        expect(metaBar).toHaveTextContent('220 cobrables');
        expect(metaBar).toHaveTextContent('30 becados');
        expect(metaBar).toHaveTextContent(fechaEsperada);

        expect(screen.queryByText(/Datos actualizados/i)).not.toBeInTheDocument();
        expect(screen.queryByText(/Probar consulta alternativa/i)).not.toBeInTheDocument();
    });

    it('conserva datos válidos previos y muestra aviso stale cuando falla una recarga', async () => {
        dashboardService.getDashboardStats
            .mockResolvedValueOnce(MOCK_STATS)
            .mockRejectedValueOnce(new Error('Timeout'));

        renderDashboard();

        expect(await screen.findByText('Panel de control')).toBeInTheDocument();
        expect(screen.getByText('Alumnos activos')).toBeInTheDocument();

        fireEvent.click(screen.getByRole('button', { name: /Actualizar/i }));

        expect(await screen.findByText(/Datos desactualizados/i)).toBeInTheDocument();
        expect(screen.getByText('Alumnos activos')).toBeInTheDocument();
    });

    it('envía feedback al backend y solo confirma cuando responde con registro persistido', async () => {
        dashboardService.getDashboardStats.mockResolvedValueOnce(MOCK_STATS);
        dashboardService.registrarFeedbackDashboard.mockResolvedValueOnce({
            id: 42,
            dashboard: 'admin',
            tipo: 'confirmacion',
            creado_en: '2026-12-21T14:25:00Z',
        });

        renderDashboard();

        const btnConfirmar = await screen.findByRole('button', { name: 'Confirmar observación' });
        fireEvent.click(btnConfirmar);

        await waitFor(() => {
            expect(dashboardService.registrarFeedbackDashboard).toHaveBeenCalledWith(
                expect.objectContaining({
                    dashboard: 'admin',
                    tipo: 'confirmacion',
                    sede: 7,
                })
            );
        });

        expect(await screen.findByText(/Observación confirmada \(registro #42\)/i)).toBeInTheDocument();
        expect(toast.success).toHaveBeenCalledWith(expect.stringContaining('#42'));
    });

    it('maneja error en feedback sin fingir éxito ni guardar localmente', async () => {
        dashboardService.getDashboardStats.mockResolvedValueOnce(MOCK_STATS);
        dashboardService.registrarFeedbackDashboard.mockRejectedValueOnce(new Error('500 Server Error'));

        renderDashboard();

        const btnReportar = await screen.findByRole('button', { name: 'Reportar para revisión' });
        fireEvent.click(btnReportar);

        await waitFor(() => {
            expect(dashboardService.registrarFeedbackDashboard).toHaveBeenCalledWith(
                expect.objectContaining({
                    dashboard: 'admin',
                    tipo: 'reporte',
                    sede: 7,
                })
            );
        });

        expect(toast.error).toHaveBeenCalled();
        expect(toast.success).not.toHaveBeenCalled();
        expect(screen.queryByText(/guardado localmente/i)).not.toBeInTheDocument();
        expect(screen.queryByText(/registro #/i)).not.toBeInTheDocument();
    });

    it('permite solicitar revisión humana conectada al backend cuando no hay pagos hoy', async () => {
        dashboardService.getDashboardStats.mockResolvedValueOnce(MOCK_STATS);
        dashboardService.registrarFeedbackDashboard.mockResolvedValueOnce({
            id: 99,
            dashboard: 'admin',
            tipo: 'revision',
            creado_en: '2026-12-21T14:30:00Z',
        });

        renderDashboard();

        const btnRevision = await screen.findByRole('button', { name: /Solicitar revisión humana/i });
        fireEvent.click(btnRevision);

        await waitFor(() => {
            expect(dashboardService.registrarFeedbackDashboard).toHaveBeenCalledWith(
                expect.objectContaining({
                    dashboard: 'admin',
                    tipo: 'revision',
                    sede: 7,
                })
            );
        });

        expect(await screen.findByText(/Solicitud de revisión humana registrada \(registro #99\)/i)).toBeInTheDocument();
        expect(toast.success).toHaveBeenCalledWith(expect.stringContaining('#99'));
    });
});
