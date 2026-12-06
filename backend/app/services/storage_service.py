"""Armazenamento privado de XML (fora de qualquer diretório público)."""

from __future__ import annotations

import re
from pathlib import Path

from app.core.config import get_settings

_SAFE = re.compile(r"^[A-Za-z0-9_\-]+$")


class XmlStorage:
    def __init__(self, base_dir: str | Path | None = None) -> None:
        self.base = Path(base_dir or get_settings().xml_storage_dir).resolve()

    def save(self, kind: str, competence: str, name: str, content: bytes, ext: str = "xml") -> str:
        for part in (kind, competence, name):
            if not _SAFE.match(part):
                raise ValueError("Nome de arquivo inválido.")
        if ext not in ("xml", "pdf"):
            raise ValueError("Extensão não permitida.")
        rel = f"{kind}/{competence}/{name}.{ext}"
        path = self.base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(content)
        tmp.replace(path)  # escrita atômica
        return rel

    def read(self, ref: str) -> bytes:
        path = (self.base / ref).resolve()
        if self.base not in path.parents:
            raise ValueError("Referência de arquivo inválida.")
        return path.read_bytes()
