import { useEffect, useState } from "react";
import { useEmailTest, useIssuer, useSystem, useUpdateIssuer } from "../api/hooks";
import { EmailTemplateEditor } from "../components/EmailTemplateEditor";
import { IssuerFields, normalizeIssuer } from "../components/IssuerFields";
import { IssuersCard } from "../components/IssuersCard";
import { ErrorAlert, Loading, apiMessage, useToast } from "../components/ui";
import { issuerShortName, useIssuerContext } from "../context/IssuerContext";
import { formatDateTime, formatTaxId } from "../lib/format";
import type { IssuerPayload } from "../types/api";

const MISSING: Record<string, string> = {
  total_tax_sn_percent: "Percentual aproximado de tributos do Simples (pTotTribSN)",
  tax_regime: "Regime de apuração do Simples",
  dps_series: "Série da DPS (1–49999)",
  ibge_code: "Código IBGE",
  cnpj: "CNPJ",
};

export function SettingsPage() {
  const issuer = useIssuer();
  const sys = useSystem();
  const save = useUpdateIssuer();
  const toast = useToast();
  const emailTest = useEmailTest();
  const ctx = useIssuerContext();
  const [f, setF] = useState<IssuerPayload | null>(null);
  useEffect(() => {
    if (issuer.data && !f) {
      const {
        id: _id, environment: _e, missing_fields: _m, updated_at: _u,
        is_default: _d, is_active: _a, certificate_configured: _c, has_issued: _h, email_auto_enabled,
        ...rest
      } = issuer.data;
      setF({ ...rest, email_auto_enabled });
    }
  }, [issuer.data, f]);

  if (issuer.isLoading || !f) return issuer.error ? <ErrorAlert error={issuer.error} /> : <Loading />;
  const patch = (p: Partial<IssuerPayload>) => setF({ ...f, ...p });
  const missing = issuer.data?.missing_fields ?? [];
  const cert = sys.data?.certificate;
  const current = issuer.data;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Configurações</h1>
          <p>
            {ctx.multi && current ? <>Empresa <strong>{issuerShortName(current)}</strong> · </> : null}
            Dados do emitente usados na DPS e situação da integração com a SEFIN Nacional.
          </p>
        </div>
      </div>
      <div className="stack">
        <div className="card card-pad">
          <h2 style={{ marginBottom: 12 }}>Integração</h2>
          <dl className="dl">
            <dt>Ambiente NFS-e</dt>
            <dd><span className={`env-pill env-${sys.data?.nfse_env}`}>{sys.data?.nfse_env === "producao" ? "Produção" : "Homologação"}</span> <span className="subtle">tpAmb={sys.data?.tp_amb} · definido no servidor (NFSE_ENV)</span></dd>
            <dt>Provedor</dt><dd>{sys.data?.nfse_provider === "sefin" ? "SEFIN Nacional (API oficial, mTLS)" : "Simulado (mock) — sem emissão real"}</dd>
            <dt>Leiaute / XSD</dt><dd>DPS {sys.data?.layout_version} · esquemas {sys.data?.xsd_version} · leiaute {sys.data?.dps_layout === "nt009" ? "NT 009 (novo)" : "NT 004 (atual)"} <span className="subtle">{sys.data?.dps_layout_auto ? "automático: acompanha a SEFIN" : "fixo no servidor (NFSE_DPS_LAYOUT)"}</span></dd>
            <dt>Certificado A1</dt>
            <dd>
              {!sys.data?.certificate_configured && <span className="badge b-warn">Não configurado</span>}
              {sys.data?.certificate_error && <span className="badge b-danger">{sys.data.certificate_error}</span>}
              {cert && (
                <>
                  <span className={`badge ${cert.expired ? "b-danger" : "b-ok"}`}>{cert.expired ? "Expirado" : "Válido"}</span>{" "}
                  <span className="subtle">até {formatDateTime(cert.not_valid_after)}</span>
                  <div className="subtle mono">{cert.subject}</div>
                </>
              )}
              {!sys.data?.certificate_configured && current && !current.is_default && (
                <div className="subtle">
                  Coloque <span className="mono">cert.pfx</span> e <span className="mono">password</span> em{" "}
                  <span className="mono">secrets/emitentes/{current.cnpj}/</span> e reinicie o sistema (veja o Manual do usuário).
                </div>
              )}
            </dd>
          </dl>
        </div>

        <div className="card card-pad">
          <div className="row" style={{ marginBottom: 12 }}>
            <h2>E-mail de faturamento</h2>
            <span className="spacer" />
            <button className="btn btn-sm" disabled={!sys.data?.email_enabled || emailTest.isPending}
              onClick={() => emailTest.mutate(undefined, { onSuccess: (r) => toast("ok", r.message), onError: (e) => toast("error", apiMessage(e)) })}>
              Enviar e-mail de teste
            </button>
          </div>
          <dl className="dl" style={{ marginBottom: 14 }}>
            <dt>Situação</dt>
            <dd>{sys.data?.email_enabled ? <span className="badge b-ok">Ativo</span> : <span className="badge b-warn">Desativado (EMAIL_ENABLED / SMTP_*)</span>}
              {" "}<span className="subtle">remetente {sys.data?.email_from ?? "—"}</span></dd>
            {sys.data?.email_redirect_to && (<><dt>Fora de produção</dt><dd><span className="badge b-warn">Todos os e-mails vão para {sys.data.email_redirect_to}</span></dd></>)}
            <dt>PDF anexado</dt><dd>{sys.data?.danfse_source === "local" ? "Gerado do XML oficial" : "DANFSe oficial (ADN); se indisponível, gerado do XML oficial"}</dd>
          </dl>
          <div className="form-grid" style={{ marginBottom: 14 }}>
            <div className="field span-6"><label htmlFor="efn">Nome do remetente</label>
              <input id="efn" value={f.email_from_name ?? ""} placeholder="padrão do sistema" onChange={(e) => patch({ email_from_name: e.target.value || null })} />
              <span className="hint">A conta de envio é única; muda o nome exibido. Em branco: usa o padrão do sistema.</span></div>
            <div className="field span-6"><label htmlFor="erp">E-mail de resposta</label>
              <input id="erp" type="email" value={f.email_reply_to ?? ""} placeholder="padrão do sistema" onChange={(e) => patch({ email_reply_to: e.target.value || null })} />
              <span className="hint">Para onde vai a resposta do cliente. Em branco: usa o padrão do sistema.</span></div>
            <div className="field span-12">
              <label className="check">
                <input type="checkbox" checked={!!f.email_auto_enabled} onChange={(e) => patch({ email_auto_enabled: e.target.checked })} />
                Enviar o e-mail automaticamente após cada emissão desta empresa
              </label>
              <span className="hint">Cada cliente ainda pode desligar o envio automático no seu cadastro. Salve com "Salvar emitente".</span></div>
          </div>
          <h3 style={{ marginBottom: 8 }}>Modelo padrão</h3>
          <p className="subtle" style={{ marginTop: 0 }}>Usado para os clientes sem modelo próprio (Clientes → Editar). Salve com "Salvar emitente".</p>
          <EmailTemplateEditor subject={f.email_subject_template} body={f.email_body_template} inheritLabel="modelo do sistema"
            onChange={(s, b) => setF({ ...f, email_subject_template: s, email_body_template: b })} />
        </div>

        <div className="card card-pad">
          <h2 style={{ marginBottom: 12 }}>Empresa emitente</h2>
          {current && <p className="subtle" style={{ marginTop: 0 }}>CNPJ {formatTaxId(current.cnpj)}</p>}
          {missing.length > 0 && (
            <div className="alert alert-warn" style={{ marginBottom: 14 }}>
              <strong>Pendências que bloqueiam a emissão:</strong>
              <ul>{missing.map((m) => <li key={m}>{MISSING[m] ?? m}</li>)}</ul>
            </div>
          )}
          <IssuerFields f={f} onChange={patch} lockIdentity={!!current?.has_issued} showDisplayName={ctx.multi} />
          <ErrorAlert error={save.error} />
          <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
            <button className="btn btn-primary" disabled={save.isPending}
              onClick={() => save.mutate(normalizeIssuer(f),
                { onSuccess: (d) => toast(d.missing_fields.length ? "info" : "ok", d.missing_fields.length ? "Salvo, com pendências." : "Emitente salvo e completo.") })}>
              Salvar emitente
            </button>
          </div>
        </div>

        <IssuersCard />
      </div>
    </>
  );
}
