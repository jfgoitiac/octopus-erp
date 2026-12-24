import axiosInstance from "./apiClient";

export const getDashboardStats = async (signal) => {
    const response = await axiosInstance.get('cobranza/stats/', { signal });
    return response.data;
};

export const getDashboardRecargos = async (params = {}, signal) => {
    const response = await axiosInstance.get('cobranza/dashboard/recargos/', { params, signal });
    return response.data;
};

export const getDashboardMorosidad = async (params = {}, signal) => {
    const response = await axiosInstance.get('cobranza/dashboard/morosidad/', { params, signal });
    return response.data;
};

export const registrarFeedbackDashboard = async ({ dashboard, tipo, contexto = {}, sede } = {}) => {
    const payload = { dashboard, tipo, contexto };
    if (sede !== undefined && sede !== null && sede !== '') {
        payload.sede = sede;
    }
    const response = await axiosInstance.post('dashboard-auditoria/feedback/', payload);
    return response.data;
};
