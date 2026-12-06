"""Logging estruturado (Loguru) com correlation_id e redação de segredos."""

from __future__ import annotations

import re
import sys
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from loguru import logger

correlation_id_var: ContextVar[str] = ContextVar("correlation_id", default="-")

_SENSITIVE_KEYS = re.compile(
    r"(?i)(password|senha|secret|token|pfx|p12|private_key|cert_password|authorization|cookie)"
)
_INLINE_PATTERNS = [
    # chave=valor / "chave": "valor"
    (re.compile(r'(?i)("?(?:password|senha|secret|token|cert_password)"?\s*[:=]\s*)"?[^",\s}]+"?'), r"\1***"),
    # blocos PEM
    (re.compile(r"-----BEGIN [A-Z ]+-----.*?-----END [A-Z ]+-----", re.S), "***PEM***"),
    # Bearer tokens
    (re.compile(r"(?i)bearer\s+[a-z0-9\-_\.]+"), "Bearer ***"),
]


def redact_text(text: str) -> str:
    for pattern, repl in _INLINE_PATTERNS:
        text = pattern.sub(repl, text)
    return text


def mask_document(doc: str | None) -> str | None:
    """Mascara CPF/CNPJ para logs: mantém só os 4 primeiros e 2 últimos dígitos."""
    if not doc:
        return doc
    digits = re.sub(r"\D", "", doc)
    if len(digits) < 8:
        return "***"
    return digits[:4] + "*" * (len(digits) - 6) + digits[-2:]


def redact(value: Any) -> Any:
    """Redação recursiva de estruturas (dict/list/str)."""
    if isinstance(value, dict):
        return {k: ("***" if _SENSITIVE_KEYS.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    if isinstance(value, bytes | bytearray):
        return f"<{len(value)} bytes>"
    if isinstance(value, str):
        return redact_text(value)
    return value


def _patch(record: dict) -> None:
    record["extra"].setdefault("correlation_id", correlation_id_var.get())
    record["message"] = redact_text(record["message"])


_configured = False


def setup_logging(log_dir: str, level: str = "INFO") -> None:
    global _configured
    if _configured:
        return
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    logger.remove()
    logger.configure(patcher=_patch)
    fmt = "{time:YYYY-MM-DDTHH:mm:ss.SSSZ} | {level:<7} | {extra[correlation_id]} | {name}:{line} | {message}"
    logger.add(sys.stdout, format=fmt, level=level)
    logger.add(
        Path(log_dir) / "app.log",
        format=fmt,
        level=level,
        rotation="10 MB",
        retention="30 days",
        encoding="utf-8",
    )
    logger.add(
        Path(log_dir) / "audit.jsonl",
        serialize=True,
        level="INFO",
        rotation="10 MB",
        retention="365 days",
        encoding="utf-8",
        filter=lambda r: r["extra"].get("audit") is True,
    )
    _configured = True
