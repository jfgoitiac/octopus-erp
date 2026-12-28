import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import RevisionComprobantes from './RevisionComprobantes';

vi.mock('../api/apiClient', () => {
  const get = vi.fn(() => Promise.resolve({
    data: {
      conteos: { pendiente: 2, aprobado: 5, rechazado: 1 },
      filtros_activos: false,
      results: [
        {
          id: 101,
          estatus: 'pendiente',
          fecha_subida: '2026-12-20T14:00:00Z',
          alumno: '2 estudiantes',
          alumno_ids: [1, 2],
          grado: null,
          representante: 'María González',
          representante_cedula: 'V12345678',
          mensualidad: '2 períodos',
          mensualidades: [
            { id: 10, mes_nombre: 'Noviembre', anio: 2026, alumno: 'Pedro González', monto_usd: '35.00' },
            { id: 11, mes_nombre: 'Noviembre', anio: 2026, alumno: 'Ana González', monto_usd: '35.00' },
          ],
          monto_usd: '70.00',
          referencia_bancaria: '445566',
          banco_receptor_nombre: 'Banesco',
        },
      ],
    },
  }));
  return { default: { get }, API_BASE: 'http://test' };
});

describe('RevisionComprobantes', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('muestra encabezado, conteos por estado, pago familiar sin "Sin grado" y acción accesible', async () => {
    render(
      <MemoryRouter>
        <RevisionComprobantes />
      </MemoryRouter>
    );

    expect(screen.getByRole('heading', { name: 'Revisión de pagos' })).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('Pedro, Ana')).toBeInTheDocument();
    });

    expect(screen.queryByText('2 estudiantes')).not.toBeInTheDocument();
    expect(screen.queryByText('Sin grado')).not.toBeInTheDocument();
    expect(screen.getByText('Pedro González, Ana González')).toBeInTheDocument();
    expect(screen.getByText('2')).toBeInTheDocument();
    expect(screen.getByText('5')).toBeInTheDocument();
    expect(screen.getByText('1')).toBeInTheDocument();
    expect(screen.getByText('Ref. 445566')).toBeInTheDocument();
    expect(screen.getByText('Banesco')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Revisar comprobante/i })).toBeInTheDocument();
    expect(screen.getByText(/Ordenados del más antiguo al más reciente/i)).toBeInTheDocument();
  });
});
