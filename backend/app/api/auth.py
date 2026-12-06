from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.audit import service as audit
from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import create_access_token, login_rate_limiter, verify_password
from app.models import User
from app.schemas import LoginRequest, LoginResponse, MessageResponse, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> LoginResponse:
    email = body.email.lower().strip()
    key = f"{request.client.host if request.client else '-'}|{email}"
    if login_rate_limiter.is_blocked(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Muitas tentativas. Aguarde alguns minutos.")
    user = db.scalars(select(User).where(User.email == email)).first()
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        login_rate_limiter.register_failure(key)
        audit.record(db, action="auth.login", result="failure", actor=email, entity_type="user")
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-mail ou senha inválidos.")
    login_rate_limiter.reset(key)
    token = create_access_token(str(user.id))
    s = get_settings()
    response.set_cookie(
        s.cookie_name,
        token,
        httponly=True,
        secure=s.cookie_secure,
        samesite="strict",
        max_age=s.access_token_minutes * 60,
        path="/",
    )
    audit.record(db, action="auth.login", result="success", user=user, entity_type="user", entity_id=user.id)
    db.commit()
    return LoginResponse(user=UserOut.model_validate(user), access_token=token)


@router.post("/logout", response_model=MessageResponse)
def logout(response: Response) -> MessageResponse:
    response.delete_cookie(get_settings().cookie_name, path="/")
    return MessageResponse(message="Sessão encerrada.")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(user)
