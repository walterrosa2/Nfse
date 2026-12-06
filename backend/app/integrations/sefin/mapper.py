"""Codificação do payload e interpretação das respostas da SEFIN Nacional.

Contrato (API Sefin Nacional / Emissor Público Nacional):
- POST /nfse    body {"dpsXmlGZipB64": base64(gzip(xml_dps_assinado))}
  sucesso       {"chaveAcesso", "nfseXmlGZipB64", "idDps", "dataHoraProcessamento", "alertas"?}
  rejeição      {"erros": [{"Codigo", "Descricao", "Complemento"}]} (ou "erro" único)
- GET /nfse/{chave}  {"chaveAcesso", "nfseXmlGZipB64", ...}
- GET /dps/{id}      {"chaveAcesso", ...}
Campos são lidos de forma tolerante a maiúsculas/minúsculas.
"""

from __future__ import annotations

import base64
import gzip
from datetime import datetime
from typing import Any

from lxml import etree

from app.integrations.sefin.adapter import IssueResult, NfseResult, RejectionItem

NFSE_NS = "http://www.sped.fazenda.gov.br/nfse"
_PARSER = etree.XMLParser(no_network=True, load_dtd=False, resolve_entities=False)


def encode_dps(xml: bytes) -> dict[str, str]:
    return {"dpsXmlGZipB64": base64.b64encode(gzip.compress(xml, mtime=0)).decode("ascii")}


def decode_gzip_b64(value: str) -> bytes:
    return gzip.decompress(base64.b64decode(value))


def _get(d: dict, *names: str) -> Any:
    lower = {k.lower(): v for k, v in d.items()} if isinstance(d, dict) else {}
    for n in names:
        if n.lower() in lower and lower[n.lower()] not in (None, ""):
            return lower[n.lower()]
    return None


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_nfse_xml(xml: bytes) -> tuple[str | None, datetime | None, str | None]:
    """Extrai (nNFSe, dhProc, chave a partir do Id 'NFS...') do XML da NFS-e."""
    try:
        root = etree.fromstring(xml, _PARSER)
    except etree.XMLSyntaxError:
        return None, None, None
    inf = root.find(f".//{{{NFSE_NS}}}infNFSe")
    if inf is None:
        return None, None, None
    n = inf.findtext(f"{{{NFSE_NS}}}nNFSe")
    dh = _parse_dt(inf.findtext(f"{{{NFSE_NS}}}dhProc"))
    ident = inf.get("Id") or ""
    chave = ident[3:] if ident.startswith("NFS") else None
    return n, dh, chave


def _items(raw: Any) -> list[RejectionItem]:
    if raw is None:
        return []
    if isinstance(raw, dict):
        raw = [raw]
    out = []
    for it in raw if isinstance(raw, list) else []:
        if isinstance(it, dict):
            out.append(
                RejectionItem(
                    code=str(_get(it, "Codigo", "codigo", "code") or "SEM_CODIGO"),
                    description=str(_get(it, "Descricao", "descricao", "mensagem", "message") or ""),
                    complement=_get(it, "Complemento", "complemento"),
                )
            )
        else:
            out.append(RejectionItem(code="SEM_CODIGO", description=str(it)))
    return out


def parse_rejection(body: Any) -> list[RejectionItem]:
    if not isinstance(body, dict):
        return []
    return _items(_get(body, "erros", "erro", "errors"))


def parse_issue_success(body: dict, http_status: int) -> IssueResult:
    xml_b64 = _get(body, "nfseXmlGZipB64")
    nfse_xml = decode_gzip_b64(xml_b64) if xml_b64 else None
    n, dh, chave_xml = parse_nfse_xml(nfse_xml) if nfse_xml else (None, None, None)
    chave = _get(body, "chaveAcesso") or chave_xml
    return IssueResult(
        success=True,
        access_key=str(chave) if chave else None,
        nfse_xml=nfse_xml,
        nfse_number=n,
        processed_at=dh or _parse_dt(_get(body, "dataHoraProcessamento")),
        alerts=_items(_get(body, "alertas")),
        http_status=http_status,
    )


def parse_nfse_query(body: dict) -> NfseResult:
    xml = decode_gzip_b64(_get(body, "nfseXmlGZipB64"))
    n, dh, chave_xml = parse_nfse_xml(xml)
    return NfseResult(
        access_key=str(_get(body, "chaveAcesso") or chave_xml),
        nfse_xml=xml,
        nfse_number=n,
        processed_at=dh,
    )
