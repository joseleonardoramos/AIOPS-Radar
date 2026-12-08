"""Excepciones E1: API de lectura (docs/DISENO_EXCEPCIONES.md §5, §7 y §8). Sobre las vistas SQLite del demo."""
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.db import DbError
from app.demo import seed
from app import excepciones_routes
from app.excepciones_routes import router

D1, D2 = "2026-12-06", "2026-12-07"


class DbFalsa:
    """Misma firma que app.db.Database.query; un error de SQL sale como DbError (503)."""

    def __init__(self, conn):
        self.conn = conn

    def query(self, sql, params=()):
        try:
            cur = self.conn.execute(sql, params)
        except sqlite3.OperationalError as e:
            raise DbError(str(e)) from e
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, f)) for f in cur.fetchall()]


def equipo(conn, d, host, vigente=1):
    conn.execute("INSERT INTO inventario_conciliado (snapshot_date, host, estado, en_ad, en_pmp, en_epdr, ad_vigente, "
                 "epdr_efectivo, pmp_efectivo) VALUES (?, ?, 'COMPLETO', 1, 1, 1, ?, 1, 1)", (d, host, vigente))


def excepcion(conn, clave, **kw):
    fila = {"tipo_objeto": "EQUIPO", "clave": clave, "tenant": None, "afecta": "compliance",
            "clasificacion": "nombre_virtual_cluster", "motivo": "Nombre virtual del cluster SQL, no es un equipo",
            "vigente_desde": D1, "vigente_hasta": None, "permanente": 1, "creado_por": "dba@elcatador.com",
            "revocado_por": None, "revocado_en": None, **kw}
    conn.execute(f"INSERT INTO excepcion ({', '.join(fila)}) VALUES ({', '.join('?' * len(fila))})", tuple(fila.values()))


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:", check_same_thread=False)
    seed.crear_esquema(c)
    for d in (D1, D2):
        for i in range(18):
            equipo(c, d, f"LAPTOPCAT{i:02}")
        equipo(c, d, "CATCLDB01")
        equipo(c, d, "CATSRVPR05")
        equipo(c, d, "CATVIEJO01", vigente=0)
    excepcion(c, "CATCLDB01")
    excepcion(c, "CATSRVPR05", clasificacion="otro", vigente_desde=D2, vigente_hasta="2999-01-01", permanente=0)
    excepcion(c, "CATVIEJO01", clasificacion="infraestructura")
    excepcion(c, "LAPTOPCAT00", clasificacion="otro", revocado_por="dba@elcatador.com", revocado_en="2026-12-01 15:00:00")
    c.commit()
    return c


def cliente(conn):
    app = FastAPI()
    app.include_router(router)
    app.state.excepciones_db = DbFalsa(conn)
    app.add_exception_handler(DbError, lambda _r, e: JSONResponse({"detail": str(e)}, status_code=503))
    return TestClient(app)


def test_lista_todas_con_estado_y_conteo_por_estado(conn):
    r = cliente(conn).get("/api/excepciones").json()
    assert {e["clave"]: e["estado"] for e in r["excepciones"]} == {
        "CATCLDB01": "VIGENTE", "CATSRVPR05": "VIGENTE", "CATVIEJO01": "VIGENTE", "LAPTOPCAT00": "REVOCADA"}
    assert r["estados"] == {"VIGENTE": 3, "POR_VENCER": 0, "VENCIDA": 0, "REVOCADA": 1}


def test_filtra_por_estado_y_por_indicador(conn):
    c = cliente(conn)
    assert [e["clave"] for e in c.get("/api/excepciones", params={"estado": "REVOCADA"}).json()["excepciones"]] == ["LAPTOPCAT00"]
    assert c.get("/api/excepciones", params={"afecta": "parches"}).json()["excepciones"] == []
    assert c.get("/api/excepciones", params={"estado": "OTRA"}).status_code == 422


def test_contador_del_indicador_solo_cuenta_vigentes_en_ad_del_ultimo_snapshot(conn):
    ind = {i["afecta"]: i for i in cliente(conn).get("/api/excepciones").json()["indicadores"]}
    c = ind["compliance"]
    # CATCLDB01 y CATSRVPR05 salen del indicador hoy; CATVIEJO01 no cuenta (AD no vigente)
    assert (c["fecha"], c["excluidos"], c["en_indicador"]) == (D2, 2, 18)
    assert c["pct"] == 10.0
    assert "mfa" not in ind          # el demo no tiene vistas de MFA: el indicador se omite, no rompe la respuesta


def test_aviso_cuando_los_excluidos_superan_el_porcentaje(conn, monkeypatch):
    monkeypatch.setattr(excepciones_routes, "AVISO_PCT", 10.0)
    c = cliente(conn).get("/api/excepciones").json()
    assert c["aviso_pct"] == 10.0 and c["indicadores"][0]["aviso"] is False      # 10 % no supera el 10 %
    monkeypatch.setattr(excepciones_routes, "AVISO_PCT", 5.0)
    assert cliente(conn).get("/api/excepciones").json()["indicadores"][0]["aviso"] is True


def test_drill_de_excluidos_coincide_con_el_contador(conn):
    r = cliente(conn).get("/api/excepciones/excluidos", params={"afecta": "compliance"}).json()
    assert r["fecha"] == D2
    assert [(f["clave"], f["clasificacion"]) for f in r["filas"]] == [("CATCLDB01", "nombre_virtual_cluster"), ("CATSRVPR05", "otro")]
    assert r["filas"][0]["motivo"].startswith("Nombre virtual")


def test_drill_valida_el_indicador(conn):
    c = cliente(conn)
    assert c.get("/api/excepciones/excluidos", params={"afecta": "x"}).status_code == 422
    assert c.get("/api/excepciones/excluidos", params={"afecta": "mfa"}).status_code == 200   # el demo ya trae MFA
    conn.execute("DROP VIEW vw_mfa_kpi"); conn.execute("DROP VIEW vw_mfa_detalle")
    assert c.get("/api/excepciones/excluidos", params={"afecta": "mfa"}).status_code == 503   # MFA sin desplegar


def test_sin_tabla_de_excepciones_responde_503():
    c = sqlite3.connect(":memory:", check_same_thread=False)
    assert cliente(c).get("/api/excepciones").status_code == 503


def test_demo_muestra_una_excepcion_por_estado_sin_cambiar_las_cifras(client):
    """App completa en modo demo (conftest): el router esta montado y las excepciones del demo no tocan el KPI."""
    r = client.get("/api/excepciones").json()
    assert r["estados"] == {"VIGENTE": 1, "POR_VENCER": 1, "VENCIDA": 1, "REVOCADA": 1}
    comp = next(i for i in r["indicadores"] if i["afecta"] == "compliance")
    assert (comp["en_indicador"], comp["excluidos"]) == (344, 0)
    assert client.get("/api/excepciones/excluidos", params={"afecta": "compliance"}).json()["filas"] == []
