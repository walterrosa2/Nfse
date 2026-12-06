"""Exceções de domínio mapeadas para respostas HTTP padronizadas."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    status_code = 400
    code = "APP_ERROR"

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class NotFoundError(AppError):
    status_code = 404
    code = "NOT_FOUND"


class DomainError(AppError):
    """Violação de regra de negócio / transição de estado inválida."""

    status_code = 409
    code = "DOMAIN_ERROR"


class InvalidTransitionError(DomainError):
    code = "INVALID_TRANSITION"


class IdempotencyError(DomainError):
    code = "IDEMPOTENCY_BLOCKED"


class ValidationFailedError(AppError):
    status_code = 422
    code = "VALIDATION_FAILED"
