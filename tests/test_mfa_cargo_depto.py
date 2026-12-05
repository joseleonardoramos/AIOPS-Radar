"""MFA: cargo y departamento (Graph jobTitle/department) y desglose de los 'sin MFA' por causa."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

import fuente_entra_mfa as fe
import mfa_sql
from app.mfa_routes import router
from test_mfa_solo_nube import ConexionFalsa, DbFalsa, FECHA, detalle


def cliente(db):
    app = FastAPI()
    app.state.mfa_db = db
    app.include_router(router)
    return TestClient(app)


def test_la_consulta_pide_cargo_y_departamento():
    assert "jobTitle" in fe.SELECT_USERS and "department" in fe.SELECT_USERS


def test_consolidar_guarda_cargo_y_departamento_o_vacio():
    us = [{"id": "u1", "userPrincipalName": "a@x", "accountEnabled": True, "jobTitle": "Analista", "department": "TI"},
          {"id": "u2", "userPrincipalName": "b@x", "accountEnabled": True}]
    filas, _ = fe.consolidar(us, [])
    assert [(f["cargo"], f["departamento"]) for f in filas] == [("Analista", "TI"), (None, None)]


def test_la_carga_incluye_cargo_y_departamento_truncados():
    fila = {"user_id": "u1", "upn": "a@x", "tipo_usuario": "Member", "habilitado": True,
            "cargo": "C" * 300, "departamento": "Finanzas"}
    conn = ConexionFalsa()
    mfa_sql.cargar(conn, "catador", "El Catador", FECHA, [fila])
    dato = dict(zip(mfa_sql.COLS, conn.cur.datos[0]))
    assert "cargo" in conn.cur.sql and "departamento" in conn.cur.sql
    assert len(dato["cargo"]) == 256 and dato["departamento"] == "Finanzas"


def test_el_detalle_trae_cargo_departamento_y_causa():
    det = [detalle("a@x", cargo="Analista", departamento="TI", causa_sin_mfa="sin_metodo")]
    u = cliente(DbFalsa([], det)).get("/api/mfa/usuarios", params={"tenant": "catador", "filtro": "solo_nube"}).json()[0]
    assert (u["cargo"], u["departamento"], u["causa_sin_mfa"]) == ("Analista", "TI", "sin_metodo")


def test_el_resumen_trae_el_desglose_por_causa():
    kpi = [{"snapshot_date": FECHA, "tenant": "catador", "tenant_nombre": "El Catador", "total_usuarios": 10,
            "invitados": 0, "deshabilitados": 0, "en_alcance": 5, "cumplen": 2, "sin_mfa": 3, "registrados": 2,
            "admins": 0, "admins_sin_mfa": 0, "sin_contrasena": 0, "compliance_pct": 40.0,
            "solo_nube": 4, "solo_nube_con_licencia": 1, "solo_nube_con_mfa": 1, "solo_nube_sin_mfa": 3,
            "solo_nube_mfa_pct": 25.0,
            "sin_mfa_sin_metodo": 1, "sin_mfa_sin_registrar": 1, "sin_mfa_estado_off": 1,
            "solo_nube_sin_metodo": 2, "solo_nube_sin_registrar": 1, "solo_nube_estado_off": 0}]
    t = cliente(DbFalsa(kpi, [])).get("/api/mfa/resumen").json()["tenants"][0]
    assert (t["sin_mfa_sin_metodo"], t["sin_mfa_sin_registrar"], t["sin_mfa_estado_off"]) == (1, 1, 1)
    assert (t["solo_nube_sin_metodo"], t["solo_nube_sin_registrar"], t["solo_nube_estado_off"]) == (2, 1, 0)


def test_filtros_por_causa_separan_alcance_y_solo_nube():
    det = [detalle("a@x", alcance_ad="en_alcance", en_alcance=1, causa_sin_mfa="sin_registrar"),
           detalle("b@x", alcance_ad="en_alcance", en_alcance=1, causa_sin_mfa="sin_metodo"),
           detalle("c@x", causa_sin_mfa="sin_registrar"),
           detalle("d@x", alcance_ad="en_alcance", en_alcance=1, cumple=1, causa_sin_mfa=None)]
    c = cliente(DbFalsa([], det))
    r = c.get("/api/mfa/usuarios", params={"tenant": "catador", "filtro": "sin_mfa_causa", "valor": "sin_registrar"})
    assert [u["upn"] for u in r.json()] == ["a@x"]
    r = c.get("/api/mfa/usuarios", params={"tenant": "catador", "filtro": "solo_nube_causa", "valor": "sin_registrar"})
    assert [u["upn"] for u in r.json()] == ["c@x"]
    assert c.get("/api/mfa/usuarios", params={"tenant": "catador", "filtro": "sin_mfa_causa"}).status_code == 422
