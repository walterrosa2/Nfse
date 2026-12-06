import { useState } from "react";
import { useEmailPreview, useIssueEmails, useSendEmail } from "../api/hooks";
import { formatDateTime } from "../lib/format";
import { Loading, apiMessage, useToast } from "./ui";

/** E-mail de faturamento de uma NFS-e emitida: prévia, envio/reenvio manual e histórico. */
export function IssueEmailCard({ issueId }: { issueId: number }) {
  const history = useIssueEmails(issueId);
  const [showPreview, setShowPreview] = useState(false);
  const preview = useEmailPreview(issueId, showPreview);
  const send = useSendEmail();
  const toast = useToast();
  const sent = (history.data ?? []).some((e) => e.status === "ENVIADO");

  const onSend = () => {
    if (sent && !window.confirm("Este e-mail já foi enviado. Enviar novamente ao cliente?")) return;
    send.mutate(issueId, {
      onSuccess: (d) => toast(d.status === "ENVIADO" ? "ok" : "error",
        d.status === "ENVIADO" ? `E-mail enviado${d.redirected ? " (redirecionado - homologação)" : ""}.` : `Falha no envio: ${d.error}`),
      onError: (e) => toast("error", apiMessage(e)),
    });
  };

  return (
    <div className="card">
      <div className="card-head">
        <h2>E-mail de faturamento</h2>
        <div className="toolbar">
          <button className="btn btn-sm" onClick={() => setShowPreview((v) => !v)}>{showPreview ? "Ocultar prévia" : "Ver prévia"}</button>
          <button className="btn btn-sm btn-primary" onClick={onSend} disabled={send.isPending}>
            {send.isPending ? "Enviando…" : sent ? "Reenviar e-mail" : "Enviar e-mail"}
          </button>
        </div>
      </div>
      {showPreview && (
        <div className="card-pad" style={{ borderBottom: "1px solid var(--border)" }}>
          {preview.isLoading ? <Loading /> : preview.data && (
            <div className="stack" style={{ gap: 8 }}>
              {preview.data.redirected_to && <div className="alert alert-warn">Homologação: o envio irá para {preview.data.redirected_to}, não para o cliente.</div>}
              {!preview.data.enabled && <div className="alert alert-warn">Envio desativado (configure EMAIL_ENABLED e SMTP).</div>}
              <dl className="dl">
                <dt>Para</dt><dd>{preview.data.to.join(", ") || "—"}</dd>
                {preview.data.cc.length > 0 && (<><dt>Cc</dt><dd>{preview.data.cc.join(", ")}</dd></>)}
                <dt>Assunto</dt><dd>{preview.data.subject}</dd>
                <dt>Anexos</dt><dd>PDF da NFS-e + XML oficial</dd>
              </dl>
              <pre style={{ whiteSpace: "pre-wrap", fontFamily: "var(--font)", background: "var(--surface-2)", padding: 12, borderRadius: 8, margin: 0 }}>{preview.data.body}</pre>
            </div>
          )}
        </div>
      )}
      {history.isLoading ? <Loading /> : (history.data ?? []).length === 0 ? (
        <div className="card-pad subtle">Nenhum envio registrado.</div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Quando</th><th>Origem</th><th>Situação</th><th>Destinatários</th><th>PDF</th></tr></thead>
            <tbody>
              {history.data!.map((e) => (
                <tr key={e.id}>
                  <td className="mono">{formatDateTime(e.created_at)}</td>
                  <td>{e.trigger === "AUTOMATICO" ? "Automático" : "Manual"}</td>
                  <td>
                    <span className={`badge ${e.status === "ENVIADO" ? "b-ok" : "b-danger"}`}>{e.status === "ENVIADO" ? "Enviado" : "Falha"}</span>
                    {e.redirected && <span className="badge b-warn" style={{ marginLeft: 4 }}>homologação</span>}
                    {e.error && <div className="cell-sub" title={e.error}>{e.error.slice(0, 80)}</div>}
                  </td>
                  <td>{[...e.to_json, ...e.cc_json].join(", ")}</td>
                  <td>{e.pdf_source === "OFICIAL" ? "Oficial" : e.pdf_source === "LOCAL" ? "Gerado do XML" : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
