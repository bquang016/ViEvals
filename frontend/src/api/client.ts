import createClient from "openapi-fetch";
import type { paths } from "./schema";
import { useAppStore } from "../store/useAppStore";

export interface NormalizedApiError {
  code: string;
  message: string;
  correlationId?: string;
}

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8100";

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split("=")[1]) : null;
}

export const apiClient = createClient<paths>({
  baseUrl: API_BASE_URL,
  credentials: "include",
});

apiClient.use({
  async onRequest({ request }) {
    const method = request.method.toUpperCase();
    if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
      const token = useAppStore.getState().csrfToken || readCookie("vieval_csrf");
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
