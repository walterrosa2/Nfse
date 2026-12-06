"""Smoke test ponta a ponta contra uma instância em execução (Docker ou local).

Uso:
  py -3 scripts/smoke_e2e.py --base http://localhost:8080 --email ADMIN --password SENHA

Fluxo: health -> login -> configura pTotTribSN (se ausente) -> gera competência corrente ->
valida -> emite as validadas -> confere idempotência -> histórico -> download do XML.
Com NFSE_PROVIDER=mock nenhuma nota real é emitida. NUNCA aponte para produção.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import sys
import urllib.error
import urllib.request
from datetime import date


class Api:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, object]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"} if data else {})
        try:
            with self.opener.open(req, timeout=60) as r:
                raw = r.read()
                ctype = r.headers.get("Content-Type", "")
                return r.status, (json.loads(raw) if "json" in ctype and raw else raw)
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw)
            except ValueError:
                return e.code, raw


def check(cond: bool, msg: str) -> None:
    print(("  OK   " if cond else "  FALHA ") + msg)
    if not cond:
        sys.exit(1)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://localhost:8080")
    p.add_argument("--email", required=True)
    p.add_argument("--password", required=True)
    p.add_argument("--competence", default=date.today().strftime("%Y-%m"))
    a = p.parse_args()
    api = Api(a.base)

    print("== Saúde e segurança")
    s, h = api.call("GET", "/api/health")
    check(s == 200 and h["database"] is True, f"health: {h}")
    check(h["nfse_env"] == "homologacao", "ambiente de homologação (CA07)")
    s, _ = api.call("GET", "/api/clients")
    check(s == 401, "rota protegida sem login -> 401 (CA08)")

    print("== Autenticação")
    s, r = api.call("POST", "/api/auth/login", {"email": a.email, "password": a.password})
    check(s == 200, "login")
    s, sysinfo = api.call("GET", "/api/system")
    check(s == 200, f"sistema: provider={sysinfo['nfse_provider']} xsd={sysinfo['xsd_version']}")
    if sysinfo["nfse_provider"] != "mock":
        print("  AVISO: provider != mock -> o smoke vai enviar DPS à SEFIN (homologação).")

    print("== Emitente")
    s, issuer = api.call("GET", "/api/issuer")
    if issuer["total_tax_sn_percent"] is None:
        body = {k: v for k, v in issuer.items() if k not in ("id", "environment", "missing_fields", "updated_at")}
        body["total_tax_sn_percent"] = "6.00"
        s, issuer = api.call("PUT", "/api/issuer", body)
    check(issuer["missing_fields"] == [], f"emitente completo ({issuer['legal_name']})")

    print("== Clientes")
    s, clients = api.call("GET", "/api/clients")
    check(len(clients) == 14, f"14 clientes na base consolidada ({len(clients)})")
    inc = [c["legal_name"] for c in clients if c["registration_status"] == "INCOMPLETO"]
    print(f"  info  incompletos: {inc}")

    print(f"== Geração da competência {a.competence}")
    s, g = api.call("POST", "/api/pre-issues/generate", {"competence": a.competence})
    check(s == 200, f"geração: criadas={g['created']} existentes={g['skipped_existing']}")
    items = g["items"]
    total = sum(float(i["amount"]) for i in items if i["source"] == "RECORRENCIA")
    check(abs(total - 21500.0) < 0.001, f"total sugerido R$ {total:,.2f} (esperado 21.500,00)")
    s, g2 = api.call("POST", "/api/pre-issues/generate", {"competence": a.competence})
    check(g2["created"] == 0, "segunda geração não duplica (CA01)")

    print("== Validação")
    ready = []
    for it in items:
        if it["status"] in ("AGUARDANDO_REVISAO", "REJEITADO"):
            s, v = api.call("POST", f"/api/pre-issues/{it['id']}/validate")
            label = "válida" if v["valid"] else f"pendências: {[e['message'] for e in v['errors']][:2]}"
            print(f"  info  {it['client_name'][:40]:40} {label}")
            if v["valid"]:
                ready.append(it["id"])
        elif it["status"] == "VALIDADO":
            ready.append(it["id"])
    check(len(ready) >= 1, f"{len(ready)} pré-emissão(ões) prontas")

    print("== Emissão")
    s, res = api.call("POST", "/api/issues", {"pre_issue_ids": ready})
    for r in res["results"]:
        print(f"  info  #{r['pre_issue_id']} {r['status']} {r.get('nfse_number') or r['message']}")
    check(res["succeeded"] == len(ready), f"{res['succeeded']} emitida(s)")
    s, again = api.call("POST", "/api/issues", {"pre_issue_ids": ready[:1]})
    check(again["failed"] == 1, "reemissão bloqueada por idempotência (CA06)")

    print("== Histórico e XML")
    s, hist = api.call("GET", f"/api/issues?competence={a.competence}&status=EMITIDO")
    check(len(hist) >= len(ready), f"histórico com {len(hist)} emissão(ões)")
    s, xml = api.call("GET", f"/api/issues/{hist[0]['id']}/xml/nfse")
    check(s == 200 and b"<NFSe" in xml, "download do XML da NFS-e autenticado")
    print("\nSMOKE E2E: SUCESSO")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
