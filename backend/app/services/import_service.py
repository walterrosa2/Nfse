"""Importação de clientes a partir do Clientes.xlsx (RF05, T02.01).

Princípio: normalizar o que é explícito, nunca adivinhar. Dados ambíguos ficam vazios e o
cliente permanece INCOMPLETO, com observação para saneamento.
"""

from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass, field

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.domain.rules import detect_tax_id_type, is_valid_email, normalize_cep, only_digits
from app.models import Client, IssuerCompany, User
from app.services import client_service, ibge_service

_CEP_IN_TEXT = re.compile(r"(?i)\s*,?\s*CEP[:\s]*([0-9]{2}\.?[0-9]{3}-?[0-9]{3})")
_UF_SPLIT = re.compile(r"^\s*(?P<city>.+?)\s*(?:-|\||/)\s*(?P<uf>[A-Za-z]{1,2})\s*,?\s*$")


@dataclass
class ParsedRow:
    legal_name: str
    tax_id: str
    address_raw: str | None
    street: str | None = None
    number: str | None = None
    complement: str | None = None
    district: str | None = None
    city: str | None = None
    uf: str | None = None
    ibge_code: str | None = None
    zip_code: str | None = None
    emails: list[str] = field(default_factory=list)
    contact_name: str | None = None
    notes: list[str] = field(default_factory=list)


@dataclass
class ImportReport:
    created: int = 0
    updated: int = 0
    merged_emails: int = 0
    incomplete: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def _clean(v) -> str | None:
    if v is None:
        return None
    s = " ".join(str(v).split())
    return s or None


def _norm_header(h: str) -> str:
    h = unicodedata.normalize("NFKD", str(h or ""))
    return "".join(c for c in h if not unicodedata.combining(c)).upper().strip()


def split_emails(raw: str | None) -> list[str]:
    if not raw:
        return []
    parts = re.split(r"\s+e\s+|[,;/\s]+", raw.strip())
    return [p.strip().lower() for p in parts if is_valid_email(p.strip())]


def parse_city(raw: str | None) -> tuple[str | None, str | None, list[str]]:
    notes: list[str] = []
    if not raw:
        return None, None, ["Município ausente na planilha."]
    m = _UF_SPLIT.match(raw)
    if m:
        city, uf = m.group("city").strip(), m.group("uf").upper()
        if len(uf) != 2 or uf not in client_service.UFS:
            notes.append(f"UF inválida na planilha ('{raw}'); confirmar UF.")
            return city, None, notes
        return city, uf, notes
    notes.append(f"UF ausente na planilha ('{raw}'); confirmar UF.")
    return raw.strip(), None, notes


def parse_address(raw: str | None) -> dict:
    """Decompõe o endereço apenas quando a estrutura é explícita (vírgulas / número final)."""
    out: dict = {"street": None, "number": None, "complement": None, "district": None, "zip_code": None}
    if not raw:
        return out
    text = raw
    m = _CEP_IN_TEXT.search(text)
    if m:
        out["zip_code"] = normalize_cep(m.group(1))
        text = (text[: m.start()] + text[m.end() :]).strip(" ,")
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if len(parts) >= 2 and re.match(r"^(\d+[A-Za-z]?|S/?N)\b", parts[1], re.I):
        out["street"] = parts[0]
        num_part = parts[1]
        nm = re.match(r"^(\d+[A-Za-z]?|S/?N)(?:\s*-\s*|\s+)?(.+)?$", num_part, re.I)
        if nm:
            out["number"] = nm.group(1).upper()
            if nm.group(2):
                out["district"] = nm.group(2).strip()
        else:
            out["number"] = num_part
        rest = parts[2:]
        if rest:
            out["district"] = rest[-1]
            if len(rest) > 1:
                out["complement"] = ", ".join(rest[:-1])
        return out
    # Número final só é extraído se for o único número do texto (ex.: "AVENIDA X 1281").
    m2 = re.match(r"^([^\d]*[^\d\s])\s+(\d+)$", text)
    if len(parts) == 1 and m2:
        out["street"], out["number"] = m2.group(1).strip(), m2.group(2)
        return out
    out["street"] = text or None
    return out


def parse_workbook(content: bytes) -> tuple[list[ParsedRow], list[str]]:
    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return [], ["Planilha vazia."]
    headers = [_norm_header(h) for h in rows[0]]

    def col(*names: str) -> int | None:
        for n in names:
            for i, h in enumerate(headers):
                if h.startswith(n):
                    return i
        return None

    idx = {
        "name": col("RAZAO SOCIAL", "NOME"),
        "doc": col("CNPJ", "CPF", "DOCUMENTO"),
        "addr": col("ENDERECO"),
        "city": col("MUNICIPIO", "CIDADE"),
        "cep": col("CEP"),
        "email": col("E-MAIL", "EMAIL"),
        "contact": col("RESPONSAVEL"),
    }
    if idx["name"] is None or idx["doc"] is None:
        return [], ["Cabeçalho inválido: colunas RAZAO SOCIAL e CNPJ são obrigatórias."]

    def g(r, k):
        i = idx[k]
        return r[i] if i is not None and i < len(r) else None

    parsed: list[ParsedRow] = []
    errors: list[str] = []
    for n, r in enumerate(rows[1:], start=2):
        name, doc = _clean(g(r, "name")), _clean(g(r, "doc"))
        emails = split_emails(_clean(g(r, "email")))
        if not name and not doc:
            if emails and parsed:
                # Linha complementar (ex.: 2º e-mail do mesmo cliente): não cria novo cliente.
                parsed[-1].emails.extend(e for e in emails if e not in parsed[-1].emails)
                parsed[-1].notes.append(f"E-mail adicional consolidado da linha {n}.")
            continue
        if not name or not doc:
            errors.append(f"Linha {n}: razão social ou documento ausente.")
            continue
        addr_raw = _clean(g(r, "addr"))
        addr = parse_address(addr_raw)
        city, uf, notes = parse_city(_clean(g(r, "city")))
        cep = normalize_cep(g(r, "cep")) or addr["zip_code"]
        if not normalize_cep(g(r, "cep")) and addr["zip_code"]:
            notes.append("CEP extraído do campo de endereço.")
        ibge = ibge_service.find_code(city, uf)
        if city and uf and not ibge:
            notes.append(f"Município '{city}/{uf}' não encontrado na tabela IBGE.")
        if not uf and city:
            notes.append("Código IBGE não definido (UF pendente).")
        if not addr["district"]:
            notes.append("Bairro não identificado; endereço completo será omitido da DPS até saneamento.")
        contact = _clean(g(r, "contact"))
        parsed.append(
            ParsedRow(
                legal_name=name,
                tax_id=only_digits(doc),
                address_raw=addr_raw,
                street=addr["street"],
                number=addr["number"],
                complement=addr["complement"],
                district=addr["district"],
                city=city,
                uf=uf,
                ibge_code=ibge,
                zip_code=cep,
                emails=emails,
                contact_name=None if (contact or "").lower() == "email" else contact,
                notes=notes,
            )
        )
    return parsed, errors


def import_clients(
    db: Session, content: bytes, user: User | None = None, issuer: IssuerCompany | None = None
) -> ImportReport:
    if issuer is None:
        raise ValueError("Informe o emitente dos clientes importados.")
    rows, errors = parse_workbook(content)
    report = ImportReport(errors=errors)
    for p in rows:
        if detect_tax_id_type(p.tax_id) is None:
            report.errors.append(f"{p.legal_name}: documento inválido '{p.tax_id}'.")
            continue
        existing = db.scalars(select(Client).where(Client.issuer_id == issuer.id, Client.tax_id == p.tax_id)).first()
        if existing:
            # Reimportação não sobrescreve saneamento manual: apenas consolida e-mails novos.
            known = {existing.primary_email, *existing.extra_emails_json}
            new = [e for e in p.emails if e not in known]
            if new:
                existing.extra_emails_json = [*existing.extra_emails_json, *new]
                report.merged_emails += len(new)
                report.updated += 1
            continue
        c = Client(
            issuer_id=issuer.id,
            legal_name=p.legal_name,
            tax_id=p.tax_id,
            tax_id_type=detect_tax_id_type(p.tax_id),
            address_raw=p.address_raw,
            street=p.street,
            number=p.number,
            complement=p.complement,
            district=p.district,
            city=p.city,
            uf=p.uf,
            ibge_code=p.ibge_code,
            zip_code=p.zip_code,
            primary_email=p.emails[0] if p.emails else None,
            extra_emails_json=p.emails[1:],
            contact_name=p.contact_name,
            notes="\n".join(p.notes) or None,
            is_active=True,
        )
        client_service.refresh_client_status(c)
        db.add(c)
        report.created += 1
        if c.missing_fields_json:
            report.incomplete.append(c.legal_name)
    audit.record(
        db,
        action="clients.import",
        result="success",
        user=user,
        entity_type="clients",
        issuer_id=issuer.id,
        metadata={"created": report.created, "updated": report.updated, "errors": len(report.errors)},
    )
    db.commit()
    return report
