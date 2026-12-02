import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import NotificacionesModal from './NotificacionesModal';

const m = vi.hoisted(() => ({ debeCambiarPassword: false }));

vi.mock('../hooks/useWebPush', () => ({
  default: () => ({ supported: true, permission: 'default', loading: false, subscribe: vi.fn() }),
}));
vi.mock('../context/PortalAuthContext', () => ({
  usePortalAuth: () => ({ debeCambiarPassword: m.debeCambiarPassword }),
}));

describe('NotificacionesModal', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    localStorage.clear();
  });
  afterEach(() => vi.useRealTimers());

  it('aparece a los 10s cuando la cuenta ya está habilitada', () => {
    m.debeCambiarPassword = false;
    render(<NotificacionesModal />);
    act(() => { vi.advanceTimersByTime(10_000); });
    expect(screen.getByRole('button', { name: 'Activar Notificaciones' })).toBeInTheDocument();
  });

  it('no se ofrece mientras la contraseña temporal no se cambie (el backend respondería 401)', () => {
    m.debeCambiarPassword = true;
    render(<NotificacionesModal />);
    act(() => { vi.advanceTimersByTime(60_000); });
    expect(screen.queryByRole('button', { name: 'Activar Notificaciones' })).not.toBeInTheDocument();
  });
});
