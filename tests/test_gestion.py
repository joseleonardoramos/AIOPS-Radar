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
import itertools  # noqa: E402
import sqlite3  # noqa: E402

from app.db import Database, DbError, Pool, _public_message, make_gestion_database  # noqa: E402
from app.demo import seed  # noqa: E402


_N = itertools.count()


def db_escritura() -> Database:
    """SQLite en memoria con el esquema del demo, escribible: hace de svc_aiops_gestion en las pruebas."""
    nombre = f"file:gestion_{next(_N)}?mode=memory&cache=shared"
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


# ------------------------------------------------------------------ reglas
import datetime as dt  # noqa: E402

from pydantic import ValidationError  # noqa: E402

from app import gestion_repo  # noqa: E402
from app.gestion import Alta, fecha_fin, validar_alta  # noqa: E402

HOY = dt.date(2026, 12, 7)


def alta(**kw) -> Alta:
    base = {"tipo_objeto": "EQUIPO", "clave": "CATCLDB01", "afecta": "compliance", "clasificacion": "nombre_virtual_cluster",
            "motivo": "Nombre virtual del cluster SQL, no es un equipo", "caducidad": "permanente"}
    return Alta(**{**base, **kw})


def test_validar_alta_normaliza_la_clave():
    assert validar_alta(alta(clave="catcldb01.elcatador.local"), HOY)["clave"] == "CATCLDB01"
    u = validar_alta(alta(tipo_objeto="USUARIO", clave=" Juan@ElCatador.com ", tenant="CATADOR", afecta="mfa",
                          clasificacion="cuenta_servicio"), HOY)
    assert (u["clave"], u["tenant"]) == ("juan@elcatador.com", "CATADOR")
    f = validar_alta(alta(), HOY)
    assert (f["vigente_desde"], f["vigente_hasta"], f["permanente"]) == (HOY, None, 1)


@pytest.mark.parametrize("clase", ["cuenta_tecnica", "cuenta_compartida"])
def test_las_clases_nuevas_son_solo_de_usuarios(clase):
    u = alta(tipo_objeto="USUARIO", clave="svc@elcatador.com", tenant="CATADOR", afecta="mfa", clasificacion=clase)
    assert validar_alta(u, HOY)["clasificacion"] == clase
    with pytest.raises(HTTPException) as e:
        validar_alta(alta(clasificacion=clase), HOY)
    assert e.value.status_code == 422


@pytest.mark.parametrize("cambio", [{"afecta": "mfa"}, {"tenant": "CATADOR"}, {"clasificacion": "cuenta_servicio"},
                                    {"tipo_objeto": "USUARIO", "afecta": "mfa", "tenant": None, "clasificacion": "otro"},
                                    {"tipo_objeto": "USUARIO", "afecta": "mfa", "tenant": "CATADOR"}])
def test_validar_alta_rechaza_la_matriz(cambio):
    with pytest.raises(HTTPException) as e:
        validar_alta(alta(**cambio), HOY)
    assert e.value.status_code == 422


def test_motivo_corto_lo_rechaza_el_modelo():
    with pytest.raises(ValidationError):
        alta(motivo="   corto  14 c  ")


def test_fecha_fin():
    assert fecha_fin("30", None, HOY) == dt.date(2027, 1, 6)
    assert fecha_fin("90", None, HOY) == dt.date(2027, 3, 7)
    assert fecha_fin("permanente", None, HOY) is None
    assert fecha_fin("fecha", dt.date(2027, 12, 7), HOY) == dt.date(2027, 12, 7)
    for mala in (dt.date(2027, 12, 8), dt.date(2026, 12, 6), None):
        with pytest.raises(HTTPException):
            fecha_fin("fecha", mala, HOY)


# ------------------------------------------------------------------ escritura
def fila(**kw) -> dict:
    return {**validar_alta(alta(), HOY), **kw}


def eventos(db, accion=None):
    return db.query("SELECT * FROM excepcion_evento" + (" WHERE accion = ?" if accion else ""), (accion,) if accion else ())


def test_crear_escribe_excepcion_y_evento():
    db = db_escritura()
    i = gestion_repo.crear(db, "", fila(), ADMIN, "rid1")
    x = db.query("SELECT * FROM excepcion")
    assert len(x) == 1 and x[0]["id"] == i and x[0]["creado_por"] == ADMIN and x[0]["permanente"] == 1
    ev = eventos(db)
    assert [(e["excepcion_id"], e["accion"], e["actor"], e["request_id"]) for e in ev] == [(i, "crear", ADMIN, "rid1")]


def test_crear_duplicado_activo_da_duplicado():
    db = db_escritura()
    gestion_repo.crear(db, "", fila(), ADMIN, "r1")
    with pytest.raises(DbError) as e:
        gestion_repo.crear(db, "", fila(), ADMIN, "r2")
    assert e.value.duplicado
    assert len(db.query("SELECT id FROM excepcion")) == 1 and len(eventos(db)) == 1


def test_revocar_dos_veces_da_error_y_no_duplica_eventos():
    db = db_escritura()
    i = gestion_repo.crear(db, "", fila(), ADMIN, "r1")
    gestion_repo.revocar(db, "", i, "Fin de la prueba de validacion", ADMIN, "r2")
    x = db.query("SELECT revocado_por, revocado_en, modificado_en FROM excepcion")[0]
    assert x["revocado_por"] == ADMIN and x["revocado_en"] and x["modificado_en"]
    with pytest.raises(ValueError):
        gestion_repo.revocar(db, "", i, "Fin de la prueba de validacion", ADMIN, "r3")
    assert len(eventos(db, "revocar")) == 1
    with pytest.raises(LookupError):
        gestion_repo.revocar(db, "", 999, "Fin de la prueba de validacion", ADMIN, "r4")


def test_extender_guarda_el_valor_previo_en_antes():
    db = db_escritura()
    i = gestion_repo.crear(db, "", fila(vigente_hasta=dt.date(2027, 1, 6), permanente=0), ADMIN, "r1")
    gestion_repo.extender(db, "", i, dt.date(2027, 3, 7), "Se amplia mientras dura el retiro", ADMIN, "r2", dt.date(2027, 1, 1))
    assert str(db.query("SELECT vigente_hasta FROM excepcion")[0]["vigente_hasta"]) == "2027-03-07"
    ev = eventos(db, "extender")[0]
    assert "2027-01-06" in ev["antes"] and "2027-03-07" in ev["despues"] and ev["motivo"].startswith("Se amplia")


def test_extender_una_revocada_da_error():
    db = db_escritura()
    i = gestion_repo.crear(db, "", fila(vigente_hasta=dt.date(2027, 1, 6), permanente=0), ADMIN, "r1")
    gestion_repo.revocar(db, "", i, "Fin de la prueba de validacion", ADMIN, "r2")
    with pytest.raises(ValueError):
        gestion_repo.extender(db, "", i, dt.date(2027, 3, 7), "Se amplia mientras dura el retiro", ADMIN, "r3", dt.date(2027, 1, 1))


def test_sql_mssql_usa_output_inserted():
    sql = gestion_repo.sql_crear("mssql")
    assert "OUTPUT INSERTED.id" in sql and "SCOPE_IDENTITY" not in sql and "@@IDENTITY" not in sql
    assert "RETURNING id" in gestion_repo.sql_crear("sqlite")
