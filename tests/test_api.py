"""API del dashboard sobre la base de demostracion (la misma que produce el pipeline real sobre el mundo sintetico)."""
from urllib.parse import quote

import pytest

from conftest import dias_atras

ENDPOINTS = ["/api/salud", "/api/fechas", "/api/overview", "/api/kpi", "/api/por-tipo", "/api/por-ou", "/api/motivos", "/api/antiguedad",
             "/api/tendencia?dias=30", "/api/tendencia-rango?granularidad=semana", "/api/cola", "/api/equipos?filtro=sin_epdr", "/api/diferencias",
             "/api/no-gobernados", "/api/higiene", "/api/reincidentes", "/api/buscar-equipo?q=LAPTOP", "/api/consistencia", "/api/diagnostico",
             "/api/kpi-fecha", "/api/por-tipo-fecha", "/api/por-ou-fecha", "/api/motivos-fecha"]


@pytest.mark.parametrize("path", ENDPOINTS)
def test_endpoint_responde_200(client, path):
    r = client.get(path)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/json")


def test_cifras_base(client):
    k = client.get("/api/kpi").json()
    assert (k["equipos_en_alcance"], k["cumplen"], k["incumplen"]) == (344, 282, 62)
    assert (k["compliance_pct"], k["proteccion_pct"], k["parches_pct"]) == (81.98, 95.35, 85.76)
    assert (k["sin_epdr"], k["con_epdr"], k["sin_parches"], k["con_parches"]) == (16, 328, 49, 295)       # conteos reales, no redondeos
    assert k["meta_pct"] == 98 and k["brecha_a_meta"] == 55


def test_overview_es_lo_mismo_que_los_endpoints_sueltos(client):
    o = client.get("/api/overview").json()
    assert o["kpi"] == client.get("/api/kpi").json() and o["por_tipo"] == client.get("/api/por-tipo").json()
    assert o["por_ou"] == client.get("/api/por-ou").json() and o["motivos"] == client.get("/api/motivos").json() and o["alertas"] == []


def test_la_cola_trae_banderas_y_orden_de_prioridad(client):
    cola = client.get("/api/cola").json()
    assert len(cola) == 62 and all({"protegido_epdr", "gestionado_parches", "dias_incumpliendo", "prioridad"} <= r.keys() and r["cumple"] is False for r in cola)
    assert [r["severidad"] for r in cola] == sorted(r["severidad"] for r in cola)
    assert all(r["prioridad"] == "CRITICO" for r in client.get("/api/cola?prioridad=CRITICO").json())
    assert len(client.get("/api/cola?limite=5").json()) == 5


def test_openapi_documenta_los_endpoints(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert {"/api/overview", "/api/equipos", "/api/cola", "/api/consistencia", "/api/exportar/{recurso}"} <= set(paths) and "/api/kpi-fecha" not in paths


def test_healthz_y_readyz(client):
    assert client.get("/healthz").json()["status"] == "ok" and client.get("/readyz").json()["status"] == "ok"


# ------------------------------------------------------------------ C1: todas las vistas respetan la fecha
DATED = ["/api/overview", "/api/kpi", "/api/por-tipo", "/api/por-ou", "/api/motivos", "/api/antiguedad", "/api/cola", "/api/diferencias",
         "/api/no-gobernados", "/api/higiene", "/api/equipos?filtro=incumplen", "/api/consistencia"]


@pytest.mark.parametrize("path", DATED)
def test_cada_endpoint_acepta_fecha(client, hoy, path):
    assert client.get(f"{path}{'&' if '?' in path else '?'}fecha={dias_atras(hoy, 25)}").status_code == 200


def test_fecha_pasada_cambia_kpi_y_cola(client, hoy):
    d = dias_atras(hoy, 40)
    k_old = client.get(f"/api/kpi?fecha={d}").json()
    assert k_old["snapshot_date"] == d and k_old["compliance_pct"] != client.get("/api/kpi").json()["compliance_pct"]
    assert len(client.get(f"/api/cola?fecha={d}").json()) == k_old["incumplen"]


def test_antiguedad_historica_no_supera_la_historia_disponible(client, hoy):
    filas = client.get(f"/api/cola?fecha={dias_atras(hoy, 60)}").json()
    assert filas and max(r["dias_incumpliendo"] for r in filas) <= 61


def test_fechas_invalidas(client):
    assert client.get("/api/kpi?fecha=2020-01-01").status_code == 404
    for malo in ("2026-13-45", "hoy", "2026-10-22';DROP TABLE x;--"):
        assert client.get(f"/api/kpi?fecha={quote(malo)}").status_code == 422


def test_consistencia_en_todas_las_fechas(client, hoy):
    for n in (0, 1, 7, 30, 60, 90, 118):
        c = client.get(f"/api/consistencia?fecha={dias_atras(hoy, n)}").json()
        assert c["ok"], (n, c["alertas"])


# ------------------------------------------------------------------ cada numero abre exactamente esos equipos
def eq(client, **q):
    r = client.get("/api/equipos?" + "&".join(f"{k}={quote(str(v))}" for k, v in q.items()))
    assert r.status_code == 200, r.text
    return r.json()


def test_numeros_del_kpi_en_varias_fechas(client, hoy):
    for fecha in (None, dias_atras(hoy, 14), dias_atras(hoy, 70)):
        extra = {"fecha": fecha} if fecha else {}
        k = client.get("/api/kpi", params=extra).json()
        for filtro, campo in (("incumplen", "incumplen"), ("sin_epdr", "sin_epdr"), ("sin_parches", "sin_parches"), ("alcance", "equipos_en_alcance"), ("cumplen", "cumplen")):
            assert len(eq(client, filtro=filtro, **extra)) == k[campo], (fecha, filtro)


def test_sin_epdr_son_realmente_sin_epdr(client):
    assert all(r["protegido_epdr"] is False for r in eq(client, filtro="sin_epdr"))
    assert all(r["gestionado_parches"] is False for r in eq(client, filtro="sin_parches"))


def test_cortes_motivos_y_antiguedad(client):
    for t in client.get("/api/por-tipo").json():
        for modo, campo in (("alcance", "en_alcance"), ("cumplen", "cumplen"), ("incumplen", "incumplen")):
            assert len(eq(client, filtro=modo, tipo=t["tipo_equipo"])) == t[campo]
    for o in client.get("/api/por-ou").json():
        assert len(eq(client, filtro="alcance", ou=o["ou_raiz"])) == o["en_alcance"] and len(eq(client, filtro="incumplen", ou=o["ou_raiz"])) == o["incumplen"]
    for m in client.get("/api/motivos").json():
        assert len(eq(client, filtro="motivo", valor=m["motivo_incumplimiento"])) == m["equipos"]
    for a in client.get("/api/antiguedad").json():
        assert len(eq(client, filtro="antiguedad", valor=a["rango_antiguedad"])) == a["equipos"]


def test_diferencias_de_inventario(client):
    d = client.get("/api/diferencias").json()
    r = d["resumen"]
    for fuente, campo in (("ad", "en_ad"), ("patch", "en_patch_manager"), ("epdr", "en_epdr")):
        assert len(eq(client, filtro="fuente", valor=fuente)) == r[campo]
    for grupo, campo in (("ad_sin_patch", "ad_sin_patch"), ("ad_sin_epdr", "ad_sin_epdr"), ("tres_fuentes", "en_las_tres"), ("patch_sin_agente", "patch_sin_agente_real")):
        assert len(eq(client, filtro="grupo", valor=grupo)) == r[campo]
    for c in d["combinaciones"]:
        assert len(eq(client, filtro="combo", valor=c["combinacion"])) == c["equipos"]
    assert sum(c["equipos"] for c in d["combinaciones"]) == r["total_hosts_unicos"] == 355


def test_con_agente_sin_ad_cuenta_equipos_unicos(client):
    r = client.get("/api/diferencias").json()["resumen"]
    assert r["fuera_de_gobierno"] == len(eq(client, filtro="grupo", valor="fuera_gobierno")) == 2
    assert r["patch_sin_ad"] + r["epdr_sin_ad"] == 3 != r["fuera_de_gobierno"]       # la suma de v1 contaba dos veces a CATSRVWEB01


def test_validacion_de_filtros(client):
    for q in ("filtro=inventado", "filtro=motivo", "filtro=fuente&valor=otra", "filtro=grupo&valor=otro"):
        assert client.get("/api/equipos?" + q).status_code == 422


def test_trayectoria_comparar_reincidentes_tendencia_busqueda(client, hoy):
    reinc = client.get("/api/reincidentes?limite=10").json()
    assert len(reinc) == 10 and reinc == sorted(reinc, key=lambda r: -r["dias_incumpliendo"])
    host = reinc[0]["host"]
    tr = client.get(f"/api/trayectoria/{host}").json()
    assert tr[0]["snapshot_date"] > tr[-1]["snapshot_date"] and tr[-1]["cambio_estado"] is False
    assert all(r["cambio_estado"] for r in client.get(f"/api/trayectoria/{host}?solo_cambios=true").json())
    assert client.get("/api/trayectoria/NO_EXISTE").json() == []
    c = client.get(f"/api/comparar?fecha_a={dias_atras(hoy, 30)}&fecha_b={dias_atras(hoy, 0)}").json()
    assert c["variacion_compliance"] == round(c["kpi_fin"]["compliance_pct"] - c["kpi_inicio"]["compliance_pct"], 2)
    assert client.get(f"/api/comparar?fecha_a=2020-01-01&fecha_b={dias_atras(hoy, 0)}").status_code == 404
    sem = client.get("/api/tendencia-rango?granularidad=semana").json()
    assert all(p["compliance_min"] <= p["compliance_pct"] <= p["compliance_max"] for p in sem)
    assert all(p["periodo"].endswith("-01") for p in client.get("/api/tendencia-rango?granularidad=mes").json())
    assert len(client.get(f"/api/tendencia-rango?desde={dias_atras(hoy, 9)}").json()) == 10
    assert client.get("/api/buscar-equipo?q=a").status_code == 422
    assert all("laptopcat1" in x["host"].lower() for x in client.get("/api/buscar-equipo?q=laptopcat1").json())
