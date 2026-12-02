import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import PortalCambiarContrasena from './PortalCambiarContrasena';

const m = vi.hoisted(() => ({
  debeCambiarPassword: false,
  marcarContrasenaCambiada: vi.fn(),
  getEstadoPush: vi.fn(),
  actualizarTiposPush: vi.fn(),
  subscribe: vi.fn(),
  cambiarContrasena: vi.fn(),
}));

vi.mock('../context/PortalAuthContext', () => ({
  usePortalAuth: () => ({
    debeCambiarPassword: m.debeCambiarPassword,
    marcarContrasenaCambiada: m.marcarContrasenaCambiada,
  }),
}));

vi.mock('../api/notificaciones.service', () => ({
  getEstadoPush: (...a) => m.getEstadoPush(...a),
  actualizarTiposPush: (...a) => m.actualizarTiposPush(...a),
}));

vi.mock('../hooks/useWebPush', () => ({
  default: () => ({ supported: true, subscribe: m.subscribe }),
}));

vi.mock('../api/portal.service', () => ({
  cambiarContrasena: (...a) => m.cambiarContrasena(...a),
}));

vi.mock('react-toastify', () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

describe('PortalCambiarContrasena — notificaciones push', () => {
  beforeEach(() => {
    m.debeCambiarPassword = false;
    m.marcarContrasenaCambiada.mockReset();
    m.getEstadoPush.mockReset();
    m.actualizarTiposPush.mockReset();
    m.subscribe.mockReset();
    m.cambiarContrasena.mockReset();
  });

  it('deshabilita los toggles y no consulta el estado mientras falte cambiar la contraseña temporal', () => {
    m.debeCambiarPassword = true;
    render(
      <MemoryRouter>
        <PortalCambiarContrasena />
      </MemoryRouter>,
    );

    expect(screen.getByText(/Cambia tu contraseña temporal/i)).toBeInTheDocument();
    const switches = screen.getAllByRole('switch');
    expect(switches.length).toBeGreaterThan(0);
    switches.forEach((sw) => expect(sw).toBeDisabled());
    expect(m.getEstadoPush).not.toHaveBeenCalled();
  });

  it('cuando la contraseña ya fue cambiada, activar un switch suscribe con ese tipo', async () => {
    m.debeCambiarPassword = false;
    m.getEstadoPush.mockResolvedValue({ data: { activa: false, tipos_activos: [] } });
    m.subscribe.mockResolvedValue(true);

    render(
      <MemoryRouter>
        <PortalCambiarContrasena />
      </MemoryRouter>,
    );

    const sw = await screen.findByRole('switch', { name: 'Circulares y comunicados' });
    expect(sw).not.toBeDisabled();
    fireEvent.click(sw);

    await waitFor(() => {
      expect(m.subscribe).toHaveBeenCalledWith(['circular']);
    });
  });
});
