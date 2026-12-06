/**
 * Emitente selecionado nesta aba (multi-emitente, v0.4.0).
 *
 * - `sessionStorage`: vale só para esta aba (duas abas podem operar empresas diferentes sem se misturar).
 * - `localStorage`: apenas a "última escolha", usada como ponto de partida em uma aba nova.
 * O backend sempre confere o emitente contra cada registro, então este valor nunca é a única proteção.
 */
const SESSION_KEY = "nfse_issuer_id";
const LAST_KEY = "nfse_issuer_last";

function parse(v: string | null): number | null {
  const n = v ? Number(v) : NaN;
  return Number.isInteger(n) && n > 0 ? n : null;
}

function readStored(): number | null {
  try {
    return parse(sessionStorage.getItem(SESSION_KEY)) ?? parse(localStorage.getItem(LAST_KEY));
  } catch {
    return null; // armazenamento bloqueado: segue sem lembrar a escolha
  }
}

let current: number | null = readStored();

export const getIssuerId = (): number | null => current;

export function setIssuerId(id: number | null): void {
  current = id;
  try {
    if (id === null) {
      sessionStorage.removeItem(SESSION_KEY);
    } else {
      sessionStorage.setItem(SESSION_KEY, String(id));
      localStorage.setItem(LAST_KEY, String(id));
    }
  } catch {
    /* sem armazenamento: a escolha vale só enquanto a aba estiver aberta */
  }
}

/** Restaura o valor guardado (usado nos testes). */
export const reloadStoredIssuer = (): void => {
  current = readStored();
};
