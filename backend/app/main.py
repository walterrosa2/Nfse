"""Aplicação FastAPI — Emissor NFS-e ENTHUS."""

from __future__ import annotations

import re
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger
from sqlalchemy import text

from app.api import auth, clients, invoices, issuers, preissues, recurrences, service_models, system
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.exceptions import AppError
from app.core.logging import correlation_id_var, setup_logging

_CID_RE = re.compile(r"^[A-Za-z0-9\-]{8,64}$")


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    setup_logging(s.log_dir)
    logger.info(
        "Iniciando Emissor NFS-e v{v} | ambiente NFS-e={env} (tpAmb={tp}) | provider={p} | leiaute DPS={lay}",
        v=s.app_version,
        env=s.nfse_env,
        tp=s.tp_amb,
        p=s.nfse_provider,
        lay=s.dps_layout,
    )
    if s.nfse_env == "producao":
        logger.warning("ATENÇÃO: ambiente de PRODUÇÃO NFS-e ativo — emissões têm valor fiscal.")
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="Emissor NFS-e ENTHUS",
        version=s.app_version,
        lifespan=lifespan,
        docs_url="/api/docs" if s.app_env != "prod" else None,
        openapi_url="/api/openapi.json" if s.app_env != "prod" else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type", "Authorization", "X-Correlation-ID", "X-Issuer-Id"],
    )

    @app.middleware("http")
    async def correlation_and_headers(request: Request, call_next):
        incoming = request.headers.get("X-Correlation-ID", "")
        cid = incoming if _CID_RE.match(incoming) else uuid.uuid4().hex
        token = correlation_id_var.set(cid)
        try:
            response = await call_next(request)
        finally:
            correlation_id_var.reset(token)
        response.headers["X-Correlation-ID"] = cid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        return JSONResponse(
            status_code=exc.status_code, content={"code": exc.code, "message": exc.message, "details": exc.details}
        )

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": f"HTTP_{exc.status_code}", "message": str(exc.detail), "details": None},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        details = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
        return JSONResponse(
            status_code=422, content={"code": "VALIDATION_FAILED", "message": "Dados inválidos.", "details": details}
        )

    @app.exception_handler(ValueError)
    async def value_error(_: Request, exc: ValueError):
        return JSONResponse(
            status_code=422, content={"code": "VALIDATION_FAILED", "message": str(exc), "details": None}
        )

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception):
        logger.exception("Erro não tratado: {t}", t=type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={
                "code": "INTERNAL_ERROR",
                "message": "Erro interno. Consulte os logs pelo correlation id.",
                "details": {"correlation_id": correlation_id_var.get()},
            },
        )

    @app.get("/api/health", tags=["system"])
    def health() -> dict:
        db_ok = True
        try:
            with SessionLocal() as db:
                db.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001
            db_ok = False
        return {
            "status": "ok" if db_ok else "degraded",
            "database": db_ok,
            "nfse_env": s.nfse_env,
            "version": s.app_version,
            "dps_layout": s.dps_layout,
        }

    for r in (
        auth.router,
        system.router,
        issuers.router,
        clients.router,
        service_models.router,
        recurrences.router,
        preissues.router,
        invoices.router,
    ):
        app.include_router(r)
    return app


app = create_app()
