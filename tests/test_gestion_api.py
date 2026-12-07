"""Excepciones E2: endpoints /api/gestion/* sobre una SQLite escribible con el esquema del demo."""
import dataclasses
import itertools
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Database, DbError, Pool
from app.demo import seed
from app.excepciones_routes import router as excepciones_router
from app.gestion_routes import router
from app.main import create_app
from conftest import make_stack
from test_excepciones_api import DbFalsa, equipo

ADMIN, OTRO = "admin@elcatador.com", "otro@elcatador.com"
CSRF = {"X-AIOPS-Gestion": "1", "Origin": "http://testserver"}
ALTA = {"tipo_objeto": "EQUIPO", "clave": "catcldb01.elcatador.local", "afecta": "compliance",
        "clasificacion": "nombre_virtual_cluster", "motivo": "Nombre virtual del cluster SQL, no es un equipo",
        "caducidad": "permanente"}
REVOCA = {"motivo": "El cluster se dio de baja en diciembre"}
_N = itertools.count()


class Conexion(sqlite3.Connection):
    """Admite el atributo nombre (sqlite3.Connection no)."""


@pytest.fixture
def conn():
    nombre = f"file:gestion_api_{next(_N)}?mode=memory&cache=shared"
    maestra = sqlite3.connect(nombre, uri=True, check_same_thread=False, factory=Conexion)
    seed.crear_esquema(maestra)
    for host in ("CATCLDB01", "LAPTOPCAT01"):
        equipo(maestra, "2026-12-07", host)
    maestra.commit()
    maestra.nombre = nombre
    return maestra


def cliente(conn, gestion=True, **kw):
    app = FastAPI()
    app.include_router(router)
    app.include_router(excepciones_router)
    app.state.settings = dataclasses.replace(Settings(), **{"confiar_cabeceras_proxy": True, "gestion_admins": (ADMIN,), **kw})
    app.state.excepciones_db = DbFalsa(conn)
    app.state.gestion_db = Database(Pool(lambda: sqlite3.connect(conn.nombre, uri=True, check_same_thread=False), size=2),
                                    dialecto="sqlite") if gestion else None
    app.add_exception_handler(DbError, lambda _r, e: JSONResponse({"detail": str(e)}, status_code=503))
    return TestClient(app)


def post(c, ruta, body, quien=ADMIN, cabeceras=CSRF):
    return c.post(ruta, json=body, headers={**cabeceras, "X-Auth-Request-Email": quien})


def filas(conn):
    return conn.execute("SELECT COUNT(*) FROM excepcion").fetchone()[0]


def test_yo_apagada(conn):
    c = cliente(conn, gestion=False)
    assert c.get("/api/gestion/yo").json() == {"habilitada": False, "actor": None, "admin": False}
    for ruta, body in (("/api/gestion/excepciones", ALTA), ("/api/gestion/excepciones/1/extender", {}),
                       ("/api/gestion/excepciones/1/revocar", REVOCA)):
        assert post(c, ruta, body).status_code == 404


def test_yo_admin(conn):
    r = cliente(conn).get("/api/gestion/yo", headers={"X-Auth-Request-Email": "Admin@ElCatador.com"}).json()
    assert r == {"habilitada": True, "actor": ADMIN, "admin": True}


def test_crear_ok_y_aparece_en_api_excepciones(conn):
    c = cliente(conn)
    r = post(c, "/api/gestion/excepciones", ALTA)
    assert r.status_code == 201 and isinstance(r.json()["id"], int)
    lista = c.get("/api/excepciones").json()["excepciones"]
    assert [(e["clave"], e["creado_por"], e["estado"]) for e in lista] == [("CATCLDB01", ADMIN, "VIGENTE")]


def test_cabecera_falsa_sin_confiar_proxy(conn):
    assert post(cliente(conn, confiar_cabeceras_proxy=False), "/api/gestion/excepciones", ALTA).status_code == 401


def test_no_admin(conn):
    assert post(cliente(conn), "/api/gestion/excepciones", ALTA, quien=OTRO).status_code == 403


def test_csrf_sin_cabecera(conn):
    r = post(cliente(conn), "/api/gestion/excepciones", ALTA, cabeceras={"Origin": "http://testserver"})
    assert r.status_code == 403 and filas(conn) == 0


def test_objeto_inexistente(conn):
    r = post(cliente(conn), "/api/gestion/excepciones", {**ALTA, "clave": "CATNOEXISTE01"})
    assert r.status_code == 422 and "no existe en el ultimo snapshot" in r.json()["detail"] and filas(conn) == 0


def test_duplicado_activo(conn):
    c = cliente(conn)
    assert post(c, "/api/gestion/excepciones", ALTA).status_code == 201
    assert post(c, "/api/gestion/excepciones", ALTA).status_code == 409
    assert filas(conn) == 1


def test_revocar_y_revocar_otra_vez(conn):
    c = cliente(conn)
    i = post(c, "/api/gestion/excepciones", ALTA).json()["id"]
    assert post(c, f"/api/gestion/excepciones/{i}/revocar", REVOCA).json() == {"id": i}
    assert post(c, f"/api/gestion/excepciones/{i}/revocar", REVOCA).status_code == 409


def test_extender_id_inexistente(conn):
    r = post(cliente(conn), "/api/gestion/excepciones/999/extender",
             {"caducidad": "90", "motivo": "Se extiende mientras migra el cluster"})
    assert r.status_code == 404


def test_resumen_refleja_la_excepcion():
    """Review Focus 1: tras crear, el KPI cambia sin esperar a la proxima carga (la cache se invalida)."""
    cfg, factory, db, svc = make_stack(CONFIAR_CABECERAS_PROXY="true", GESTION_ADMINS=ADMIN)
    app = create_app(cfg, svc)
    app.state.gestion_db = Database(Pool(lambda: sqlite3.connect(factory.nombre, uri=True, check_same_thread=False), size=2), dialecto="sqlite")
    c = TestClient(app)
    antes = c.get("/api/overview").json()["kpi"]["equipos_en_alcance"]
    host = factory.master.execute(
        "SELECT host FROM vw_compliance_detalle WHERE en_ad = 1 AND ad_vigente = 1 AND excepcion_id IS NULL "
        "AND snapshot_date = (SELECT MAX(snapshot_date) FROM vw_compliance_detalle) LIMIT 1").fetchone()[0]
    assert post(c, "/api/gestion/excepciones", {**ALTA, "clave": host, "clasificacion": "infraestructura"}).status_code == 201
    assert c.get("/api/overview").json()["kpi"]["equipos_en_alcance"] == antes - 1
