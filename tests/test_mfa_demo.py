"""P2-14/P2-15: MFA en el modo demo. Los usuarios falsos de Entra y AD (app/demo/mfa.py) pasan por consolidar,
aplicar_alcance y mfa_sql.cargar REALES; las vistas SQLite emulan 08_mfa.sql. Cada numero de la pestana tiene su lista."""
from pathlib import Path

import pytest

from app.demo import mfa as demo_mfa


@pytest.fixture(scope="module")
def resumen(client):
    r = client.get("/api/mfa/resumen")
    assert r.status_code == 200, r.text
    return r.json()


def test_el_demo_trae_mfa_de_los_dos_tenants(resumen, hoy):
    assert resumen["fecha"] == hoy.isoformat() and resumen["es_ultimo"]
    assert [t["tenant"] for t in resumen["tenants"]] == ["bona", "catador"]
    for t in resumen["tenants"]:
        assert 0 < t["cumplen"] < t["en_alcance"] and t["compliance_pct"] == round(100 * t["cumplen"] / t["en_alcance"], 2)
        assert t["sin_mfa"] == t["en_alcance"] - t["cumplen"] == t["sin_mfa_sin_metodo"] + t["sin_mfa_sin_registrar"] + t["sin_mfa_estado_off"]
        assert t["invitados"] and t["solo_nube"] and t["buzones_no_personales"] and t["admins"] and t["metodos"]


@pytest.mark.parametrize("filtro,campo", [("sin_mfa", "sin_mfa"), ("cumplen", "cumplen"), ("alcance", "en_alcance"),
                                          ("admins_sin_mfa", "admins_sin_mfa"), ("solo_nube", "solo_nube"),
                                          ("solo_nube_sin_mfa", "solo_nube_sin_mfa"), ("invitados", "invitados"),
                                          ("buzones_no_personales", "buzones_no_personales"),
                                          ("deshabilitados_con_licencia", "deshabilitados_con_licencia")])
def test_cada_numero_coincide_con_su_lista(client, resumen, filtro, campo):
    for t in resumen["tenants"]:
        r = client.get("/api/mfa/usuarios", params={"tenant": t["tenant"], "filtro": filtro})
        assert r.status_code == 200 and len(r.json()) == t[campo], (t["tenant"], filtro)


def test_las_cuentas_solo_nube_cuentan_en_el_indicador(client, resumen):
    for t in resumen["tenants"]:
        def lista(filtro):
            r = client.get("/api/mfa/usuarios", params={"tenant": t["tenant"], "filtro": filtro})
            return {u["upn"] for u in r.json()}
        assert lista("solo_nube") and lista("solo_nube") <= lista("alcance")
        assert lista("solo_nube_sin_mfa") <= lista("sin_mfa")


def test_la_vista_de_sql_server_cuenta_las_solo_nube():
    sql = (Path(__file__).resolve().parents[1] / "sql" / "08_mfa.sql").read_text(encoding="utf-8")
    assert sql.count("alcance_ad IN ('en_alcance', 'solo_nube')") == 2          # en_alcance y cumple
    assert "Excluido: solo en la nube" not in sql


def test_deshabilitadas_con_licencia_son_alerta_de_costo(client, resumen):
    """P2-22: cuenta deshabilitada en Entra con licencia asignada = licencia pagada sin uso (fuera del indicador)."""
    assert sum(t["deshabilitados_con_licencia"] for t in resumen["tenants"]) > 0
    for t in resumen["tenants"]:
        filas = client.get("/api/mfa/usuarios", params={"tenant": t["tenant"], "filtro": "deshabilitados_con_licencia"}).json()
        assert all(not f["habilitado"] and f["con_licencia"] and not f["en_alcance"] for f in filas)


def test_hay_tendencia_y_la_carga_quedo_registrada(client, resumen):
    serie = client.get("/api/mfa/tendencia", params={"tenant": "catador"}).json()
    assert len(serie) >= demo_mfa.DIAS_MFA - 1
    assert serie[0]["compliance_pct"] < serie[-1]["compliance_pct"]          # el demo mejora con los dias


def test_el_diagnostico_ve_mfa_desplegado_y_completo(client):
    d = client.get("/api/diagnostico").json()
    assert d["mfa"]["desplegado"] and d["mfa"]["ok"] and d["ok"]
