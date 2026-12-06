import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useIssuerId } from "../context/IssuerContext";
import { api } from "./client";
import type {
  AuditEvent,
  Client,
  ClientPayload,
  EmailDispatch,
  EmailPlaceholders,
  EmailPreview,
  GenerateResponse,
  ImportReport,
  IssueBatchResponse,
  IssueDetail,
  IssueItemResult,
  IssueListItem,
  Issuer,
  IssuerPayload,
  LoginResponse,
  MessageResponse,
  Municipality,
  PreIssue,
  PreIssueCreate,
  PreIssueUpdate,
  Recurrence,
  RecurrencePayload,
  ServiceModel,
  ServiceModelPayload,
  SystemInfo,
  User,
  ValidateResponse,
} from "../types/api";

const qs = (params: Record<string, string | number | undefined | null>) => {
  const s = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") s.set(k, String(v));
  });
  const out = s.toString();
  return out ? `?${out}` : "";
};

// ---------------------------------------------------------------- auth
export const useMe = () =>
  useQuery({ queryKey: ["me"], queryFn: () => api.get<User>("/api/auth/me"), retry: false, staleTime: 60_000 });

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { email: string; password: string }) => api.post<LoginResponse>("/api/auth/login", b),
    onSuccess: (r) => qc.setQueryData(["me"], r.user),
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post("/api/auth/logout"),
    onSuccess: () => {
      qc.clear();
      qc.setQueryData(["me"], null);
    },
  });
}

// ---------------------------------------------------------------- sistema / emitente
// As chaves de cache incluem o emitente: trocar de empresa nunca mostra dados da anterior.
export const useSystem = () => {
  const iid = useIssuerId();
  return useQuery({ queryKey: ["system", iid], queryFn: () => api.get<SystemInfo>("/api/system") });
};
export const useIssuer = () => {
  const iid = useIssuerId();
  return useQuery({ queryKey: ["issuer", iid], queryFn: () => api.get<Issuer>("/api/issuer") });
};

export function useUpdateIssuer() {
  const qc = useQueryClient();
  const iid = useIssuerId();
  return useMutation({
    mutationFn: (b: IssuerPayload) => api.put<Issuer>("/api/issuer", b),
    onSuccess: (d) => {
      qc.setQueryData(["issuer", iid], d);
      qc.invalidateQueries({ queryKey: ["issuers"] });
      qc.invalidateQueries({ queryKey: ["system"] });
      qc.invalidateQueries({ queryKey: ["pre-issues"] });
    },
  });
}

// ---------------------------------------------------------------- empresas emitentes
export const useIssuers = () =>
  useQuery({ queryKey: ["issuers"], queryFn: () => api.get<Issuer[]>("/api/issuers"), staleTime: 30_000 });

export function useCreateIssuer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: IssuerPayload) => api.post<Issuer>("/api/issuers", b),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["issuers"] }),
  });
}

export function useSetIssuerActive() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, active }: { id: number; active: boolean }) =>
      api.post<Issuer>(`/api/issuers/${id}/${active ? "activate" : "deactivate"}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["issuers"] }),
  });
}

export const useMunicipalities = (q: string, uf?: string) =>
  useQuery({
    queryKey: ["municipalities", q, uf],
    queryFn: () => api.get<Municipality[]>(`/api/municipalities${qs({ q, uf })}`),
    enabled: q.trim().length >= 2,
    staleTime: Infinity,
  });

export const useAuditEvents = (entityType?: string, entityId?: string | number) => {
  const iid = useIssuerId();
  return useQuery({
    queryKey: ["audit", iid, entityType, entityId],
    queryFn: () => api.get<AuditEvent[]>(`/api/audit-events${qs({ entity_type: entityType, entity_id: entityId })}`),
    enabled: !!entityId,
  });
};

// ---------------------------------------------------------------- clientes
export const useClients = (q = "", includeInactive = false) => {
  const iid = useIssuerId();
  return useQuery({
    queryKey: ["clients", iid, q, includeInactive],
    queryFn: () => api.get<Client[]>(`/api/clients${qs({ q, include_inactive: includeInactive ? "true" : "" })}`),
  });
};

export function useSaveClient() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id?: number; body: ClientPayload }) =>
      id ? api.put<Client>(`/api/clients/${id}`, body) : api.post<Client>("/api/clients", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["clients"] });
      qc.invalidateQueries({ queryKey: ["pre-issues"] });
      qc.invalidateQueries({ queryKey: ["recurrences"] });
    },
  });
}

export function useImportClients() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      return api.post<ImportReport>("/api/clients/import", fd);
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["clients"] }),
  });
}

// ---------------------------------------------------------------- modelos
export const useServiceModels = () => {
  const iid = useIssuerId();
  return useQuery({ queryKey: ["service-models", iid], queryFn: () => api.get<ServiceModel[]>("/api/service-models") });
};

export function useSaveServiceModel() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id?: number; body: ServiceModelPayload }) =>
      id ? api.put<ServiceModel>(`/api/service-models/${id}`, body) : api.post<ServiceModel>("/api/service-models", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["service-models"] }),
  });
}

// ---------------------------------------------------------------- recorrências
export const useRecurrences = () => {
  const iid = useIssuerId();
  return useQuery({ queryKey: ["recurrences", iid], queryFn: () => api.get<Recurrence[]>("/api/recurrences") });
};

export function useSaveRecurrence() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id?: number; body: RecurrencePayload }) =>
      id ? api.put<Recurrence>(`/api/recurrences/${id}`, body) : api.post<Recurrence>("/api/recurrences", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["recurrences"] }),
  });
}

// ---------------------------------------------------------------- pré-emissões
export const usePreIssues = (competence: string) => {
  const iid = useIssuerId();
  return useQuery({
    queryKey: ["pre-issues", iid, competence],
    queryFn: () => api.get<PreIssue[]>(`/api/pre-issues${qs({ competence })}`),
  });
};

function useInvalidatePreIssues() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["pre-issues"] });
    qc.invalidateQueries({ queryKey: ["issues"] });
  };
}

export function useGenerate() {
  const inv = useInvalidatePreIssues();
  return useMutation({
    mutationFn: (competence: string) => api.post<GenerateResponse>("/api/pre-issues/generate", { competence }),
    onSuccess: inv,
  });
}

export function useCreatePreIssue() {
  const inv = useInvalidatePreIssues();
  return useMutation({ mutationFn: (b: PreIssueCreate) => api.post<PreIssue>("/api/pre-issues", b), onSuccess: inv });
}

export function useUpdatePreIssue() {
  const inv = useInvalidatePreIssues();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: PreIssueUpdate }) => api.put<PreIssue>(`/api/pre-issues/${id}`, body),
    onSuccess: inv,
  });
}

export function useValidatePreIssue() {
  const inv = useInvalidatePreIssues();
  return useMutation({
    mutationFn: (id: number) => api.post<ValidateResponse>(`/api/pre-issues/${id}/validate`),
    onSuccess: inv,
  });
}

export function useDeletePreIssue() {
  const inv = useInvalidatePreIssues();
  return useMutation({ mutationFn: (id: number) => api.del<void>(`/api/pre-issues/${id}`), onSuccess: inv });
}

// ---------------------------------------------------------------- emissão
export function useIssue() {
  const inv = useInvalidatePreIssues();
  const iid = useIssuerId();
  return useMutation({
    // O corpo leva o emitente: o backend recusa o lote inteiro se algum item for de outra empresa.
    mutationFn: (ids: number[]) =>
      api.post<IssueBatchResponse>("/api/issues", { pre_issue_ids: ids, issuer_id: iid ?? undefined }),
    onSettled: inv,
  });
}

export function useReconcile() {
  const inv = useInvalidatePreIssues();
  return useMutation({
    mutationFn: (preIssueId: number) => api.post<IssueItemResult>(`/api/issues/reconcile/${preIssueId}`),
    onSettled: inv,
  });
}

export interface IssueFilters {
  competence?: string;
  client_id?: number | string;
  status?: string;
  nfse_number?: string;
  access_key?: string;
}

export const useIssues = (f: IssueFilters) => {
  const iid = useIssuerId();
  return useQuery({
    queryKey: ["issues", iid, f],
    queryFn: () => api.get<IssueListItem[]>(`/api/issues${qs({ ...f })}`),
  });
};

export const useIssueDetail = (id: number) => {
  const iid = useIssuerId();
  return useQuery({ queryKey: ["issues", iid, "detail", id], queryFn: () => api.get<IssueDetail>(`/api/issues/${id}`) });
};

// ---------------------------------------------------------------- e-mail de faturamento
export const useEmailPlaceholders = () =>
  useQuery({ queryKey: ["email", "placeholders"], queryFn: () => api.get<EmailPlaceholders>("/api/email/placeholders"), staleTime: Infinity });

export const useEmailPreview = (issueId: number, enabled = true) => {
  const iid = useIssuerId();
  return useQuery({ queryKey: ["email", iid, "preview", issueId], queryFn: () => api.get<EmailPreview>(`/api/issues/${issueId}/email/preview`), enabled });
};

export const useIssueEmails = (issueId: number) => {
  const iid = useIssuerId();
  return useQuery({ queryKey: ["email", iid, "history", issueId], queryFn: () => api.get<EmailDispatch[]>(`/api/issues/${issueId}/emails`) });
};

export function useSendEmail() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (issueId: number) => api.post<EmailDispatch>(`/api/issues/${issueId}/email`),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["email"] });
      qc.invalidateQueries({ queryKey: ["issues"] });
    },
  });
}

export const useEmailTest = () => useMutation({ mutationFn: () => api.post<MessageResponse>("/api/email/test") });
