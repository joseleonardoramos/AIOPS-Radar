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


# ------------------------------------------------------------------ conexion de escritura
import sqlite3  # noqa: E402

from app.db import Database, DbError, Pool, _public_message, make_gestion_database  # noqa: E402
from app.demo import seed  # noqa: E402


def db_escritura() -> Database:
    """SQLite en memoria con el esquema del demo, escribible: hace de svc_aiops_gestion en las pruebas."""
    nombre = f"file:gestion_{id(object())}?mode=memory&cache=shared"
    maestra = sqlite3.connect(nombre, uri=True, check_same_thread=False)
    seed.crear_esquema(maestra)
    db = Database(Pool(lambda: sqlite3.connect(nombre, uri=True, check_same_thread=False), size=2))
    db.dialecto, db.maestra = "sqlite", maestra
    return db


def test_transaction_hace_rollback_si_falla_el_segundo_insert():
    db = db_escritura()
    with pytest.raises(DbError):
        with db.transaction() as cur:
            cur.execute("INSERT INTO excepcion (tipo_objeto, clave, afecta, clasificacion, motivo, vigente_desde, permanente, creado_por) "
                        "VALUES ('EQUIPO', 'X1', 'compliance', 'otro', 'motivo de prueba largo', '2026-12-07', 1, 'a@b.c')")
            cur.execute("INSERT INTO excepcion_evento (excepcion_id, accion, actor) VALUES (NULL, 'crear', 'a@b.c')")
    assert db.query("SELECT COUNT(*) AS n FROM excepcion")[0]["n"] == 0


def test_transaction_confirma_si_todo_sale_bien():
    db = db_escritura()
    with db.transaction() as cur:
        cur.execute("INSERT INTO excepcion (tipo_objeto, clave, afecta, clasificacion, motivo, vigente_desde, permanente, creado_por) "
                    "VALUES ('EQUIPO', 'X1', 'compliance', 'otro', 'motivo de prueba largo', '2026-12-07', 1, 'a@b.c')")
    assert db.query("SELECT COUNT(*) AS n FROM excepcion")[0]["n"] == 1


def test_make_gestion_database_apagada_sin_usuario():
    assert make_gestion_database(Settings()) is None
    assert make_gestion_database(ajustes(gestion_sql_usuario="svc_aiops_gestion", modo_demo=True)) is None


def test_duplicado_se_reconoce():
    assert _public_message(Exception("[23000] ... (2627) Violation of UNIQUE KEY")) == "Ya existe una excepcion activa para ese objeto e indicador"
    assert DbError("x").duplicado is False
