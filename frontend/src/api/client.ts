import createClient from "openapi-fetch";
import type { paths } from "./schema";
import { useAppStore } from "../store/useAppStore";

export interface NormalizedApiError {
  code: string;
  message: string;
  correlationId?: string;
}

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8100";

export function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

export function resolveActiveCsrfToken(): string | null {
  // Prefer live cookie first so multi-tab rotations and page refreshes stay in sync (F05).
  const cookieToken = readCookie("vieval_csrf");
  if (cookieToken) {
    if (useAppStore.getState().csrfToken !== cookieToken) {
      useAppStore.getState().setCsrfToken(cookieToken);
    }
    return cookieToken;
  }
  return useAppStore.getState().csrfToken;
}

export const apiClient = createClient<paths>({
  baseUrl: API_BASE_URL,
  credentials: "include",
});

apiClient.use({
  async onRequest({ request }) {
    const method = request.method.toUpperCase();
    if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
      const token = resolveActiveCsrfToken();
      if (token) {
        request.headers.set("X-CSRF-Token", token);
      }
    }
    return request;
  },
});

export function normalizeApiError(err: unknown): NormalizedApiError {
  if (err && typeof err === "object" && "error" in err) {
    const inner = (err as { error?: { code?: string; message?: string; correlation_id?: string } })
      .error;
    if (inner) {
      return {
        code: inner.code || "UNKNOWN_ERROR",
        message: inner.message || "Request failed.",
        correlationId: inner.correlation_id,
      };
    }
  }
  return { code: "NETWORK_OR_UNKNOWN_ERROR", message: "Unexpected API error." };
}

export async function bootstrapCsrfToken(): Promise<string> {
  const { data, error } = await apiClient.GET("/api/v1/auth/csrf");
  if (error || !data) {
    throw normalizeApiError(error);
  }
  useAppStore.getState().setCsrfToken(data.csrf_token);
  return data.csrf_token;
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? "GET").toUpperCase();
  const headers = new Headers(init?.headers ?? {});
  if (!headers.has("Content-Type") && init?.body && typeof init.body === "string") {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const token = resolveActiveCsrfToken();
    if (token) {
      headers.set("X-CSRF-Token", token);
    }
  }
  const resp = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    method,
    headers,
    credentials: "include",
  });
  const text = await resp.text();
  const parsed = text ? (JSON.parse(text) as unknown) : null;
  if (!resp.ok) {
    throw parsed ?? { error: { code: `HTTP_${resp.status}`, message: resp.statusText } };
  }
  return parsed as T;
}
