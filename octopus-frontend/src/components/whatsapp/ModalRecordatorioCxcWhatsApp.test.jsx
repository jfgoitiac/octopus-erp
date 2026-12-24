import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { toast } from 'react-toastify';
import ModalRecordatorioCxcWhatsApp from './ModalRecordatorioCxcWhatsApp';
import {
  listarPlantillasWhatsAppCxc,
  previsualizarCobroWhatsAppCxc,
} from '../../api/notificaciones.service';

vi.mock('react-toastify', () => ({
  toast: { error: vi.fn(), success: vi.fn(), warning: vi.fn() },
}));

vi.mock('../../api/notificaciones.service', () => ({
  listarPlantillasWhatsAppCxc: vi.fn(),
  previsualizarCobroWhatsAppCxc: vi.fn(),
  registrarEnvioManualCobroWhatsAppCxc: vi.fn(),
}));

const TITULAR = {
  id: 10,
  tipo: 'personal',
  nombre: 'José',
  apellido: 'García',
};

describe('ModalRecordatorioCxcWhatsApp', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listarPlantillasWhatsAppCxc.mockResolvedValue({
      data: [
        { id: 1, nombre: 'Recordatorio amable de consumo', activa: true, predeterminada: true },
      ],
    });
  });

  it('previsualiza el mensaje con productos, cantidades e importes exclusivamente en bolívares', async () => {
    const mensajeEsperado = (
      'Hola José García.\n\n'
      + 'Tienes los siguientes consumos pendientes:\n\n'
      + '*Librería*\n'
      + '• 2 × Cuaderno — Bs. 320,00\n'
      + '• 1 × Lápiz — Bs. 40,00\n\n'
      + '*Total pendiente: Bs. 360,00*'
    );
    previsualizarCobroWhatsAppCxc.mockResolvedValue({
      data: {
        mensaje: mensajeEsperado,
        telefono: '+584141234567',
        telefono_valido: true,
        monto_total_bs: '360.00',
        envio_reciente: false,
      },
    });

    render(
      <ModalRecordatorioCxcWhatsApp open onClose={vi.fn()} titular={TITULAR} area="libreria" />,
    );

    await waitFor(() => expect(previsualizarCobroWhatsAppCxc).toHaveBeenCalledTimes(1));
    const textarea = await screen.findByLabelText('Mensaje');
    expect(textarea.value).toBe(mensajeEsperado);
    expect(textarea.value).toContain('Bs. 320,00');
    expect(textarea.value).not.toMatch(/USD|\$|REF|tasa/i);
    expect(
      screen.getByText(/Los precios corresponden al valor registrado cuando se realizó la compra/i),
    ).toBeInTheDocument();
  });

  it('muestra toast y alerta controlada cuando la API devuelve error de monto histórico', async () => {
    const errorMsg = 'No se puede generar el recordatorio en bolívares porque existen consumos históricos sin tasa ni monto en bolívares registrados.';
    previsualizarCobroWhatsAppCxc.mockRejectedValue({
      response: { status: 422, data: { error: errorMsg, codigo: 'MONTO_HISTORICO_NO_DISPONIBLE' } },
    });

    render(
      <ModalRecordatorioCxcWhatsApp open onClose={vi.fn()} titular={TITULAR} area="libreria" />,
    );

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(errorMsg));
    expect(screen.getByRole('alert')).toHaveTextContent(errorMsg);
    expect(screen.getByRole('button', { name: /Abrir WhatsApp/i })).toBeDisabled();
  });
});
