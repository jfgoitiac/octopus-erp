import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { AuthContext } from '../../../context/AuthContext';
import { SedeContext } from '../../../context/SedeContext';
import Dashboard from '../../../pages/Dashboard';
import axiosInstance from '../../../api/apiClient';
import * as dashboardService from '../../../api/dashboardService';

vi.mock('../../../api/apiClient', () => ({
    default: {
        get: vi.fn(),
    },
}));

vi.mock('../../../api/dashboardService', () => ({
    getDashboardStats: vi.fn(),
    getDashboardRecargos: vi.fn(),
    getDashboardMorosidad: vi.fn(),
}));

vi.mock('../../../hooks/useAutoRefresh', () => ({
    useAutoRefresh: vi.fn(),
}));

vi.mock('../../../hooks/useInscripcionesStats', () => ({
    useInscripcionesStats: () => ({
        loading: false,
        error: false,
        retry: vi.fn(),
        visible: true,
        periodoEscolar: '2026-2027',
        ocupacionGlobalPct: 82,
        kpi: {
            totalInscritos: '250',
            nuevoIngreso: '50',
            nuevoIngresoPct: 20,
            regular: '200',
            regularPct: 80,
            documentosPendientes: '4',
        },
        mesActual: {
            mes: 11,
            cantidad: '12',
            variacionPct: 15,
            tendencia: 'up',
        },
        gradoData: [],
    }),
}));

vi.mock('../../../hooks/useSolvenciaMensual', () => ({
    useSolvenciaMensual: () => ({
        periodoEscolar: '2026-2027',
        meses: [],
        porGrado: [],
        totales: null,
        loading: false,
        error: false,
        retry: vi.fn(),
    }),
}));

const MODERN_STATS = {
    total_activos: 250,
    inactivos: 12,
    becados: 25,
    solventes: 180,
    morosos: 45,
    base_cobrable: 225,
    porcentaje_solvencia: 80.0,
    tasa_bcv: 54.32,
    tasa_bcv_fecha: '2026-12-20',
    tasa_bcv_fuente: 'BCV',
    periodo_escolar: '2026-2027',
    cobrado_hoy_usd: 320.5,
    cobrado_hoy_total_usd: 320.5,
    cobrado_hoy_ves: 17409.56,
    cobrado_hoy_ves_puro: 17409.56,
    pagos_hoy_count: 6,
    recaudacion_mes: {
        mes: 12,
        anio: 2026,
        exigible_usd: 10000,
        cobrado_devengo_usd: 7800,
        cumplimiento_pct: 78.0,
        caja_usd: 8100,
        caja_mes_anterior_usd: 7200,
        variacion_caja_pct: 12.5,
    },
    cartera: {
        vencida_usd: 2150.75,
        vencida_cuotas: 62,
        vencida_alumnos: 45,
        por_vencer_30d_usd: 3200,
        por_vencer_5d_alumnos: 14,
        por_vencer_5d_usd: 700,
        mora_mayor_30d_usd: 950,
        mora_mayor_30d_alumnos: 11,
    },
    pendientes_operativos: {
        comprobantes_por_revisar: 3,
        comprobantes_monto_usd: 185,
        comprobantes_mas_antiguo_dias: 2,
        pagos_en_revision: 1,
    },
    top_grados_mora: [
        { grado: '5to Grado A', morosos: 10, total_alumnos: 30, monto_vencido_usd: 520, solvencia_pct: 66.7 },
    ],
};

const TENDENCIA_OK = {
    meses: 6,
    serie: [
        { anio: 2026, mes: 11, etiqueta: 'Nov 26', exigible_usd: 9800, cobrado_devengo_usd: 7400, caja_usd: 7200, cumplimiento_pct: 75.5, pagos_count: 140 },
        { anio: 2026, mes: 12, etiqueta: 'Dic 26', exigible_usd: 10000, cobrado_devengo_usd: 7800, caja_usd: 8100, cumplimiento_pct: 78.0, pagos_count: 152 },
    ],
};

const renderDashboard = ({ rol = 'director', sedeActiva = { id: 2, nombre: 'Sede Norte' } } = {}) =>
    render(
        <MemoryRouter>
            <AuthContext.Provider value={{ user: { rol } }}>
                <SedeContext.Provider value={{ sedeActiva, sedes: sedeActiva ? [sedeActiva] : [] }}>
                    <Dashboard />
                </SedeContext.Provider>
            </AuthContext.Provider>
        </MemoryRouter>
    );

describe('Dashboard renovado', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        dashboardService.getDashboardRecargos.mockResolvedValue({ activo: false });
        dashboardService.getDashboardMorosidad.mockResolvedValue({
            granularidad: 'mes',
            periodo_escolar: '2026-2027',
            indice_actual_pct: 20.0,
            variacion_pp: -2.0,
            en_mora_actual: 45,
            total_actual: 225,
            monto_vencido_actual_usd: 2150.75,
            serie: [
                {
                    clave: '2026-12',
                    etiqueta: 'Diciembre 2026',
                    etiqueta_corta: 'Dic 26',
                    indice_morosidad_pct: 20.0,
                    en_mora: 45,
                    al_dia: 180,
                    total: 225,
                    monto_vencido_usd: 2150.75,
                    monto_facturado_usd: 10000,
                },
            ],
        });
    });

    it('renderiza los 4 KPIs prioritarios, denominador explícito de solvencia, sede activa y elimina anti-patrones', async () => {
        axiosInstance.get.mockImplementation((url) => {
            if (url === 'cobranza/stats/') return Promise.resolve({ data: MODERN_STATS });
            if (url === 'cobranza/dashboard/tendencia-recaudacion/') return Promise.resolve({ data: TENDENCIA_OK });
            return Promise.resolve({ data: {} });
        });

        renderDashboard({ rol: 'director', sedeActiva: { id: 2, nombre: 'Sede Norte' } });

        expect(await screen.findByText('Recaudación del mes')).toBeInTheDocument();
        expect(screen.getByText('Cartera vencida')).toBeInTheDocument();
        expect(screen.getByText('Solvencia')).toBeInTheDocument();
        expect(screen.getByText('Matrícula activa')).toBeInTheDocument();

        // Denominador explícito de solvencia y barra de progreso
        expect(screen.getByText(/180 de 225 cobrables \(excl\. becados\)/i)).toBeInTheDocument();
        expect(screen.getByRole('progressbar', { name: /Porcentaje de solvencia/i })).toHaveAttribute('aria-valuenow', '80');

        // Cabecera con período, sede y hora de consulta
        expect(screen.getByText(/Período 2026-2027 · Sede Norte · Consultado \d{2}:\d{2}/i)).toBeInTheDocument();

        // Verifica que envió ?sede=2 al API
        expect(axiosInstance.get).toHaveBeenCalledWith(
            'cobranza/stats/',
            expect.objectContaining({ params: { sede: 2 } }),
        );

        // BCV contextual con fecha real (sin KPI card de Tasa BCV)
        expect(screen.getByText(/Referencia BCV:/i)).toBeInTheDocument();
        expect(screen.getByText(/20 dic 2026/i)).toBeInTheDocument();

        // Sin anti-patrones heredados
        expect(screen.queryByText(/Lectura asistida/i)).not.toBeInTheDocument();
        expect(screen.queryByText(/Distribución por género/i)).not.toBeInTheDocument();
        expect(screen.queryByText(/Solicitar revisión humana/i)).not.toBeInTheDocument();
        expect(screen.queryByText(/Probar consulta alternativa/i)).not.toBeInTheDocument();
    });

    it('distingue cero real sin generar alertas falsas ni mensajes de datos insuficientes', async () => {
        const ZERO_STATS = {
            ...MODERN_STATS,
            pagos_hoy_count: 0,
            cobrado_hoy_usd: 0,
            cobrado_hoy_total_usd: 0,
            cobrado_hoy_ves: 0,
            cobrado_hoy_ves_puro: 0,
            cartera: {
                ...MODERN_STATS.cartera,
                por_vencer_5d_alumnos: 0,
                por_vencer_5d_usd: 0,
                mora_mayor_30d_alumnos: 0,
                mora_mayor_30d_usd: 0,
            },
            pendientes_operativos: {
                comprobantes_por_revisar: 0,
                comprobantes_monto_usd: 0,
                comprobantes_mas_antiguo_dias: 0,
                pagos_en_revision: 0,
            },
            top_grados_mora: [],
        };

        axiosInstance.get.mockImplementation((url) => {
            if (url === 'cobranza/stats/') return Promise.resolve({ data: ZERO_STATS });
            if (url === 'cobranza/dashboard/tendencia-recaudacion/') return Promise.resolve({ data: TENDENCIA_OK });
            return Promise.resolve({ data: {} });
        });

        renderDashboard();

        expect(await screen.findByText('Sin pagos hoy')).toBeInTheDocument();
        expect(screen.getByText('Sin pendientes hoy')).toBeInTheDocument();
        expect(screen.queryByText(/Datos insuficientes/i)).not.toBeInTheDocument();
    });

    it('conserva los datos visibles durante refreshing y ante error parcial en refresco', async () => {
        let statsCalls = 0;
        axiosInstance.get.mockImplementation((url) => {
            if (url === 'cobranza/stats/') {
                statsCalls += 1;
                if (statsCalls === 1) return Promise.resolve({ data: MODERN_STATS });
                return Promise.reject(new Error('Network error'));
            }
            if (url === 'cobranza/dashboard/tendencia-recaudacion/') return Promise.resolve({ data: TENDENCIA_OK });
            return Promise.resolve({ data: {} });
        });

        renderDashboard();

        expect(await screen.findByText('Recaudación del mes')).toBeInTheDocument();
        expect(screen.getByText(/180 de 225 cobrables \(excl\. becados\)/i)).toBeInTheDocument();

        fireEvent.click(screen.getByRole('button', { name: /Actualizar datos del panel/i }));

        // Mantiene datos previos y muestra banner discreto de aviso
        expect(await screen.findByText(/Mostrando los últimos datos disponibles/i)).toBeInTheDocument();
        expect(screen.getByText(/180 de 225 cobrables \(excl\. becados\)/i)).toBeInTheDocument();
        expect(screen.getByText('Recaudación del mes')).toBeInTheDocument();
    });

    it('degrada limpiamente con API vieja (sin campos nuevos y 404 en tendencia-recaudacion)', async () => {
        const LEGACY_STATS = {
            total_activos: 120,
            inactivos: 5,
            becados: 10,
            solventes: 88,
            morosos: 22,
            tasa_bcv: 50.0,
            cobrado_hoy_usd: 100,
            cobrado_hoy_ves: 5000,
            pagos_hoy_count: 2,
        };

        axiosInstance.get.mockImplementation((url) => {
            if (url === 'cobranza/stats/') return Promise.resolve({ data: LEGACY_STATS });
            if (url === 'cobranza/dashboard/tendencia-recaudacion/') {
                const err = new Error('Not Found');
                err.response = { status: 404 };
                return Promise.reject(err);
            }
            return Promise.resolve({ data: {} });
        });

        renderDashboard({ sedeActiva: null });

        expect(await screen.findByText('Recaudación del mes')).toBeInTheDocument();
        // Solvencia derivada: 88 / (88 + 22) = 80.0%
        expect(screen.getByText(/88 de 110 cobrables \(excl\. becados\)/i)).toBeInTheDocument();
        // Cartera vencida cae a conteo de morosos
        expect(screen.getByText('22 alumnos')).toBeInTheDocument();
        // BCV sin fecha real muestra 'Fecha sin confirmar'
        expect(screen.getByText(/Fecha sin confirmar/i)).toBeInTheDocument();
        // Sede nula muestra 'Todas las sedes'
        expect(screen.getByText(/Todas las sedes/i)).toBeInTheDocument();
        // Pendientes operativos muestra fallback neutral de API vieja
        expect(screen.getByText(/no está disponible en esta versión del servidor/i)).toBeInTheDocument();
        // Tendencia degrada a pestaña de Morosidad
        await waitFor(() => {
            expect(screen.getByRole('tab', { name: 'Morosidad' })).toHaveAttribute('aria-selected', 'true');
        });
    });

    it('respeta permisos por rol en CTA principal y enlaces de pendientes operativos', async () => {
        axiosInstance.get.mockImplementation((url) => {
            if (url === 'cobranza/stats/') return Promise.resolve({ data: MODERN_STATS });
            if (url === 'cobranza/dashboard/tendencia-recaudacion/') return Promise.resolve({ data: TENDENCIA_OK });
            return Promise.resolve({ data: {} });
        });

        renderDashboard({ rol: 'directivo_red' });

        expect(await screen.findByText('Recaudación del mes')).toBeInTheDocument();

        // directivo_red NO puede registrar pagos ni entrar a /morosos o /comprobantes/revision
        expect(screen.queryByRole('button', { name: /Registrar pago/i })).not.toBeInTheDocument();
        expect(screen.queryByRole('button', { name: /Ver morosos/i })).not.toBeInTheDocument();
        expect(screen.queryByRole('button', { name: /Comprobantes por revisar/i })).not.toBeInTheDocument();
        expect(screen.queryByRole('button', { name: /Mora mayor a 30 días/i })).not.toBeInTheDocument();
        expect(screen.queryByRole('button', { name: /5to Grado A/i })).not.toBeInTheDocument();

        // Pero sí puede ver el texto informativo y navegar a vencimientos (/cobranza/dashboard)
        expect(screen.getByText('Comprobantes por revisar')).toBeInTheDocument();
        expect(screen.getByRole('button', { name: /Vencimientos ≤ 5 días/i })).toBeInTheDocument();
    });
});
