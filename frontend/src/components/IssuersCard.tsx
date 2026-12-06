import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useCreateIssuer, useIssuers, useSetIssuerActive } from "../api/hooks";
import { issuerShortName, useIssuerContext } from "../context/IssuerContext";
import { formatTaxId } from "../lib/format";
import type { IssuerPayload } from "../types/api";
import { IssuerFields, REGIME_LABEL, normalizeIssuer } from "./IssuerFields";
import { ErrorAlert, Loading, Modal, apiMessage, useToast } from "./ui";

const EMPTY: IssuerPayload = {
  legal_name: "",
  cnpj: "",
  municipal_registration: null,
  city: "",
  uf: "",
  ibge_code: "",
  zip_code: null,
  address: null,
  email: null,
  phone: null,
  simples_option: "3",
  tax_regime: "1",
  special_tax_regime: "0",
  total_tax_sn_percent: null,
  issqn_sn_rate_percent: null,
  dps_series: "1",
  email_subject_template: null,
  email_body_template: null,
  display_name: null,
  email_from_name: null,
  email_reply_to: null,
};

/** Lista de empresas emitentes (Configurações): cadastrar, selecionar e ativar/desativar. Não há exclusão. */
export function IssuersCard() {
  const issuers = useIssuers();
  const setActive = useSetIssuerActive();
  const ctx = useIssuerContext();
  const toast = useToast();
  const [creating, setCreating] = useState(false);

  const toggle = (id: number, name: string, active: boolean) => {
    const efeito = active
      ? "Ela volta a aparecer no seletor e a poder emitir."
      : "Ela some do seletor e não poderá emitir até ser reativada (os dados são mantidos).";
    if (!window.confirm(`${active ? "Reativar" : "Desativar"} a empresa ${name}?\n\n${efeito}`)) return;
    setActive.mutate(
      { id, active },
      { onSuccess: () => toast("ok", active ? "Empresa reativada." : "Empresa desativada."), onError: (e) => toast("error", apiMessage(e)) },
    );
  };

  return (
    <div className="card card-pad">
      <div className="row" style={{ marginBottom: 12 }}>
        <h2>Empresas emitentes</h2>
        <span className="spacer" />
        <button className="btn btn-sm" onClick={() => setCreating(true)}>Nova empresa</button>
      </div>
      <p className="subtle" style={{ marginTop: 0 }}>
        Cada empresa tem seus próprios clientes, modelos, recorrências, numeração de DPS e certificado A1. Empresas não
        são excluídas, apenas desativadas. A empresa marcada como padrão é usada quando nenhuma é indicada.
      </p>
      {issuers.isLoading ? <Loading /> : <ErrorAlert error={issuers.error} />}
      {issuers.data && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Empresa</th><th>Regime</th><th>Certificado A1</th><th>E-mail automático</th><th>Situação</th><th><span className="sr-only">Ações</span></th></tr>
            </thead>
            <tbody>
              {issuers.data.map((i) => (
                <tr key={i.id}>
                  <td>{issuerShortName(i)} <span className="subtle">{i.legal_name}</span><div className="mono subtle">{formatTaxId(i.cnpj)}</div></td>
                  <td>{REGIME_LABEL[i.simples_option]}</td>
                  <td>{i.certificate_configured ? <span className="badge b-ok">Configurado</span> : <span className="badge b-warn">Não configurado</span>}</td>
                  <td>{i.email_auto_enabled ? <span className="badge b-ok">Ligado</span> : <span className="badge b-neutral">Desligado</span>}</td>
                  <td>
                    {i.is_default && <span className="badge b-info">Padrão</span>}{" "}
                    {i.is_active ? <span className="badge b-ok">Ativa</span> : <span className="badge b-neutral">Inativa</span>}
                    {ctx.issuerId === i.id && <> <span className="badge b-accent">Selecionada</span></>}
                  </td>
                  <td className="actions">
                    {i.is_active && ctx.issuerId !== i.id && (
                      <button className="btn btn-sm" aria-label={`Selecionar ${issuerShortName(i)}`} onClick={() => ctx.select(i.id)}>Selecionar</button>
                    )}{" "}
                    {!i.is_default && (
                      <button className="btn btn-ghost btn-sm" disabled={setActive.isPending} aria-label={`${i.is_active ? "Desativar" : "Reativar"} ${issuerShortName(i)}`} onClick={() => toggle(i.id, issuerShortName(i), !i.is_active)}>
                        {i.is_active ? "Desativar" : "Reativar"}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {creating && <NewIssuerModal onClose={() => setCreating(false)} />}
    </div>
  );
}

function NewIssuerModal({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const create = useCreateIssuer();
  const ctx = useIssuerContext();
  const toast = useToast();
  const [f, setF] = useState<IssuerPayload>(EMPTY);

  const submit = async () => {
    try {
      const created = await create.mutateAsync(normalizeIssuer(f));
      await qc.refetchQueries({ queryKey: ["issuers"] }); // a nova empresa precisa estar na lista antes de ser selecionada
      toast("ok", "Empresa criada com o envio automático de e-mail desligado. Falta colocar o certificado A1.");
      ctx.select(created.id);
      onClose();
    } catch {
      /* o erro aparece no ErrorAlert do formulário */
    }
  };

  return (
    <Modal
      title="Nova empresa emitente"
      onClose={onClose}
      width={860}
      footer={
        <>
          <button className="btn" onClick={onClose} disabled={create.isPending}>Cancelar</button>
          <button className="btn btn-primary" onClick={submit} disabled={create.isPending}>{create.isPending ? "Salvando…" : "Cadastrar empresa"}</button>
        </>
      }
    >
      <div className="stack">
        <ErrorAlert error={create.error} />
        <IssuerFields f={f} onChange={(p) => setF((cur) => ({ ...cur, ...p }))} idPrefix="n-" />
        <div className="subtle">
          Depois de cadastrar, coloque o certificado A1 da empresa em <span className="mono">secrets/emitentes/&lt;CNPJ&gt;/</span>{" "}
          (arquivos <span className="mono">cert.pfx</span> e <span className="mono">password</span>) e faça uma nota de teste
          na homologação antes de emitir em produção.
        </div>
      </div>
    </Modal>
  );
}
