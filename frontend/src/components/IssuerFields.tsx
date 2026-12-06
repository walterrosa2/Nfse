import { formatTaxId, onlyDigits } from "../lib/format";
import type { IssuerPayload } from "../types/api";

type Patch = Partial<IssuerPayload>;

/** Corpo enviado à API: percentuais com 2 casas; MEI não envia regime de apuração nem percentuais do Simples. */
export function normalizeIssuer(f: IssuerPayload): IssuerPayload {
  if (f.simples_option === "2") {
    return { ...f, tax_regime: null, total_tax_sn_percent: null, issqn_sn_rate_percent: null };
  }
  return {
    ...f,
    total_tax_sn_percent: f.total_tax_sn_percent ? Number(f.total_tax_sn_percent).toFixed(2) : null,
    issqn_sn_rate_percent: f.issqn_sn_rate_percent ? Number(f.issqn_sn_rate_percent).toFixed(2) : null,
  };
}

export const REGIME_LABEL: Record<string, string> = { "1": "Não optante", "2": "MEI", "3": "ME/EPP" };

interface Props {
  f: IssuerPayload;
  onChange: (patch: Patch) => void;
  /** Prefixo dos ids (evita duplicar ids quando o formulário aparece em um modal sobre a página). */
  idPrefix?: string;
  /** Depois da 1ª emissão, CNPJ e município não podem mais ser alterados. */
  lockIdentity?: boolean;
  /** Mostra o 'nome curto' do seletor (sem sentido enquanto há uma só empresa). */
  showDisplayName?: boolean;
}

/** Campos da empresa emitente, compartilhados entre Configurações e o cadastro de nova empresa. */
export function IssuerFields({ f, onChange, idPrefix = "", lockIdentity = false, showDisplayName = true }: Props) {
  const id = (s: string) => `${idPrefix}${s}`;
  const set = <K extends keyof IssuerPayload>(k: K, v: IssuerPayload[K]) => onChange({ [k]: v } as Patch);
  const mei = f.simples_option === "2";
  const changeSimples = (v: IssuerPayload["simples_option"]) =>
    onChange(
      v === "2"
        ? { simples_option: v, tax_regime: null, total_tax_sn_percent: null, issqn_sn_rate_percent: null }
        : v === "3"
          ? { simples_option: v, tax_regime: f.tax_regime ?? "1" }
          : { simples_option: v },
    );

  return (
    <div className="form-grid">
      <div className="field span-8"><label htmlFor={id("il")}>Razão social</label><input id={id("il")} value={f.legal_name} onChange={(e) => set("legal_name", e.target.value)} /></div>
      <div className="field span-4"><label htmlFor={id("ic")}>CNPJ</label>
        <input id={id("ic")} value={formatTaxId(f.cnpj)} disabled={lockIdentity} onChange={(e) => set("cnpj", onlyDigits(e.target.value))} />
        {lockIdentity && <span className="hint">Bloqueado: já houve emissão (ou reserva de número de DPS) por esta empresa; vale também para município, UF e IBGE.</span>}</div>
      <div className="field span-4"><label htmlFor={id("im")}>Inscrição municipal</label><input id={id("im")} value={f.municipal_registration ?? ""} onChange={(e) => set("municipal_registration", e.target.value || null)} />
        <span className="hint">Obrigatória se houver cadastro complementar no CNC do município.</span></div>
      <div className="field span-4"><label htmlFor={id("ci")}>Município</label><input id={id("ci")} value={f.city} disabled={lockIdentity} onChange={(e) => set("city", e.target.value)} /></div>
      <div className="field span-2"><label htmlFor={id("iu")}>UF</label><input id={id("iu")} maxLength={2} value={f.uf} disabled={lockIdentity} onChange={(e) => set("uf", e.target.value.toUpperCase())} /></div>
      <div className="field span-2"><label htmlFor={id("ib")}>IBGE</label><input id={id("ib")} value={f.ibge_code} disabled={lockIdentity} onChange={(e) => set("ibge_code", onlyDigits(e.target.value))} /></div>
      <div className="field span-6"><label htmlFor={id("ie")}>E-mail</label><input id={id("ie")} type="email" value={f.email ?? ""} onChange={(e) => set("email", e.target.value || null)} /></div>
      <div className="field span-6"><label htmlFor={id("ip")}>Telefone</label><input id={id("ip")} value={f.phone ?? ""} onChange={(e) => set("phone", e.target.value || null)} /></div>
      <div className="field span-4"><label htmlFor={id("is")}>Simples Nacional</label>
        <select id={id("is")} value={f.simples_option} onChange={(e) => changeSimples(e.target.value as IssuerPayload["simples_option"])}>
          <option value="3">3 - Optante ME/EPP</option><option value="2">2 - MEI</option><option value="1">1 - Não optante</option>
        </select></div>
      {f.simples_option !== "3" && !mei ? null : mei ? (
        <div className="field span-8">
          <div className="alert alert-info" role="note">
            <strong>MEI:</strong> a DPS vai com opSimpNac=2, sem regime de apuração e sem percentual de tributos
            (indTotTrib=0). ISS retido pelo tomador não é permitido para MEI.
          </div>
        </div>
      ) : (
        <>
          <div className="field span-4"><label htmlFor={id("ir")}>Regime de apuração (SN)</label>
            <select id={id("ir")} value={f.tax_regime ?? ""} onChange={(e) => set("tax_regime", (e.target.value || null) as IssuerPayload["tax_regime"])}>
              <option value="1">1 - Tributos federais e municipal pelo SN</option>
              <option value="2">2 - Federais pelo SN, ISSQN fora</option>
              <option value="3">3 - Federais e municipal fora do SN</option>
            </select></div>
          <div className="field span-4"><label htmlFor={id("ip2")}>Tributos aprox. do SN (%)</label>
            <input id={id("ip2")} inputMode="decimal" placeholder="ex.: 6,00" value={f.total_tax_sn_percent?.replace(".", ",") ?? ""}
              onChange={(e) => { const v = e.target.value.replace(",", "."); set("total_tax_sn_percent", v === "" ? null : v); }} />
            <span className="hint">Campo pTotTribSN da DPS (alíquota efetiva do Simples).</span></div>
          <div className="field span-4"><label htmlFor={id("iss")}>Alíquota do ISS no Simples (%)</label>
            <input id={id("iss")} inputMode="decimal" placeholder="ex.: 3,06" value={f.issqn_sn_rate_percent?.replace(".", ",") ?? ""}
              onChange={(e) => { const v = e.target.value.replace(",", "."); set("issqn_sn_rate_percent", v === "" ? null : v); }} />
            <span className="hint">Usada só nas notas de clientes com ISS retido (pAliq), de 1,80% a 5,00%. Atualize quando mudar a faixa do PGDAS-D.</span></div>
        </>
      )}
      <div className="field span-4"><label htmlFor={id("id")}>Série da DPS</label><input id={id("id")} value={f.dps_series} onChange={(e) => set("dps_series", onlyDigits(e.target.value))} />
        <span className="hint">1 a 49999 = emissão por aplicativo próprio.</span></div>
      {showDisplayName && (<div className="field span-4"><label htmlFor={id("dn")}>Nome curto (seletor)</label><input id={id("dn")} maxLength={60} value={f.display_name ?? ""} onChange={(e) => set("display_name", e.target.value || null)} />
        <span className="hint">Aparece no seletor de empresa. Em branco: primeira palavra da razão social.</span></div>)}
    </div>
  );
}
