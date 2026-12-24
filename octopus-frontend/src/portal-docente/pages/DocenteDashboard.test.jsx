import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import DocenteDashboard from './DocenteDashboard';
import { AuthContext } from '../../context/AuthContext';

const mockGetMisMaterias = vi.fn();
const mockGetMensajes = vi.fn();
const mockGetIncidentes = vi.fn();
const mockGetMiHorario = vi.fn();
const mockGetLapsos = vi.fn();
const mockGetNotasGrado = vi.fn();
const mockGetAlertasRiesgo = vi.fn();
const mockGetRadarCierreLapso = vi.fn();

vi.mock('react-toastify', () => ({
  toast: { error: vi.fn(), success: vi.fn() },
}));

vi.mock('../api/academico.service', () => ({
  getMisMaterias: (...args) => mockGetMisMaterias(...args),
  getIncidentes: (...args) => mockGetIncidentes(...args),
  createIncidente: vi.fn(),
  getMiHorario: (...args) => mockGetMiHorario(...args),
  getLapsos: (...args) => mockGetLapsos(...args),
  getNotasGrado: (...args) => mockGetNotasGrado(...args),
  getAlertasRiesgo: (...args) => mockGetAlertasRiesgo(...args),
  getRadarCierreLapso: (...args) => mockGetRadarCierreLapso(...args),
}));

vi.mock('../api/comunicacion.service', () => ({
  getMensajes: (...args) => mockGetMensajes(...args),
}));

vi.mock('../hooks/useDocentePerfil', () => ({
  useDocentePerfil: () => ({ perfil: { foto: null } }),
}));

vi.mock('../components/widgets/WidgetCalendario', () => ({
  default: () => <div data-testid="widget-calendario">Calendario</div>,
}));

function renderDocente() {
  return render(
    <AuthContext.Provider value={{ user: { nombre: 'Prof. Carlos' } }}>
      <MemoryRouter>
        <DocenteDashboard />
      </MemoryRouter>
    </AuthContext.Provider>,
  );
}

describe('DocenteDashboard', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockGetMisMaterias.mockResolvedValue({
      data: [{ id: 1, nombre: 'Matemática', grado_seccion: '3° A', cantidad_alumnos: 25 }],
      headers: { 'x-calculado-en': '2026-10-20T15:00:00Z' },
    });
    mockGetMensajes.mockResolvedValue({
      data: [
        {
          id: 10,
          alumno_id: 7,
          alumno_nombre: 'Luis Gómez',
          cuerpo: 'Consulta de tarea',
          fecha: new Date().toISOString(),
          leido: false,
          es_propio: false,
        },
      ],
      headers: { 'x-calculado-en': '2026-10-20T15:05:00Z' },
    });
    mockGetIncidentes.mockResolvedValue({
      data: [],
      headers: { 'x-calculado-en': '2026-10-20T15:00:00Z' },
    });
    mockGetMiHorario.mockResolvedValue({
      data: [
        {
          id: 99,
          materia: { id: 1, nombre: 'Matemática' },
          dia_semana_label: 'Lunes',
          hora_inicio: '08:00:00',
          hora_fin: '09:30:00',
          aula: 'A-1',
        },
      ],
      headers: { 'x-calculado-en': '2026-10-20T15:00:00Z' },
    });
    mockGetLapsos.mockResolvedValue({ data: [{ id: 1, nombre: 'Lapso 1', activo: true }] });
    mockGetNotasGrado.mockResolvedValue({
      data: { calificaciones: [], progreso: { evaluados: 10, esperados: 25, porcentaje: 40 } },
    });
    mockGetAlertasRiesgo.mockResolvedValue({ data: [] });
    mockGetRadarCierreLapso.mockResolvedValue({
      data: { calculado_en: '2026-10-20T15:10:00Z', dias_para_cierre: 3, items_vencidos: [], materias_sin_plan: [] },
    });
  });

  afterEach(cleanup);

  it('aisla el fallo de un endpoint sin ocultar ni vaciar los demás widgets y permite reintentar', async () => {
    mockGetMisMaterias.mockRejectedValueOnce(new Error('Fallo de red'));

    renderDocente();

    await waitFor(() => {
      expect(screen.getByText(/No se pudieron cargar tus materias/i)).toBeTruthy();
    });

    // Otros widgets siguen visibles con sus datos reales
    expect(screen.getByText('Luis Gómez')).toBeTruthy();
    expect(screen.getAllByText('Matemática').length).toBeGreaterThan(0); // desde horario
    expect(screen.getByText(/Cierre en 3 días/i)).toBeTruthy();
    expect(screen.getByText(/Última sincronización:/i)).toBeTruthy();

    // Reintentar materias recupera el widget
    mockGetMisMaterias.mockResolvedValueOnce({
      data: [{ id: 1, nombre: 'Física', grado_seccion: '4° B', cantidad_alumnos: 20 }],
      headers: { 'x-calculado-en': '2026-10-20T15:15:00Z' },
    });

    const botonesReintentar = screen.getAllByRole('button', { name: /Reintentar/i });
    fireEvent.click(botonesReintentar[0]);

    await waitFor(() => {
      expect(screen.getAllByText('Física').length).toBeGreaterThan(0);
    });
  });

  it('muestra estado vacío limpio en incidentes sin afectar las demás secciones', async () => {
    renderDocente();

    await waitFor(() => {
      expect(screen.getByText(/No hay incidentes registrados/i)).toBeTruthy();
    });
    expect(screen.getByText('Luis Gómez')).toBeTruthy();
  });
});
