import { ApiError, api, errorDetails } from "../api/client";

function mockFetch(status: number, body: unknown) {
  return vi.fn().mockResolvedValue(
    new Response(body === null ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }),
  );
}

describe("api client", () => {
  afterEach(() => vi.restoreAllMocks());

  it("envia cookies e JSON", async () => {
    const f = mockFetch(200, { ok: 1 });
    vi.stubGlobal("fetch", f);
    await api.post("/api/x", { a: 1 });
    const [url, init] = f.mock.calls[0];
    expect(url).toBe("/api/x");
    expect(init.credentials).toBe("include");
    expect(init.body).toBe('{"a":1}');
  });

  it("mapeia 422 com detalhes", async () => {
    vi.stubGlobal("fetch", mockFetch(422, { code: "VALIDATION_FAILED", message: "Dados inválidos.", details: [{ field: "amount", message: "deve ser > 0" }] }));
    const err = (await api.post("/api/x").catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(422);
    expect(errorDetails(err)).toEqual(["amount: deve ser > 0"]);
  });

  it("dispara evento em 401", async () => {
    vi.stubGlobal("fetch", mockFetch(401, { code: "HTTP_401", message: "Não autenticado." }));
    const spy = vi.fn();
    window.addEventListener("nfse:unauthorized", spy);
    await api.get("/api/clients").catch(() => undefined);
    expect(spy).toHaveBeenCalled();
  });

  it("mensagem amigável para 500 sem corpo e falha de rede", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("boom", { status: 500 })));
    const err = (await api.get("/api/x").catch((e: unknown) => e)) as ApiError;
    expect(err.message).toMatch(/servidor/);
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
    const net = (await api.get("/api/x").catch((e: unknown) => e)) as ApiError;
    expect(net.code).toBe("NETWORK");
  });

  it("204 retorna undefined", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 204 })));
    await expect(api.del("/api/x")).resolves.toBeUndefined();
  });
});
