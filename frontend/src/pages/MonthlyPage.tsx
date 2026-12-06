import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  useClients,
  useCreatePreIssue,
  useDeletePreIssue,
  useGenerate,
  useIssue,
  usePreIssues,
  useReconcile,
  useServiceModels,
  useSystem,
  useUpdatePreIssue,
  useValidatePreIssue,
} from "../api/hooks";
import { Empty, ErrorAlert, Icon, Loading, Modal, PreIssueBadge, apiMessage, useToast } from "../components/ui";
import { issuerShortName, useIssuerContext } from "../context/IssuerContext";
import {
  currentCompetence,
  formatCompetence,
  formatDate,
  formatMoney,
  formatPercent,
  formatTaxId,
  parseMoneyInput,
  shiftCompetence,
  sumMoney,
} from "../lib/format";
import type { IssueBatchResponse, PreIssue } from "../types/api";

const EDITABLE = new Set(["RASCUNHO", "AGUARDANDO_REVISAO", "VALIDADO", "REJEITADO"]);

export function MonthlyPage() {
  const [comp, setComp] = useState(currentCompetence());
  const list = usePreIssues(comp);
  const sys = useSystem();
  const generate = useGenerate();
  const validate = useValidatePreIssue();
  const del = useDeletePreIssue();
  const reconcile = useReconcile();
  const toast = useToast();
  const { issuer, multi } = useIssuerContext();
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [editing, setEditing] = useState<PreIssue | null>(null);
  const [creating, setCreating] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [results, setResults] = useState<IssueBatchResponse | null>(null);

  const items = useMemo(() => list.data ?? [], [list.data]);
  const validated = items.filter((i) => i.status === "VALIDADO");
  const chosen = items.filter((i) => selected.has(i.id) && i.status === "VALIDADO");
  const stats = {
    total: sumMoney(items.filter((i) => i.status !== "CANCELADO").map((i) => i.amount)),
    issued: items.filter((i) => i.status === "EMITIDO"),
    pending: items.filter((i) => ["AGUARDANDO_REVISAO", "RASCUNHO", "REJEITADO"].includes(i.status)),
  };

  const changeComp = (c: string) => {
    setComp(c);
    setSelected(new Set());
  };

  const toggle = (id: number) =>
    setSelected((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  const onGenerate = () =>
    generate.mutate(comp, {
      onSuccess: (r) =>
        toast(
          "ok",
          r.created
            ? `${r.created} pré-emissão(ões) criada(s) · ${formatMoney(r.total_suggested)} sugeridos. Revise antes de validar.`
            : `Nada novo: ${r.skipped_existing} já existente(s) nesta competência.`,
        ),
      onError: (e) => toast("error", apiMessage(e)),
    });

  const onValidate = (p: PreIssue) =>
    validate.mutate(p.id, {
      onSuccess: (r) =>
        r.valid
          ? toast("ok", `${p.client_name}: validado e pronto para emissão.`)
          : toast("error", `${p.client_name}: ${r.errors.length} pendência(s) de validação.`),
      onError: (e) => toast("error", apiMessage(e)),
    });

  const onValidateAll = async () => {
    const targets = items.filter((i) => ["AGUARDANDO_REVISAO", "REJEITADO", "RASCUNHO"].includes(i.status));
    let ok = 0;
    for (const t of targets) {
      try {
        const r = await validate.mutateAsync(t.id);
        if (r.valid) ok += 1;
      } catch {
        /* erro exibido na linha após recarregar */
      }
    }
    toast(ok === targets.length ? "ok" : "error", `${ok} de ${targets.length} validada(s).`);
  };

  const onDelete = (p: PreIssue) => {
    if (!window.confirm(`Excluir a pré-emissão de ${p.client_name}?`)) return;
    del.mutate(p.id, { onSuccess: () => toast("ok", "Pré-emissão excluída."), onError: (e) => toast("error", apiMessage(e)) });
  };

  const onReconcile = (p: PreIssue) =>
    reconcile.mutate(p.id, {
      onSuccess: (r) => toast(r.ok ? "ok" : "error", r.message),
      onError: (e) => toast("error", apiMessage(e)),
    });

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Emissão mensal</h1>
          <p>Gere as pré-emissões das recorrências, revise valores e descrições, valide e emita.</p>
          {multi && issuer && (
            <p className="issuer-banner">Emitindo por <strong>{issuer.legal_name}</strong> · CNPJ {formatTaxId(issuer.cnpj)}</p>
          )}
        </div>
        <div className="toolbar">
          <div className="comp-nav" aria-label="Competência">
            <button className="btn btn-ghost btn-sm" onClick={() => changeComp(shiftCompetence(comp, -1))} aria-label="Mês anterior">‹</button>
            <strong>{formatCompetence(comp)}</strong>
            <button className="btn btn-ghost btn-sm" onClick={() => changeComp(shiftCompetence(comp, 1))} aria-label="Próximo mês">›</button>
          </div>
          <button className="btn" onClick={() => setCreating(true)}>
            <Icon.plus /> Avulsa
          </button>
          <button className="btn btn-primary" onClick={onGenerate} disabled={generate.isPending}>
            {generate.isPending ? "Gerando…" : "Gerar competência"}
          </button>
        </div>
      </div>

      {sys.data?.nfse_env === "producao" && (
        <div className="alert alert-danger" style={{ marginBottom: 14 }}>
          <strong>Ambiente de PRODUÇÃO.</strong> As notas emitidas têm valor fiscal.
        </div>
      )}

      <div className="stats">
        <div className="card stat"><div className="stat-label">Pré-emissões</div><div className="stat-value">{items.length}</div></div>
        <div className="card stat"><div className="stat-label">Valor da competência</div><div className="stat-value">{formatMoney(stats.total)}</div></div>
        <div className="card stat"><div className="stat-label">Pendentes de revisão</div><div className="stat-value">{stats.pending.length}</div></div>
        <div className="card stat"><div className="stat-label">Prontas p/ emitir</div><div className="stat-value">{validated.length}</div></div>
        <div className="card stat"><div className="stat-label">Emitidas</div><div className="stat-value">{stats.issued.length}</div></div>
      </div>

      <div className="card">
        <div className="card-head">
          <h2>{formatCompetence(comp)}</h2>
          <div className="toolbar">
            {stats.pending.length > 0 && (
              <button className="btn btn-sm" onClick={onValidateAll} disabled={validate.isPending}>
                <Icon.check /> Validar pendentes
              </button>
            )}
            {validated.length > 0 && (
              <button
                className="btn btn-sm"
                onClick={() => setSelected(chosen.length === validated.length ? new Set() : new Set(validated.map((v) => v.id)))}
              >
                {chosen.length === validated.length ? "Limpar seleção" : "Selecionar validadas"}
              </button>
            )}
          </div>
        </div>
        {list.isLoading ? (
          <Loading />
        ) : list.error ? (
          <div className="card-pad"><ErrorAlert error={list.error} /></div>
        ) : items.length === 0 ? (
          <Empty title="Nenhuma pré-emissão nesta competência">
            <p>Use <strong>Gerar competência</strong> para criar as pré-emissões a partir das recorrências ativas.</p>
          </Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th style={{ width: 36 }}><span className="sr-only">Selecionar</span></th>
                  <th>Cliente</th>
                  <th>Descrição</th>
                  <th>Competência</th>
                  <th className="num">Valor</th>
                  <th>Situação</th>
                  <th style={{ textAlign: "right" }}>Ações</th>
                </tr>
              </thead>
              <tbody>
                {items.map((p) => (
                  <Row
                    key={p.id}
                    p={p}
                    selected={selected.has(p.id)}
                    onToggle={() => toggle(p.id)}
                    onEdit={() => setEditing(p)}
                    onValidate={() => onValidate(p)}
                    onDelete={() => onDelete(p)}
                    onReconcile={() => onReconcile(p)}
                    busy={validate.isPending || reconcile.isPending}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {chosen.length > 0 && (
        <div className="selection-bar">
          <span>
            <strong>{chosen.length}</strong> selecionada(s) · {formatMoney(sumMoney(chosen.map((c) => c.amount)))}
          </span>
          <span className="spacer" />
          <button className="btn btn-sm" onClick={() => setSelected(new Set())}>Cancelar</button>
          <button className="btn btn-primary btn-sm" onClick={() => setConfirming(true)}>
            <Icon.send /> Emitir selecionadas
          </button>
        </div>
      )}

      {editing && <EditModal p={editing} onClose={() => setEditing(null)} />}
      {creating && <ManualModal comp={comp} onClose={() => setCreating(false)} />}
      {confirming && (
        <ConfirmIssueModal
          items={chosen}
          env={sys.data?.nfse_env ?? "homologacao"}
          simulated={sys.data?.nfse_provider === "mock"}
          issuerLabel={multi && issuer ? `${issuer.legal_name} · CNPJ ${formatTaxId(issuer.cnpj)}` : null}
          issuerName={multi && issuer ? issuerShortName(issuer) : null}
          onClose={() => setConfirming(false)}
          onDone={(r) => {
            setConfirming(false);
            setSelected(new Set());
            setResults(r);
          }}
        />
      )}
      {results && <ResultsModal r={results} items={items} onClose={() => setResults(null)} />}
    </>
  );
}

function Row(props: {
  p: PreIssue;
  selected: boolean;
  busy: boolean;
  onToggle: () => void;
  onEdit: () => void;
  onValidate: () => void;
  onDelete: () => void;
  onReconcile: () => void;
}) {
  const { p } = props;
  const issue = p.issue;
  const needsReconcile = issue && (issue.status === "PENDENTE_CONCILIACAO" || issue.status === "EMITINDO");
  const canValidate = ["AGUARDANDO_REVISAO", "REJEITADO", "RASCUNHO"].includes(p.status);
  return (
    <>
      <tr className={props.selected ? "selected" : undefined}>
        <td>
          <input
            type="checkbox"
            aria-label={`Selecionar ${p.client_name}`}
            checked={props.selected}
            disabled={p.status !== "VALIDADO"}
            onChange={props.onToggle}
          />
        </td>
        <td>
          <div className="cell-title">{p.client_name}</div>
          <div className="cell-sub">{formatTaxId(p.client_tax_id)}</div>
          <div className="row" style={{ gap: 6, marginTop: 4 }}>
            {p.client_status === "INCOMPLETO" && <span className="badge b-warn">Cadastro incompleto</span>}
            {p.source === "MANUAL" && <span className="badge b-neutral">Avulsa</span>}
            {p.issqn_withheld && <span className="badge b-info">ISS retido {p.issqn_rate ? formatPercent(p.issqn_rate) : ""}</span>}
          </div>
        </td>
        <td><div className="clamp" title={p.description}>{p.description}</div></td>
        <td className="mono">{formatDate(p.competence_date)}</td>
        <td className="num">
          {formatMoney(p.amount)}
          {p.issqn_withheld && p.issqn_amount && p.status !== "EMITIDO" && (
            <div className="cell-sub" title="Valor líquido = valor do serviço − ISS retido pelo tomador">
              líquido {formatMoney(p.net_amount)}
            </div>
          )}
        </td>
        <td>
          <PreIssueBadge status={p.status} />
          {issue?.nfse_number && <div className="cell-sub">NFS-e nº {issue.nfse_number}</div>}
          {issue && issue.status === "PENDENTE_CONCILIACAO" && <div className="cell-sub">aguarda conciliação</div>}
          {issue && issue.status === "FALHA_TECNICA" && issue.last_error && <div className="cell-sub" title={issue.last_error}>última falha técnica</div>}
        </td>
        <td>
          <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
            {EDITABLE.has(p.status) && <button className="btn btn-sm" onClick={props.onEdit}>Editar</button>}
            {canValidate && <button className="btn btn-sm" onClick={props.onValidate} disabled={props.busy}>Validar</button>}
            {needsReconcile && <button className="btn btn-sm btn-primary" onClick={props.onReconcile} disabled={props.busy}>Conciliar</button>}
            {issue && issue.attempts > 0 && <Link className="btn btn-sm btn-ghost" to={`/historico/${issue.id}`}>Detalhes</Link>}
            {EDITABLE.has(p.status) && (!issue || issue.attempts === 0) && (
              <button className="btn btn-sm btn-ghost btn-danger" onClick={props.onDelete} aria-label="Excluir">Excluir</button>
            )}
          </div>
        </td>
      </tr>
      {(p.validation_errors.length > 0 || (p.status === "REJEITADO" && issue?.rejection_message)) && (
        <tr>
          <td />
          <td colSpan={6} style={{ paddingTop: 0 }}>
            {p.status === "REJEITADO" && issue?.rejection_message && (
              <div className="alert alert-danger"><strong>Rejeição SEFIN:</strong> {issue.rejection_message}</div>
            )}
            {p.validation_errors.length > 0 && (
              <div className="alert alert-warn">
                <strong>Pendências de validação</strong>
                <ul>{p.validation_errors.map((e, i) => <li key={i}>{e.message}</li>)}</ul>
              </div>
            )}
          </td>
        </tr>
      )}
    </>
  );
}

function EditModal({ p, onClose }: { p: PreIssue; onClose: () => void }) {
  const upd = useUpdatePreIssue();
  const toast = useToast();
  const [amount, setAmount] = useState(p.amount.replace(".", ","));
  const [description, setDescription] = useState(p.description);
  const [date, setDate] = useState(p.competence_date);
  const parsed = parseMoneyInput(amount);
  const save = () => {
    if (!parsed) return;
    upd.mutate(
      { id: p.id, body: { amount: parsed, description, competence_date: date } },
      { onSuccess: () => { toast("ok", "Alterações salvas. Valide novamente antes de emitir."); onClose(); } },
    );
  };
  return (
    <Modal
      title={`Revisar · ${p.client_name}`}
      onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>Cancelar</button>
          <button className="btn btn-primary" onClick={save} disabled={!parsed || !description.trim() || upd.isPending}>Salvar</button>
        </>
      }
    >
      <div className="form-grid">
        <div className={`field span-6 ${parsed ? "" : "field-error"}`}>
          <label htmlFor="amount">Valor do serviço (R$)</label>
          <input id="amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
          <span className="hint">{parsed ? formatMoney(parsed) : "Informe um valor maior que zero."}</span>
        </div>
        <div className="field span-6">
          <label htmlFor="cdate">Data de competência</label>
          <input id="cdate" type="date" value={date} min={`${p.competence_month}-01`} max={`${p.competence_month}-31`} onChange={(e) => setDate(e.target.value)} />
          <span className="hint">Deve estar em {formatCompetence(p.competence_month)} e não ser futura.</span>
        </div>
        <div className="field">
          <label htmlFor="desc">Descrição do serviço</label>
          <textarea id="desc" maxLength={2000} rows={5} value={description} onChange={(e) => setDescription(e.target.value)} />
          <span className="hint">{description.length}/2000</span>
        </div>
      </div>
      <ErrorAlert error={upd.error} />
    </Modal>
  );
}

function ManualModal({ comp, onClose }: { comp: string; onClose: () => void }) {
  const clients = useClients();
  const models = useServiceModels();
  const create = useCreatePreIssue();
  const toast = useToast();
  const [clientId, setClientId] = useState("");
  const [modelId, setModelId] = useState("");
  const [amount, setAmount] = useState("");
  const [description, setDescription] = useState("");
  const parsed = parseMoneyInput(amount);
  const model = models.data?.find((m) => String(m.id) === modelId);
  const save = () =>
    create.mutate(
      {
        client_id: Number(clientId),
        service_model_id: Number(modelId),
        competence: comp,
        amount: parsed!,
        description: description.trim() || null,
        competence_date: null,
      },
      { onSuccess: () => { toast("ok", "Pré-emissão avulsa criada."); onClose(); } },
    );
  return (
    <Modal
      title={`Pré-emissão avulsa · ${formatCompetence(comp)}`}
      onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>Cancelar</button>
          <button className="btn btn-primary" onClick={save} disabled={!clientId || !modelId || !parsed || create.isPending}>Criar</button>
        </>
      }
    >
      <div className="form-grid">
        <div className="field span-6">
          <label htmlFor="mc">Cliente</label>
          <select id="mc" value={clientId} onChange={(e) => setClientId(e.target.value)}>
            <option value="">Selecione…</option>
            {clients.data?.map((c) => <option key={c.id} value={c.id}>{c.legal_name}</option>)}
          </select>
        </div>
        <div className="field span-6">
          <label htmlFor="mm">Modelo de serviço</label>
          <select id="mm" value={modelId} onChange={(e) => setModelId(e.target.value)}>
            <option value="">Selecione…</option>
            {models.data?.filter((m) => m.is_active).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
        </div>
        <div className="field span-6">
          <label htmlFor="ma">Valor (R$)</label>
          <input id="ma" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="0,00" />
        </div>
        <div className="field">
          <label htmlFor="md">Descrição</label>
          <textarea id="md" maxLength={2000} value={description} placeholder={model?.default_description} onChange={(e) => setDescription(e.target.value)} />
          <span className="hint">Em branco, usa a descrição padrão do modelo.</span>
        </div>
      </div>
      <ErrorAlert error={create.error} />
    </Modal>
  );
}

function ConfirmIssueModal(props: {
  items: PreIssue[];
  env: string;
  simulated: boolean;
  /** Empresa emissora em destaque (só quando há mais de uma empresa). */
  issuerLabel: string | null;
  /** Nome curto da empresa, repetido no botão e no texto de autorização (só com mais de uma empresa). */
  issuerName: string | null;
  onClose: () => void;
  onDone: (r: IssueBatchResponse) => void;
}) {
  const issue = useIssue();
  const [ack, setAck] = useState(false);
  const prod = props.env === "producao";
  const withheld = props.items.some((i) => i.issqn_withheld);
  return (
    <Modal
      title="Confirmar emissão"
      onClose={props.onClose}
      width={640}
      footer={
        <>
          <button className="btn" onClick={props.onClose} disabled={issue.isPending}>Voltar</button>
          <button
            className="btn btn-primary"
            disabled={!ack || issue.isPending}
            onClick={() => issue.mutate(props.items.map((i) => i.id), { onSuccess: props.onDone })}
          >
            {issue.isPending ? "Emitindo…" : `Emitir ${props.items.length} NFS-e${props.issuerName ? ` por ${props.issuerName}` : ""}`}
          </button>
        </>
      }
    >
      <div className="stack">
        {props.issuerLabel && (
          <div className="alert alert-info" role="status">
            Empresa emissora: <strong>{props.issuerLabel}</strong>
          </div>
        )}
        <div className={`alert ${prod ? "alert-danger" : "alert-warn"}`}>
          Ambiente: <strong>{prod ? "PRODUÇÃO (valor fiscal)" : "Homologação / produção restrita"}</strong>
          {props.simulated && " · provedor SIMULADO (nenhuma nota real será gerada)"}
        </div>
        <table>
          <thead>
            <tr>
              <th>Cliente</th><th className="num">Valor</th>
              {withheld && <><th className="num">ISS retido</th><th className="num">Líquido</th></>}
            </tr>
          </thead>
          <tbody>
            {props.items.map((i) => (
              <tr key={i.id}>
                <td>{i.client_name}</td><td className="num">{formatMoney(i.amount)}</td>
                {withheld && (
                  <>
                    <td className="num">{i.issqn_withheld ? `${formatMoney(i.issqn_amount)} (${formatPercent(i.issqn_rate)})` : "—"}</td>
                    <td className="num">{formatMoney(i.net_amount)}</td>
                  </>
                )}
              </tr>
            ))}
            <tr>
              <td><strong>Total</strong></td><td className="num"><strong>{formatMoney(sumMoney(props.items.map((i) => i.amount)))}</strong></td>
              {withheld && (
                <>
                  <td className="num"><strong>{formatMoney(sumMoney(props.items.map((i) => i.issqn_amount ?? "0")))}</strong></td>
                  <td className="num"><strong>{formatMoney(sumMoney(props.items.map((i) => i.net_amount)))}</strong></td>
                </>
              )}
            </tr>
          </tbody>
        </table>
        {withheld && (
          <div className="subtle">
            ISS retido: valores previstos com a alíquota de Configurações. Os oficiais são calculados pela SEFIN e constam na NFS-e.
          </div>
        )}
        <label className="check">
          <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
          Revisei valores, descrições e tomadores e autorizo a emissão{props.issuerName ? ` por ${props.issuerName}` : ""}.
        </label>
        <ErrorAlert error={issue.error} />
      </div>
    </Modal>
  );
}

function ResultsModal({ r, items, onClose }: { r: IssueBatchResponse; items: PreIssue[]; onClose: () => void }) {
  const name = (id: number) => items.find((i) => i.id === id)?.client_name ?? `#${id}`;
  return (
    <Modal title="Resultado da emissão" onClose={onClose} width={680} footer={<button className="btn btn-primary" onClick={onClose}>Fechar</button>}>
      <div className="stack">
        <div className={`alert ${r.failed ? "alert-warn" : "alert-ok"}`}>
          {r.succeeded} emitida(s) · {r.failed} com pendência
        </div>
        {r.succeeded > 0 && <div className="subtle">Os e-mails de faturamento são enviados automaticamente em seguida (clientes com envio automático). Acompanhe em Histórico.</div>}
        <table>
          <thead><tr><th>Cliente</th><th>Resultado</th></tr></thead>
          <tbody>
            {r.results.map((x) => (
              <tr key={x.pre_issue_id}>
                <td>{name(x.pre_issue_id)}</td>
                <td>
                  <span className={`badge ${x.ok ? "b-ok" : "b-danger"}`}>{x.ok ? "OK" : x.status}</span>{" "}
                  {x.nfse_number ? `NFS-e nº ${x.nfse_number}` : x.message}
                  {x.errors?.length > 0 && (
                    <ul className="subtle">
                      {x.errors.map((e, i) => <li key={i}>{String(e.code ?? e.field ?? "")} {String(e.description ?? e.message ?? "")}</li>)}
                    </ul>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Modal>
  );
}
