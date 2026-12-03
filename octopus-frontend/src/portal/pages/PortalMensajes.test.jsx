import { render, screen, cleanup, waitFor, fireEvent } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import PortalMensajes from './PortalMensajes';

const { alumno, docentesMock, enviarMock } = vi.hoisted(() => ({
  alumno: { id: 1, nombre: 'Luis', apellido: 'Gomez', grado_seccion: '5to Grado A' },
  docentesMock: [
    {
      docente_id: 42,
      nombre_completo: 'María López',
      materias: ['Matemáticas', 'Física'],
      foto: null,
      activo_en_seccion: true,
      tiene_conversacion: false,
      no_leidos: 0,
      ultimo_mensaje: null,
    },
  ],
  enviarMock: vi.fn().mockResolvedValue({
    data: {
      id: 99,
      alumno_id: 1,
      docente_id: 42,
      docente_nombre: 'María López',
      cuerpo: 'Hola profesora, consulta sobre la tarea',
      es_propio: true,
      leido: false,
      fecha: '2026-04-15T15:00:00Z',
    },
  }),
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
}));

vi.mock('../api/comunicacion.service', () => ({
  getDocentesAlumnoPortal: vi.fn().mockResolvedValue({ data: docentesMock }),
  getMensajesPortal: vi.fn().mockResolvedValue({ data: [] }),
  enviarMensajePortal: (...args) => enviarMock(...args),
  marcarMensajeLeidoPortal: vi.fn().mockResolvedValue({}),
}));

afterEach(() => {
  cleanup();
  enviarMock.mockClear();
});

describe('PortalMensajes iniciado por representante', () => {
  it('permite elegir un profesor sin conversación previa y enviar el primer mensaje', async () => {
    window.HTMLElement.prototype.scrollIntoView = vi.fn();
    render(<PortalMensajes />);

    await waitFor(() => {
      expect(screen.getByText('María López')).toBeTruthy();
    });
    expect(screen.getByText('Matemáticas · Física')).toBeTruthy();
    expect(screen.getByText('Toca para iniciar una conversación')).toBeTruthy();

    fireEvent.click(screen.getByText('María López'));

    const input = await screen.findByPlaceholderText('Escribe a María López...');
    fireEvent.change(input, { target: { value: 'Hola profesora, consulta sobre la tarea' } });
    fireEvent.click(screen.getByLabelText('Enviar mensaje'));

    await waitFor(() => {
      expect(enviarMock).toHaveBeenCalledWith({
        alumno_id: 1,
        docente_id: 42,
        cuerpo: 'Hola profesora, consulta sobre la tarea',
      });
    });
    expect(await screen.findByText('Hola profesora, consulta sobre la tarea')).toBeTruthy();
  });
});
