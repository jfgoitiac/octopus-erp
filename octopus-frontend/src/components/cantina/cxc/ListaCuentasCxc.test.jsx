import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import ListaCuentasCxc from './ListaCuentasCxc';

const cuenta = {
  tipo: 'representante', id: 7, cedula: 'V123', nombre: 'Rosa', apellido: 'Peña',
  telefono: '04141234567', saldo_usd: '19.50', dias_deuda_mas_antigua: 30,
  alumnos: [{ nombre: 'Andrea', apellido: 'Gauna' }],
};

describe('ListaCuentasCxc recordatorios', () => {
  it('abre el recordatorio de WhatsApp para una cuenta con teléfono', () => {
    const onRecordatorio = vi.fn();
    render(
      <ListaCuentasCxc
        cuentas={[cuenta]}
        cargando={false}
        tasa={100}
        onVer={vi.fn()}
        onRecordatorio={onRecordatorio}
      />,
    );
    fireEvent.click(screen.getAllByRole('button', { name: 'WhatsApp a Rosa Peña' })[0]);
    expect(onRecordatorio).toHaveBeenCalledWith(cuenta);
  });

  it('deshabilita WhatsApp y explica cuando falta teléfono', () => {
    render(
      <ListaCuentasCxc
        cuentas={[{ ...cuenta, telefono: '' }]}
        cargando={false}
        tasa={100}
        onVer={vi.fn()}
        onRecordatorio={vi.fn()}
      />,
    );
    const botones = screen.getAllByRole('button', { name: 'Sin teléfono para Rosa Peña' });
    expect(botones[0]).toBeDisabled();
    expect(botones[0]).toHaveAttribute('title', 'El titular no tiene teléfono registrado');
  });
});
