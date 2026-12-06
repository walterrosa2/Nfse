import { useState } from "react";
import { useSaveServiceModel, useServiceModels } from "../api/hooks";
import { Empty, ErrorAlert, Icon, Loading, Modal, useToast } from "../components/ui";
import type { ServiceModel, ServiceModelPayload } from "../types/api";

const fmtCTrib = (c: string) => c.replace(/^(\d{2})(\d{2})(\d{2})$/, "$1.$2.$3");
const fmtNbs = (c: string | null) => (c ? c.replace(/^(\d)(\d{4})(\d{2})(\d{2})$/, "$1.$2.$3.$4") : "—");

export function ServiceModelsPage() {
  const list = useServiceModels();
  const [editing, setEditing] = useState<ServiceModel | "new" | null>(null);
  const items = list.data ?? [];
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Modelos de serviço</h1>
          <p>Parâmetros fiscais reutilizáveis. Alterações valem apenas para emissões futuras.</p>
        </div>
        <button className="btn btn-primary" onClick={() => setEditing("new")}><Icon.plus /> Novo modelo</button>
      </div>
      <div className="card">
        {list.isLoading ? <Loading /> : list.error ? <div className="card-pad"><ErrorAlert error={list.error} /></div> : items.length === 0 ? <Empty title="Nenhum modelo" /> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Modelo</th><th>Trib. nacional</th><th>NBS</th><th>ISSQN</th><th>Status</th><th /></tr></thead>
              <tbody>
                {items.map((m) => (
                  <tr key={m.id}>
                    <td><div className="cell-title">{m.name}</div><div className="subtle clamp">{m.default_description}</div></td>
                    <td className="mono">{fmtCTrib(m.national_tax_code)}</td>
                    <td className="mono">{fmtNbs(m.nbs_code)}</td>
                    <td>{m.issqn_tax_type === "1" ? "Tributável" : `Tipo ${m.issqn_tax_type}`} · {m.issqn_withholding_type === "1" ? "não retido" : "retido"}</td>
                    <td><span className={`badge ${m.is_active ? "b-ok" : "b-neutral"}`}>{m.is_active ? "Ativo" : "Inativo"}</span></td>
                    <td style={{ textAlign: "right" }}><button className="btn btn-sm" onClick={() => setEditing(m)}>Editar</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {editing && <ModelModal model={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}

function ModelModal({ model, onClose }: { model: ServiceModel | null; onClose: () => void }) {
  const save = useSaveServiceModel();
  const toast = useToast();
  const [f, setF] = useState<ServiceModelPayload>(
    model ?? {
      name: "", national_tax_code: "", nbs_code: null, municipal_tax_code: null, default_description: "",
      issqn_tax_type: "1", issqn_withholding_type: "1", incidence_city_ibge: null, is_active: true,
    },
  );
  const submit = () => save.mutate({ id: model?.id, body: f }, { onSuccess: () => { toast("ok", "Modelo salvo."); onClose(); } });
  return (
    <Modal title={model ? "Editar modelo" : "Novo modelo"} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancelar</button><button className="btn btn-primary" onClick={submit} disabled={save.isPending}>Salvar</button></>}>
      <div className="form-grid">
        <div className="field"><label htmlFor="sn">Nome</label><input id="sn" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></div>
        <div className="field span-4"><label htmlFor="sc">Cód. tributação nacional</label><input id="sc" placeholder="08.02.01" value={f.national_tax_code} onChange={(e) => setF({ ...f, national_tax_code: e.target.value })} /></div>
        <div className="field span-4"><label htmlFor="sb">NBS</label><input id="sb" placeholder="1.2205.19.00" value={f.nbs_code ?? ""} onChange={(e) => setF({ ...f, nbs_code: e.target.value || null })} /></div>
        <div className="field span-4"><label htmlFor="sm">Cód. tributação municipal</label><input id="sm" placeholder="opcional (3 dígitos)" value={f.municipal_tax_code ?? ""} onChange={(e) => setF({ ...f, municipal_tax_code: e.target.value || null })} /></div>
        <div className="field span-6"><label htmlFor="st">Tributação do ISSQN</label>
          <select id="st" value={f.issqn_tax_type} onChange={(e) => setF({ ...f, issqn_tax_type: e.target.value as ServiceModelPayload["issqn_tax_type"] })}>
            <option value="1">1 - Operação tributável</option><option value="2">2 - Imunidade</option><option value="3">3 - Exportação</option><option value="4">4 - Não incidência</option>
          </select></div>
        <div className="field span-6"><label htmlFor="sr">Retenção do ISSQN</label>
          <select id="sr" value={f.issqn_withholding_type} onChange={(e) => setF({ ...f, issqn_withholding_type: e.target.value as ServiceModelPayload["issqn_withholding_type"] })}>
            <option value="1">1 - Não retido</option><option value="2">2 - Retido pelo tomador</option><option value="3">3 - Retido pelo intermediário</option>
          </select>
          <span className="hint">Mantenha "Não retido". A retenção pelo tomador é definida no cadastro do cliente (Clientes → Editar → Tributação).</span>
          {(f.issqn_withholding_type !== "1" || f.issqn_tax_type !== "1") && <span className="hint">A emissão aceita apenas operação tributável com o modelo "Não retido".</span>}
        </div>
        <div className="field span-6"><label htmlFor="si">Local da prestação (IBGE)</label><input id="si" placeholder="vazio = município do emitente" value={f.incidence_city_ibge ?? ""} onChange={(e) => setF({ ...f, incidence_city_ibge: e.target.value || null })} /></div>
        <div className="field"><label htmlFor="sd">Descrição padrão</label><textarea id="sd" maxLength={2000} value={f.default_description} onChange={(e) => setF({ ...f, default_description: e.target.value })} /></div>
        <div className="field"><label className="check"><input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} /> Ativo</label></div>
      </div>
      <ErrorAlert error={save.error} />
    </Modal>
  );
}
