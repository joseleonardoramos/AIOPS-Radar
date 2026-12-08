"""P2-13: la pestana MFA muestra como salio la ultima carga de cada tenant (salida/ultima_corrida_mfa.json)."""
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

import mfa_main
from app.mfa_routes import router
from test_mfa_solo_nube import DbFalsa, FECHA

KPI = [{"snapshot_date": FECHA, "tenant": "catador", "tenant_nombre": "El Catador", "total_usuarios": 10, "invitados": 0,
        "deshabilitados": 0, "en_alcance": 5, "cumplen": 2, "sin_mfa": 3, "registrados": 2, "admins": 0, "admins_sin_mfa": 0,
        "sin_contrasena": 0, "compliance_pct": 40.0, "solo_nube": 0, "solo_nube_con_licencia": 0, "solo_nube_con_mfa": 0,
        "solo_nube_sin_mfa": 0, "solo_nube_mfa_pct": None}]


def cliente(salida):
    app = FastAPI()
    app.state.mfa_db, app.state.mfa_salida = DbFalsa(KPI, []), str(salida)
    app.include_router(router)
    return TestClient(app)


def test_el_resumen_trae_el_estado_de_la_ultima_carga_por_tenant_sin_las_cifras(tmp_path):
    (tmp_path / "ultima_corrida_mfa.json").write_text(json.dumps({
        "fecha": "2026-12-08", "fin": "2026-12-08T02:14:00-04:00", "modo": "completo", "tenants": {
            "catador": {"nombre": "El Catador", "estado": "OK", "en_alcance": 427, "filas_cargadas": 531},
            "bona": {"nombre": "Bona", "estado": "ABORTADO", "motivo": "falta el permiso MailboxSettings.Read"}}}), encoding="utf-8")
    c = cliente(tmp_path).get("/api/mfa/resumen").json()["corrida"]
    assert c["fecha"] == "2026-12-08" and c["fin"] == "2026-12-08T02:14:00-04:00"
    assert c["tenants"] == [{"tenant": "bona", "nombre": "Bona", "estado": "ABORTADO", "motivo": "falta el permiso MailboxSettings.Read"},
                            {"tenant": "catador", "nombre": "El Catador", "estado": "OK", "motivo": None}]


def test_sin_archivo_o_roto_la_corrida_es_none(tmp_path):
    assert cliente(tmp_path).get("/api/mfa/resumen").json()["corrida"] is None
    (tmp_path / "ultima_corrida_mfa.json").write_text("{roto", encoding="utf-8")
    assert cliente(tmp_path).get("/api/mfa/resumen").json()["corrida"] is None


def test_mfa_main_anota_cuando_termino(tmp_path, monkeypatch):
    monkeypatch.setenv("MFA_SALIDA", str(tmp_path))
    monkeypatch.setattr(mfa_main, "tenants_configurados", lambda: [])
    monkeypatch.setattr(mfa_main, "leer_ad_usuarios", lambda: [])
    mfa_main.main(["--modo", "diagnostico"])
    assert json.loads((tmp_path / "ultima_corrida_mfa.json").read_text(encoding="utf-8"))["fin"]
