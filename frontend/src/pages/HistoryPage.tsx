import { useState } from "react";
import { Link } from "react-router-dom";
import { useClients, useIssues, type IssueFilters } from "../api/hooks";
import { Empty, ErrorAlert, IssueBadge, Loading } from "../components/ui";
import { formatCompetence, formatDateTime, formatMoney, formatTaxId, sumMoney } from "../lib/format";

const STATUSES = [
  ["", "Todas"],
  ["EMITIDO", "Emitidas"],
  ["REJEITADO", "Rejeitadas"],
  ["PENDENTE_CONCILIACAO", "Pendentes de conciliação"],
  ["FALHA_TECNICA", "Falha técnica"],
];

export function HistoryPage() {
  const [f, setF] = useState<IssueFilters>({});
  const issues = useIssues(f);
  const clients = useClients("", true);
  const items = issues.data ?? [];
  const issued = items.filter((i) => i.status === "EMITIDO");
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Histórico</h1>
          <p>Todas as tentativas de emissão, com DPS, NFS-e, chave de acesso e retorno da SEFIN.</p>
        </div>
      </div>
      <div className="card card-pad" style={{ marginBottom: 14 }}>
        <div className="form-grid">
          <div className="field span-2"><label htmlFor="fc">Competência</label><input id="fc" type="month" value={f.competence ?? ""} onChange={(e) => setF({ ...f, competence: e.target.value || undefined })} /></div>
          <div className="field span-4"><label htmlFor="fl">Cliente</label>
            <select id="fl" value={f.client_id ?? ""} onChange={(e) => setF({ ...f, client_id: e.target.value || undefined })}>
              <option value="">Todos</option>
              {clients.data?.map((c) => <option key={c.id} value={c.id}>{c.legal_name}</option>)}
            </select></div>
          <div className="field span-2"><label htmlFor="fs">Situação</label>
            <select id="fs" value={f.status ?? ""} onChange={(e) => setF({ ...f, status: e.target.value || undefined })}>
              {STATUSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select></div>
          <div className="field span-2"><label htmlFor="fn">Nº NFS-e</label><input id="fn" value={f.nfse_number ?? ""} onChange={(e) => setF({ ...f, nfse_number: e.target.value || undefined })} /></div>
          <div className="field span-2"><label htmlFor="fk">Chave de acesso</label><input id="fk" value={f.access_key ?? ""} onChange={(e) => setF({ ...f, access_key: e.target.value || undefined })} /></div>
        </div>
      </div>
      <div className="stats">
        <div className="card stat"><div className="stat-label">Registros</div><div className="stat-value">{items.length}</div></div>
        <div className="card stat"><div className="stat-label">Emitidas</div><div className="stat-value">{issued.length}</div></div>
        <div className="card stat"><div className="stat-label">Valor emitido</div><div className="stat-value">{formatMoney(sumMoney(issued.map((i) => i.amount)))}</div></div>
      </div>
      <div className="card">
        {issues.isLoading ? <Loading /> : issues.error ? <div className="card-pad"><ErrorAlert error={issues.error} /></div> : items.length === 0 ? (
          <Empty title="Nenhuma emissão encontrada" />
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>NFS-e</th><th>Cliente</th><th>Competência</th><th className="num">Valor</th><th>Situação</th><th>E-mail</th><th>Atualizado</th><th /></tr></thead>
              <tbody>
                {items.map((i) => (
                  <tr key={i.id}>
                    <td className="mono">{i.nfse_number ?? "—"}<div className="cell-sub">DPS {i.dps_series}/{i.dps_number}</div></td>
                    <td><div className="cell-title">{i.client_name}</div><div className="cell-sub">{formatTaxId(i.client_tax_id)}</div></td>
                    <td>{formatCompetence(i.competence_month)}</td>
                    <td className="num">{formatMoney(i.amount)}</td>
                    <td><IssueBadge status={i.status} />{i.rejection_code && <div className="cell-sub">{i.rejection_code}</div>}
                      {i.environment !== "producao" && <div className="cell-sub">homologação</div>}</td>
                    <td>{i.email_status === "ENVIADO" ? <span className="badge b-ok">Enviado</span> : i.email_status === "FALHA" ? <span className="badge b-danger">Falha</span> : i.status === "EMITIDO" ? <span className="badge b-neutral">Não enviado</span> : "—"}</td>
                    <td className="mono">{formatDateTime(i.issued_at ?? i.updated_at)}</td>
                    <td style={{ textAlign: "right" }}><Link className="btn btn-sm" to={`/historico/${i.id}`}>Abrir</Link></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
