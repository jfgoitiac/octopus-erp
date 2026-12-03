import { render, screen, cleanup } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import WidgetResumenFinanciero from './WidgetResumenFinanciero';

afterEach(cleanup);
const penalidad = { id: 91, tipo: 'recargo_convenio', alumno_id: 1, alumno_nombre: 'Ana Pérez',
  concepto: 'Penalidad del convenio #7, período 1', monto_usd: '5.00', fecha_programada: '2026-07-20' };

describe('penalidades en el resumen financiero', () => {
  it('muestra la penalidad una vez y no ofrece reportarla como mensualidad', () => {
    render(<WidgetResumenFinanciero resumen={{ penalidades_convenio: [penalidad] }} tieneDeuda onPagar={vi.fn()} />);
    expect(screen.getAllByText(penalidad.concepto)).toHaveLength(1);
    expect(screen.getByText(/Generada el 20 de jul 2026/)).toBeTruthy();
    expect(screen.getByText(/1 concepto\./)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Reportar pago' })).toBeNull();
  });
  it('filtra la imputación estable por alumno sin repetirla entre hermanos', () => {
    render(<WidgetResumenFinanciero resumen={{ penalidades_convenio: [penalidad] }} tieneDeuda={false} alumnoId={2} />);
    expect(screen.queryByText(penalidad.concepto)).toBeNull();
  });
  it('muestra el desglose de abono parcial y el saldo restante', () => {
    const mensualidadAbonada = {
      id: 50, alumno_id: 1, alumno_nombre: 'Ana Pérez',
      mes: 11, mes_nombre: 'Noviembre', anio: 2026,
      monto_usd: '35.00', monto_pagado: '15.00', saldo: '20.00', monto_total: '20.00',
      dias_mora: 3, fecha_vencimiento: '2026-11-05',
    };
    render(<WidgetResumenFinanciero resumen={{ mensualidades_vencidas: [mensualidadAbonada] }} tieneDeuda onPagar={vi.fn()} />);
    expect(screen.getByText(/Abonado: REF\. 15,00 de REF\. 35,00/)).toBeTruthy();
    expect(screen.getByText(/20,00/)).toBeTruthy();
  });
  it('muestra el total real pagado cuando el abono parcial incluyó mora', () => {
    const mensualidadConMoraPagada = {
      id: 51, alumno_id: 1, alumno_nombre: 'Ana Pérez',
      mes: 10, mes_nombre: 'Octubre', anio: 2026,
      monto_usd: '30.00', monto_pagado: '15.00', monto_recargo_pagado: '5.00',
      monto_total_pagado: '20.00', saldo: '15.00', monto_total: '15.00',
      dias_mora: 10, fecha_vencimiento: '2026-10-05',
    };
    render(<WidgetResumenFinanciero resumen={{ mensualidades_vencidas: [mensualidadConMoraPagada] }} tieneDeuda onPagar={vi.fn()} />);
    expect(screen.getByText(/Pagado: REF\. 20,00 \(REF\. 15,00 cuota \+ REF\. 5,00 mora\)/)).toBeTruthy();
  });
});
