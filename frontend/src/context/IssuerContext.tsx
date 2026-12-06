import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { ErrorAlert, Loading, useToast } from "../components/ui";
import { getIssuerId, setIssuerId } from "../lib/issuer";
import type { Issuer } from "../types/api";

interface IssuerCtx {
  /** Empresas ativas. */
  issuers: Issuer[];
  /** Empresa selecionada (nunca nula depois de carregar). */
  issuer: Issuer | null;
  issuerId: number | null;
  /** Há mais de uma empresa ativa: o seletor aparece. */
  multi: boolean;
  select: (id: number) => void;
}

const Ctx = createContext<IssuerCtx>({ issuers: [], issuer: null, issuerId: null, multi: false, select: () => undefined });

export const useIssuerContext = () => useContext(Ctx);
/** Id do emitente da aba, para compor as chaves de cache (fora do provedor: null). */
export const useIssuerId = () => useContext(Ctx).issuerId;

/** Nome curto: rótulo cadastrado ou a primeira palavra da razão social (hoje: "ENTHUS"). */
export const issuerShortName = (i: Pick<Issuer, "display_name" | "legal_name"> | null | undefined): string =>
  i ? i.display_name?.trim() || i.legal_name.split(" ")[0] : "";

export function IssuerProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const toast = useToast();
  const list = useQuery({ queryKey: ["issuers"], queryFn: () => api.get<Issuer[]>("/api/issuers"), staleTime: 30_000 });
  const active = useMemo(() => (list.data ?? []).filter((i) => i.is_active), [list.data]);
  const [wanted, setWanted] = useState<number | null>(() => getIssuerId());

  const fallback = active.find((i) => i.is_default) ?? active[0] ?? null;
  const issuer = active.find((i) => i.id === wanted) ?? fallback;

  // Sincroniza o armazenamento ANTES dos filhos consultarem a API (o cabeçalho X-Issuer-Id sai dele).
  if (issuer && getIssuerId() !== issuer.id) setIssuerId(issuer.id);

  // EC02: a empresa lembrada foi desativada/removida -> volta para a padrão e avisa.
  useEffect(() => {
    if (issuer && wanted !== null && wanted !== issuer.id) {
      toast("info", `A empresa selecionada não está mais disponível; usando ${issuerShortName(issuer)}.`);
      setWanted(issuer.id);
    }
  }, [issuer, wanted, toast]);

  const select = useCallback(
    (id: number) => {
      void qc.cancelQueries(); // respostas em andamento da empresa anterior não podem cair no cache da nova
      setIssuerId(id);
      setWanted(id);
      const target = active.find((i) => i.id === id);
      if (target) toast("info", `Agora operando por ${issuerShortName(target)}.`); // anunciado (aria-live)
    },
    [qc, active, toast],
  );

  const value = useMemo<IssuerCtx>(
    () => ({ issuers: active, issuer, issuerId: issuer?.id ?? null, multi: active.length > 1, select }),
    [active, issuer, select],
  );

  if (list.isLoading) return <Loading label="Carregando empresas…" />;
  if (list.error) {
    return (
      <div className="main" role="alert">
        <ErrorAlert error={list.error} title="Não foi possível carregar as empresas emitentes" />
        <div className="row" style={{ gap: 8, marginTop: 12 }}>
          <button className="btn btn-primary" onClick={() => void list.refetch()}>Tentar de novo</button>
          <button
            className="btn"
            onClick={() => api.post("/api/auth/logout").finally(() => window.location.assign("/login"))}
          >
            Sair
          </button>
        </div>
      </div>
    );
  }
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
