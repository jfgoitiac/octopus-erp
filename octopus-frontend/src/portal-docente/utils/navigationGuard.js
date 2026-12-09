export const solicitarNavegacionDocente = (event, destino) => {
  const permitido = window.dispatchEvent(new CustomEvent('octopus:docente-navigate', {
    cancelable: true,
    detail: destino,
  }));
  if (!permitido) event?.preventDefault?.();
  return permitido;
};
