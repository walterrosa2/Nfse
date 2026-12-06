// Espelho dos schemas Pydantic em backend/app/schemas/__init__.py.
// Valores monetários trafegam como string decimal ("3000.00") para não perder precisão.

export type Money = string;

export type PreIssueStatus =
  | "RASCUNHO"
  | "AGUARDANDO_REVISAO"
  | "VALIDADO"
  | "EMITINDO"
  | "EMITIDO"
  | "REJEITADO"
  | "CANCELADO";

export type IssueStatus = "EMITINDO" | "EMITIDO" | "REJEITADO" | "PENDENTE_CONCILIACAO" | "FALHA_TECNICA";

export interface ErrorItem {
  field: string | null;
  message: string;
  path?: string | null;
}

export interface ApiErrorBody {
  code: string;
  message: string;
  details: unknown;
}

export interface MessageResponse {
  message: string;
}

export interface User {
  id: number;
  email: string;
}

export interface LoginResponse {
  user: User;
  access_token: string;
  token_type: "bearer";
}

export interface SystemInfo {
  app_version: string;
  nfse_env: "homologacao" | "producao";
  nfse_provider: "mock" | "sefin";
  tp_amb: string;
  xsd_version: string;
  layout_version: string;
  dps_layout: "nt004" | "nt009";
  dps_layout_auto: boolean;
  certificate_configured: boolean;
  certificate: {
    subject: string;
    issuer: string;
    serial_number: string;
    not_valid_before: string;
    not_valid_after: string;
    expired: boolean;
  } | null;
  certificate_error: string | null;
  email_enabled: boolean;
  email_from: string | null;
  email_redirect_to: string | null;
  danfse_source: string;
  issuer_id: number | null;
}

export interface IssuerPayload {
  legal_name: string;
  cnpj: string;
  municipal_registration: string | null;
  city: string;
  uf: string;
  ibge_code: string;
  zip_code: string | null;
  address: string | null;
  email: string | null;
  phone: string | null;
  simples_option: "1" | "2" | "3";
  tax_regime: "1" | "2" | "3" | null;
  special_tax_regime: "0" | "1" | "2" | "3" | "4" | "5" | "6" | "9";
  total_tax_sn_percent: Money | null;
  /** pAliq para clientes que retêm o ISS (alíquota do ISS na faixa do Simples). */
  issqn_sn_rate_percent: Money | null;
  dps_series: string;
  email_subject_template: string | null;
  email_body_template: string | null;
  /** Rótulo curto do seletor de empresa. */
  display_name: string | null;
  /** Identidade do e-mail de faturamento (a conta SMTP é única). Nulo = usa o remetente/resposta globais. */
  email_from_name: string | null;
  email_reply_to: string | null;
  /** Envio automático após a emissão (empresa nova nasce desligado). Ausente no PUT = não altera. */
  email_auto_enabled?: boolean | null;
}

export interface Issuer extends IssuerPayload {
  id: number;
  environment: string;
  missing_fields: string[];
  updated_at: string;
  is_default: boolean;
  is_active: boolean;
  email_auto_enabled: boolean;
  certificate_configured: boolean;
  /** Já houve emissão: CNPJ e município ficam bloqueados. */
  has_issued: boolean;
}

export interface ClientPayload {
  legal_name: string;
  tax_id: string;
  street: string | null;
  number: string | null;
  complement: string | null;
  district: string | null;
  city: string | null;
  uf: string | null;
  ibge_code: string | null;
  zip_code: string | null;
  primary_email: string | null;
  extra_emails: string[];
  contact_name: string | null;
  notes: string | null;
  is_active?: boolean;
  email_auto_send: boolean;
  email_to: string[];
  email_cc: string[];
  email_subject_template: string | null;
  email_body_template: string | null;
  /** O tomador retém o ISS (tpRetISSQN=2). */
  issqn_withheld: boolean;
}

export interface Client extends Omit<ClientPayload, "is_active"> {
  id: number;
  tax_id_type: "CNPJ" | "CPF";
  address_raw: string | null;
  registration_status: "COMPLETO" | "INCOMPLETO";
  missing_fields: string[];
  is_active: boolean;
  updated_at: string;
}

export interface ImportReport {
  created: number;
  updated: number;
  merged_emails: number;
  incomplete: string[];
  errors: string[];
}

export interface Municipality {
  codigo_ibge: string;
  municipio: string;
  uf: string;
}

export interface ServiceModelPayload {
  name: string;
  national_tax_code: string;
  nbs_code: string | null;
  municipal_tax_code: string | null;
  default_description: string;
  issqn_tax_type: "1" | "2" | "3" | "4";
  issqn_withholding_type: "1" | "2" | "3";
  incidence_city_ibge: string | null;
  is_active: boolean;
}

export interface ServiceModel extends ServiceModelPayload {
  id: number;
  updated_at: string;
}

export interface RecurrencePayload {
  client_id: number;
  service_model_id: number;
  default_amount: Money;
  description_override: string | null;
  suggested_issue_day: number | null;
  start_date: string;
  end_date: string | null;
  is_active: boolean;
}

export interface Recurrence extends RecurrencePayload {
  id: number;
  client_name: string;
  service_model_name: string;
  frequency: "MENSAL";
  effective_description: string;
}

export interface IssueSummary {
  id: number;
  status: IssueStatus;
  dps_series: string;
  dps_number: number;
  dps_id: string;
  nfse_number: string | null;
  access_key: string | null;
  issued_at: string | null;
  rejection_code: string | null;
  rejection_message: string | null;
  last_error: string | null;
  attempts: number;
}

export interface PreIssue {
  id: number;
  issuer_id: number;
  recurrence_id: number | null;
  client_id: number;
  client_name: string;
  client_tax_id: string;
  client_status: "COMPLETO" | "INCOMPLETO";
  service_model_id: number;
  service_model_name: string;
  competence_month: string;
  competence_date: string;
  amount: Money;
  description: string;
  source: "RECORRENCIA" | "MANUAL";
  status: PreIssueStatus;
  validation_errors: ErrorItem[];
  issue: IssueSummary | null;
  /** Projeção com o cadastro atual; após a emissão valem os valores do XML da NFS-e. */
  issqn_withheld: boolean;
  issqn_rate: Money | null;
  issqn_amount: Money | null;
  net_amount: Money;
  created_at: string;
  updated_at: string;
}

export interface PreIssueCreate {
  client_id: number;
  service_model_id: number;
  competence: string;
  amount: Money;
  description: string | null;
  competence_date: string | null;
}

export interface PreIssueUpdate {
  amount?: Money;
  description?: string;
  competence_date?: string;
}

export interface GenerateResponse {
  competence: string;
  created: number;
  skipped_existing: number;
  skipped_inactive: number;
  total_suggested: Money;
  items: PreIssue[];
}

export interface ValidateResponse {
  pre_issue: PreIssue;
  valid: boolean;
  errors: ErrorItem[];
}

export interface IssueItemResult {
  pre_issue_id: number;
  ok: boolean;
  status: string;
  message: string;
  access_key: string | null;
  nfse_number: string | null;
  errors: Array<Record<string, unknown>>;
}

export interface IssueBatchResponse {
  results: IssueItemResult[];
  succeeded: number;
  failed: number;
}

export interface IssueListItem {
  id: number;
  issuer_id: number;
  issuer_name: string;
  pre_issue_id: number;
  competence_month: string;
  client_id: number;
  client_name: string;
  client_tax_id: string;
  amount: Money;
  status: IssueStatus;
  dps_series: string;
  dps_number: number;
  nfse_number: string | null;
  access_key: string | null;
  issued_at: string | null;
  environment: string;
  rejection_code: string | null;
  attempts: number;
  updated_at: string;
  email_status: "ENVIADO" | "FALHA" | null;
}

export interface IssueDetail extends IssueListItem {
  description: string;
  competence_date: string;
  dps_id: string;
  rejection_message: string | null;
  rejection_details: Array<{ code?: string; description?: string; complement?: string | null }>;
  last_error: string | null;
  xsd_version: string | null;
  has_dps_xml: boolean;
  has_nfse_xml: boolean;
  pre_issue_status: PreIssueStatus;
  created_at: string;
}

export interface AuditEvent {
  id: number;
  actor: string;
  correlation_id: string;
  event_type: string;
  entity_type: string | null;
  entity_id: string | null;
  result: string;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface EmailPreview {
  to: string[];
  cc: string[];
  subject: string;
  body: string;
  redirected_to: string | null;
  enabled: boolean;
}

export interface EmailDispatch {
  id: number;
  trigger: "AUTOMATICO" | "MANUAL";
  status: "ENVIADO" | "FALHA";
  to_json: string[];
  cc_json: string[];
  redirected: boolean;
  subject: string;
  pdf_source: "OFICIAL" | "LOCAL" | null;
  error: string | null;
  created_at: string;
}

export interface EmailPlaceholders {
  placeholders: Record<string, string>;
  default_subject: string;
  default_body: string;
}
