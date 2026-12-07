import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { toast } from 'react-toastify';
import PlantillasRecordatorioCxc from './PlantillasRecordatorioCxc';
import {
  listarPlantillasWhatsAppCxc,
  obtenerVariablesWhatsAppCxc,
} from '../../api/notificaciones.service';

vi.mock('react-toastify', () => ({
  toast: { error: vi.fn(), success: vi.fn(), warning: vi.fn() },
}));

vi.mock('../../api/notificaciones.service', () => ({
  listarPlantillasWhatsAppCxc: vi.fn(),
  crearPlantillaWhatsAppCxc: vi.fn(),
  actualizarPlantillaWhatsAppCxc: vi.fn(),
  eliminarPlantillaWhatsAppCxc: vi.fn(),
  obtenerVariablesWhatsAppCxc: vi.fn(),
}));

const VARIABLES_BS = [
  { token: '{{titular.nombre}}', etiqueta: 'Nombre del titular', boton: '+ Nombre del titular' },
  { token: '{{deuda.productos}}', etiqueta: 'Productos pendientes en bolívares (Bs.)', boton: '+ Productos pendientes (Bs.)' },
  { token: '{{deuda.total_bs}}', etiqueta: 'Total pendiente en bolívares (Bs.)', boton: '+ Total pendiente (Bs.)' },
  { token: '{{deuda.cantina_bs}}', etiqueta: 'Deuda de cantina en bolívares (Bs.)', boton: '+ Deuda cantina (Bs.)' },
  { token: '{{deuda.libreria_bs}}', etiqueta: 'Deuda de librería en bolívares (Bs.)', boton: '+ Deuda librería (Bs.)' },
  { token: '{{deuda.detalle_bs}}', etiqueta: 'Detalle por área en bolívares (Bs.)', boton: '+ Detalle por área (Bs.)' },
];

describe('PlantillasRecordatorioCxc', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    obtenerVariablesWhatsAppCxc.mockResolvedValue({ data: VARIABLES_BS });
  });

  it('renderiza la aclaración histórica y los nuevos tokens en bolívares dentro del editor', async () => {
    const user = userEvent.setup();
    listarPlantillasWhatsAppCxc.mockResolvedValue({
      data: [
        {
          id: 1,
          nombre: 'Recordatorio amable de consumo',
          tipo: 'recordatorio',
          area_cxc: 'todas',
          predeterminada: true,
          activa: true,
          cuerpo: 'Hola {{titular.nombre}}.\n\n{{deuda.productos}}\n\n*Total pendiente: {{deuda.total_bs}}*',
        },
      ],
    });

    render(
      <MemoryRouter>
        <PlantillasRecordatorioCxc />
      </MemoryRouter>,
    );

    await waitFor(() => expect(screen.getByText('Recordatorio amable de consumo')).toBeInTheDocument());
    expect(
      screen.getByText(/Los precios corresponden al valor registrado cuando se realizó la compra/i),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Editar/i }));

    await waitFor(() => expect(obtenerVariablesWhatsAppCxc).toHaveBeenCalledTimes(1));
    expect(screen.getByRole('button', { name: '+ Productos pendientes (Bs.)' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '+ Total pendiente (Bs.)' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '+ Deuda cantina (Bs.)' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '+ Deuda librería (Bs.)' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '+ Detalle por área (Bs.)' })).toBeInTheDocument();
  });

  it('muestra toast de error si falla la carga de plantillas', async () => {
    listarPlantillasWhatsAppCxc.mockRejectedValue({
      response: { data: { error: 'Error al consultar plantillas.' } },
    });

    render(
      <MemoryRouter>
        <PlantillasRecordatorioCxc />
      </MemoryRouter>,
    );

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Error al consultar plantillas.'));
  });
});
