import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { ApiError } from "../api/client";
import { ErrorAlert, IssueBadge, PreIssueBadge, RegistrationBadge } from "../components/ui";
import { LoginPage } from "../pages/LoginPage";

function wrap(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("badges", () => {
  it("rótulos em português", () => {
    render(<><PreIssueBadge status="AGUARDANDO_REVISAO" /><IssueBadge status="PENDENTE_CONCILIACAO" /><RegistrationBadge status="INCOMPLETO" /></>);
    expect(screen.getByText("Aguardando revisão")).toBeInTheDocument();
    expect(screen.getByText("Pendente de conciliação")).toBeInTheDocument();
    expect(screen.getByText("Incompleto")).toBeInTheDocument();
  });

  it("ErrorAlert exibe mensagem e detalhes", () => {
    render(<ErrorAlert error={new ApiError(422, "V", "Dados inválidos.", [{ field: "x", message: "obrigatório" }])} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Dados inválidos.");
    expect(screen.getByText("x: obrigatório")).toBeInTheDocument();
  });
});

describe("LoginPage", () => {
  afterEach(() => vi.restoreAllMocks());

  it("mostra erro de credenciais inválidas", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) =>
        Promise.resolve(
          url.endsWith("/me")
            ? new Response(JSON.stringify({ code: "HTTP_401", message: "Não autenticado." }), { status: 401 })
            : new Response(JSON.stringify({ code: "HTTP_401", message: "E-mail ou senha inválidos." }), { status: 401 }),
        ),
      ),
    );
    wrap(<LoginPage />);
    await userEvent.type(screen.getByLabelText("E-mail"), "admin@enthus.test");
    await userEvent.type(screen.getByLabelText("Senha"), "errada");
    await userEvent.click(screen.getByRole("button", { name: "Entrar" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("E-mail ou senha inválidos."));
  });
});
