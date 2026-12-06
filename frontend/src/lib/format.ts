// Formatação de exibição. Regras de negócio permanecem no backend.

const brl = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });

export function formatMoney(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = typeof value === "number" ? value : Number(value);
  return Number.isFinite(n) ? brl.format(n) : "—";
}

/** Percentual decimal ("3.06") em pt-BR ("3,06%"). */
export function formatPercent(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = typeof value === "number" ? value : Number(value);
  return Number.isFinite(n) ? `${n.toFixed(2).replace(".", ",")}%` : "—";
}

/** Converte entrada do usuário ("3.000,50", "3000.5", "R$ 3.000") em decimal string "3000.50". */
export function parseMoneyInput(input: string): string | null {
  const cleaned = input.replace(/[^\d,.-]/g, "").trim();
  if (!cleaned) return null;
  let normalized = cleaned;
  if (cleaned.includes(",")) normalized = cleaned.replace(/\./g, "").replace(",", ".");
  // Sem vírgula: pontos agrupando trios ("7.000", "1.234.567") são separadores de milhar (pt-BR).
  else if (/^\d{1,3}(\.\d{3})+$/.test(cleaned)) normalized = cleaned.replace(/\./g, "");
  const n = Number(normalized);
  if (!Number.isFinite(n) || n <= 0) return null;
  return n.toFixed(2);
}

export function onlyDigits(v: string | null | undefined): string {
  return (v ?? "").replace(/\D/g, "");
}

export function formatTaxId(v: string | null | undefined): string {
  const d = onlyDigits(v);
  if (d.length === 14) return d.replace(/^(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})$/, "$1.$2.$3/$4-$5");
  if (d.length === 11) return d.replace(/^(\d{3})(\d{3})(\d{3})(\d{2})$/, "$1.$2.$3-$4");
  return v ?? "";
}

export function formatCep(v: string | null | undefined): string {
  const d = onlyDigits(v);
  return d.length === 8 ? `${d.slice(0, 5)}-${d.slice(5)}` : v ?? "";
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [y, m, d] = iso.slice(0, 10).split("-");
  return `${d}/${m}/${y}`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const dt = new Date(iso);
  return Number.isNaN(dt.getTime())
    ? iso
    : dt.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short", timeZone: "America/Sao_Paulo" });
}

export function currentCompetence(today = new Date()): string {
  return `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}`;
}

export function shiftCompetence(comp: string, delta: number): string {
  const [y, m] = comp.split("-").map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

export function formatCompetence(comp: string): string {
  const [y, m] = comp.split("-").map(Number);
  const name = new Date(y, m - 1, 1).toLocaleString("pt-BR", { month: "long" });
  return `${name.charAt(0).toUpperCase()}${name.slice(1)}/${y}`;
}

export function formatAccessKey(k: string | null | undefined): string {
  return k ? k.replace(/(\d{5})(?=\d)/g, "$1 ") : "—";
}

export function sumMoney(values: Array<string | number>): number {
  // Soma em centavos para evitar erro de ponto flutuante.
  return values.reduce<number>((acc, v) => acc + Math.round(Number(v) * 100), 0) / 100;
}
