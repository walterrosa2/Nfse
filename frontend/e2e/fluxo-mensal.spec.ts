import { expect, test, type Page } from "@playwright/test";

// Fluxo crítico de negócio pela interface (provider mock em homologação).
// Requer: E2E_EMAIL, E2E_PASSWORD e a stack recém-iniciada (banco limpo).
const EMAIL = process.env.E2E_EMAIL ?? "";
const PASSWORD = process.env.E2E_PASSWORD ?? "";
const SHOTS = process.env.E2E_SHOTS_DIR ?? "../artifacts/screenshots";

async function shot(page: Page, name: string) {
  await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
}

test.describe.configure({ mode: "serial" });

test("rota protegida redireciona para o login", async ({ page }) => {
  await page.goto("/historico");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "Emissor NFS-e" })).toBeVisible();
  await shot(page, "01-login");
});

test("fluxo mensal completo: configurar, gerar, revisar, validar, emitir, consultar", async ({ page }) => {
  test.skip(!EMAIL || !PASSWORD, "defina E2E_EMAIL e E2E_PASSWORD");

  // Login
  await page.goto("/login");
  await page.getByLabel("E-mail").fill(EMAIL);
  await page.getByLabel("Senha").fill("senha-errada");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("alert")).toContainText("inválidos");
  await page.getByLabel("Senha").fill(PASSWORD);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: "Emissão mensal" })).toBeVisible();
  await expect(page.getByText("Homologação · simulado")).toBeVisible();

  // Emitente: cadastro inicial já completo (pTotTribSN 6% confirmado); salvar continua consistente
  await page.getByRole("link", { name: "Configurações" }).click();
  await expect(page.getByText("Pendências que bloqueiam a emissão")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "E-mail de faturamento" })).toBeVisible();
  await page.getByLabel("Tributos aprox. do SN (%)").fill("6,00");
  await page.getByRole("button", { name: "Salvar emitente" }).click();
  await expect(page.getByText("Emitente salvo e completo.")).toBeVisible();
  await shot(page, "02-configuracoes");

  // Clientes: base consolidada com incompletos sinalizados
  await page.getByRole("link", { name: "Clientes" }).click();
  await expect(page.getByText("EMPRESA ALFA CONSTRUCOES LTDA")).toBeVisible();
  await expect(page.getByText("3 incompleto(s)")).toBeVisible();
  await shot(page, "03-clientes");

  // Geração da competência corrente
  await page.getByRole("link", { name: "Emissão mensal" }).click();
  await page.getByRole("button", { name: "Gerar competência" }).click();
  await expect(page.getByText(/5 pré-emissão\(ões\) criada\(s\)/)).toBeVisible();
  await expect(page.getByText("R$ 21.500,00").first()).toBeVisible();

  // Revisão: editar o valor da EMPRESA GAMA
  const gama = page.getByRole("row", { name: /EMPRESA GAMA/ });
  await gama.getByRole("button", { name: "Editar" }).click();
  await page.getByLabel("Valor do serviço (R$)").fill("2.500,00");
  await page.getByRole("button", { name: "Salvar" }).click();
  await expect(page.getByRole("row", { name: /EMPRESA GAMA/ })).toContainText("R$ 2.500,00");

  // Validação em lote: todas as 5 com cadastro completo
  await page.getByRole("button", { name: "Validar pendentes" }).click();
  await expect(page.getByText("5 de 5 validada(s).")).toBeVisible();
  await shot(page, "04-revisao-validacao");

  // Seleção e confirmação explícita
  await page.getByRole("button", { name: "Selecionar validadas" }).click();
  await expect(page.getByText("5 selecionada(s)")).toBeVisible();
  await page.getByRole("button", { name: "Emitir selecionadas" }).click();
  const dialog = page.getByRole("dialog", { name: "Confirmar emissão" });
  await expect(dialog).toContainText("R$ 22.000,00");
  await expect(dialog.getByRole("button", { name: "Emitir 5 NFS-e" })).toBeDisabled();
  await dialog.getByLabel("Revisei valores, descrições e tomadores e autorizo a emissão.").check();
  await shot(page, "05-confirmacao");
  await dialog.getByRole("button", { name: "Emitir 5 NFS-e" }).click();

  const result = page.getByRole("dialog", { name: "Resultado da emissão" });
  await expect(result).toContainText("5 emitida(s) · 0 com pendência");
  await shot(page, "06-resultado");
  await result.getByRole("button", { name: "Fechar", exact: true }).last().click();
  await expect(page.getByRole("row", { name: /ALFA/ })).toContainText("Emitido");
  // Emitidas não podem ser editadas nem selecionadas novamente
  await expect(page.getByRole("row", { name: /ALFA/ }).getByRole("button", { name: "Editar" })).toHaveCount(0);

  // Histórico e detalhe
  await page.getByRole("link", { name: "Histórico" }).click();
  await expect(page.getByRole("row", { name: /BETA/ })).toContainText("Emitida");
  await shot(page, "07-historico");
  await page.getByRole("row", { name: /BETA/ }).getByRole("link", { name: "Abrir" }).click();
  await expect(page.getByRole("heading", { name: /NFS-e nº/ })).toBeVisible();
  await expect(page.getByRole("link", { name: "XML da NFS-e" })).toBeVisible();
  await expect(page.getByText("issue.send").first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "E-mail de faturamento" })).toBeVisible();
  await page.getByRole("button", { name: "Ver prévia" }).click();
  await expect(page.getByText("Anexos")).toBeVisible();
  await expect(page.getByRole("link", { name: "PDF da NFS-e" })).toBeVisible();
  await shot(page, "08-detalhe");

  // Download do XML autenticado
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "XML da NFS-e" }).click();
  expect((await download).suggestedFilename()).toMatch(/^NFSe-\d+\.xml$/);
});
