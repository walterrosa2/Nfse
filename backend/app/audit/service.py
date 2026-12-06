"""Eventos de auditoria: persistidos no banco e espelhados em logs/audit.jsonl (RNF02)."""

from __future__ import annotations

from typing import Any

from loguru import logger
from sqlalchemy.orm import Session

from app.core.logging import correlation_id_var, redact
from app.models import AuditEvent, User


def record(
    db: Session,
    *,
    action: str,
    result: str,
    user: User | None = None,
    actor: str | None = None,
    entity_type: str | None = None,
    entity_id: Any = None,
    metadata: dict | None = None,
    issuer_id: int | None = None,
) -> AuditEvent:
    safe_meta = redact(metadata or {})
    event = AuditEvent(
        user_id=user.id if user else None,
        issuer_id=issuer_id,
        actor=actor or (user.email if user else "system"),
        correlation_id=correlation_id_var.get(),
        event_type=action,
        entity_type=entity_type,
        entity_id=str(entity_id)[:64] if entity_id is not None else None,
        result=result,
        metadata_json=safe_meta,
    )
    db.add(event)
    logger.bind(
        audit=True,
        actor=event.actor,
        action=action,
        target=f"{entity_type}:{entity_id}",
        outcome=result,
        evidence=safe_meta,
    ).info(f"audit {action} {entity_type}:{entity_id} -> {result}")
    return event
