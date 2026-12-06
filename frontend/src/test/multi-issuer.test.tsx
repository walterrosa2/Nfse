import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { api } from "../api/client";
import { IssuersCard } from "../components/IssuersCard";
import { Layout } from "../components/Layout";
import { Modal, ToastProvider } from "../components/ui";
import { IssuerProvider } from "../context/IssuerContext";
import { getIssuerId, setIssuerId } from "../lib/issuer";
import { SettingsPage } from "../pages/SettingsPage";
import type { Issuer } from "../types/api";

const ENTHUS: Issuer = {
  id: 1, legal_name: "ENTHUS CONSULTORIA LTDA", cnpj: "10000001000190", municipal_registration: null, city: "Uberlândia",
  uf: "MG", ibge_code: "3170206", zip_code: null, address: null, email: "ia@enthus.test", phone: null,
  simples_option: "3", tax_regime: "1", special_tax_regime: "0", total_tax_sn_percent: "6.00", issqn_sn_rate_percent: "3.06",
  dps_series: "1", email_subject_template: null, email_body_template: null, display_name: null, email_from_name: null,
  email_reply_to: null, environment: "producao", missing_fields: [], updated_at: "2026-11-18T10:00:00Z",
  is_default: true, is_active: true, email_auto_enabled: true, certificate_configured: true, has_issued: true,
} as unknown as Issuer;
const EMPRESA_B: Issuer = {
  ...ENTHUS, id: 2, legal_name: "EMPRESA B LTDA", cnpj: "11222333000181", display_name: "Empresa B", simples_option: "2",
  tax_regime: null, total_tax_sn_percent: null, issqn_sn_rate_percent: null, is_default: false, email_auto_enabled: false,
  certificate_configured: false, has_issued: false,
};
const SYSTEM = {
  app_version: "0.4.0", nfse_env: "homologacao", nfse_provider: "mock", tp_amb: "2", xsd_version: "v1.01", layout_version: "1.01",
  certificate_configured: false, certificate: null, certificate_error: null, email_enabled: false, email_from: null,
  email_redirect_to: null, danfse_source: "local", issuer_id: 1,
};

type Handler = (init: RequestInit) => unknown;
function mockApi(routes: Record<string, Handler | unknown>) {
  const calls: Array<{ method: string; path: string; init: RequestInit }> = [];
  const f = vi.fn((url: string, init: RequestInit = {}) => {
    const path = url.split("?")[0];
    const method = init.method ?? "GET";
    calls.push({ method, path, init });
    const key = `${method} ${path}`;
    if (!(key in routes)) {
      return Promise.resolve(new Response(JSON.stringify({ code: "HTTP_404", message: `sem rota ${key}` }), { status: 404 }));
    }
    const v = routes[key];
    const data = typeof v === "function" ? (v as Handler)(init) : v;
    return Promise.resolve(new Response(JSON.stringify(data), { status: 200, headers: { "Content-Type": "application/json" } }));
  });
  vi.stubGlobal("fetch", f);
  return { calls };
}

const headerOf = (init: RequestInit, name: string) => (init.headers as Record<string, string> | undefined)?.[name];

function shell(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <ToastProvider>{ui}</ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function appShell() {
  return shell(
    <IssuerProvider>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<div>conteúdo da página</div>} />
        </Route>
      </Routes>
    </IssuerProvider>,
  );
}

const baseRoutes = (issuers: Issuer[]) => ({
  "GET /api/auth/me": { id: 1, email: "admin@enthus.test" },
  "GET /api/system": SYSTEM,
  "GET /api/issuers": issuers,
});

beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
  setIssuerId(null);
});
afterEach(() => vi.restoreAllMocks());

describe("emitente na requisição", () => {
  it("envia X-Issuer-Id quando há empresa selecionada e nada quando não há", async () => {
    const { calls } = mockApi({ "GET /api/x": {} });
    await api.get("/api/x");
    expect(headerOf(calls[0].init, "X-Issuer-Id")).toBeUndefined();
    setIssuerId(7);
    await api.get("/api/x");
    expect(headerOf(calls[1].init, "X-Issuer-Id")).toBe("7");
  });

  it("a escolha é lembrada na aba e como última escolha", () => {
    setIssuerId(3);
    expect(sessionStorage.getItem("nfse_issuer_id")).toBe("3");
    expect(localStorage.getItem("nfse_issuer_last")).toBe("3");
    expect(getIssuerId()).toBe(3);
  });
});

describe("seletor de empresa (CA04, CA09)", () => {
  it("com uma só empresa a tela fica como hoje: sem seletor e a marca continua ENTHUS", async () => {
    mockApi(baseRoutes([ENTHUS]));
    appShell();
    expect(await screen.findByText("conteúdo da página")).toBeInTheDocument();
    expect(screen.queryByLabelText("Empresa emissora")).not.toBeInTheDocument();
    expect(screen.getByText("ENTHUS")).toBeInTheDocument();
  });

  it("com duas empresas mostra o seletor; trocar remonta a página e passa a enviar o novo emitente", async () => {
    const { calls } = mockApi(baseRoutes([ENTHUS, EMPRESA_B]));
    appShell();
    const select = await screen.findByLabelText("Empresa emissora");
    expect(select).toHaveValue("1"); // padrão
    await waitFor(() => expect(calls.some((c) => c.path === "/api/system" && headerOf(c.init, "X-Issuer-Id") === "1")).toBe(true));

    await userEvent.selectOptions(select, "2");
    await waitFor(() => expect(calls.some((c) => c.path === "/api/system" && headerOf(c.init, "X-Issuer-Id") === "2")).toBe(true));
    expect(screen.getByLabelText("Empresa emissora")).toHaveValue("2");
    expect(screen.getByText("Empresa B", { selector: ".brand-name" })).toBeInTheDocument();
    expect(getIssuerId()).toBe(2);
    expect(sessionStorage.getItem("nfse_issuer_id")).toBe("2");
  });

  it("EC02: a empresa lembrada foi desativada -> volta para a padrão e avisa", async () => {
    setIssuerId(99);
    const { calls } = mockApi(baseRoutes([ENTHUS, EMPRESA_B]));
    appShell();
    expect(await screen.findByText(/não está mais disponível/)).toBeInTheDocument();
    expect(getIssuerId()).toBe(1);
    await waitFor(() => expect(calls.some((c) => c.path === "/api/system" && headerOf(c.init, "X-Issuer-Id") === "1")).toBe(true));
    expect(calls.some((c) => c.path === "/api/system" && headerOf(c.init, "X-Issuer-Id") === "99")).toBe(false);
  });

  it("empresa inativa não aparece no seletor", async () => {
    mockApi(baseRoutes([ENTHUS, { ...EMPRESA_B, is_active: false }]));
    appShell();
    expect(await screen.findByText("conteúdo da página")).toBeInTheDocument();
    expect(screen.queryByLabelText("Empresa emissora")).not.toBeInTheDocument();
  });
});

describe("Configurações do emitente (ENTHUS inalterada e MEI)", () => {
  const settingsRoutes = (issuer: Issuer, extra: Record<string, Handler | unknown> = {}) => ({
    "GET /api/issuer": issuer,
    "GET /api/system": SYSTEM,
    "GET /api/issuers": [ENTHUS],
    ...extra,
  });

  it("ME/EPP: mostra os três campos e o corpo salvo é o de sempre", async () => {
    let body: Record<string, unknown> = {};
    mockApi(settingsRoutes(ENTHUS, { "PUT /api/issuer": (init: RequestInit) => { body = JSON.parse(init.body as string); return ENTHUS; } }));
    shell(<SettingsPage />);
    expect(await screen.findByLabelText("Regime de apuração (SN)")).toHaveValue("1");
    expect(screen.getByLabelText("Tributos aprox. do SN (%)")).toHaveValue("6,00");
    expect(screen.getByLabelText("Alíquota do ISS no Simples (%)")).toHaveValue("3,06");
    await userEvent.click(screen.getByRole("button", { name: "Salvar emitente" }));
    await waitFor(() => expect(body.legal_name).toBe("ENTHUS CONSULTORIA LTDA"));
    expect(body).toMatchObject({ simples_option: "3", tax_regime: "1", total_tax_sn_percent: "6.00", issqn_sn_rate_percent: "3.06" });
    for (const campo of ["id", "is_default", "is_active", "certificate_configured", "has_issued", "missing_fields", "environment"]) {
      expect(body).not.toHaveProperty(campo);
    }
  });

  it("MEI: esconde regime, pTotTribSN e alíquota; salva com null; voltar para ME/EPP repõe o regime", async () => {
    let body: Record<string, unknown> = {};
    mockApi(settingsRoutes(ENTHUS, { "PUT /api/issuer": (init: RequestInit) => { body = JSON.parse(init.body as string); return ENTHUS; } }));
    shell(<SettingsPage />);
    const simples = await screen.findByLabelText("Simples Nacional");
    await userEvent.selectOptions(simples, "2");
    expect(screen.queryByLabelText("Regime de apuração (SN)")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Tributos aprox. do SN (%)")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Alíquota do ISS no Simples (%)")).not.toBeInTheDocument();
    expect(screen.getByText(/MEI:/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Salvar emitente" }));
    await waitFor(() => expect(body.simples_option).toBe("2"));
    expect(body).toMatchObject({ tax_regime: null, total_tax_sn_percent: null, issqn_sn_rate_percent: null });

    await userEvent.selectOptions(screen.getByLabelText("Simples Nacional"), "3");
    expect(screen.getByLabelText("Regime de apuração (SN)")).toHaveValue("1");
  });

  it("CNPJ e município ficam bloqueados depois da primeira emissão", async () => {
    mockApi(settingsRoutes(ENTHUS));
    shell(<SettingsPage />);
    expect(await screen.findByLabelText("CNPJ")).toBeDisabled();
    expect(screen.getByLabelText("Município")).toBeDisabled();
    expect(screen.getByText(/Bloqueado: já houve emissão/)).toBeInTheDocument();
  });
});

describe("Empresas emitentes (cadastro)", () => {
  it("lista as empresas, com regime, certificado e envio automático", async () => {
    mockApi({ "GET /api/issuers": [ENTHUS, EMPRESA_B] });
    shell(<IssuersCard />);
    expect(await screen.findByText("EMPRESA B LTDA")).toBeInTheDocument();
    expect(screen.getByText("MEI")).toBeInTheDocument();
    expect(screen.getByText("ME/EPP")).toBeInTheDocument();
    expect(screen.getByText("Padrão")).toBeInTheDocument();
    expect(screen.getAllByText("Não configurado")).toHaveLength(1);
    // a empresa padrão não pode ser desativada
    expect(screen.getAllByRole("button", { name: /Desativar/ })).toHaveLength(1);
  });

  it("cadastra uma empresa MEI sem regime nem percentuais do Simples", async () => {
    let body: Record<string, unknown> = {};
    mockApi({
      "GET /api/issuers": [ENTHUS],
      "POST /api/issuers": (init: RequestInit) => { body = JSON.parse(init.body as string); return { ...EMPRESA_B, id: 5 }; },
    });
    shell(<IssuersCard />);
    await userEvent.click(await screen.findByRole("button", { name: "Nova empresa" }));
    await userEvent.type(screen.getByLabelText("Razão social"), "EMPRESA B LTDA");
    await userEvent.type(screen.getByLabelText("CNPJ"), "11222333000181");
    await userEvent.type(screen.getByLabelText("Município"), "Uberlândia");
    await userEvent.type(screen.getByLabelText("UF"), "mg");
    await userEvent.type(screen.getByLabelText("IBGE"), "3170206");
    await userEvent.selectOptions(screen.getByLabelText("Simples Nacional"), "2");
    await userEvent.click(screen.getByRole("button", { name: "Cadastrar empresa" }));
    await waitFor(() => expect(body.legal_name).toBe("EMPRESA B LTDA"));
    expect(body).toMatchObject({
      cnpj: "11222333000181", uf: "MG", simples_option: "2", tax_regime: null, total_tax_sn_percent: null,
      issqn_sn_rate_percent: null, dps_series: "1",
    });
    expect(await screen.findByText(/envio automático de e-mail desligado/)).toBeInTheDocument();
  });

  it("mostra o erro do servidor quando o CNPJ já existe", async () => {
    mockApi({ "GET /api/issuers": [ENTHUS] });
    vi.stubGlobal(
      "fetch",
      vi.fn((_url: string, init: RequestInit = {}) =>
        Promise.resolve(
          init.method === "POST"
            ? new Response(JSON.stringify({ code: "DOMAIN_ERROR", message: "Já existe emitente com este CNPJ." }), { status: 409 })
            : new Response(JSON.stringify([ENTHUS]), { status: 200 }),
        ),
      ),
    );
    shell(<IssuersCard />);
    await userEvent.click(await screen.findByRole("button", { name: "Nova empresa" }));
    await userEvent.click(screen.getByRole("button", { name: "Cadastrar empresa" }));
    expect(await screen.findByText("Já existe emitente com este CNPJ.")).toBeInTheDocument();
  });
});


describe("correções da revisão (acessibilidade e robustez)", () => {
  it("o seletor mostra o CNPJ no rótulo da opção e a troca é anunciada", async () => {
    mockApi(baseRoutes([ENTHUS, EMPRESA_B]));
    appShell();
    const select = await screen.findByLabelText("Empresa emissora");
    expect(screen.getByRole("option", { name: /Empresa B · 11\.222\.333\/0001-81/ })).toBeInTheDocument();
    await userEvent.selectOptions(select, "2");
    expect(await screen.findByText("Agora operando por Empresa B.")).toBeInTheDocument();
  });

  it("falha ao carregar as empresas oferece 'Tentar de novo' e 'Sair' em vez de travar o app", async () => {
    let falha = true;
    const base = baseRoutes([ENTHUS]);
    mockApi({ ...base, "GET /api/issuers": () => { if (falha) throw new Error("x"); return [ENTHUS]; } });
    // a rota que lança vira Promise rejeitada -> rede indisponível
    appShell();
    expect(await screen.findByRole("button", { name: "Tentar de novo" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sair" })).toBeInTheDocument();
    falha = false;
    await userEvent.click(screen.getByRole("button", { name: "Tentar de novo" }));
    expect(await screen.findByText("conteúdo da página")).toBeInTheDocument();
  });

  it("Modal prende o foco (Tab e Shift+Tab não saem) e devolve o foco ao fechar", async () => {
    function Host() {
      const [open, setOpen] = useState(false);
      return (
        <>
          <button onClick={() => setOpen(true)}>abrir</button>
          <button>fora do modal</button>
          {open && (
            <Modal title="Teste" onClose={() => setOpen(false)} footer={<button>último</button>}>
              <input aria-label="campo" />
            </Modal>
          )}
        </>
      );
    }
    render(<Host />);
    const abrir = screen.getByRole("button", { name: "abrir" });
    await userEvent.click(abrir);
    const dialog = screen.getByRole("dialog");
    const ultimo = screen.getByRole("button", { name: "último" });
    ultimo.focus();
    await userEvent.tab();
    expect(dialog).toContainElement(document.activeElement as HTMLElement); // deu a volta, não saiu
    expect(screen.getByRole("button", { name: "fora do modal" })).not.toHaveFocus();
    await userEvent.tab({ shift: true });
    expect(dialog).toContainElement(document.activeElement as HTMLElement);
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(abrir).toHaveFocus();
  });

  it("com uma só empresa o 'nome curto do seletor' não aparece em Configurações", async () => {
    mockApi({ "GET /api/issuer": ENTHUS, "GET /api/system": SYSTEM, "GET /api/issuers": [ENTHUS] });
    shell(<SettingsPage />);
    await screen.findByLabelText("Regime de apuração (SN)");
    expect(screen.queryByLabelText("Nome curto (seletor)")).not.toBeInTheDocument();
  });

  it("'Não optante' não mostra os campos de ME/EPP", async () => {
    mockApi({ "GET /api/issuer": ENTHUS, "GET /api/system": SYSTEM, "GET /api/issuers": [ENTHUS] });
    shell(<SettingsPage />);
    await userEvent.selectOptions(await screen.findByLabelText("Simples Nacional"), "1");
    expect(screen.queryByLabelText("Regime de apuração (SN)")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Tributos aprox. do SN (%)")).not.toBeInTheDocument();
  });
});
