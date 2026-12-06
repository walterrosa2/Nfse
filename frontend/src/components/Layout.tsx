import { useIsMutating } from "@tanstack/react-query";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useLogout, useMe, useSystem } from "../api/hooks";
import { issuerShortName, useIssuerContext } from "../context/IssuerContext";
import { formatTaxId } from "../lib/format";
import { Icon } from "./ui";

const LINKS = [
  { to: "/", label: "Emissão mensal", icon: Icon.calendar, end: true },
  { to: "/historico", label: "Histórico", icon: Icon.history },
  { to: "/clientes", label: "Clientes", icon: Icon.users },
  { to: "/recorrencias", label: "Recorrências", icon: Icon.repeat },
  { to: "/modelos", label: "Modelos de serviço", icon: Icon.layers },
  { to: "/configuracoes", label: "Configurações", icon: Icon.settings },
];

export function Layout() {
  const me = useMe();
  const sys = useSystem();
  const logout = useLogout();
  const nav = useNavigate();
  const env = sys.data?.nfse_env;
  const { issuer, issuers, issuerId, multi, select } = useIssuerContext();
  const busy = useIsMutating() > 0; // não troca de empresa no meio de uma emissão/gravação

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">NF</div>
          <div className="brand-name">
            {issuerShortName(issuer) || "NFS-e"}
            <small>Emissor NFS-e</small>
          </div>
        </div>
        {multi && (
          <div className="issuer-switch">
            <label htmlFor="issuer-select">Empresa emissora</label>
            <select id="issuer-select" value={issuerId ?? ""} disabled={busy} onChange={(e) => select(Number(e.target.value))}>
              {issuers.map((i) => (
                <option key={i.id} value={i.id}>{issuerShortName(i)} · {formatTaxId(i.cnpj)}</option>
              ))}
            </select>
            {issuer && <span className="mono">{formatTaxId(issuer.cnpj)}</span>}
          </div>
        )}
        <nav className="nav" aria-label="Principal">
          {LINKS.map(({ to, label, icon: I, end }) => (
            <NavLink key={to} to={to} end={end}>
              <I />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-foot">
          {env && (
            <span className={`env-pill env-${env}`} title={`tpAmb=${sys.data?.tp_amb} · provider=${sys.data?.nfse_provider}`}>
              {env === "producao" ? "Produção" : "Homologação"}
              {sys.data?.nfse_provider === "mock" ? " · simulado" : ""}
            </span>
          )}
          <span className="subtle">{me.data?.email}</span>
          <button
            className="btn btn-ghost btn-sm"
            onClick={() => logout.mutate(undefined, { onSettled: () => nav("/login") })}
          >
            <Icon.logout /> Sair
          </button>
        </div>
      </aside>
      <main className="main">
        {/* key: trocar de empresa remonta a página (estado local, seleções e filtros recomeçam limpos) */}
        <Outlet key={issuerId ?? "sem-empresa"} />
      </main>
    </div>
  );
}
