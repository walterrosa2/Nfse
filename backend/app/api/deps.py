"""Dependências comuns: sessão de banco, usuário autenticado (CA08) e emitente da requisição (v0.4.0)."""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.exceptions import AppError, NotFoundError
from app.core.security import decode_access_token
from app.models import IssuerCompany, User
from app.services import issuer_service


def _token_from_request(request: Request) -> str | None:
    cookie = request.cookies.get(get_settings().cookie_name)
    if cookie:
        return cookie
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = _token_from_request(request)
    sub = decode_access_token(token) if token else None
    user = db.get(User, int(sub)) if sub and sub.isdigit() else None
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Não autenticado.")
    return user


def _parse_issuer_header(raw: str | None) -> int | None:
    value = (raw or "").strip()
    if not value:
        return None
    if not value.isascii() or not value.isdigit() or len(value) > 9:  # cabe em int32
        raise AppError("Cabeçalho X-Issuer-Id inválido.")
    return int(value)


def current_issuer(
    x_issuer_id: str | None = Header(default=None, alias="X-Issuer-Id"),
    issuer_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> IssuerCompany:
    """Emitente da requisição: o do cabeçalho X-Issuer-Id (ativo) ou, se ausente, o emitente PADRÃO.

    A ausência do cabeçalho mantém scripts e clientes anteriores à v0.4.0 funcionando sobre a ENTHUS.
    O parâmetro `?issuer_id=` é aceito só como alternativa ao cabeçalho, para links de download (XML/PDF),
    que o navegador abre sem poder enviar cabeçalhos. O cabeçalho tem precedência.
    """
    return issuer_service.resolve(db, _parse_issuer_header((x_issuer_id or "").strip() or issuer_id))


def optional_issuer(
    x_issuer_id: str | None = Header(default=None, alias="X-Issuer-Id"),
    issuer_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> IssuerCompany | None:
    """Como `current_issuer`, mas devolve None se ainda não houver nenhum emitente (instalação nova)."""
    try:
        return issuer_service.resolve(db, _parse_issuer_header((x_issuer_id or "").strip() or issuer_id))
    except NotFoundError:
        return None
