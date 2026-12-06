import { Link, useParams } from "react-router-dom";
import { ApiError, pdfUrl, xmlUrl } from "../api/client";
import { IssueEmailCard } from "../components/IssueEmailCard";
import { useAuditEvents, useIssueDetail, useReconcile } from "../api/hooks";
import { ErrorAlert, IssueBadge, Loading, PreIssueBadge, apiMessage, useToast } from "../components/ui";
import { useIssuerContext } from "../context/IssuerContext";
import { formatAccessKey, formatCompetence, formatDate, formatDateTime, formatMoney, formatTaxId } from "../lib/format";

export function IssueDetailPage() {
  const id = Number(useParams().id);
  const q = useIssueDetail(id);
  const audit = useAuditEvents("pre_issue", q.data?.pre_issue_id);
  const reconcile = useReconcile();
  const toast = useToast();
  const { multi } = useIssuerContext();
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) {
    const otherCompany = multi && q.error instanceof ApiError && q.error.status === 404;
    return (
      <>
        <Link to="/historico" className="subtle">← Histórico</Link>
        <ErrorAlert error={q.error ?? new Error("Emissão não encontrada.")} />
        {otherCompany && (
          <p className="subtle">Esta emissão pode pertencer a outra empresa: troque a empresa no menu ou volte ao histórico.</p>
        )}
      </>
    );
  }
  const d = q.data;
  const pending = d.status === "PENDENTE_CONCILIACAO" || d.status === "EMITINDO";

  return (
    <>
      <div className="page-head">
        <div>
          <Link to="/historico" className="subtle">← Histórico</Link>
          <h1 style={{ marginTop: 6 }}>{d.nfse_number ? `NFS-e nº ${d.nfse_number}` : `DPS ${d.dps_series}/${d.dps_number}`}</h1>
          <p>{d.client_name} · {formatCompetence(d.competence_month)}</p>
        </div>
        <div className="toolbar">
          {pending && (
            <button className="btn btn-primary" disabled={reconcile.isPending}
              onClick={() => reconcile.mutate(d.pre_issue_id, { onSuccess: (r) => { toast(r.ok ? "ok" : "error", r.message); q.refetch(); }, onError: (e) => toast("error", apiMessage(e)) })}>
              Conciliar com a SEFIN
            </button>
          )}
          {d.has_dps_xml && <a className="btn" href={xmlUrl(d.id, "dps", d.issuer_id)}>XML da DPS</a>}
          {d.has_nfse_xml && <a className="btn" href={xmlUrl(d.id, "nfse", d.issuer_id)}>XML da NFS-e</a>}
          {d.status === "EMITIDO" && d.has_nfse_xml && <a className="btn btn-primary" href={pdfUrl(d.id, d.issuer_id)} target="_blank" rel="noreferrer">PDF da NFS-e</a>}
        </div>
      </div>

      {pending && (
        <div className="alert alert-warn" style={{ marginBottom: 14 }}>
          O resultado do envio é incerto (timeout, indisponibilidade ou duplicidade). Por segurança, nenhum reenvio é
          feito automaticamente: use <strong>Conciliar com a SEFIN</strong> para consultar a DPS antes de qualquer nova tentativa.
        </div>
      )}
      {d.rejection_message && (
        <div className="alert alert-danger" style={{ marginBottom: 14 }}>
          <strong>Rejeição {d.rejection_code}</strong>
          <ul>{(d.rejection_details.length ? d.rejection_details : [{ code: d.rejection_code ?? "", description: d.rejection_message }]).map((r, i) => (
            <li key={i}>{r.code} — {r.description}{r.complement ? ` (${r.complement})` : ""}</li>
          ))}</ul>
        </div>
      )}

      <div className="stack">
        <div className="card card-pad">
          <dl className="dl">
            <dt>Situação</dt><dd><IssueBadge status={d.status} /> <span className="subtle">pré-emissão:</span> <PreIssueBadge status={d.pre_issue_status} /></dd>
            {multi && (<><dt>Empresa emissora</dt><dd>{d.issuer_name}</dd></>)}
            <dt>Tomador</dt><dd>{d.client_name} <span className="mono subtle">{formatTaxId(d.client_tax_id)}</span></dd>
            <dt>Valor do serviço</dt><dd className="mono">{formatMoney(d.amount)}</dd>
            <dt>Descrição</dt><dd style={{ whiteSpace: "pre-line" }}>{d.description}</dd>
            <dt>Data de competência</dt><dd>{formatDate(d.competence_date)}</dd>
            <dt>Chave de acesso</dt><dd className="mono">{formatAccessKey(d.access_key)}</dd>
            <dt>Emitida em</dt><dd>{formatDateTime(d.issued_at)}</dd>
            <dt>Identificador DPS</dt><dd className="mono" style={{ fontSize: 12.5 }}>{d.dps_id}</dd>
            <dt>Série / número DPS</dt><dd className="mono">{d.dps_series} / {d.dps_number}</dd>
            <dt>Ambiente</dt><dd>{d.environment === "producao" ? "Produção" : "Homologação (produção restrita)"}</dd>
            <dt>Tentativas</dt><dd>{d.attempts}</dd>
            <dt>Leiaute XSD</dt><dd>{d.xsd_version ?? "—"}</dd>
            {d.last_error && (<><dt>Última ocorrência técnica</dt><dd>{d.last_error}</dd></>)}
          </dl>
        </div>

        {d.status === "EMITIDO" && <IssueEmailCard issueId={d.id} />}

        <div className="card">
          <div className="card-head"><h2>Trilha de auditoria</h2></div>
          {audit.isLoading ? <Loading /> : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Quando</th><th>Evento</th><th>Resultado</th><th>Usuário</th><th>Correlação</th></tr></thead>
                <tbody>
                  {(audit.data ?? []).map((e) => (
                    <tr key={e.id}>
                      <td className="mono">{formatDateTime(e.created_at)}</td>
                      <td>{e.event_type}</td>
                      <td>{e.result}</td>
                      <td>{e.actor}</td>
                      <td className="mono subtle">{e.correlation_id.slice(0, 12)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
