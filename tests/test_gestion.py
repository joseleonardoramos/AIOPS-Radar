"""Excepciones E2: identidad, CSRF, transaccion y reglas de escritura (docs/superpowers/plans/2026-12-07-excepciones-e2.md)."""
import dataclasses

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app import gestion
from app.config import Settings, load_settings

ADMIN = "admin@elcatador.com"


def req(headers: dict) -> Request:
    h = {"host": "testserver", **{k.lower(): v for k, v in headers.items()}}
    return Request({"type": "http", "method": "POST", "path": "/", "scheme": "http", "server": ("testserver", 80),
                    "query_string": b"", "headers": [(k.encode(), v.encode()) for k, v in h.items()]})


def ajustes(**kw) -> Settings:
    return dataclasses.replace(Settings(), **kw)


# ------------------------------------------------------------------ identidad
def test_actor_solo_si_se_confia_en_el_proxy():
    r = req({"X-Auth-Request-Email": "Admin@ElCatador.com"})
    assert gestion.actor(r, ajustes(confiar_cabeceras_proxy=False)) is None
    assert gestion.actor(r, ajustes(confiar_cabeceras_proxy=True)) == ADMIN
    assert gestion.actor(req({}), ajustes(confiar_cabeceras_proxy=True)) is None


def test_es_admin_por_lista():
    s = ajustes(gestion_admins=(ADMIN,))
    assert gestion.es_admin(ADMIN, s)
    assert not gestion.es_admin("otro@elcatador.com", s) and not gestion.es_admin(None, s)


def test_load_settings_gestion():
    s = load_settings({"GESTION_ADMINS": " A@x.com, ,b@x.com", "CONFIAR_CABECERAS_PROXY": "true", "GESTION_SQL_USUARIO": "svc_aiops_gestion"})
    assert s.gestion_admins == ("a@x.com", "b@x.com") and s.confiar_cabeceras_proxy and s.gestion_sql_usuario == "svc_aiops_gestion"
    assert load_settings({}).gestion_admins == () and not load_settings({}).confiar_cabeceras_proxy


# ------------------------------------------------------------------ CSRF
VALIDAS = {"Content-Type": "application/json", "X-AIOPS-Gestion": "1", "Origin": "http://testserver"}


def test_csrf_acepta_la_peticion_del_propio_tablero():
    gestion.verificar_csrf(req(VALIDAS))
    gestion.verificar_csrf(req({**VALIDAS, "Origin": "https://testserver"}))   # detras del proxy TLS el esquema interno es http


@pytest.mark.parametrize("cambio", [{"X-AIOPS-Gestion": None}, {"Origin": "https://malo.com"}, {"Origin": None},
                                    {"Content-Type": "text/plain"}])
def test_csrf_rechaza(cambio):
    h = {k: v for k, v in {**VALIDAS, **cambio}.items() if v is not None}
    with pytest.raises(HTTPException) as e:
        gestion.verificar_csrf(req(h))
    assert e.value.status_code == 403
