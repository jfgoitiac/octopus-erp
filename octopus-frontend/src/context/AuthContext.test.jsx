import { useContext } from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({
  contarPendientes: vi.fn(),
  purgarOffline: vi.fn(),
  purgarAsistencia: vi.fn(),
  tokenClear: vi.fn(),
}));

vi.mock('jwt-decode', () => ({
  jwtDecode: () => ({ username: 'coord1', rol: 'coordinador', exp: 4_102_444_800 }),
}));
vi.mock('axios', () => ({ default: { post: vi.fn() } }));
vi.mock('../api/apiClient', () => ({ default: { post: vi.fn() } }));
vi.mock('../api/tokenStore', () => ({
  tokenStore: { get: () => 'token-vigente', set: vi.fn(), clear: mocks.tokenClear },
}));
vi.mock('../portal-docente/utils/asistenciaLocal', () => ({
  purgarDatosAsistenciaLocal: mocks.purgarAsistencia,
}));
vi.mock('../utils/consejoOfflineStore', () => ({
  contarPendientesOfflineUsuario: mocks.contarPendientes,
  purgarDatosUsuarioOffline: mocks.purgarOffline,
}));

import { AuthProvider, AuthContext } from './AuthContext';

function Consumidor() {
  const { user, logout } = useContext(AuthContext);
  return (
    <div>
      <span>{user?.username || 'sin-sesion'}</span>
      <button type="button" onClick={logout}>Salir</button>
    </div>
  );
}

describe('AuthContext logout con outbox pendiente', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.purgarOffline.mockResolvedValue(true);
  });

  it('cancela el logout y conserva los datos si se rechaza la advertencia', async () => {
    mocks.contarPendientes.mockResolvedValue(2);
    vi.spyOn(window, 'confirm').mockReturnValue(false);
    render(<AuthProvider><Consumidor /></AuthProvider>);
    await screen.findByText('coord1');

    fireEvent.click(screen.getByRole('button', { name: 'Salir' }));

    await waitFor(() => expect(mocks.contarPendientes).toHaveBeenCalledWith('coord1'));
    expect(window.confirm).toHaveBeenCalled();
    expect(mocks.purgarOffline).not.toHaveBeenCalled();
    expect(mocks.tokenClear).not.toHaveBeenCalled();
    expect(screen.getByText('coord1')).toBeInTheDocument();
  });

  it('purga y cierra sesión tras confirmación explícita', async () => {
    mocks.contarPendientes.mockResolvedValue(1);
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    render(<AuthProvider><Consumidor /></AuthProvider>);
    await screen.findByText('coord1');

    fireEvent.click(screen.getByRole('button', { name: 'Salir' }));

    await screen.findByText('sin-sesion');
    expect(mocks.purgarOffline).toHaveBeenCalledWith('coord1');
    expect(mocks.purgarAsistencia).toHaveBeenCalled();
    expect(mocks.tokenClear).toHaveBeenCalled();
  });
});
