import {
  currentCompetence,
  formatAccessKey,
  formatCep,
  formatCompetence,
  formatDate,
  formatMoney,
  formatPercent,
  formatTaxId,
  parseMoneyInput,
  shiftCompetence,
  sumMoney,
} from "../lib/format";

describe("format", () => {
  it("formata moeda BRL", () => {
    expect(formatMoney("3000.00").replace(/\s/g, " ")).toBe("R$ 3.000,00");
    expect(formatMoney(null)).toBe("—");
  });

  it("formata percentual pt-BR", () => {
    expect(formatPercent("3.06")).toBe("3,06%");
    expect(formatPercent("5")).toBe("5,00%");
    expect(formatPercent(null)).toBe("—");
  });

  it("interpreta valores digitados", () => {
    expect(parseMoneyInput("3.000,50")).toBe("3000.50");
    expect(parseMoneyInput("3000.5")).toBe("3000.50");
    expect(parseMoneyInput("R$ 7.000")).toBe("7000.00");
    expect(parseMoneyInput("1.234.567")).toBe("1234567.00");
    expect(parseMoneyInput("0")).toBeNull();
    expect(parseMoneyInput("abc")).toBeNull();
  });

  it("soma em centavos sem erro de ponto flutuante", () => {
    expect(sumMoney(["0.10", "0.20"])).toBe(0.3);
    expect(sumMoney(["3000.00", "7000.00", "2000.00", "5000.00"])).toBe(17000);
  });

  it("mascara documentos e CEP", () => {
    expect(formatTaxId("10000001000190")).toBe("10.000.001/0001-90");
    expect(formatTaxId("12345678909")).toBe("123.456.789-09");
    expect(formatCep("38400058")).toBe("38400-058");
  });

  it("competências", () => {
    expect(currentCompetence(new Date(2026, 9, 6))).toBe("2026-10");
    expect(shiftCompetence("2026-01", -1)).toBe("2025-12");
    expect(shiftCompetence("2026-12", 1)).toBe("2027-01");
    expect(formatCompetence("2026-10")).toBe("Outubro/2026");
  });

  it("datas e chave", () => {
    expect(formatDate("2026-10-06")).toBe("06/10/2026");
    expect(formatAccessKey("1234567890")).toBe("12345 67890");
  });
});
