"""Aplicacion FastAPI: API + frontend estatico. `create_app()` permite probarla con otra configuracion."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware

from . import middleware
from .config import Settings, load_settings
from .db import DbError, make_database, make_gestion_database
from .repo import Repo
from .routes import router
from .service import BadRequest, Compliance, NotFound

log = logging.getLogger("compliance")
VERSION = "2.0.0"


def create_app(settings: Settings | None = None, service: Compliance | None = None) -> FastAPI:
    s = settings or load_settings()
    logging.basicConfig(level=s.log_level, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    owned_db = None
    if service is None:
        owned_db = make_database(s)
        service = Compliance(Repo(owned_db, "" if s.modo_demo else s.sql_schema), s)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        log.info("Compliance Dashboard %s | modo=%s | servidor=%s", VERSION, "DEMO" if s.modo_demo else "SQL", s.servidor_publico)
        yield
        for db in (owned_db, app.state.gestion_db):
            if db is not None:
                db.pool.close()

    app = FastAPI(title="AIOPS-Radar · Tablero de Riesgo TI", version=VERSION, lifespan=lifespan,
                  description="Solo lectura sobre las vistas vw_compliance_* de AIOPS.")
    app.state.svc, app.state.settings = service, s
    app.include_router(router)
    from .mfa_routes import router as mfa_router
    app.include_router(mfa_router)
    from .parches_routes import router as parches_router
    app.include_router(parches_router)
    from .excepciones_routes import router as excepciones_router
    app.include_router(excepciones_router)
    from .riesgo_routes import router as riesgo_router
    app.include_router(riesgo_router)
    from .gestion_routes import router as gestion_router
    app.include_router(gestion_router)
    app.state.gestion_db = make_gestion_database(s)     # None: gestion apagada (sin GESTION_SQL_USUARIO o demo)
    from .auth import LimitadorIntentos, router as auth_router
    app.include_router(auth_router)
    app.state.limitador = LimitadorIntentos(s.login_max_fallos, s.login_bloqueo_min)
    if s.modo_login:
        from .ldap_auth import Directorio
        app.state.directorio = Directorio(s)

    for exc, code in ((DbError, 503), (NotFound, 404), (BadRequest, 422)):
        app.add_exception_handler(exc, lambda _r, e, c=code: JSONResponse({"detail": str(e)}, status_code=c))

    @app.exception_handler(Exception)
    async def _any(_: Request, exc: Exception):
        log.exception("Error no controlado")
        return JSONResponse({"detail": "Error interno"}, status_code=500)

    @app.get("/healthz", include_in_schema=False)
    def healthz():
        return {"status": "ok", "version": VERSION}

    @app.get("/readyz", include_in_schema=False)
    def readyz():
        ok = service.repo.db.ping()
        return JSONResponse({"status": "ok" if ok else "sin_bd"}, status_code=200 if ok else 503)

    middleware.install(app, s)
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    if os.path.isdir(s.static_dir):
        app.mount("/", StaticFiles(directory=s.static_dir, html=True), name="static")
    else:
        log.warning("No existe el directorio estatico %s: solo se sirve la API", s.static_dir)
    return app


def app_factory() -> FastAPI:
    return create_app()
