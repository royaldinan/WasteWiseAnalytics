import axios, { type AxiosError } from "axios";
import type { ApiErrorBody } from "@/types/api";

const TOKEN_KEY = "wastewise.token";

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}

export const apiClient = axios.create({
  baseURL: "/api/v1",
  timeout: 30_000,
});

apiClient.interceptors.request.use((config) => {
  const token = getToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

let onUnauthorized: (() => void) | null = null;

export function registerUnauthorizedHandler(handler: () => void): void {
  onUnauthorized = handler;
}

apiClient.interceptors.response.use(
  (response) => response,
  (error: AxiosError<ApiErrorBody>) => {
    if (error.response?.status === 401) {
      clearToken();
      onUnauthorized?.();
    }
    return Promise.reject(error);
  },
);

/** Extracts a readable message from the backend's error shape (see main.py's
 * custom RequestValidationError / HTTPException handlers — both funnel into
 * either `detail` as a string, or `errors: [{field, message}]`). */
export function extractApiError(error: unknown): string {
  if (axios.isAxiosError<ApiErrorBody>(error)) {
    const body = error.response?.data;
    if (body?.errors?.length) {
      return body.errors.map((e) => `${e.field}: ${e.message}`).join("; ");
    }
    if (typeof body?.detail === "string") {
      return body.detail;
    }
    if (error.code === "ECONNABORTED") {
      return "Request timed out. The server may be busy — try again.";
    }
    if (!error.response) {
      return "Can't reach the server. Check your connection and try again.";
    }
    return `Request failed (${error.response.status}).`;
  }
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}
