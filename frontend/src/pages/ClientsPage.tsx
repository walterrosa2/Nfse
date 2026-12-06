import { useRef, useState } from "react";
import { useClients, useImportClients, useMunicipalities, useSaveClient } from "../api/hooks";
import { EmailListInput } from "../components/EmailListInput";
import { EmailTemplateEditor } from "../components/EmailTemplateEditor";
import { Empty, ErrorAlert, Icon, Loading, Modal, RegistrationBadge, useToast } from "../components/ui";
import { formatCep, formatTaxId, onlyDigits } from "../lib/format";
import type { Client, ClientPayload, ImportReport } from "../types/api";

export const FIELD_LABEL: Record<string, string> = {
  legal_name: "Razão social",
  tax_id: "CPF/CNPJ",
  primary_email: "E-mail",
  zip_code: "CEP",
  city: "Município",
  uf: "UF",
  ibge_code: "Código IBGE",
  street: "Logradouro",
  number: "Número",
  district: "Bairro",
};

const emptyClient: ClientPayload = {
  legal_name: "", tax_id: "", street: null, number: null, complement: null, district: null, city: null, uf: null,
  ibge_code: null, zip_code: null, primary_email: null, extra_emails: [], contact_name: null, notes: null, is_active: true,
  email_auto_send: true, email_to: [], email_cc: [], email_subject_template: null, email_body_template: null,
  issqn_withheld: false,
};


export function ClientsPage() {
  const [q, setQ] = useState("");
  const [inactive, setInactive] = useState(false);
  const list = useClients(q, inactive);
  const [editing, setEditing] = useState<Client | "new" | null>(null);
  const [report, setReport] = useState<ImportReport | null>(null);
  const imp = useImportClients();
  const toast = useToast();
  const fileRef = useRef<HTMLInputElement>(null);
  const items = list.data ?? [];
  const incomplete = items.filter((c) => c.registration_status === "INCOMPLETO").length;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Clientes</h1>
          <p>Tomadores de serviço. Cadastros incompletos não podem ser emitidos.</p>
        </div>
        <div className="toolbar">
          <input ref={fileRef} type="file" accept=".xlsx" hidden onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) imp.mutate(f, { onSuccess: setReport, onError: (err) => toast("error", err.message) });
            e.target.value = "";
          }} />
          <button className="btn" onClick={() => fileRef.current?.click()} disabled={imp.isPending}>
            {imp.isPending ? "Importando…" : "Importar planilha"}
          </button>
          <button className="btn btn-primary" onClick={() => setEditing("new")}><Icon.plus /> Novo cliente</button>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div className="row" style={{ flex: 1 }}>
            <input aria-label="Buscar" placeholder="Buscar por nome, documento, e-mail ou cidade" value={q} onChange={(e) => setQ(e.target.value)} style={{ maxWidth: 380 }} />
            <label className="check"><input type="checkbox" checked={inactive} onChange={(e) => setInactive(e.target.checked)} /> Mostrar inativos</label>
          </div>
          {incomplete > 0 && <span className="badge b-warn">{incomplete} incompleto(s)</span>}
        </div>
        {list.isLoading ? <Loading /> : list.error ? <div className="card-pad"><ErrorAlert error={list.error} /></div> : items.length === 0 ? (
          <Empty title="Nenhum cliente encontrado"><p>Importe o Clientes.xlsx ou cadastre manualmente.</p></Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Cliente</th><th>Município</th><th>E-mail</th><th>Cadastro</th><th /></tr></thead>
              <tbody>
                {items.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <div className="cell-title">{c.legal_name}</div>
                      <div className="cell-sub">{formatTaxId(c.tax_id)} · {c.tax_id_type}</div>
                      {c.issqn_withheld && <span className="badge b-info" style={{ marginTop: 4 }}>ISS retido</span>}
                    </td>
                    <td>{c.city ?? "—"}{c.uf ? `/${c.uf}` : ""}<div className="cell-sub">{c.ibge_code ?? ""}</div></td>
                    <td>{c.primary_email ?? "—"}{c.extra_emails.length > 0 && <div className="cell-sub">+{c.extra_emails.length} adicional(is)</div>}</td>
                    <td>
                      <RegistrationBadge status={c.registration_status} /> {!c.is_active && <span className="badge b-neutral">Inativo</span>}
                      {c.missing_fields.length > 0 && <div className="subtle">Falta: {c.missing_fields.map((f) => FIELD_LABEL[f] ?? f).join(", ")}</div>}
                    </td>
                    <td style={{ textAlign: "right" }}><button className="btn btn-sm" onClick={() => setEditing(c)}>Editar</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {editing && <ClientModal client={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
      {report && (
        <Modal title="Resultado da importação" onClose={() => setReport(null)} footer={<button className="btn btn-primary" onClick={() => setReport(null)}>OK</button>}>
          <div className="stack">
            <div className="alert alert-ok">{report.created} criado(s) · {report.updated} atualizado(s) · {report.merged_emails} e-mail(s) consolidado(s)</div>
            {report.incomplete.length > 0 && (
              <div className="alert alert-warn"><strong>Requerem saneamento:</strong><ul>{report.incomplete.map((n) => <li key={n}>{n}</li>)}</ul></div>
            )}
            {report.errors.length > 0 && <div className="alert alert-danger"><ul>{report.errors.map((n) => <li key={n}>{n}</li>)}</ul></div>}
          </div>
        </Modal>
      )}
    </>
  );
}

function ClientModal({ client, onClose }: { client: Client | null; onClose: () => void }) {
  const save = useSaveClient();
  const toast = useToast();
  const [f, setF] = useState<ClientPayload>(() =>
    client
      ? {
          legal_name: client.legal_name, tax_id: client.tax_id, street: client.street, number: client.number,
          complement: client.complement, district: client.district, city: client.city, uf: client.uf,
          ibge_code: client.ibge_code, zip_code: client.zip_code, primary_email: client.primary_email,
          extra_emails: client.extra_emails, contact_name: client.contact_name, notes: client.notes, is_active: client.is_active,
          email_auto_send: client.email_auto_send, email_to: client.email_to, email_cc: client.email_cc,
          email_subject_template: client.email_subject_template, email_body_template: client.email_body_template,
          issqn_withheld: client.issqn_withheld,
        }
      : emptyClient,
  );
  const [cityQuery, setCityQuery] = useState("");
  const munis = useMunicipalities(cityQuery);
  const set = <K extends keyof ClientPayload>(k: K, v: ClientPayload[K]) => setF((s) => ({ ...s, [k]: v }));
  const txt = (k: keyof ClientPayload) => ({
    value: (f[k] as string | null) ?? "",
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => set(k, (e.target.value || null) as never),
  });

  const submit = () =>
    save.mutate(
      { id: client?.id, body: { ...f, tax_id: onlyDigits(f.tax_id), zip_code: onlyDigits(f.zip_code) || null } },
      {
        onSuccess: (c) => {
          toast(c.registration_status === "COMPLETO" ? "ok" : "info", `Cliente salvo · cadastro ${c.registration_status.toLowerCase()}.`);
          onClose();
        },
      },
    );

  return (
    <Modal
      title={client ? "Editar cliente" : "Novo cliente"}
      onClose={onClose}
      width={780}
      footer={<><button className="btn" onClick={onClose}>Cancelar</button><button className="btn btn-primary" onClick={submit} disabled={save.isPending || !f.legal_name || !f.tax_id}>Salvar</button></>}
    >
      <div className="stack">
        {client?.notes && <div className="alert alert-info" style={{ whiteSpace: "pre-line" }}>{client.notes}</div>}
        {client?.address_raw && <div className="subtle">Endereço original da planilha: {client.address_raw}</div>}
        <div className="form-grid">
          <div className="field span-8"><label htmlFor="ln">Razão social / nome</label><input id="ln" {...txt("legal_name")} /></div>
          <div className="field span-4"><label htmlFor="ti">CPF/CNPJ</label><input id="ti" value={formatTaxId(f.tax_id)} onChange={(e) => set("tax_id", onlyDigits(e.target.value))} /></div>
          <div className="field span-6"><label htmlFor="em">E-mail principal</label><input id="em" type="email" {...txt("primary_email")} /></div>
          <div className="field span-6">
            <label htmlFor="ee">E-mails adicionais</label>
            <EmailListInput id="ee" value={f.extra_emails} onChange={(v) => set("extra_emails", v)} />
            <span className="hint">Separe por vírgula.</span>
          </div>
          <div className="field span-6"><label htmlFor="st">Logradouro</label><input id="st" {...txt("street")} /></div>
          <div className="field span-2"><label htmlFor="nu">Número</label><input id="nu" {...txt("number")} /></div>
          <div className="field span-4"><label htmlFor="co">Complemento</label><input id="co" {...txt("complement")} /></div>
          <div className="field span-4"><label htmlFor="di">Bairro</label><input id="di" {...txt("district")} /></div>
          <div className="field span-2"><label htmlFor="ce">CEP</label><input id="ce" value={formatCep(f.zip_code)} onChange={(e) => set("zip_code", onlyDigits(e.target.value) || null)} /></div>
          <div className="field span-6">
            <label htmlFor="mu">Município (busca IBGE)</label>
            <input id="mu" list="munis" placeholder={f.city ? `${f.city}${f.uf ? "/" + f.uf : ""} · ${f.ibge_code ?? "sem IBGE"}` : "Digite para buscar"}
              value={cityQuery}
              onChange={(e) => {
                const v = e.target.value;
                setCityQuery(v);
                const m = munis.data?.find((x) => `${x.municipio}/${x.uf}` === v);
                if (m) { setF((s) => ({ ...s, city: m.municipio, uf: m.uf, ibge_code: m.codigo_ibge })); }
              }} />
            <datalist id="munis">{munis.data?.map((m) => <option key={m.codigo_ibge} value={`${m.municipio}/${m.uf}`} />)}</datalist>
            <span className="hint">Selecionado: {f.city ?? "—"}{f.uf ? `/${f.uf}` : ""} · IBGE {f.ibge_code ?? "—"}</span>
          </div>
          <div className="field span-6"><label htmlFor="cn">Responsável</label><input id="cn" {...txt("contact_name")} /></div>
          <div className="field"><label htmlFor="no">Observações</label><textarea id="no" rows={2} {...txt("notes")} /></div>
          <div className="field" style={{ marginTop: 6 }}>
            <h3>Tributação</h3>
            <label className="check">
              <input type="checkbox" checked={f.issqn_withheld} onChange={(e) => set("issqn_withheld", e.target.checked)} /> ISS retido pelo tomador
            </label>
            <span className="hint">
              O cliente recolhe o ISS e paga o valor líquido. A nota sai como “Retido pelo Tomador”, com a alíquota do ISS no Simples
              definida em Configurações. Exige endereço completo e CNPJ.
            </span>
          </div>
          <div className="field" style={{ marginTop: 6 }}>
            <h3>E-mail de faturamento</h3>
            <span className="hint">Enviado com o PDF e o XML da NFS-e logo após a emissão.</span>
          </div>
          <div className="field">
            <label className="check"><input type="checkbox" checked={f.email_auto_send} onChange={(e) => set("email_auto_send", e.target.checked)} /> Enviar automaticamente após emitir</label>
          </div>
          <div className="field span-6">
            <label htmlFor="eto">Destinatários (Para)</label>
            <EmailListInput id="eto" value={f.email_to} onChange={(v) => set("email_to", v)}
              placeholder={[f.primary_email, ...f.extra_emails].filter(Boolean).join(", ") || "e-mail principal + adicionais"} />
            <span className="hint">Em branco = e-mail principal + adicionais.</span>
          </div>
          <div className="field span-6">
            <label htmlFor="ecc">Cópia (Cc)</label>
            <EmailListInput id="ecc" value={f.email_cc} onChange={(v) => set("email_cc", v)} />
          </div>
          <div className="field">
            <EmailTemplateEditor subject={f.email_subject_template} body={f.email_body_template} inheritLabel="modelo padrão (Configurações)"
              onChange={(s, b) => setF((x) => ({ ...x, email_subject_template: s, email_body_template: b }))} />
          </div>
          {client && (
            <div className="field"><label className="check"><input type="checkbox" checked={f.is_active ?? true} onChange={(e) => set("is_active", e.target.checked)} /> Cliente ativo</label></div>
          )}
        </div>
        <ErrorAlert error={save.error} />
      </div>
    </Modal>
  );
}
