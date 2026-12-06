import { useState } from "react";
import { useClients, useRecurrences, useSaveRecurrence, useServiceModels } from "../api/hooks";
import { Empty, ErrorAlert, Icon, Loading, Modal, useToast } from "../components/ui";
import { formatDate, formatMoney, parseMoneyInput, sumMoney } from "../lib/format";
import type { Recurrence, RecurrencePayload } from "../types/api";

export function RecurrencesPage() {
  const list = useRecurrences();
  const [editing, setEditing] = useState<Recurrence | "new" | null>(null);
  const items = list.data ?? [];
  const active = items.filter((r) => r.is_active);
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Recorrências</h1>
          <p>Cliente + modelo + valor sugerido. Valores e descrições são sugestões revisadas a cada mês.</p>
        </div>
        <button className="btn btn-primary" onClick={() => setEditing("new")}><Icon.plus /> Nova recorrência</button>
      </div>
      <div className="stats">
        <div className="card stat"><div className="stat-label">Ativas</div><div className="stat-value">{active.length}</div></div>
        <div className="card stat"><div className="stat-label">Total mensal sugerido</div><div className="stat-value">{formatMoney(sumMoney(active.map((r) => r.default_amount)))}</div></div>
      </div>
      <div className="card">
        {list.isLoading ? <Loading /> : list.error ? <div className="card-pad"><ErrorAlert error={list.error} /></div> : items.length === 0 ? (
          <Empty title="Nenhuma recorrência cadastrada" />
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Cliente</th><th>Descrição efetiva</th><th>Vigência</th><th className="num">Valor sugerido</th><th>Status</th><th /></tr></thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.id}>
                    <td><div className="cell-title">{r.client_name}</div><div className="subtle">{r.service_model_name}</div></td>
                    <td><div className="clamp">{r.effective_description}</div>{r.description_override && <span className="badge b-neutral">personalizada</span>}</td>
                    <td className="mono">{formatDate(r.start_date)} → {r.end_date ? formatDate(r.end_date) : "∞"}</td>
                    <td className="num">{formatMoney(r.default_amount)}</td>
                    <td><span className={`badge ${r.is_active ? "b-ok" : "b-neutral"}`}>{r.is_active ? "Ativa" : "Inativa"}</span></td>
                    <td style={{ textAlign: "right" }}><button className="btn btn-sm" onClick={() => setEditing(r)}>Editar</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {editing && <RecurrenceModal rec={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}

function RecurrenceModal({ rec, onClose }: { rec: Recurrence | null; onClose: () => void }) {
  const clients = useClients("", true);
  const models = useServiceModels();
  const save = useSaveRecurrence();
  const toast = useToast();
  const [f, setF] = useState<RecurrencePayload>(
    rec ?? {
      client_id: 0, service_model_id: models.data?.[0]?.id ?? 0, default_amount: "", description_override: null,
      suggested_issue_day: null, start_date: new Date().toISOString().slice(0, 8) + "01", end_date: null, is_active: true,
    },
  );
  const [amount, setAmount] = useState(rec ? rec.default_amount.replace(".", ",") : "");
  const parsed = parseMoneyInput(amount);
  const model = models.data?.find((m) => m.id === f.service_model_id);
  const submit = () =>
    save.mutate(
      { id: rec?.id, body: { ...f, default_amount: parsed! } },
      { onSuccess: () => { toast("ok", "Recorrência salva."); onClose(); } },
    );
  return (
    <Modal title={rec ? "Editar recorrência" : "Nova recorrência"} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancelar</button><button className="btn btn-primary" onClick={submit} disabled={!f.client_id || !f.service_model_id || !parsed || save.isPending}>Salvar</button></>}>
      <div className="form-grid">
        <div className="field span-6"><label htmlFor="rc">Cliente</label>
          <select id="rc" value={f.client_id || ""} onChange={(e) => setF({ ...f, client_id: Number(e.target.value) })}>
            <option value="">Selecione…</option>
            {clients.data?.map((c) => <option key={c.id} value={c.id}>{c.legal_name}{c.registration_status === "INCOMPLETO" ? " (incompleto)" : ""}</option>)}
          </select></div>
        <div className="field span-6"><label htmlFor="rm">Modelo de serviço</label>
          <select id="rm" value={f.service_model_id || ""} onChange={(e) => setF({ ...f, service_model_id: Number(e.target.value) })}>
            <option value="">Selecione…</option>
            {models.data?.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select></div>
        <div className="field span-4"><label htmlFor="ra">Valor sugerido (R$)</label><input id="ra" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} /></div>
        <div className="field span-4"><label htmlFor="rs">Início</label><input id="rs" type="date" value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value })} /></div>
        <div className="field span-4"><label htmlFor="re">Fim (opcional)</label><input id="re" type="date" value={f.end_date ?? ""} onChange={(e) => setF({ ...f, end_date: e.target.value || null })} /></div>
        <div className="field"><label htmlFor="rd">Descrição personalizada (opcional)</label>
          <textarea id="rd" maxLength={2000} placeholder={model?.default_description} value={f.description_override ?? ""} onChange={(e) => setF({ ...f, description_override: e.target.value || null })} />
          <span className="hint">Em branco, usa a descrição padrão do modelo.</span></div>
        <div className="field"><label className="check"><input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} /> Ativa</label></div>
      </div>
      <ErrorAlert error={save.error} />
    </Modal>
  );
}
