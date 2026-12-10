"""Seccion 'solo nube' de MFA (CLAUDE §9.3.1 punto 3 y §10 pendiente 21): licencia, antiguedad, API y carga."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

import fuente_entra_mfa as fe
import mfa_sql
from app.mfa_routes import router

FECHA = "2026-12-04"


# ------------------------------------------------------------------ pipeline
def test_la_consulta_de_usuarios_pide_licencias_y_fecha_de_creacion():
    assert "assignedLicenses" in fe.SELECT_USERS and "createdDateTime" in fe.SELECT_USERS


def test_consolidar_guarda_licencia_y_fecha_de_creacion():
    us = [{"id": "u1", "userPrincipalName": "a@x", "accountEnabled": True,
           "assignedLicenses": [{"skuId": "s"}], "createdDateTime": "2024-05-01T10:00:00Z"},
          {"id": "u2", "userPrincipalName": "b@x", "accountEnabled": True, "assignedLicenses": []}]
    filas, _ = fe.consolidar(us, [])
    assert [f["con_licencia"] for f in filas] == [True, False]
    assert [f["creado_en"] for f in filas] == ["2024-05-01T10:00:00Z", None]


class CursorFalso:
    def __init__(self):
        self.datos = None

    def execute(self, *a):
        pass

    def executemany(self, sql, datos):
        self.sql, self.datos = sql, datos


class ConexionFalsa:
    def __init__(self):
        self.cur = CursorFalso()

    def cursor(self):
        return self.cur

    def commit(self):
        pass

    def rollback(self):
        pass


def test_la_carga_incluye_licencia_y_fecha_normalizada():
    fila = {"user_id": "u1", "upn": "a@x", "tipo_usuario": "Member", "habilitado": True, "con_licencia": True,
            "creado_en": "2024-05-01T10:00:00Z"}
    conn = ConexionFalsa()
    mfa_sql.cargar(conn, "catador", "El Catador", FECHA, [fila])
    dato = dict(zip(mfa_sql.COLS, conn.cur.datos[0]))
    assert "con_licencia" in conn.cur.sql and "creado_en" in conn.cur.sql
    assert dato["con_licencia"] == 1 and dato["creado_en"] == "2024-05-01 10:00:00"


# ----------------------------------------------------------------------- API
def detalle(upn, **kw):
    base = {"snapshot_date": FECHA, "tenant": "catador", "tenant_nombre": "El Catador", "upn": upn, "nombre": upn,
            "tipo_usuario": "Member", "habilitado": 1, "sincronizado_ad": 0, "es_admin": 0, "mfa_registrado": 0,
            "mfa_capaz": 0, "sin_contrasena": 0, "metodo_predeterminado": None, "metodos": None,
            "sin_datos_registro": 0, "en_alcance": 0, "cumple": 0, "motivo": "x", "alcance_ad": "solo_nube",
            "con_licencia": 0, "creado_en": None, "mfa_ok": 0, "tipo_buzon": None, "buzon_no_personal": 0, "excepcion_clasificacion": None}
    return {**base, **kw}


class DbFalsa:
    def __init__(self, kpi, det):
        self.kpi, self.det, self.sqls = kpi, det, []

    def query(self, sql, params=()):
        self.sqls.append(sql)
        if "MAX(snapshot_date)" in sql:
            return [{"f": None}]
        if "DISTINCT" in sql:
            return [{"snapshot_date": FECHA}]
        if "en_alcance = 1" in sql:
            return []
        if "vw_mfa_detalle" in sql:
            return [dict(r) for r in self.det]
        return [dict(r) for r in self.kpi]


def cliente(db):
    app = FastAPI()
    app.state.mfa_db = db
    app.include_router(router)
    return TestClient(app)


def test_filtro_solo_nube_devuelve_solo_miembros_activos_y_trae_licencia_y_antiguedad():
    det = [detalle("nube@x", con_licencia=1, creado_en="2024-05-01 10:00:00"),
           detalle("invitado@x", tipo_usuario="Guest"),
           detalle("apagada@x", habilitado=0),
           detalle("ad@x", alcance_ad="en_alcance", en_alcance=1),
           detalle("fuera@x", alcance_ad="ad_fuera_de_ou")]
    r = cliente(DbFalsa([], det)).get("/api/mfa/usuarios", params={"tenant": "catador", "filtro": "solo_nube"})
    assert r.status_code == 200
    assert [u["upn"] for u in r.json()] == ["nube@x"]
    assert r.json()[0]["con_licencia"] is True and r.json()[0]["alcance_ad"] == "solo_nube"


def test_resumen_trae_los_conteos_de_solo_nube():
    kpi = [{"snapshot_date": FECHA, "tenant": "catador", "tenant_nombre": "El Catador", "total_usuarios": 10,
            "invitados": 1, "deshabilitados": 1, "en_alcance": 5, "cumplen": 4, "sin_mfa": 1, "registrados": 4,
            "admins": 0, "admins_sin_mfa": 0, "sin_contrasena": 0, "compliance_pct": 80.0,
            "solo_nube": 104, "solo_nube_con_licencia": 5,
            "solo_nube_con_mfa": 40, "solo_nube_sin_mfa": 64, "solo_nube_mfa_pct": 38.46}]
    db = DbFalsa(kpi, [])
    t = cliente(db).get("/api/mfa/resumen").json()["tenants"][0]
    assert (t["solo_nube"], t["solo_nube_con_licencia"]) == (104, 5)
    assert (t["solo_nube_con_mfa"], t["solo_nube_sin_mfa"], t["solo_nube_mfa_pct"]) == (40, 64, 38.46)
    assert any("solo_nube_con_licencia" in s for s in db.sqls)
    assert any("solo_nube_mfa_pct" in s and "solo_nube_sin_mfa" in s for s in db.sqls)


def test_resumen_sin_usuarios_solo_nube_no_inventa_porcentaje():
    kpi = [{"snapshot_date": FECHA, "tenant": "catador", "tenant_nombre": "El Catador", "total_usuarios": 1,
            "invitados": 0, "deshabilitados": 0, "en_alcance": 1, "cumplen": 1, "sin_mfa": 0, "registrados": 1,
            "admins": 0, "admins_sin_mfa": 0, "sin_contrasena": 0, "compliance_pct": 100.0,
            "solo_nube": 0, "solo_nube_con_licencia": 0,
            "solo_nube_con_mfa": 0, "solo_nube_sin_mfa": 0, "solo_nube_mfa_pct": None}]
    t = cliente(DbFalsa(kpi, [])).get("/api/mfa/resumen").json()["tenants"][0]
    assert t["solo_nube_mfa_pct"] is None


def test_filtro_solo_nube_sin_mfa_devuelve_los_que_no_cumplen_mfa():
    det = [detalle("con@x", mfa_ok=1), detalle("sin@x", mfa_ok=0),
           detalle("invitado@x", tipo_usuario="Guest", mfa_ok=0), detalle("ad@x", alcance_ad="en_alcance")]
    r = cliente(DbFalsa([], det)).get("/api/mfa/usuarios", params={"tenant": "catador", "filtro": "solo_nube_sin_mfa"})
    assert [u["upn"] for u in r.json()] == ["sin@x"]
    todos = cliente(DbFalsa([], det)).get("/api/mfa/usuarios", params={"tenant": "catador", "filtro": "solo_nube"}).json()
    por_upn = {u["upn"]: u["mfa_ok"] for u in todos}
    assert por_upn["con@x"] is True and por_upn["sin@x"] is False


def test_toda_columna_que_pide_la_api_existe_en_el_sql():
    from pathlib import Path
    from app import mfa_routes
    sql = (Path(__file__).resolve().parent.parent / "sql" / "08_mfa.sql").read_text(encoding="utf-8")
    for col in (mfa_routes.KPI_COLS + "," + mfa_routes.DET_COLS).replace("\n", " ").split(","):
        assert col.strip() in sql, f"{col.strip()} no esta en sql/08_mfa.sql"
