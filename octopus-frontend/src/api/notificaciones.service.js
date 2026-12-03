import apiClient from './apiClient';

export const listarPlantillasWhatsApp = (signal) =>
    apiClient.get('notificaciones/plantillas-whatsapp/', signal ? { signal } : undefined);

export const crearPlantillaWhatsApp = (data) =>
    apiClient.post('notificaciones/plantillas-whatsapp/', data);

export const actualizarPlantillaWhatsApp = (id, data) =>
    apiClient.patch(`notificaciones/plantillas-whatsapp/${id}/`, data);

export const eliminarPlantillaWhatsApp = (id) =>
    apiClient.delete(`notificaciones/plantillas-whatsapp/${id}/`);

export const obtenerVariablesWhatsApp = (signal) =>
    apiClient.get('notificaciones/plantillas-whatsapp/variables/', signal ? { signal } : undefined);

export const previsualizarCobroWhatsApp = (data) =>
    apiClient.post('notificaciones/cobro-whatsapp/previsualizar/', data);

export const registrarEnvioManualCobroWhatsApp = (data) =>
    apiClient.post('notificaciones/cobro-whatsapp/registrar-envio-manual/', data);

export const listarLogsCobroWhatsApp = ({ page = 1, pageSize = 20 } = {}, signal) =>
    apiClient.get('notificaciones/logs/', {
        params: { canal: 'whatsapp', tipo: 'cobro_whatsapp', page, page_size: pageSize },
        ...(signal ? { signal } : {}),
    });

export const descargarAdjuntoWhatsApp = (id, signal) =>
    apiClient.get(`notificaciones/whatsapp/adjuntos/${id}/`, { responseType: 'blob', signal });

export const listarPlantillasWhatsAppCxc = (area, signal) =>
    apiClient.get('notificaciones/plantillas-whatsapp-cxc/', {
        params: area ? { area } : undefined, signal,
    });

export const crearPlantillaWhatsAppCxc = (data) =>
    apiClient.post('notificaciones/plantillas-whatsapp-cxc/', data);

export const actualizarPlantillaWhatsAppCxc = (id, data) =>
    apiClient.patch(`notificaciones/plantillas-whatsapp-cxc/${id}/`, data);

export const eliminarPlantillaWhatsAppCxc = (id) =>
    apiClient.delete(`notificaciones/plantillas-whatsapp-cxc/${id}/`);

export const obtenerVariablesWhatsAppCxc = (signal) =>
    apiClient.get('notificaciones/plantillas-whatsapp-cxc/variables/', { signal });

export const previsualizarCobroWhatsAppCxc = (data) =>
    apiClient.post('notificaciones/cobro-cxc-whatsapp/previsualizar/', data);

export const registrarEnvioManualCobroWhatsAppCxc = (data) =>
    apiClient.post('notificaciones/cobro-cxc-whatsapp/registrar-envio-manual/', data);
