"""Conferência ANTES x DEPOIS de uma migração (somente leitura) — v0.4.0, CA02.

Tira uma "fotografia" dos dados de negócio e compara duas fotografias. Serve para provar que a migração
0004 (multi-emitente) não alterou nada da ENTHUS. A fotografia contém:
- contagens por tabela, soma de valores, notas por status, próximo número de DPS por série;
- hash do CONTEÚDO de cada tabela (todas as colunas originais, em ordem de chave primária), o que pega
  trocas de status entre notas, valores trocados, e-mail/nome de cliente alterado etc.;
- hash dos eventos de auditoria já existentes (novos eventos são esperados: o bootstrap grava `seed.reference`
  a cada subida do container) e a distribuição dos registros por emitente (`issuer_scope`).
As colunas criadas pela migração (`issuer_id` e os campos novos do emitente) ficam fora dos hashes.

Uso (a fotografia "antes" precisa ser tirada ANTES de o rebuild aplicar a migração):
  python scripts/conferir_migracao.py snapshot --database-url <URL> --out antes.json
  ... atualiza ...
  python scripts/conferir_migracao.py snapshot --database-url <URL> --out depois.json --against antes.json
  python scripts/conferir_migracao.py compare antes.json depois.json      # exit 0 = sem diferenças

Na produção Docker (o script não está na imagem; é enviado por stdin e o banco vem do ambiente do container):
  docker exec -i <backend> sh -c 'python - snapshot --database-url "$DATABASE_URL" --out /tmp/antes.json' \
      < scripts/conferir_migracao.py
  docker exec <backend> cat /tmp/antes.json > antes.json

Nunca grava no banco. Não imprime dados pessoais: só contagens, somas e hashes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

IGNORED_TABLES = {"alembic_version"}
SCOPED = ("clients", "service_models", "recurrences", "pre_issues", "nfse_issues", "dps_sequences")
# Colunas criadas pela migração 0004 (fora dos hashes de conteúdo).
NEW_COLUMNS = {
    **{t: {"issuer_id"} for t in (*SCOPED, "audit_events")},
    "issuer_company": {
        "is_default",
        "is_active",
        "display_name",
        "email_from_name",
        "email_reply_to",
        "email_auto_enabled",
    },
}


def _norm(value) -> str:
    if isinstance(value, dict | list):
        return json.dumps(value, sort_keys=True, default=str)
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


def _table_hash(conn, insp, table: str, *, audit_limit: int | None = None) -> str:
    cols = [c["name"] for c in insp.get_columns(table) if c["name"] not in NEW_COLUMNS.get(table, set())]
    pk = [c for c in insp.get_pk_constraint(table)["constrained_columns"] if c in cols] or cols
    select_cols = ", ".join(f'"{c}"' for c in cols)
    sql = f'SELECT {select_cols} FROM "{table}"'  # noqa: S608 - nomes vêm do inspector
    params: dict = {}
    if table == "audit_events" and audit_limit is not None:
        sql += " WHERE id <= :lim"
        params["lim"] = audit_limit
    sql += " ORDER BY " + ", ".join(f'"{c}"' for c in pk)
    h = hashlib.sha256()
    for row in conn.execute(text(sql), params):
        h.update(json.dumps([_norm(v) for v in row], ensure_ascii=False).encode())
        h.update(b"\n")
    return h.hexdigest()


def _scalar(conn, sql: str, **params):
    return conn.execute(text(sql), params).scalar()


def snapshot(database_url: str, against: dict | None = None) -> dict:
    engine = create_engine(database_url)
    out: dict = {
        "counts": {},
        "sums": {},
        "issues_by_status": {},
        "pre_issues_by_status": {},
        "sequences": {},
        "table_hashes": {},
    }
    with engine.connect() as conn:
        insp = inspect(conn)
        tables = sorted(t for t in insp.get_table_names() if t not in IGNORED_TABLES)
        for t in tables:
            out["counts"][t] = _scalar(conn, f'SELECT COUNT(*) FROM "{t}"')  # noqa: S608 - nomes vêm do inspector
        out["alembic_version"] = (
            _scalar(conn, "SELECT version_num FROM alembic_version")
            if "alembic_version" in insp.get_table_names()
            else None
        )

        issuers = conn.execute(text("SELECT id, cnpj FROM issuer_company ORDER BY id")).all()
        cnpj_by_id = {row[0]: row[1] for row in issuers}
        out["issuers"] = [row[1] for row in issuers]

        def money(sql: str) -> str:
            return str(Decimal(str(_scalar(conn, sql))).quantize(Decimal("0.01")))

        if "pre_issues" in tables:
            out["sums"]["pre_issues.amount"] = money("SELECT COALESCE(SUM(amount), 0) FROM pre_issues")
            for status, n in conn.execute(
                text("SELECT status, COUNT(*) FROM pre_issues GROUP BY status ORDER BY status")
            ):
                out["pre_issues_by_status"][status] = n
        if "recurrences" in tables:
            out["sums"]["recurrences.default_amount"] = money(
                "SELECT COALESCE(SUM(default_amount), 0) FROM recurrences"
            )
        if "nfse_issues" in tables:
            for status, n in conn.execute(
                text("SELECT status, COUNT(*) FROM nfse_issues GROUP BY status ORDER BY status")
            ):
                out["issues_by_status"][status] = n
            ids = [r[0] for r in conn.execute(text("SELECT dps_id FROM nfse_issues ORDER BY dps_id"))]
            out["dps_ids_sha256"] = hashlib.sha256("\n".join(ids).encode()).hexdigest()
            keys = [r[0] or "" for r in conn.execute(text("SELECT access_key FROM nfse_issues ORDER BY dps_id"))]
            out["access_keys_sha256"] = hashlib.sha256("\n".join(keys).encode()).hexdigest()
            out["max_dps_number"] = _scalar(conn, "SELECT COALESCE(MAX(dps_number), 0) FROM nfse_issues")
        if "dps_sequences" in tables:
            cols = {c["name"] for c in insp.get_columns("dps_sequences")}
            if "issuer_id" in cols:
                for issuer_id, series, nxt in conn.execute(
                    text("SELECT issuer_id, series, next_number FROM dps_sequences")
                ):
                    out["sequences"][f"{cnpj_by_id.get(issuer_id, issuer_id)}:{series}"] = nxt
            else:  # esquema 0003: um só emitente
                only = out["issuers"][0] if len(out["issuers"]) == 1 else "?"
                for series, nxt in conn.execute(text("SELECT series, next_number FROM dps_sequences")):
                    out["sequences"][f"{only}:{series}"] = nxt

        # Auditoria: novos eventos são esperados; os que já existiam não podem mudar.
        if "audit_events" in tables:
            out["audit_max_id"] = _scalar(conn, "SELECT COALESCE(MAX(id), 0) FROM audit_events")
            out["audit_limit"] = (
                against["audit_max_id"] if against and "audit_max_id" in against else out["audit_max_id"]
            )
        for t in tables:
            out["table_hashes"][t] = _table_hash(conn, insp, t, audit_limit=out.get("audit_limit"))

        for t in SCOPED:
            if t in tables and "issuer_id" in {c["name"] for c in insp.get_columns(t)}:
                out.setdefault("issuer_scope", {})[t] = {
                    str(cnpj_by_id.get(i, i)): n
                    for i, n in conn.execute(
                        text(f'SELECT issuer_id, COUNT(*) FROM "{t}" GROUP BY issuer_id')  # noqa: S608
                    )
                }
    engine.dispose()
    return out


def compare(before: dict, after: dict) -> list[str]:
    diffs: list[str] = []
    for table, n in before["counts"].items():
        got = after["counts"].get(table)
        if table == "audit_events":
            if got is None or got < n:  # só cresce (seed.reference a cada subida)
                diffs.append(f"eventos de auditoria diminuíram: {n} -> {got}")
        elif got != n:
            diffs.append(f"contagem de {table}: {n} -> {got}")
    for key in ("sums", "issues_by_status", "pre_issues_by_status", "sequences", "issuers"):
        if before.get(key) != after.get(key):
            diffs.append(f"{key}: {before.get(key)} -> {after.get(key)}")
    for key in ("dps_ids_sha256", "access_keys_sha256", "max_dps_number"):
        if before.get(key) != after.get(key):
            diffs.append(f"{key}: {before.get(key)} -> {after.get(key)}")

    # conteúdo de cada tabela (colunas originais)
    if "audit_max_id" in before and after.get("audit_limit") != before["audit_max_id"]:
        diffs.append(
            "a fotografia 'depois' deve ser tirada com --against <antes.json> (hash de auditoria não comparável)"
        )
    for table, digest in before.get("table_hashes", {}).items():
        if table == "audit_events" and after.get("audit_limit") != before.get("audit_max_id"):
            continue
        if after.get("table_hashes", {}).get(table) != digest:
            diffs.append(f"conteúdo alterado em {table}")

    # tudo o que existia pertence ao emitente (único) de antes
    if "issuer_scope" in after and len(before.get("issuers", [])) == 1:
        owner = before["issuers"][0]
        for t, n in before["counts"].items():
            if t in SCOPED and after["issuer_scope"].get(t) != ({owner: n} if n else {}):
                got = after["issuer_scope"].get(t)
                diffs.append(f"distribuição por emitente de {t}: esperado {{{owner}: {n}}}, obtido {got}")
    elif "issuer_scope" in before and before.get("issuer_scope") != after.get("issuer_scope"):
        diffs.append(f"issuer_scope: {before.get('issuer_scope')} -> {after.get('issuer_scope')}")
    return diffs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snapshot")
    s.add_argument("--database-url", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--against", help="fotografia 'antes' (limita o hash de auditoria aos eventos que já existiam)")
    c = sub.add_parser("compare")
    c.add_argument("before")
    c.add_argument("after")
    args = ap.parse_args(argv)

    if args.cmd == "snapshot":
        against = json.loads(Path(args.against).read_text(encoding="utf-8")) if args.against else None
        data = snapshot(args.database_url, against)
        Path(args.out).write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
        total, n_tab = sum(data["counts"].values()), len(data["counts"])
        print(f"fotografia gravada em {args.out}: {total} registros em {n_tab} tabelas")
        return 0
    before = json.loads(Path(args.before).read_text(encoding="utf-8"))
    after = json.loads(Path(args.after).read_text(encoding="utf-8"))
    diffs = compare(before, after)
    novos = after["counts"].get("audit_events", 0) - before["counts"].get("audit_events", 0)
    if diffs:
        print("DIFERENÇAS ENCONTRADAS:")
        for d in diffs:
            print(" -", d)
        return 1
    print(f"OK: nenhuma diferença nos dados de negócio (+{novos} evento(s) de auditoria novos, esperado).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
