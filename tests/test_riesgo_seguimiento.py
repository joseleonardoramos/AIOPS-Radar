"""Riesgo, entrega 2: responsable, estado y fecha por problema y por caso (spec 2026-12-14 §5)."""
import dataclasses
import datetime as dt
import itertools
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Database, DbError, Pool
from app.demo import seed
from app.gestion_routes import _hoy
from app.riesgo_routes import router
from test_gestion_api import ADMIN, CSRF, Conexion
from test_parches_api import DbFalsa

HOY = dt.date(2026, 12, 14)
NOTA = "Se acepta hasta cambiar el equipo en marzo"
_N = itertools.count()


@pytest.fixture(scope="module")
def base():
    c = sqlite3.connect(":memory:", check_same_thread=False)
    seed.build(c, HOY, 30)
    return c


@pytest.fixture
def conn(base):
    nombre = f"file:seguimiento_{next(_N)}?mode=memory&cache=shared"
    c = sqlite3.connect(nombre, uri=True, check_same_thread=False, factory=Conexion)
    base.backup(c)
    c.nombre = nombre
    return c


def cliente(conn, gestion=True, hoy=HOY) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.settings = dataclasses.replace(Settings(), confiar_cabeceras_proxy=True, gestion_admins=(ADMIN,))
    app.state.riesgo_db = app.state.excepciones_db = DbFalsa(conn)
    app.dependency_overrides[_hoy] = lambda: hoy
    app.state.gestion_db = Database(Pool(lambda: sqlite3.connect(conn.nombre, uri=True, check_same_thread=False), size=2),
                                    dialecto="sqlite") if gestion else None
    app.add_exception_handler(DbError, lambda _r, e: JSONResponse({"detail": str(e)}, status_code=503))
    return TestClient(app)


def anotar(cl, quien=ADMIN, cabeceras=CSRF, **body):
    body = {"problema": "epdr_equipo", "responsable": "Carlos", "estado": "En curso", **body}
    return cl.post("/api/riesgo/seguimiento", json=body, headers={**cabeceras, "X-Auth-Request-Email": quien})


def linea(cl, codigo="epdr_equipo"):
    return next(x for x in cl.get("/api/riesgo").json()["problemas"] if x["codigo"] == codigo)


def casos(cl, codigo="epdr_equipo"):
    return cl.get("/api/riesgo/casos", params={"problema": codigo}).json()


def test_lo_del_problema_lo_heredan_sus_casos(conn):
    cl = cliente(conn)
    assert linea(cl)["seguimiento"] is None
    assert anotar(cl, fecha="2026-12-22").status_code == 201
    s = linea(cl)["seguimiento"]
    assert (s["responsable"], s["estado"], s["fecha"], s["vencida"]) == ("Carlos", "En curso", "2026-12-22", False)
    assert all(c["seguimiento"]["responsable"] == "Carlos" and not c["propio"] for c in casos(cl))
    assert cl.get("/api/riesgo").json()["responsables"] == ["Carlos"]


def test_lo_del_caso_manda_y_se_puede_volver_al_del_problema(conn):
    cl = cliente(conn)
    anotar(cl)
    c = casos(cl)[0]
    assert anotar(cl, caso=c["caso"], tenant=c["tenant"], responsable="Ana").status_code == 201
    uno = {x["caso"]: x for x in casos(cl)}[c["caso"]]
    assert uno["seguimiento"]["responsable"] == "Ana" and uno["propio"]
    assert linea(cl)["propios"] == 1
    assert anotar(cl, caso=c["caso"], tenant=c["tenant"], quitar=True).status_code == 201
    uno = {x["caso"]: x for x in casos(cl)}[c["caso"]]
    assert uno["seguimiento"]["responsable"] == "Carlos" and not uno["propio"] and linea(cl)["propios"] == 0


def test_un_caso_que_se_resolvio_y_reaparece_no_conserva_su_anotacion(conn):
    cl = cliente(conn)
    c = casos(cl)[0]
    anotar(cl, caso=c["caso"], tenant=c["tenant"], responsable="Ana")
    conn.execute("UPDATE riesgo_seguimiento SET racha = '2026-01-01'")     # la anotacion era de una racha anterior
    conn.commit()
    uno = {x["caso"]: x for x in casos(cl)}[c["caso"]]
    assert uno["seguimiento"] is None and not uno["propio"]


def test_aceptar_exige_motivo_y_fecha_de_revision(conn):
    cl = cliente(conn)
    for body in ({}, {"nota": NOTA}, {"nota": "corto", "fecha": "2027-03-15"}, {"nota": NOTA, "fecha": "2026-12-14"},
                 {"nota": NOTA, "fecha": "2027-12-15"}):
        assert anotar(cl, estado="Aceptado", **body).status_code == 422, body


def test_aceptar_no_cambia_cifras_y_al_vencer_vuelve_a_pendiente(conn):
    cl = cliente(conn)
    antes = linea(cl)["casos"], cl.get("/api/riesgo/trimestre").json()["indicadores"]
    assert anotar(cl, estado="Aceptado", nota=NOTA, fecha="2027-03-15").status_code == 201
    t = cl.get("/api/riesgo/trimestre").json()
    assert (linea(cl)["casos"], t["indicadores"]) == antes
    assert t["aceptados"] == [{"titulo": "Laptops y desktops sin antivirus funcionando", "caso": None,
                               "motivo": NOTA, "fecha": "2027-03-15"}]
    tarde = cliente(conn, hoy=dt.date(2027, 3, 16))
    s = linea(tarde)["seguimiento"]
    assert s["estado"] == "Pendiente" and s["revision_vencida"]
    assert tarde.get("/api/riesgo/trimestre").json()["aceptados"] == []


def test_fecha_comprometida_pasada_se_marca_vencida(conn):
    anotar(cliente(conn), fecha="2026-12-20")
    assert linea(cliente(conn, hoy=dt.date(2026, 12, 21)))["seguimiento"]["vencida"]


def test_controles_de_escritura(conn):
    assert anotar(cliente(conn, gestion=False)).status_code == 404
    cl = cliente(conn)
    assert anotar(cl, cabeceras={}).status_code == 403
    assert anotar(cl, quien="").status_code == 401
    assert anotar(cl, quien="otro@x.com").status_code == 403
    assert anotar(cl, problema="inventado").status_code == 422
    assert anotar(cl, caso="NO-EXISTE", tenant="catador").status_code == 422
    assert anotar(cl, estado="Resuelto").status_code == 422
    assert anotar(cl, responsable="x" * 101).status_code == 422
    assert conn.execute("SELECT COUNT(*) FROM riesgo_seguimiento").fetchone()[0] == 0


def test_sin_la_tabla_desplegada_el_tablero_sigue_funcionando(conn):
    conn.execute("DROP VIEW vw_riesgo_seguimiento")
    conn.commit()
    d = cliente(conn).get("/api/riesgo").json()
    assert d["seguimiento_disponible"] is False and d["problemas"] and d["problemas"][0]["seguimiento"] is None
