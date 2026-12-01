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
