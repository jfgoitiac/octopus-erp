import { render, screen, cleanup, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import PortalHistorialPagos from './PortalHistorialPagos';

const { alumno } = vi.hoisted(() => ({
  alumno: { id: 1, nombre: 'Luis', apellido: 'Gomez', grado_seccion: '5to Grado A' },
}));

vi.mock('../context/AlumnoActivoContext', () => ({
  useAlumnoActivo: () => ({
    alumnoActivo: alumno,
    setAlumnoActivo: vi.fn(),
    sincronizarConLista: vi.fn(),
  }),
}));

vi.mock('../api/portal.service', () => ({
  getDashboard: vi.fn().mockResolvedValue({ data: { alumnos: [alumno] } }),
  getHistorial: vi.fn().mockResolvedValue({
    data: {
      total: 1,
      page: 1,
      page_size: 10,
      total_pages: 1,
      results: [
        {
          id: 10,
          factura_id: 'REC-0010',
          fecha_pago: '2026-04-15T14:00:00Z',
          monto_usd: '35.00',
          monto_recargo_usd: '5.00',
          monto_capital_usd: '30.00',
          tiene_recargo: true,
          metodo_pago: 'pago_movil',
          metodos_pago: ['pago_movil', 'efectivo'],
          estatus: 'completado',
          concepto: 'Mensualidad',
        },
      ],
    },
  }),
  getReciboPago: vi.fn(),
}));

afterEach(cleanup);

describe('PortalHistorialPagos con mora', () => {
  it('muestra el monto real pagado con mora y los métodos combinados', async () => {
    render(<PortalHistorialPagos />);
    await waitFor(() => {
      expect(screen.getByText(/REF\. 35,00/)).toBeTruthy();
    });
    expect(screen.getByText(/Incluye REF\. 5,00 de recargo por mora/)).toBeTruthy();
    expect(screen.getByText(/Pago móvil \+ Efectivo \(USD\)/)).toBeTruthy();
  });
});
