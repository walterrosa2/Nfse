import { getIssuerId } from "../lib/issuer";
import type { ApiErrorBody } from "../types/api";

// Sem URL hardcoded: vazio = mesma origem (proxy do Vite / Nginx).
const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: unknown = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function messageFor(status: number, body: Partial<ApiErrorBody> | null): string {
  if (body?.message) return body.message;
  if (status === 401) return "Sessão expirada. Entre novamente.";
  if (status === 422) return "Dados inválidos.";
  if (status >= 500) return "Erro no servidor. Tente novamente em instantes.";
  return `Falha na requisição (HTTP ${status}).`;
}

export async function request<T>(method: string, path: string, body?: unknown, init?: RequestInit): Promise<T> {
  const isForm = body instanceof FormData;
  let res: Response;
  const headers: Record<string, string> = {};
  if (!(body === undefined || isForm)) headers["Content-Type"] = "application/json";
  const issuerId = getIssuerId(); // empresa emitente da aba (multi-emitente)
  if (issuerId !== null) headers["X-Issuer-Id"] = String(issuerId);
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      credentials: "include",
      headers,
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
      ...init,
    });
  } catch {
    throw new ApiError(0, "NETWORK", "Não foi possível conectar ao servidor.");
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!res.ok) {
    const b = data as Partial<ApiErrorBody> | null;
    const err = new ApiError(res.status, b?.code ?? `HTTP_${res.status}`, messageFor(res.status, b), b?.details);
    if (res.status === 401) window.dispatchEvent(new CustomEvent("nfse:unauthorized"));
    throw err;
  }
  return data as T;
}

export const api = {
  get: <T>(p: string) => request<T>("GET", p),
  post: <T>(p: string, b?: unknown) => request<T>("POST", p, b),
  put: <T>(p: string, b?: unknown) => request<T>("PUT", p, b),
  del: <T>(p: string) => request<T>("DELETE", p),
};

// Links de download não enviam cabeçalhos: o emitente da nota vai na query (?issuer_id=).
const issuerQuery = (issuerId?: number) => (issuerId ? `?issuer_id=${issuerId}` : "");

export function xmlUrl(issueId: number, kind: "dps" | "nfse", issuerId?: number): string {
  return `${BASE}/api/issues/${issueId}/xml/${kind}${issuerQuery(issuerId)}`;
}

/** Lista de mensagens de detalhe (422 do FastAPI) para exibição. */
export function errorDetails(err: unknown): string[] {
  if (!(err instanceof ApiError) || !Array.isArray(err.details)) return [];
  return (err.details as Array<{ field?: string; message?: string }>).map((d) =>
    d.field ? `${d.field}: ${d.message}` : String(d.message),
  );
}

export function pdfUrl(issueId: number, issuerId?: number): string {
  return `${BASE}/api/issues/${issueId}/pdf${issuerQuery(issuerId)}`;
}
