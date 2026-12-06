"""Validação de XML contra o XSD oficial versionado (RN10, T05.04)."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from lxml import etree

from app.core.config import get_settings

_SAFE_PARSER = etree.XMLParser(no_network=True, load_dtd=False, resolve_entities=False, huge_tree=False)


@dataclass(frozen=True)
class XsdError:
    line: int
    path: str | None
    message: str

    def as_dict(self) -> dict:
        return {"line": self.line, "path": self.path, "message": self.message}


@lru_cache
def _schema(xsd_path: str) -> etree.XMLSchema:
    return etree.XMLSchema(etree.parse(xsd_path, _SAFE_PARSER))


def dps_schema_path(layout: str | None = None) -> Path:
    """XSD da DPS do leiaute efetivo (ou do informado, para a retentativa no outro leiaute)."""
    s = get_settings()
    base = s.xsd_dir if layout is None else s.xsd_dir_for(layout)
    return base / f"DPS_v{s.nfse_layout_version}.xsd"


def validate_xml(xml: bytes, xsd_path: Path | None = None) -> list[XsdError]:
    path = xsd_path or dps_schema_path()
    if not path.exists():
        return [XsdError(0, None, f"Schema XSD não encontrado: {path.name}")]
    try:
        doc = etree.fromstring(xml, _SAFE_PARSER)
    except etree.XMLSyntaxError as exc:
        return [XsdError(exc.lineno or 0, None, f"XML mal formado: {exc.msg}")]
    schema = _schema(str(path))
    if schema.validate(doc):
        return []
    return [
        XsdError(e.line, e.path, _humanize(e.message))
        for e in schema.error_log  # type: ignore[attr-defined]
    ]


def _humanize(msg: str) -> str:
    return msg.replace("{http://www.sped.fazenda.gov.br/nfse}", "")
