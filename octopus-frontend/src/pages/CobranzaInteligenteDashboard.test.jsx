import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { AuthContext } from '../context/AuthContext';
import CobranzaInteligenteDashboard from './CobranzaInteligenteDashboard';

const m = vi.hoisted(() => ({
    resumen: vi.fn(),
    estado: vi.fn(),
    dashboard: vi.fn(),
    bandeja: vi.fn(),
    toastError: vi.fn(),
    toastSuccess: vi.fn(),
}));

vi.mock('../api/cobranza.service', () => ({
    getResumenPorConcepto: (...a) => m.resumen(...a),
    getEstadoPorConcepto: (...a) => m.estado(...a),
    exportarEstadoPorConceptoExcel: vi.fn(),
    getDashboardInteligente: (...a) => m.dashboard(...a),
    getBandejaInteligente: (...a) => m.bandeja(...a),
    accionCicloInteligente: vi.fn(),
    crearConvenioInteligente: vi.fn(),
    guardarLineaBaseInteligente: vi.fn(),
}));
vi.mock('../context/SedeContext', () => ({ useSede: () => ({ sedeActiva: null, sedes: [] }) }));
vi.mock('../components/GradoSelect', () => ({ default: () => <select aria-label="Filtrar por grado" /> }));
vi.mock('react-toastify', () => ({
    toast: {
        success: (...a) => m.toastSuccess(...a),
        error: (...a) => m.toastError(...a),
    },
}));

const linea = (mes, anio, etiqueta) => ({
    etiqueta, mes, anio, total: 4, pagados: 2, parciales: 1, pendientes: 1, porcentaje: 50, monto_pendiente_usd: '75.00',
});
const resumen = {
    total_filas: 4, pagados: 2, parciales: 1, pendientes: 1, monto_cobrado_usd: '125.00', monto_pendiente_usd: '75.00',
};
const fila = {
    nivel: 'alumno', alumno_id: 1, nombre: 'Ana Rojas', cedula_escolar: 'E1', grado_seccion: '1A',
    representante: { id: 9, nombre: 'Luis Rojas', cedula: 'V9', telefono: '0414' },
    monto_usd: '50.00', monto_pagado_usd: '0.00', saldo_usd: '50.00', estado: 'pendiente', fecha_pago: null, dias_atraso: 12,
};
const dashboard = {
    efectividad: { cobrado_al_vencimiento_pct: 80, mora_15_pct: 12, base_meses: 3 },
    comparacion_linea_base: { delta_cobrado_al_vencimiento_pp: 5, delta_mora_15_pp: -2 },
    distribucion_por_etapa: {
        vencida: { casos: 2, saldo_usd: '100.00' }, seguimiento: { casos: 1, saldo_usd: '30.00' },
        preventiva: { casos: 3, saldo_usd: '90.00' },
    },
    ventana_preventiva_dias: 30,
    bandeja: { casos_abiertos: 7, antiguedad_max_dias: 20, casos_mas_de_15_dias: 3 },
    pagos_por_conciliar: 2,
    envios_7_dias: { enviado: 11, pendiente: 4 },
    recuperado: { total_recuperado_usd: '300.00', atribuido_usd: '120.00', casos_atribuidos: 2, casos_totales: 5 },
};

const caso = {
    representante: { id: 9, nombre: 'Luis Rojas', cedula: 'V9', telefono: '0414' },
    puntaje: 64, razones: [{ texto: 'Mora de 40 días', puntos: 30 }], saldo_total_usd: '150.00', dias_mora_max: 40,
    ciclos: [1, 2], estados: ['critica'], responsable: null, gestion_humana: false,
    accion_sugerida: { codigo: 'ofrecer_convenio', texto: 'Ofrecer un convenio de pago' },
};

const montar = (rol) => render(
    <MemoryRouter>
        <AuthContext.Provider value={{ user: { rol } }}>
            <CobranzaInteligenteDashboard />
        </AuthContext.Provider>
    </MemoryRouter>,
);

describe('CobranzaInteligenteDashboard', () => {
    beforeEach(() => {
        Object.values(m).forEach(f => f.mockReset());
        m.resumen.mockResolvedValue({ data: { lineas: [linea(9, 2025, 'Septiembre 2025'), linea(10, 2025, 'Octubre 2025')], totales: {} } });
        m.estado.mockResolvedValue({ data: { count: 1, results: [fila], resumen } });
        m.dashboard.mockResolvedValue({ data: dashboard });
        m.bandeja.mockResolvedValue({ data: { count: 1, results: [caso] } });
    });

    it('muestra KPIs del mes, la tabla y los indicadores de gestión', async () => {
        montar('director');
        expect(await screen.findByText('$200,00', {}, { timeout: 5000 })).toBeInTheDocument();
        expect(screen.getByText('$125,00')).toBeInTheDocument();
        expect(screen.getByText('63% del total')).toBeInTheDocument();
        expect((await screen.findAllByText('Ana Rojas')).length).toBeGreaterThan(0);
        expect(screen.getAllByText('Con deuda · 12 d').length).toBeGreaterThan(0);
        expect(await screen.findByText('Casos por atender')).toBeInTheDocument();
        expect(screen.getByText('11')).toBeInTheDocument();
        expect(await screen.findByText('Casos críticos')).toBeInTheDocument();
        expect(screen.getByText('64 pts')).toBeInTheDocument();
        expect(m.estado).toHaveBeenCalledWith(expect.objectContaining({ concepto: 'mensualidad', mes: 10, anio: 2025 }), expect.anything());
    });

    it('la cartera usa las etapas reales del ciclo y separa lo que aún no vence', async () => {
        montar('director');
        expect(await screen.findByText('Cartera por etapa · 3 en mora · 3 por vencer en 30 días')).toBeInTheDocument();
        expect(screen.getByText('Seguimiento')).toBeInTheDocument();
        expect(screen.getByText('1 · $30')).toBeInTheDocument();
    });

    it('una mensualidad con saldo que aún no vence se muestra "Por vencer", no "Con deuda"', async () => {
        m.estado.mockResolvedValue({
            data: { count: 1, results: [{ ...fila, dias_atraso: null, vencida: false, fecha_vencimiento: '2026-11-05' }], resumen },
        });
        montar('cajero');
        expect((await screen.findAllByText('Por vencer')).length).toBeGreaterThan(0);
        expect(screen.queryByText(/^Con deuda ·/)).not.toBeInTheDocument();
        const botones = screen.getAllByRole('button', { name: 'WhatsApp a Luis Rojas' });
        expect(botones.every(boton => boton.disabled)).toBe(true);
        expect(botones[0]).toHaveAttribute('title', expect.stringContaining('Saldo por vencer'));
    });

    it('avisa cuando el motor de recordatorios (Celery Beat) no está corriendo', async () => {
        m.dashboard.mockResolvedValue({ data: { ...dashboard, motor: { activo: false, ultima_ejecucion: null } } });
        montar('director');
        expect(await screen.findByText('Los recordatorios automáticos no están saliendo')).toBeInTheDocument();
        expect(screen.getByText(/No se ha ejecutado nunca/)).toBeInTheDocument();
    });

    it('no muestra el aviso si el motor corrió recientemente', async () => {
        m.dashboard.mockResolvedValue({
            data: { ...dashboard, motor: { activo: true, ultima_ejecucion: '2026-10-28T12:05:00Z' } },
        });
        montar('director');
        expect(await screen.findByText('Gestión inteligente')).toBeInTheDocument();
        expect(screen.queryByText('Los recordatorios automáticos no están saliendo')).not.toBeInTheDocument();
    });

    it('no deja la aplicación en blanco si el dashboard llega parcialmente poblado', async () => {
        m.dashboard.mockResolvedValue({ data: { motor: { activo: false, ultima_ejecucion: 'fecha-invalida' } } });
        montar('director');
        expect(await screen.findByText('Gestión inteligente')).toBeInTheDocument();
        expect(screen.getByText('Los recordatorios automáticos no están saliendo')).toBeInTheDocument();
        expect(screen.getByText(/No se ha ejecutado nunca en este servidor/)).toBeInTheDocument();
        expect(screen.getByText('Casos por atender')).toBeInTheDocument();
    });

    it('no deja la aplicación en blanco si la bandeja omite results', async () => {
        m.bandeja.mockResolvedValue({ data: { count: 0 } });
        montar('director');
        expect(await screen.findByText('Nada requiere atención hoy.')).toBeInTheDocument();
        expect(screen.getByText('Cobranza')).toBeInTheDocument();
    });

    it('la acción sugerida de un caso crítico abre su modal', async () => {
        montar('cobranza');
        await userEvent.click(await screen.findByRole('button', { name: 'Ofrecer un convenio de pago' }));
        expect(await screen.findByText('Convenio · Luis Rojas')).toBeInTheDocument();
    });

    it('para cajero no pide los resultados de gestión (solo dirección)', async () => {
        montar('cajero');
        expect((await screen.findAllByText('Ana Rojas')).length).toBeGreaterThan(0);
        await waitFor(() => expect(m.estado).toHaveBeenCalled());
        expect(m.dashboard).not.toHaveBeenCalled();
        expect(screen.queryByText('Gestión inteligente')).not.toBeInTheDocument();
        expect(screen.queryByText('Recordatorios')).not.toBeInTheDocument();
    });

    it('distingue 0 pagos reales (0%) de datos insuficientes según denominador_disponible y casos_totales', async () => {
        m.dashboard.mockResolvedValueOnce({
            data: {
                ...dashboard,
                calculado_en: '2026-10-28T15:00:00Z',
                meta: { periodo: 'Últimos 3 meses', sede: 'Sede Norte', universo: 'Cartera mensualidades' },
                efectividad: {
                    cobrado_al_vencimiento_pct: 0,
                    mora_15_pct: 0,
                    base_meses: 3,
                    facturado_elegible_vencimiento_usd: 1500,
                    cobrado_al_vencimiento_usd: 0,
                    denominador_disponible: true,
                    denominadores_disponibles: { vencimiento: true, mora_7: true, mora_15: true, mora_30: true },
                },
                recuperado: { total_recuperado_usd: '0.00', atribuido_usd: '0.00', casos_atribuidos: 0, casos_totales: 4 },
            },
        });
        const { unmount } = montar('director');
        expect(await screen.findByText('Sobre $1.500 facturados en últimos 3 meses')).toBeInTheDocument();
        expect(screen.getAllByText('0%').length).toBe(2);
        expect(screen.getByText('$0')).toBeInTheDocument();
        expect(screen.queryByText('Sin base suficiente')).not.toBeInTheDocument();
        expect(screen.getByText('Sede Norte')).toBeInTheDocument();
        expect(screen.getByText('Cartera mensualidades')).toBeInTheDocument();

        unmount();

        // Ahora sin denominador disponible -> muestra "Sin base suficiente"
        m.dashboard.mockResolvedValueOnce({
            data: {
                ...dashboard,
                efectividad: {
                    cobrado_al_vencimiento_pct: null,
                    mora_15_pct: null,
                    base_meses: 3,
                    facturado_elegible_vencimiento_usd: 0,
                    cobrado_al_vencimiento_usd: 0,
                    denominador_disponible: false,
                    denominadores_disponibles: { vencimiento: false, mora_7: false, mora_15: false, mora_30: false },
                },
                recuperado: { total_recuperado_usd: '0.00', atribuido_usd: '0.00', casos_atribuidos: 0, casos_totales: 0 },
            },
        });
        montar('director');
        expect((await screen.findAllByText('Sin base suficiente')).length).toBe(3);
        expect(screen.getByText(/Cobertura parcial/i)).toBeInTheDocument();
    });

    it('renderiza los metadatos estructurados del backend sin provocar React error #31', async () => {
        m.dashboard.mockResolvedValueOnce({
            data: {
                ...dashboard,
                meta: {
                    periodo: {
                        tipo: 'mes', etiqueta: '2026-12', desde: '2026-12-01', hasta: '2026-12-22',
                        efectividad_ventana_meses: 3, efectividad_desde: '2026-09-01',
                    },
                    sede: { alcance: 'sede', id: 4, nombre: 'Sede Norte', sedes_incluidas: 1 },
                },
            },
        });
        montar('director');
        expect(await screen.findByText('2026-12')).toBeInTheDocument();
        expect(screen.getByText('Sede Norte')).toBeInTheDocument();
        expect(screen.getByText('Gestión inteligente')).toBeInTheDocument();
    });

    it('en una recarga fallida conserva los datos válidos, muestra aviso stale y notifica con toast.error', async () => {
        montar('director');
        expect(await screen.findByText('Gestión inteligente')).toBeInTheDocument();
        expect(screen.getByText('80%')).toBeInTheDocument();

        m.dashboard.mockRejectedValueOnce({
            response: { status: 500, data: { detail: 'Error al refrescar métricas' } },
        });
        await userEvent.click(screen.getByRole('button', { name: /Actualizar/i }));

        expect(await screen.findByText(/Datos de gestión inteligente posiblemente desactualizados/i)).toBeInTheDocument();
        expect(screen.getByText('80%')).toBeInTheDocument();
        expect(m.toastError).toHaveBeenCalledWith('Error al refrescar métricas');
    });

    it('muestra panel de error con Reintentar cuando falla la carga inicial de gestión inteligente', async () => {
        m.dashboard.mockRejectedValueOnce({
            response: { status: 500, data: { detail: 'Fallo en el servidor de analítica' } },
        });
        montar('director');

        expect(await screen.findByText('No se pudieron cargar los resultados de gestión inteligente')).toBeInTheDocument();
        expect(m.toastError).toHaveBeenCalledWith('Fallo en el servidor de analítica');

        m.dashboard.mockResolvedValueOnce({ data: dashboard });
        const botonesReintentar = screen.getAllByRole('button', { name: /Reintentar/i });
        await userEvent.click(botonesReintentar[0]);

        expect(await screen.findByText('Gestión inteligente')).toBeInTheDocument();
    });
});
