"""Gestion de excepciones (fase E2): alta, extension y revocacion. docs/DISENO_EXCEPCIONES.md §5 y §6.

Orden de los controles en cada POST: 404 gestion apagada -> 403 CSRF -> 401 sin actor -> 403 no Admin -> 422 reglas u objeto
inexistente -> 409 duplicado o ya revocada -> 404 id inexistente. Tras escribir se fuerza la version de datos: el KPI cambia ya.
"""
from __future__ import annotations

import datetime as dt
import logging
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request

from . import gestion_repo as repo
from .db import DbError
from .excepciones_routes import _db
from .gestion import Alta, Extension, Revocacion, actor, es_admin, fecha_fin, validar_alta, verificar_csrf

router = APIRouter(prefix="/api/gestion", tags=["Gestion"])
log = logging.getLogger("compliance.access")


def _hoy(request: Request) -> dt.date:
    svc = getattr(request.app.state, "svc", None)
    return svc.hoy() if svc is not None else dt.datetime.now(ZoneInfo(request.app.state.settings.tz)).date()


def _admin(request: Request):
    """Los controles comunes a todo POST; devuelve (db de escritura, esquema, actor).
    Va como dependencia para que corra antes de validar el cuerpo: sin gestion es 404 y sin CSRF 403, nunca 422."""
    db = getattr(request.app.state, "gestion_db", None)
    if db is None:
        raise HTTPException(404, "Gestion de excepciones desactivada")
    verificar_csrf(request)
    s = request.app.state.settings
    quien = actor(request, s)
    if quien is None:
        raise HTTPException(401, "Sin identidad: la gestion requiere el login del proxy")
    if not es_admin(quien, s, getattr(request.state, "rol", None)):
        raise HTTPException(403, "Solo los Admin gestionan excepciones")
    return db, _db(request)[1], quien


def _escribir(request: Request, accion: str, fn, quien: str) -> int:
    rid = getattr(request.state, "rid", None)
    try:
        id_ = fn(rid)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    except DbError as e:
        if e.duplicado:
            raise HTTPException(409, str(e)) from e
        raise
    log.info("gestion %s id=%s actor=%s rid=%s", accion, id_, quien, rid)
    svc = getattr(request.app.state, "svc", None)
    if svc is not None:
        svc.version(force=True)
    return id_


@router.get("/yo", summary="Quien soy para la gestion: si esta activa, mi correo y si soy Admin")
def yo(request: Request):
    s = request.app.state.settings
    quien = actor(request, s)
    return {"habilitada": getattr(request.app.state, "gestion_db", None) is not None, "actor": quien, "admin": es_admin(quien, s, getattr(request.state, "rol", None))}


@router.post("/excepciones", status_code=201, summary="Crea una excepcion (solo Admin)")
def crear(request: Request, alta: Alta, ctx=Depends(_admin)):
    db, s, quien = ctx
    fila = validar_alta(alta, _hoy(request))
    lectura, s_lectura = _db(request)
    if not repo.existe_objeto(lectura, s_lectura, fila["afecta"], fila["clave"], fila["tenant"]):
        raise HTTPException(422, f"{fila['clave']} no existe en el ultimo snapshot de {fila['afecta']}")
    return {"id": _escribir(request, "crear", lambda rid: repo.crear(db, s, fila, quien, rid), quien)}


@router.post("/excepciones/{id_}/extender", summary="Extiende la vigencia de una excepcion activa (solo Admin)")
def extender(request: Request, id_: int, ext: Extension, ctx=Depends(_admin)):
    db, s, quien = ctx
    hasta = fecha_fin(ext.caducidad, ext.vigente_hasta, _hoy(request))
    _escribir(request, "extender", lambda rid: repo.extender(db, s, id_, hasta, ext.motivo, quien, rid, _hoy(request)) or id_, quien)
    return {"id": id_}


@router.post("/excepciones/{id_}/revocar", summary="Revoca una excepcion; nunca se borra (solo Admin)")
def revocar(request: Request, id_: int, rev: Revocacion, ctx=Depends(_admin)):
    db, s, quien = ctx
    _escribir(request, "revocar", lambda rid: repo.revocar(db, s, id_, rev.motivo, quien, rid) or id_, quien)
    return {"id": id_}
