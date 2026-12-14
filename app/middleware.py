"""Middleware: login opcional, ETag/304, cabeceras de seguridad, cache de estaticos y registro de acceso."""
from __future__ import annotations

import base64
import hashlib
import logging
import secrets
import time
import uuid
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response

from starlette.responses import JSONResponse

from .config import Settings
from .sesion import COOKIE, leer

log = logging.getLogger("compliance.access")
PUBLICAS_LOGIN = {"/healthz", "/readyz", "/api/login", "/api/sesion"}
PROTEGIDAS_LOGIN = ("/api/", "/docs", "/redoc", "/openapi.json")   # lo demas (estaticos) no lleva datos
SIN_ETAG = {"/api/salud", "/api/diagnostico", "/api/sesion"}   # la sesion depende de la cookie, no de la version de datos
SIN_ETAG_PREFIJOS = ("/api/exportar/", "/api/mfa/", "/api/parches/", "/api/excepciones", "/api/gestion/", "/api/riesgo")   # su version no sale de vw_estado_pipeline
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
       "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
CSP_DOCS = ("default-src 'self' https://cdn.jsdelivr.net; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: https://fastapi.tiangolo.com; frame-ancestors 'none'")


# huella del codigo: tras actualizar, con los mismos datos, el navegador no debe conservar la respuesta vieja
CODIGO = hashlib.sha1(b"".join(f.read_bytes() for f in sorted(Path(__file__).parent.rglob("*.py")))).hexdigest()[:8]


def _etag(version_tag: str, path: str, query: str) -> str:
    q = "&".join(sorted(query.split("&"))) if query else ""
    return f'W/"{hashlib.sha1(f"{CODIGO}|{version_tag}|{path}|{q}".encode()).hexdigest()[:20]}"'


def _coincide(header: str | None, tag: str) -> bool:
    return bool(header) and (header.strip() == "*" or tag in [t.strip() for t in header.split(",")])


def _usuario(request: Request) -> str:
    for h in ("x-auth-request-email", "x-forwarded-email", "x-forwarded-user", "x-auth-request-user"):
        if request.headers.get(h):
            return request.headers[h][:120]
    return "-"


def install(app, settings: Settings) -> None:
    expected = (settings.auth_user, settings.auth_password) if settings.auth_user else None

    @app.middleware("http")
    async def seguridad_y_cache(request: Request, call_next):
        t0, rid, path = time.perf_counter(), request.headers.get("x-request-id") or uuid.uuid4().hex[:12], request.url.path
        login = settings.modo_login   # el login gana a Basic y las cabeceras de proxy no cuentan como identidad
        request.state.user, request.state.rid, request.state.rol = ("-" if login else _usuario(request)), rid, None
        if login:
            ses = leer(request.cookies.get(COOKIE), settings.sesion_secreto)
            if ses:
                request.state.user, request.state.rol = ses
            elif path not in PUBLICAS_LOGIN and path.startswith(PROTEGIDAS_LOGIN):
                return _final(JSONResponse({"detail": "Sesion requerida"}, status_code=401), request, settings, rid, t0, 401)
        elif expected and path != "/healthz":
            user = None
            auth = request.headers.get("authorization", "")
            if auth.lower().startswith("basic "):
                try:
                    u, _, p = base64.b64decode(auth[6:]).decode("utf-8").partition(":")
                    if secrets.compare_digest(u, expected[0]) & secrets.compare_digest(p, expected[1]):
                        user = u
                except Exception:  # noqa: BLE001
                    user = None
            if user is None:
                return _final(Response("Autenticacion requerida", status_code=401,
                                       headers={"WWW-Authenticate": 'Basic realm="Compliance", charset="UTF-8"'}), request, settings, rid, t0, 401)
            request.state.user = user
        tag = None
        if request.method == "GET" and path.startswith("/api/") and path not in SIN_ETAG and not path.startswith(SIN_ETAG_PREFIJOS):
            svc = getattr(request.app.state, "svc", None)
            if svc is not None:
                try:
                    tag = _etag((await run_in_threadpool(svc.version)).tag, path, request.url.query)
                except Exception:  # noqa: BLE001 - sin BD no hay ETag; el handler respondera el error
                    tag = None
            if tag and _coincide(request.headers.get("if-none-match"), tag):
                return _final(Response(status_code=304, headers={"ETag": tag, "Cache-Control": "private, max-age=0, must-revalidate"}),
                              request, settings, rid, t0, 304)
        resp = await call_next(request)
        if tag and resp.status_code == 200:
            resp.headers["ETag"], resp.headers["Cache-Control"] = tag, "private, max-age=0, must-revalidate"
        elif path.startswith("/api/") and "cache-control" not in resp.headers:
            resp.headers["Cache-Control"] = "no-store"
        return _final(resp, request, settings, rid, t0, resp.status_code)


def _final(resp: Response, request: Request, s: Settings, rid: str, t0: float, status: int) -> Response:
    path, h = request.url.path, resp.headers
    h["X-Request-ID"], h["X-Content-Type-Options"], h["X-Frame-Options"] = rid, "nosniff", "DENY"
    h["Referrer-Policy"], h["Permissions-Policy"] = "no-referrer", "geolocation=(), microphone=(), camera=()"
    h["Content-Security-Policy"] = CSP_DOCS if path.startswith(("/docs", "/redoc")) else CSP
    if s.hsts:
        h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if not path.startswith("/api/") and "cache-control" not in h:
        h["Cache-Control"] = "public, max-age=31536000, immutable" if path.startswith("/assets/") else "no-cache"
    log.info("%s %s %d %.0fms user=%s rid=%s", request.method, path, status, (time.perf_counter() - t0) * 1000,
             getattr(request.state, "user", "-"), rid)
    return resp
