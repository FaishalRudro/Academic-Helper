import axios, { type AxiosRequestConfig } from "axios";

// The JWT lives only in an httpOnly cookie (set by app/api/auth/login),
// never in JS state — the browser sends it automatically to this
// same-origin /api/backend proxy, which forwards it to the real backend.
// There is no client-side Authorization header to attach here.
export const api = axios.create({
  baseURL: "/api/backend",
  timeout: 300000
});

export async function apiRequest<T>(config: AxiosRequestConfig) {
  const response = await api.request<T>(config);

  return response.data;
}

export function getApiErrorMessage(error: unknown) {
  if (axios.isAxiosError(error)) {
    const payload = error.response?.data;
    
    if (typeof payload === "string") {
      return payload;
    }

    const detail = payload?.detail;
    const message = payload?.message;

    if (typeof detail === "string") {
      return detail;
    }

    if (Array.isArray(detail)) {
      return detail
        .map((item) => item?.msg || JSON.stringify(item))
        .filter(Boolean)
        .join(" ");
    }

    if (typeof message === "string") {
      return message;
    }

    if (typeof detail === "object" && detail !== null) {
      return JSON.stringify(detail);
    }

    return error.message;
  }

  if (error instanceof Error) {
    return error.message;
  }

  return "Unexpected error.";
}
