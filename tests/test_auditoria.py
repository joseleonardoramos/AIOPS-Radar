"""Fallos encontrados en la auditoria del 2026-12-16: cada prueba fallaba antes de su correccion."""
import datetime as dt
import json
import os
import time
from types import SimpleNamespace

import pytest

import cruce_usuarios_ad as cu
import estado
import fuente_metodos_mfa as fm
import http_util
import mfa_main
import parches_main as pm
from app import gestion_repo
from fuente_admanager import ExtractorADManager
from fuente_entra_mfa import GraphError
from fuente_epdr import ExtractorEPDR
from fuente_patchmanager import ExtractorPatchManager
from test_gestion import ADMIN, db_escritura, fila

MOTIVO = "Se amplia mientras dura el retiro"


# ---------------------------------------------------------------- administradores
class GraphRoto:
    base = "x"

    def __init__(self, error):
        self.error = error

    def paginar(self, url):
        raise GraphError(self.error)


def test_sin_permiso_de_roles_nadie_es_admin():
    assert fm.admins(GraphRoto("Graph HTTP 403 en /v1.0/directoryRoles: denegado")) == set()


@pytest.mark.parametrize("error", ["Graph HTTP 503 en /v1.0/directoryRoles: x", "Sin conexion con Graph: Timeout"])
def test_un_fallo_pasajero_leyendo_roles_no_publica_cero_administradores(error):
    with pytest.raises(GraphError):
        fm.admins(GraphRoto(error))


# ---------------------------------------------------------------- excepciones vencidas
def _con_vencimiento(hasta):
    db = db_escritura()
    return db, gestion_repo.crear(db, "", fila(vigente_hasta=hasta, permanente=0), ADMIN, "r1")


def test_extender_una_vencida_se_rechaza_para_no_reescribir_el_pasado():
    db, i = _con_vencimiento(dt.date(2027, 1, 6))
    with pytest.raises(ValueError, match="venci"):
        gestion_repo.extender(db, "", i, dt.date(2027, 3, 7), MOTIVO, ADMIN, "r2", dt.date(2027, 1, 7))
    assert str(db.query("SELECT vigente_hasta FROM excepcion")[0]["vigente_hasta"]) == "2027-01-06"


def test_el_ultimo_dia_de_vigencia_todavia_se_puede_extender():
    db, i = _con_vencimiento(dt.date(2027, 1, 6))
    gestion_repo.extender(db, "", i, dt.date(2027, 3, 7), MOTIVO, ADMIN, "r2", dt.date(2027, 1, 6))
    assert str(db.query("SELECT vigente_hasta FROM excepcion")[0]["vigente_hasta"]) == "2027-03-07"


# ---------------------------------------------------------------- cruce con AD
@pytest.mark.parametrize("orden", [1, -1])
def test_con_correo_repetido_gana_la_cuenta_habilitada_y_dentro_de_la_ou(orden):
    base = {"upn": "", "correo": "ana@x.com", "tenant": "El Catador"}
    ad = [{**base, "habilitado": False}, {**base, "habilitado": True, "tenant": None}, {**base, "habilitado": True}][::orden]
    assert cu.cruzar([{"upn": "ana@x.com", "correo": "ana@x.com"}], ad)[0]["categoria"] == "en_alcance"


# ---------------------------------------------------------------- SQL caido al conectar
def _sin_sql():
    raise OSError("SQL Server no responde")


def test_mfa_sin_sql_deja_error_y_no_el_ok_de_ayer(tmp_path, monkeypatch):
    monkeypatch.setenv("MFA_SALIDA", str(tmp_path))
    monkeypatch.setattr(mfa_main, "tenants_configurados", lambda: [{"clave": "catador", "nombre": "El Catador"}])
    monkeypatch.setattr(mfa_main, "leer_ad_usuarios", lambda: [{"upn": "a@x"}])
    assert mfa_main.main([], conectar=_sin_sql) == 3
    t = json.loads((tmp_path / "ultima_corrida_mfa.json").read_text(encoding="utf-8"))["tenants"]["catador"]
    assert t["estado"] == "ERROR" and "SQL" in t["motivo"]


def test_parches_sin_sql_deja_error(tmp_path, monkeypatch):
    monkeypatch.setenv("PARCHES_SALIDA", str(tmp_path))
    assert pm.main([], extraer=lambda c: {}, conectar=_sin_sql) == pm.CARGA
    assert json.loads((tmp_path / "ultima_corrida_parches.json").read_text(encoding="utf-8"))["estado"] == "ERROR"


# ---------------------------------------------------------------- descargas incompletas
class Sesion:
    """Devuelve las paginas en orden; la ultima viene vacia antes de llegar al total."""

    def __init__(self, *cuerpos):
        self.cuerpos, self.headers, self.pedidos = list(cuerpos), {}, []

    def get(self, url, **kw):
        self.pedidos.append((url, kw))
        cuerpo = self.cuerpos.pop(0)
        return SimpleNamespace(status_code=200, json=lambda: cuerpo, raise_for_status=lambda: None, text="")


CFG = SimpleNamespace(base_url="https://x", authtoken="t", verificar_ssl=False, dominios="d", account_id="a", api_key="k")
LOTE = [{}] * 100


@pytest.mark.parametrize("clase,paginas", [
    (ExtractorADManager, ({"data": LOTE, "meta": {"total_no_of_objects": 150}}, {"data": []})),
    (ExtractorPatchManager, ({"message_response": {"computers": [{}] * 1000, "total": 1500}}, {"message_response": {"computers": []}})),
    (ExtractorEPDR, ({"data": [{}] * 1000, "total_items": 1500}, {"data": []})),
])
def test_una_descarga_incompleta_falla_en_vez_de_publicarse(clase, paginas):
    e = clase(CFG)
    e.sesion, e.token = Sesion(*paginas), "t"
    with pytest.raises(RuntimeError, match="incompleta"):
        e.extraer()


def test_usuarios_de_ad_para_mfa_usan_la_sesion_con_reintentos(monkeypatch):
    s = Sesion({"data": [{"LOGON_NAME": "a@x"}], "meta": {"total_no_of_objects": 1}})
    monkeypatch.setattr(http_util, "sesion_con_reintentos", lambda: s)
    assert [u["upn"] for u in cu.leer_usuarios("https://x/", "tok", "d.local", verificar_ssl=False)] == ["a@x"]
    url, kw = s.pedidos[0]
    assert url == "https://x/api/v2/users" and kw["params"]["from"] == 1 and s.headers["Authorization"] == "tok" and s.verify is False


# ---------------------------------------------------------------- limpieza de salida/
def test_se_borran_solo_los_csv_del_pipeline_con_mas_de_30_dias(tmp_path):
    viejo = time.time() - 31 * 86400
    nombres = ["crudo_ad_1.csv", "conciliado_1.csv", "excepciones_1.csv", "mfa_bona_1.csv", "otro.csv", "corridas.jsonl"]
    for n in nombres:
        (tmp_path / n).write_text("x")
        os.utime(tmp_path / n, (viejo, viejo))
    (tmp_path / "conciliado_2.csv").write_text("x")
    estado.purgar_csv(str(tmp_path))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["conciliado_2.csv", "corridas.jsonl", "otro.csv"]
