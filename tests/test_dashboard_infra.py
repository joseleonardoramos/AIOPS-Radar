"""Cache, calidad de datos, seguridad HTTP y estado del pipeline en el dashboard."""
import base64
import datetime as dt
import json
import logging
import threading

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from conftest import dias_atras, make_stack


def test_consistencia_detecta_vistas_que_no_cuadran():
    cfg, factory, db, svc = make_stack()
    original = svc.repo.por_tipo
    svc.repo.por_tipo = lambda f: sorted(original(f), key=lambda r: -r["en_alcance"])[1:]
    c = TestClient(create_app(cfg, svc))
    cons = c.get("/api/consistencia").json()
    assert cons["ok"] is False and any("tipo de equipo" in a for a in cons["alertas"])
    assert "tipo de equipo" in c.get("/api/overview").json()["alertas"][0]


def test_diagnostico_ok_y_detecta_una_vista_rota():
    cfg, factory, db, svc = make_stack()
    c = TestClient(create_app(cfg, svc))
    d = c.get("/api/diagnostico").json()
    assert d["ok"] and d["antiguedad"]["ok"]                        # mi antiguedad == vw_compliance_antiguedad (la de 05_compliance.sql)
    factory.master.execute("DROP VIEW vw_diferencias_inventario")
    d = c.get("/api/diagnostico").json()
    assert d["ok"] is False and [v["vista"] for v in d["vistas"] if not v["ok"]] == ["vw_diferencias_inventario"]


def test_diagnostico_incluye_mfa_sin_desplegar_no_es_error_desplegado_incompleto_si():
    """P2-11: el demo y las pruebas no tienen 08_mfa.sql; en produccion una vista MFA rota tiene que verse."""
    cfg, factory, db, svc = make_stack()
    c = TestClient(create_app(cfg, svc))
    factory.master.execute("DROP VIEW vw_mfa_kpi")                     # el demo trae MFA (P2-15): se simula 08 sin ejecutar
    factory.master.execute("DROP VIEW vw_mfa_detalle")
    d = c.get("/api/diagnostico").json()
    assert d["ok"] and d["mfa"]["desplegado"] is False and {v["vista"] for v in d["mfa"]["vistas"]} == {"vw_mfa_kpi", "vw_mfa_detalle"}
    factory.master.execute("CREATE VIEW vw_mfa_kpi AS SELECT '2026-12-08' AS snapshot_date, 'elcatador' AS tenant")
    d = c.get("/api/diagnostico").json()
    assert d["mfa"]["desplegado"] and d["mfa"]["ok"] is False and d["ok"] is False
    assert "compliance_pct" in next(v for v in d["mfa"]["vistas"] if v["vista"] == "vw_mfa_kpi")["faltan"]


def test_single_flight_y_cache_por_fecha():
    cfg, factory, db, svc = make_stack()
    c = TestClient(create_app(cfg, svc))
    d = dias_atras(factory.hoy, 10)
    db.log.clear()
    res = []
    ts = [threading.Thread(target=lambda: res.append(c.get(f"/api/overview?fecha={d}").status_code)) for _ in range(20)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert res == [200] * 20
    assert len([q for q in db.log if "FROM vw_compliance_detalle WHERE snapshot_date = ?" in q[0] and "MAX(CASE" not in q[0]]) == 1
    n = len(db.log)
    c.get(f"/api/overview?fecha={d}"); c.get(f"/api/cola?fecha={d}"); c.get(f"/api/equipos?filtro=sin_epdr&fecha={d}")
    assert len(db.log) == n


def test_un_snapshot_nuevo_invalida_la_cache():
    cfg, factory, db, svc = make_stack(VERSION_TTL=0)
    c = TestClient(create_app(cfg, svc))
    k1 = c.get("/api/kpi").json()
    manana = (factory.hoy + dt.timedelta(days=1)).isoformat()
    cols = "host, tipo_equipo, ad_ou, ad_descripcion, ad_so, estado, accion, critico, en_ad, ad_vigente, en_pmp, en_epdr, pmp_instalado, pmp_efectivo, epdr_efectivo"
    factory.master.execute(f"INSERT INTO inventario_conciliado (snapshot_date, {cols}) SELECT ?, {cols} FROM inventario_conciliado WHERE snapshot_date = ?", (manana, factory.hoy.isoformat()))
    factory.master.commit()
    assert k1["snapshot_date"] == factory.hoy.isoformat() and c.get("/api/kpi").json()["snapshot_date"] == manana


def test_semaforo_de_frescura_usa_hora_local():
    from zoneinfo import ZoneInfo
    cfg, factory, db, svc = make_stack()
    svc.cfg = cfg.__class__(**{**cfg.__dict__, "modo_demo": False})
    tz, last = ZoneInfo("America/Santo_Domingo"), factory.hoy
    svc._now = lambda: dt.datetime(last.year, last.month, last.day, 21, 30, tzinfo=tz)            # 01:30 UTC del dia siguiente
    assert svc.salud()["fresco"] and svc.salud()["mensaje"] == "Datos al dia"
    svc._now = lambda: dt.datetime.combine(last + dt.timedelta(days=1), dt.time(9, 0), tzinfo=tz)
    assert "ayer" in svc.salud()["mensaje"]
    svc._now = lambda: dt.datetime.combine(last + dt.timedelta(days=4), dt.time(9, 0), tzinfo=tz)
    s = svc.salud()
    assert not s["fresco"] and "desactualizados" in s["mensaje"]


def test_salud_muestra_el_resultado_de_la_ultima_corrida_del_pipeline(tmp_path):
    cfg, factory, db, svc = make_stack(PIPELINE_SALIDA=tmp_path)
    c = TestClient(create_app(cfg, svc))
    assert c.get("/api/salud").json()["pipeline"] is None                               # nunca corrio / volumen sin montar: no rompe
    (tmp_path / "ultima_corrida.json").write_text(json.dumps({"estado": "ABORTADA", "mensaje": "Carga abortada: EPDR caido", "fin": "2026-10-22T02:03:00-04:00",
                                                              "motivos": ["x"], "errores_extraccion": {"epdr": "503"}, "algo_interno": "no se expone"}))
    p = c.get("/api/salud").json()["pipeline"]
    assert p["estado"] == "ABORTADA" and p["errores_extraccion"] == {"epdr": "503"} and "algo_interno" not in p
    (tmp_path / "ultima_corrida.json").write_text("{ esto no es json")
    assert c.get("/api/salud").json()["pipeline"] is None


# ------------------------------------------------------------------ HTTP
def test_etag_y_304(client):
    tag = client.get("/api/kpi").headers["etag"]
    assert tag.startswith('W/"') and client.get("/api/kpi", headers={"If-None-Match": tag}).status_code == 304
    assert client.get("/api/kpi?fecha=2026-10-01", headers={"If-None-Match": tag}).status_code != 304
    assert client.get("/api/kpi", headers={"If-None-Match": f'W/"x", {tag}'}).status_code == 304


def test_actualizar_el_codigo_cambia_el_etag(monkeypatch, client):
    """Con los mismos datos, una version nueva no puede responder 304: el navegador se quedaria con la forma vieja."""
    from app import middleware
    tag = client.get("/api/kpi").headers["etag"]
    monkeypatch.setattr(middleware, "CODIGO", "otra-version")
    assert client.get("/api/kpi", headers={"If-None-Match": tag}).status_code == 200


def test_riesgo_no_usa_la_huella_de_compliance(client):
    """Su respuesta cambia al recargar parches, que esa huella no ve (ya cachea en el servidor)."""
    assert "etag" not in client.get("/api/riesgo").headers


def test_304_no_ejecuta_el_handler():
    cfg, factory, db, svc = make_stack()
    c = TestClient(create_app(cfg, svc))
    tag = c.get("/api/overview").headers["etag"]
    db.log.clear()
    assert c.get("/api/overview", headers={"If-None-Match": tag}).status_code == 304
    assert not [q for q in db.log if "vw_compliance_detalle" in q[0] or "vw_compliance_kpi" in q[0]]


def test_salud_nunca_se_cachea_y_hay_gzip(client):
    r = client.get("/api/salud")
    assert "etag" not in r.headers and r.headers["cache-control"] == "no-store"
    assert client.get("/api/cola", headers={"Accept-Encoding": "gzip"}).headers.get("content-encoding") == "gzip"


def test_cabeceras_de_seguridad(client):
    h = client.get("/api/kpi").headers
    assert "script-src 'self'" in h["content-security-policy"] and "frame-ancestors 'none'" in h["content-security-policy"]
    assert (h["x-content-type-options"], h["x-frame-options"], h["referrer-policy"]) == ("nosniff", "DENY", "no-referrer") and h["x-request-id"]
    cfg, factory, db, svc = make_stack(HSTS="true")
    assert "max-age=31536000" in TestClient(create_app(cfg, svc)).get("/healthz").headers["strict-transport-security"]


def test_errores_de_bd_no_filtran_detalles():
    cfg, factory, db, svc = make_stack()
    factory.master.execute("DROP VIEW vw_compliance_kpi"); factory.master.commit()
    r = TestClient(create_app(cfg, svc)).get("/api/kpi")
    assert r.status_code == 503 and "vw_compliance_kpi" not in r.text and "sqlite" not in r.text.lower() and "05_compliance.sql" in r.text


def test_inyeccion_sql_y_valores_hostiles(stack):
    from urllib.parse import quote
    c, m = stack["client"], stack["factory"].master
    antes = m.execute("SELECT COUNT(*) FROM inventario_conciliado").fetchone()[0]
    for v in map(lambda x: quote(x, safe=""), ["'; DROP TABLE inventario_conciliado;--", "' OR '1'='1", "%", "_", "\\", "<script>alert(1)</script>", "a" * 500, "\x00", "1; SELECT * FROM sys.sql_logins"]):
        for path in (f"/api/buscar-equipo?q={v}", f"/api/equipos?filtro=motivo&valor={v}", f"/api/trayectoria/{v}", f"/api/cola?tipo={v}&ou={v}&q={v}&prioridad={v}"):
            r = c.get(path)
            assert r.status_code in (200, 404, 422) and (r.status_code != 200 or r.json() == [] or "DROP" not in r.text)
    assert m.execute("SELECT COUNT(*) FROM inventario_conciliado").fetchone()[0] == antes


def test_la_conexion_del_dashboard_es_de_solo_lectura(stack):
    import sqlite3
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        stack["factory"]().execute("DELETE FROM inventario_conciliado")


def test_autenticacion_basica():
    cfg, factory, db, svc = make_stack(AUTH_BASIC_USER="jramos", AUTH_BASIC_PASSWORD="s3cr;et}")
    c = TestClient(create_app(cfg, svc))
    assert c.get("/api/kpi").status_code == 401 and c.get("/api/kpi").headers["www-authenticate"].startswith("Basic") and c.get("/healthz").status_code == 200
    tok = lambda u, p: {"Authorization": "Basic " + base64.b64encode(f"{u}:{p}".encode()).decode()}  # noqa: E731
    assert c.get("/api/kpi", headers=tok("jramos", "mala")).status_code == 401 and c.get("/api/kpi", headers={"Authorization": "Basic %%%"}).status_code == 401
    assert c.get("/api/kpi", headers=tok("jramos", "s3cr;et}")).status_code == 200


def test_exportar_csv_con_bom_auditoria_y_proteccion_de_formulas(caplog):
    cfg, factory, db, svc = make_stack()
    m, f = factory.master, factory.hoy.isoformat()
    m.execute("UPDATE inventario_conciliado SET host='=HYPERLINK(\"http://x\")', ad_descripcion='+cmd|calc' WHERE snapshot_date=? AND host=(SELECT host FROM vw_compliance_detalle WHERE severidad=1 AND snapshot_date=? LIMIT 1)", (f, f))
    m.commit()
    c = TestClient(create_app(cfg, svc))
    with caplog.at_level(logging.INFO, logger="compliance.audit"):
        r = c.get("/api/exportar/cola", headers={"X-Forwarded-Email": "jramos@elcatador.com"})
    assert r.status_code == 200 and r.content.startswith("\ufeff".encode()) and len(r.text.lstrip("\ufeff").splitlines()) == 63
    assert "'=HYPERLINK" in r.text and "'+cmd|calc" in r.text and ",=HYPERLINK" not in r.text
    assert any("EXPORT recurso=cola" in x.message and "jramos@elcatador.com" in x.message for x in caplog.records)
    assert c.get("/api/exportar/secretos").status_code == 404 and c.get("/api/exportar/higiene").status_code == 200


# ------------------------------------------------------------------ P0-2: una segunda carga del mismo dia cambia la version
def test_recargar_el_mismo_dia_con_las_mismas_filas_cambia_la_version_y_salud():
    from conftest import make_stack
    cfg, factory, _, svc = make_stack()
    c = TestClient(create_app(cfg, svc))
    antes = c.get("/api/salud").json()
    assert antes["version_datos"] == svc.version().tag
    factory.master.execute("UPDATE inventario_conciliado SET cargado_en = '2099-01-01 06:00:00' WHERE snapshot_date = ?",
                           (factory.hoy.isoformat(),))   # misma fecha y mismas filas: solo cambia la hora de carga
    factory.master.commit()
    despues = c.get("/api/salud").json()
    assert despues["ultimo_snapshot"] == antes["ultimo_snapshot"] and despues["filas_totales"] == antes["filas_totales"]
    assert despues["version_datos"] != antes["version_datos"]


# ------------------------------------------------------------------ excepciones E2: la version de datos las incluye
def test_la_version_cambia_al_crear_una_excepcion():
    from conftest import make_stack
    _, factory, _, svc = make_stack()
    antes = svc.version(force=True).tag
    factory.master.execute("INSERT INTO excepcion (tipo_objeto, clave, afecta, clasificacion, motivo, vigente_desde, permanente, creado_por) "
                           "VALUES ('EQUIPO', 'X1', 'compliance', 'otro', 'motivo de prueba largo', '2026-12-07', 1, 'a@b.c')")
    factory.master.commit()
    assert svc.version(force=True).tag != antes


def test_repetir_la_carga_mfa_cambia_la_version_de_datos():
    """P2-16: MFA carga aparte (y se puede forzar por tenant). El navegador solo recarga la pestana si cambia version_datos."""
    from conftest import make_stack
    cfg, factory, _, svc = make_stack()
    c = TestClient(create_app(cfg, svc))
    antes = c.get("/api/salud").json()["version_datos"]
    factory.master.execute("UPDATE mfa_usuarios SET cargado_en = '2099-01-01 06:00:00' WHERE tenant = 'bona' AND snapshot_date = ?",
                           (factory.hoy.isoformat(),))   # se repite solo la carga MFA de Bona: compliance no cambia
    factory.master.commit()
    svc.version(force=True)
    assert c.get("/api/salud").json()["version_datos"] != antes


def test_sin_vistas_mfa_la_version_sigue_funcionando():
    from conftest import make_stack
    _, factory, _, svc = make_stack()
    factory.master.execute("DROP VIEW vw_mfa_kpi"); factory.master.execute("DROP VIEW vw_mfa_detalle"); factory.master.commit()
    assert svc.version(force=True).tag


def test_sin_vw_excepcion_la_version_sigue_funcionando_y_avisa_una_vez(caplog):
    """Sin ultimo_cambio (10_excepciones.sql de E2 sin aplicar) el KPI no se refresca tras escribir: tiene que verse en el log."""
    from conftest import make_stack
    from app.db import DbError
    _, _, db, svc = make_stack()
    real = db.query
    falla = {"si": True}
    db.query = lambda sql, params=(): (_ for _ in ()).throw(DbError("falta")) if "vw_excepcion" in sql and falla["si"] else real(sql, params)
    with caplog.at_level(logging.WARNING, logger="compliance.repo"):
        v = svc.version(force=True)
        svc.version(force=True)
    assert v.excepciones is None and v.ultimo
    avisos = [r for r in caplog.records if "vw_excepcion" in r.getMessage()]
    assert len(avisos) == 1 and "10_excepciones.sql" in avisos[0].getMessage()
    falla["si"] = False                                  # se arregla la vista: deja de avisar y la huella vuelve
    assert svc.version(force=True).excepciones is not None
