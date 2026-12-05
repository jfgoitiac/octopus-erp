import apiClient from './apiClient';

const conQuery = (ruta, filtros = {}) => {
  const params = new URLSearchParams();
  Object.entries(filtros || {}).forEach(([clave, valor]) => {
    if (valor !== undefined && valor !== null && valor !== '') {
      params.set(clave, valor);
    }
  });
  const query = params.toString();
  return `${ruta}${query ? `?${query}` : ''}`;
};

export const getConfiguracionBoletin = ({ sede, nivel = 'media_general' } = {}, signal) =>
  apiClient.get(
    conQuery('academico/boletines/configuracion/', { sede, nivel }),
    signal ? { signal } : undefined,
  );

export const updateConfiguracionBoletin = (payload) =>
  apiClient.patch('academico/boletines/configuracion/', payload);

export const getOrdenMateriasBoletin = ({ periodo_id, grado_id } = {}, signal) =>
  apiClient.get(
    conQuery('academico/boletines/orden-materias/', { periodo_id, grado_id }),
    signal ? { signal } : undefined,
  );

export const saveOrdenMateriasBoletin = (payload) =>
  apiClient.put('academico/boletines/orden-materias/', payload);

export const getProfesoresGuiaBoletin = ({ periodo_id, grado_id } = {}, signal) =>
  apiClient.get(
    conQuery('academico/boletines/profesores-guia/', { periodo_id, grado_id }),
    signal ? { signal } : undefined,
  );

export const saveProfesoresGuiaBoletin = (payload) =>
  apiClient.put('academico/boletines/profesores-guia/', payload);
