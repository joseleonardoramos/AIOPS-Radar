"""
Del dato crudo al dashboard, de punta a punta, SIN SQL Server ni las APIs reales:
  APIs falsas (HTTP, con las trampas reales)  ->  extractores/main.py (proceso aparte, como en el contenedor)
  ->  cargar_sql.py (SQL real, contra un pyodbc de mentira con SQLite que rechaza textos largos como SQL Server)
  ->  vistas (port de 05_compliance.sql)  ->  API del dashboard (db.py/repo.py de produccion, schema 'dbo.').
"""
import datetime as dt
import json
import sqlite3
import sys

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app
from helpers import RAIZ, contar, correr_pipeline, crear_bd, hoy_local, leer_estado

HOY = lambda: hoy_local().isoformat()  # noqa: E731


@pytest.fixture
def bd(tmp_path):
    return crear_bd(tmp_path / "aiops.sqlite", dias_previos=2)          # ayer y anteayer ya cargados, como en produccion


def api(db, tmp_path, monkeypatch, salida=None):
    """Dashboard de PRODUCCION (MODO_DEMO=false, schema dbo.) leyendo la misma BD a traves del pyodbc de mentira."""
    import importlib
    monkeypatch.syspath_prepend(str(RAIZ / "tests" / "shims"))
    sys.modules.pop("pyodbc", None)
    importlib.import_module("pyodbc")
    monkeypatch.setenv("FAKE_PYODBC_DB", str(db))
    cfg = load_settings({"MODO_DEMO": "false", "SQL_CLAVE": "x", "SQL_USUARIO": "svc_aiops_lectura", "STATIC_DIR": "/nonexistent", "LOG_LEVEL": "ERROR",
                         "VERSION_TTL": "0", "PIPELINE_SALIDA": str(salida or tmp_path / "salida")})
    return TestClient(create_app(cfg))


def correr(fuentes, tmp_path, db, *args, env=None, falla=None):
    return correr_pipeline(fuentes.env(**(env or {})), tmp_path / "salida", "--modo", "completo", *args, db=db, falla=falla)


# --------------------------------------------------------------------------- camino feliz
def test_pipeline_completo_carga_y_el_dashboard_muestra_las_mismas_cifras(fuentes, bd, tmp_path, monkeypatch):
    f = fuentes()
    codigo, out, err = correr(f, tmp_path, bd)
    assert codigo == 0, err[-600:]
    resumen = json.loads(out)
    assert resumen["conteos_crudos"] == {"ad": 353, "patch_manager": 304, "epdr": 336}      # AD=353 como en el README real
    assert resumen["carga"] == {"filas": 355, "estado": "CARGADA", "forzada": False}
    assert (resumen["base_activa_ad"], resumen["cobertura_completa_pct"]) == (344, 81.98)

    assert contar(bd, "SELECT COUNT(*) FROM inventario_conciliado WHERE snapshot_date = ?", HOY()) == 355
    assert contar(bd, "SELECT COUNT(*) FROM inventario_conciliado") == 355 * 3                 # el historico previo NO se tocó

    c = api(bd, tmp_path, monkeypatch)
    k = c.get("/api/kpi").json()
    assert k["snapshot_date"] == HOY() and (k["equipos_en_alcance"], k["cumplen"], k["incumplen"]) == (344, 282, 62)
    assert (k["sin_epdr"], k["sin_parches"]) == (16, 49)
    assert c.get("/api/consistencia").json()["ok"] and c.get("/api/diagnostico").json()["ok"]
    s = c.get("/api/salud").json()
    assert s["fresco"] and not s["modo_demo"] and s["mensaje"] == "Datos al dia"
    assert s["pipeline"]["estado"] == "OK" and "355 equipos cargados" in s["pipeline"]["mensaje"]


def test_paginacion_respeta_los_topes_reales_de_cada_api(fuentes, bd, tmp_path):
    f = fuentes()
    assert correr(f, tmp_path, bd)[0] == 0
    ad = [(q["from"], q["limit"]) for _, q in f.llamadas_a("adm")]
    assert ad == [("1", "100"), ("101", "100"), ("201", "100"), ("301", "100")]              # 353 equipos = 4 llamadas, limit<=100
    assert all(q.get("fields") for _, q in f.llamadas_a("adm"))
    assert f.tokens_emitidos == 1                                                          # un solo token OAuth por corrida
    assert [q["pagelimit"] for _, q in f.llamadas_a("pmp")] == ["1000"]


def test_la_fecha_del_snapshot_es_la_local(fuentes, bd, tmp_path):
    f = fuentes()
    correr(f, tmp_path, bd)
    assert leer_estado(tmp_path / "salida")["snapshot_date"] == HOY()


def test_modo_json_para_n8n_stdout_puro_y_no_toca_la_base(fuentes, bd, tmp_path):
    """Contrato con workflow_1_simple.json: `--modo json --silencioso` -> JSON puro en stdout, nada en la BD."""
    f = fuentes()
    antes = contar(bd, "SELECT COUNT(*) FROM inventario_conciliado")
    codigo, out, err = correr_pipeline(f.env(), tmp_path / "salida", "--modo", "json", "--silencioso", db=bd)
    assert codigo == 0
    datos = json.loads(out)
    assert set(datos) == {"resumen", "equipos"} and len(datos["equipos"]) == 355
    assert {"critico", "estado", "host", "ad_descripcion"} <= set(datos["equipos"][0])         # lo que lee el nodo "Procesar resultado"
    assert datos["resumen"]["cobertura_completa_pct"] == 81.98 and "por_tipo" in datos["resumen"]
    assert contar(bd, "SELECT COUNT(*) FROM inventario_conciliado") == antes and not (tmp_path / "salida" / "ultima_corrida.json").exists()


def test_solo_una_fuente_valida_y_muestra_muestra(fuentes, bd, tmp_path):
    f = fuentes()
    codigo, out, _ = correr_pipeline(f.env(), tmp_path / "salida", "--solo", "ad", db=bd)
    r = json.loads(out)
    assert codigo == 0 and r["conteos"]["ad"] == 353 and len(r["muestra"]) == 3 and not r["errores"]
    assert r["muestra"][0]["dias_sin_logon"] is not None                                     # las fechas con corchetes SI se parsean


def test_listar_ous(fuentes, bd, tmp_path):
    f = fuentes()
    _, out, _ = correr_pipeline(f.env(), tmp_path / "salida", "--listar-ous", db=bd)
    raices = json.loads(out)["ou_raiz"]
    assert raices["Laptop Computers"] == 211 + 4 and raices["Servers"] >= 43


# --------------------------------------------------------------------------- la guardia en acción
def test_epdr_caido_aborta_la_carga_y_la_base_queda_intacta(fuentes, bd, tmp_path, monkeypatch):
    """Defecto 1: antes se cargaba un snapshot donde TODOS los equipos aparecían SIN_EPDR."""
    f = fuentes()
    f.fallos["epdr"] = [503] * 40
    antes = contar(bd, "SELECT COUNT(*) FROM inventario_conciliado")
    codigo, out, err = correr(f, tmp_path, bd)
    assert codigo == 3
    e = leer_estado(tmp_path / "salida")
    assert e["estado"] == "ABORTADA" and "WatchGuard EPDR" in e["mensaje"] and "epdr" in e["errores_extraccion"]
    assert contar(bd, "SELECT COUNT(*) FROM inventario_conciliado") == antes
    assert contar(bd, "SELECT COUNT(*) FROM inventario_conciliado WHERE snapshot_date = ?", HOY()) == 0
    assert "password" not in out.lower() and "ClaveDePrueba" not in out + err

    s = api(bd, tmp_path, monkeypatch).get("/api/salud").json()                         # el dashboard se entera por qué
    assert s["pipeline"]["estado"] == "ABORTADA" and "WatchGuard" in s["pipeline"]["mensaje"]


def test_token_de_admanager_invalido_aborta(fuentes, bd, tmp_path):
    f = fuentes()
    codigo, _, _ = correr(f, tmp_path, bd, env={"ADM_AUTHTOKEN": "TOKEN-MALO"})
    e = leer_estado(tmp_path / "salida")
    assert codigo == 3 and "ADManager" in e["mensaje"] and "TOKEN-MALO" not in json.dumps(e)


def test_caida_brusca_sin_error_aborta_y_forzar_la_publica(fuentes, bd, crudo_hoy, tmp_path):
    f = fuentes(epdr=crudo_hoy[2][:40])                                                  # EPDR responde 200 pero con 40 de 336
    codigo, out, _ = correr(f, tmp_path, bd)
    e = leer_estado(tmp_path / "salida")
    assert codigo == 3 and e["estado"] == "ABORTADA" and any("Caida" in m and "equipos en EPDR" in m for m in e["motivos"])
    assert contar(bd, "SELECT COUNT(*) FROM inventario_conciliado WHERE snapshot_date = ?", HOY()) == 0

    codigo, out, _ = correr(f, tmp_path, bd, "--forzar")
    e = leer_estado(tmp_path / "salida")
    total = json.loads(out)["total_equipos"]                                           # sin el EPDR completo, 1 equipo que solo existia ahi desaparece
    assert codigo == 0 and e["estado"] == "OK_FORZADA" and total == 354
    assert contar(bd, "SELECT COUNT(*) FROM inventario_conciliado WHERE snapshot_date = ?", HOY()) == total


def test_umbral_de_caida_configurable(fuentes, bd, crudo_hoy, tmp_path):
    f = fuentes(epdr=crudo_hoy[2][:40])
    assert correr(f, tmp_path, bd, env={"UMBRAL_CAIDA_PCT": "95"})[0] == 0               # una caida del 88 % es aceptable con 95


def test_reintentos_de_red_hacen_que_un_corte_corto_no_cuente(fuentes, bd, tmp_path):
    f = fuentes()
    f.fallos["adm"] = [503, 503]
    f.fallos["epdr"] = [429]
    codigo, _, _ = correr(f, tmp_path, bd)
    assert codigo == 0 and leer_estado(tmp_path / "salida")["estado"] == "OK"


def test_admanager_rechaza_fields_y_se_reintenta_sin_filtro(fuentes, bd, tmp_path):
    f = fuentes()
    f.rechaza_fields = True
    assert correr(f, tmp_path, bd)[0] == 0
    assert any("fields" not in q for _, q in f.llamadas_a("adm")) and sum(1 for _, q in f.llamadas_a("adm") if "fields" in q) == 1


# --------------------------------------------------------------------------- carga a SQL: atomicidad y anchos
def test_carga_es_idempotente_por_dia(fuentes, bd, tmp_path):
    f = fuentes()
    assert correr(f, tmp_path, bd)[0] == 0 and correr(f, tmp_path, bd)[0] == 0
    assert contar(bd, "SELECT COUNT(*) FROM inventario_conciliado WHERE snapshot_date = ?", HOY()) == 355
    assert contar(bd, "SELECT COUNT(*) FROM inventario_conciliado") == 355 * 3


def test_error_a_mitad_de_la_carga_hace_rollback_y_conserva_el_snapshot_de_hoy(fuentes, bd, tmp_path):
    f = fuentes()
    assert correr(f, tmp_path, bd)[0] == 0
    codigo, _, err = correr(f, tmp_path, bd, falla="executemany")
    e = leer_estado(tmp_path / "salida")
    assert codigo == 4 and e["estado"] == "ERROR" and "fallo simulado" in e["mensaje"]
    assert contar(bd, "SELECT COUNT(*) FROM inventario_conciliado WHERE snapshot_date = ?", HOY()) == 355     # el DELETE se deshizo


def test_nombres_demasiado_largos_se_recortan_en_vez_de_tumbar_la_carga(fuentes, bd, crudo_hoy, tmp_path):
    """Defecto 2: un hostname de 80 caracteres / una descripcion de 400 hacia que SQL Server rechazara TODA la carga."""
    ad = [dict(r) for r in crudo_hoy[0]]
    ad[0]["DESCRIPTION"] = "X" * 400
    ad[0]["OPERATING_SYSTEM"] = "Windows " * 40
    larga = dict(ad[1])
    larga["COMPUTER_NAME"] = "LAPTOPCAT" + "9" * 70
    ad.append(larga)
    f = fuentes(ad=ad)
    codigo, out, err = correr(f, tmp_path, bd)
    assert codigo == 0, err[-500:]
    assert contar(bd, "SELECT MAX(LENGTH(host)) FROM inventario_conciliado WHERE snapshot_date = ?", HOY()) == 64
    assert contar(bd, "SELECT MAX(LENGTH(ad_so)) FROM inventario_conciliado WHERE snapshot_date = ?", HOY()) == 128
    assert contar(bd, "SELECT MAX(LENGTH(ad_descripcion)) FROM inventario_conciliado WHERE snapshot_date = ?", HOY()) == 255


def test_sin_el_recorte_el_servidor_rechazaria_la_carga():
    """Demuestra que el pyodbc de mentira SI se comporta como SQL Server (si no, la prueba anterior no probaria nada)."""
    sys.path.insert(0, str(RAIZ / "tests" / "shims"))
    import importlib
    import cargar_sql
    sh = importlib.import_module("pyodbc")
    cur = sh.Cursor.__new__(sh.Cursor)
    cur._cur = type("C", (), {"executemany": lambda *a: None, "rowcount": 0})()
    with pytest.raises(sh.Error, match="truncated"):
        cur.executemany("INSERT INTO dbo.inventario_conciliado (host) VALUES (?)", [("H" * 65,)])
    assert cargar_sql._valor("H" * 100, "host") == "H" * 64


# --------------------------------------------------------------------------- duplicados y filtros de OU
def test_registro_viejo_duplicado_en_patch_manager_no_genera_un_falso_agente_fallido(fuentes, bd, crudo_hoy, tmp_path):
    cumple = next(r for r in crudo_hoy[1] if r["installation_status"] == 22)
    viejo = dict(cumple, installation_status=23, agent_last_contact_time=1500000000000)       # el mismo host, desinstalado, DESPUES en la lista
    f = fuentes(pmp=list(crudo_hoy[1]) + [viejo])
    codigo, out, _ = correr(f, tmp_path, bd)
    assert codigo == 0 and json.loads(out)["duplicados_descartados"]["patch_manager"] == 1
    assert contar(bd, "SELECT estado FROM inventario_conciliado WHERE host = ? AND snapshot_date = ?", cumple["resource_name"].upper(), HOY()) != "AGENTE_FALLIDO"
    assert contar(bd, "SELECT pmp_instalado FROM inventario_conciliado WHERE host = ? AND snapshot_date = ?", cumple["resource_name"].upper(), HOY()) == 1


def test_lista_blanca_de_ou_descarta_lo_que_no_corresponde(fuentes, bd, tmp_path):
    f = fuentes()
    sin_ad = "SELECT host FROM inventario_conciliado WHERE estado = 'NO_GOBERNADO' AND en_ad = 0 AND snapshot_date = ?"
    assert correr(f, tmp_path, bd)[0] == 0
    no_gobernados = {h for (h,) in sqlite3.connect(bd).execute(sin_ad, (HOY(),)).fetchall()}
    codigo, out, _ = correr(f, tmp_path, bd, env={"OU_INCLUIDAS": "Desktop Computers,Servers,Laptop Computers"})
    r = json.loads(out)
    assert codigo == 0
    # 9 equipos en 'Computers' + NAS en 'Servers Unix' (OU hermana con el mismo prefijo: NO debe colarse).
    # Los 2 con agente y sin AD ya no se descartan: son NO_GOBERNADO (CLAUDE.md §10 P0-1).
    assert r["descartados_por_filtro"]["fuera_de_ou"] == 10 and r["total_equipos"] == 345
    assert contar(bd, "SELECT COUNT(*) FROM inventario_conciliado WHERE estado = 'NO_GOBERNADO' AND en_ad = 0 AND snapshot_date = ?", HOY()) >= 2
    assert {h for (h,) in sqlite3.connect(bd).execute(sin_ad, (HOY(),)).fetchall()} == no_gobernados    # la lista blanca no los toca
    assert contar(bd, "SELECT COUNT(*) FROM inventario_conciliado WHERE host = 'CATNASQNAP01' AND snapshot_date = ?", HOY()) == 0
