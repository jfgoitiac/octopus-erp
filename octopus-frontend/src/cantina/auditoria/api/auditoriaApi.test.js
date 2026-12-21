import { describe, it, expect } from 'vitest';
import { resolverModoMock, ES_MODO_MOCK } from './auditoriaApi';

describe('auditoriaApi — guarda de modo mock', () => {
  it('lanza error en producción cuando VITE_AUDITORIA_MOCK es "true"', () => {
    expect(() =>
      resolverModoMock({
        DEV: false,
        PROD: true,
        VITE_AUDITORIA_MOCK: 'true',
      })
    ).toThrow(/PROHIBIDO/);
  });

  it('lanza error (fail-closed) cuando DEV es false y VITE_AUDITORIA_MOCK es "true"', () => {
    expect(() =>
      resolverModoMock({
        DEV: false,
        PROD: false,
        VITE_AUDITORIA_MOCK: 'true',
      })
    ).toThrow(/PROHIBIDO/);
  });

  it('retorna false en producción cuando el mock está apagado', () => {
    expect(
      resolverModoMock({
        DEV: false,
        PROD: true,
        VITE_AUDITORIA_MOCK: 'false',
      })
    ).toBe(false);

    expect(
      resolverModoMock({
        DEV: false,
        PROD: true,
      })
    ).toBe(false);
  });

  it('retorna true en desarrollo cuando VITE_AUDITORIA_MOCK es "true"', () => {
    expect(
      resolverModoMock({
        DEV: true,
        PROD: false,
        VITE_AUDITORIA_MOCK: 'true',
      })
    ).toBe(true);
  });

  it('retorna false en desarrollo cuando el mock está apagado', () => {
    expect(
      resolverModoMock({
        DEV: true,
        PROD: false,
        VITE_AUDITORIA_MOCK: 'false',
      })
    ).toBe(false);
  });

  it('exporta ES_MODO_MOCK como booleano', () => {
    expect(typeof ES_MODO_MOCK).toBe('boolean');
  });
});
