"""API del tablero de riesgo sobre las vistas SQLite del demo: sus cifras deben ser las de las pestanas."""
import datetime as dt
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import riesgo
from app.config import Settings
from app.demo import seed
from app.riesgo_routes import router
from test_parches_api import DbFalsa

HOY = dt.date(2026, 12, 14)


@pytest.fixture(scope="module")
def base():
    c = sqlite3.connect(":memory:", check_same_thread=False)
    seed.build(c, HOY, 30)
    return c


@pytest.fixture
def conn(base):
    """Copia: las pruebas que borran datos no afectan a las demas."""
    c = sqlite3.connect(":memory:", check_same_thread=False)
    base.backup(c)
    return c


def cliente(conn) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.settings = Settings()
    app.state.riesgo_db = DbFalsa(conn)
    return TestClient(app)


def uno(conn, sql):
    return conn.execute(sql).fetchone()[0] or 0


def lineas(cl):
    return {p["codigo"]: p for p in cl.get("/api/riesgo").json()["problemas"]}


def casos_de(cl, codigo):
    return cl.get("/api/riesgo/casos", params={"problema": codigo}).json()


def test_las_cifras_coinciden_con_las_pestanas(conn):
    n = {k: v["casos"] for k, v in lineas(cliente(conn)).items()}
    s = lambda *k: sum(n.get(x, 0) for x in k)   # noqa: E731

    def mfa(expr):
        return uno(conn, f"SELECT SUM({expr}) FROM vw_mfa_kpi k WHERE snapshot_date = "
                         "(SELECT MAX(snapshot_date) FROM vw_mfa_kpi k2 WHERE k2.tenant = k.tenant)")

    def mfa_det(cond):
        return uno(conn, "SELECT COUNT(*) FROM vw_mfa_detalle d WHERE snapshot_date = (SELECT MAX(snapshot_date) "
                         f"FROM vw_mfa_detalle d2 WHERE d2.tenant = d.tenant) AND {cond}")

    assert s("mfa_admin") == mfa("admins_sin_mfa") > 0
    assert s("mfa_usuario") == mfa("sin_mfa") - mfa_det("es_admin = 1 AND en_alcance = 1 AND cumple = 0")
    assert s("mfa_buzon") == mfa("buzones_no_personales")
    assert s("mfa_licencia") == mfa("deshabilitados_con_licencia") > 0
    parches = ("parches_sin_agente", "parches_sin_escaneo", "parches_atrasado", "parches_muy_servidor", "parches_muy_equipo")
    assert s(*parches) == uno(conn, "SELECT SUM(atrasados + muy_atrasados + desconocidos) FROM vw_parches_kpi WHERE snapshot_date = "
                                    "(SELECT MAX(snapshot_date) FROM vw_parches_kpi)") > 0
    assert s("epdr_servidor", "epdr_equipo") == uno(
        conn, "SELECT COUNT(*) FROM vw_compliance_detalle WHERE en_alcance = 1 AND protegido_epdr = 0 AND snapshot_date = "
              "(SELECT MAX(snapshot_date) FROM vw_compliance_detalle)") > 0


def test_la_lista_va_por_gravedad_y_resume(conn):
    d = cliente(conn).get("/api/riesgo").json()
    orden = [("Crítico", "Alto", "Medio").index(p["gravedad"]) for p in d["problemas"]]
    assert orden == sorted(orden) and d["equipos_distintos"] > 0 and d["legacy"] > 0
    assert d["fuentes"]["mfa"]["fecha"] == HOY.isoformat() and d["fuentes"]["parches"]["desde_datos"] < HOY.isoformat()
    assert all(p["desde"] <= HOY.isoformat() and p["accion"] for p in d["problemas"])


def test_casos_igualan_la_cifra(conn):
    cl = cliente(conn)
    for codigo, p in lineas(cl).items():
        casos = casos_de(cl, codigo)
        assert len(casos) == p["casos"], codigo
        assert min(c["desde"] for c in casos) == p["desde"]
    assert cl.get("/api/riesgo/casos", params={"problema": "nada"}).status_code == 422


def test_fuente_sin_vistas_sale_null(conn):
    conn.executescript("DROP VIEW vw_mfa_kpi; DROP VIEW vw_mfa_detalle;")
    d = cliente(conn).get("/api/riesgo").json()
    assert d["fuentes"]["mfa"] is None and d["fuentes"]["equipos"] is not None
    assert not any(p["codigo"].startswith("mfa_") for p in d["problemas"])


def test_tenant_atrasado_conserva_sus_casos(conn):
    antes = len(casos_de(cliente(conn), "mfa_usuario"))
    tenant = conn.execute("SELECT MIN(tenant) FROM mfa_usuarios").fetchone()[0]
    conn.execute("DELETE FROM mfa_usuarios WHERE tenant = ? AND snapshot_date = ?", (tenant, HOY.isoformat()))
    despues = casos_de(cliente(conn), "mfa_usuario")
    assert any(c["tenant"] == tenant for c in despues) and len(despues) > 0 and abs(len(despues) - antes) < antes


def test_capturas_sin_alcance_ad_no_cuentan(conn):
    conn.execute("UPDATE mfa_usuarios SET alcance_ad = NULL WHERE snapshot_date < ?", (HOY.isoformat(),))
    d = cliente(conn).get("/api/riesgo").json()
    assert d["fuentes"]["mfa"]["desde_datos"] == HOY.isoformat()


def test_mismo_upn_en_dos_tenants_son_dos(conn):
    antes = len(casos_de(cliente(conn), "mfa_usuario"))
    a, b = [r[0] for r in conn.execute("SELECT DISTINCT tenant FROM mfa_usuarios ORDER BY tenant")]
    upn_a = next(c["caso"] for c in casos_de(cliente(conn), "mfa_usuario") if c["tenant"] == a)
    upn_b = next(c["caso"] for c in casos_de(cliente(conn), "mfa_usuario") if c["tenant"] == b)
    conn.execute("UPDATE mfa_usuarios SET upn = ? WHERE tenant = ? AND upn = ?", (upn_a, b, upn_b))
    casos = casos_de(cliente(conn), "mfa_usuario")
    assert len(casos) == antes and len([c for c in casos if c["caso"] == upn_a]) == 2


def test_trimestre_compara_inicio_y_fin(conn):
    d = cliente(conn).get("/api/riesgo/trimestre").json()
    assert d["t"] == "2026-T4" and d["comparable"] and d["inicio"] < d["fin"] == HOY.isoformat()
    assert {"Equipos (compliance)", "Parches · Servidor"} <= {i["nombre"] for i in d["indicadores"]}
    assert all(i["meta"] for i in d["indicadores"])
    assert d["graves"] and {p["gravedad"] for p in d["graves"]} <= {"Crítico", "Alto"}
    for bloque in ("resueltos", "salidos", "nuevos"):
        assert all(x["casos"] > 0 and x["titulo"] for x in d[bloque])


def test_trimestre_resuelto_frente_a_salido(conn):
    """Un equipo que arranca sin antivirus: si al final lo tiene es resuelto; si dejo de estar en alcance es salido."""
    ini, fin = conn.execute("SELECT MIN(snapshot_date), MAX(snapshot_date) FROM inventario_conciliado").fetchone()
    a, b = [r[0] for r in conn.execute(
        "SELECT host FROM vw_compliance_detalle WHERE snapshot_date = ? AND en_alcance = 1 AND host IN "
        "(SELECT host FROM vw_compliance_detalle WHERE snapshot_date = ? AND en_alcance = 1) ORDER BY host LIMIT 2", (ini, fin))]
    conn.execute("UPDATE inventario_conciliado SET epdr_efectivo = 1")
    conn.execute("UPDATE inventario_conciliado SET epdr_efectivo = 0 WHERE snapshot_date = ? AND host IN (?, ?)", (ini, a, b))
    conn.execute("UPDATE inventario_conciliado SET ad_vigente = 0 WHERE snapshot_date = ? AND host = ?", (fin, b))
    d = cliente(conn).get("/api/riesgo/trimestre").json()
    epdr = lambda bloque: sum(x["casos"] for x in d[bloque] if x["problema"].startswith("epdr"))   # noqa: E731
    assert (epdr("resueltos"), epdr("salidos"), epdr("nuevos")) == (1, 1, 0)


def test_trimestre_de_un_dia_no_es_comparable(conn):
    for tabla in ("inventario_conciliado", "parches_equipo", "mfa_usuarios"):
        conn.execute(f"DELETE FROM {tabla} WHERE snapshot_date < ?", (HOY.isoformat(),))
    d = cliente(conn).get("/api/riesgo/trimestre").json()
    assert d["comparable"] is False and d["resueltos"] == d["nuevos"] == d["salidos"] == []
    assert cliente(conn).get("/api/riesgo/trimestre", params={"t": "2026-T5"}).status_code == 422


def test_cada_indicador_dice_desde_cuando_compara(conn):
    """Parches y MFA empiezan mas tarde que equipos: el periodo general no vale para todos."""
    ind = {i["nombre"]: i for i in cliente(conn).get("/api/riesgo/trimestre").json()["indicadores"]}
    assert ind["Equipos (compliance)"]["desde"] < ind["Parches · Laptop"]["desde"] < ind["Parches · Laptop"]["hasta"] == HOY.isoformat()


# ---- revision final de la rama
def trim(conn, **params):
    return cliente(conn).get("/api/riesgo/trimestre", params=params)


def fechas(conn, tabla="inventario_conciliado"):
    return conn.execute(f"SELECT MIN(snapshot_date), MAX(snapshot_date) FROM {tabla}").fetchone()


def suma(d, bloque, prefijo):
    return sum(x["casos"] for x in d[bloque] if x["problema"].startswith(prefijo))


def test_el_resumen_impreso_dice_que_fuente_falta(conn):
    conn.executescript("DROP VIEW vw_parches_kpi; DROP VIEW vw_parches_detalle;")
    d = trim(conn).json()
    assert d["fuentes"] == {"equipos": True, "parches": False, "mfa": True}
    assert d["legacy"] is None                                   # sin dato no es "ningun riesgo aceptado"


def test_no_gobernado_excluido_es_salido_no_resuelto(conn):
    ini, fin = fechas(conn)
    host = conn.execute("SELECT host FROM vw_compliance_detalle WHERE snapshot_date = ? AND en_ad = 0 AND host IN "
                        "(SELECT host FROM vw_compliance_detalle WHERE snapshot_date = ? AND en_ad = 0) LIMIT 1",
                        (ini, fin)).fetchone()[0]
    antes = trim(conn).json()
    conn.execute("INSERT INTO excepcion (tipo_objeto, clave, afecta, clasificacion, motivo, vigente_desde, permanente, "
                 "creado_por) VALUES ('EQUIPO', ?, 'compliance', 'otro', 'Excluido para la prueba del trimestre', ?, 1, 'x')",
                 (host, fin))
    d = trim(conn).json()
    assert suma(d, "salidos", "fuera") == suma(antes, "salidos", "fuera") + 1
    assert suma(d, "resueltos", "fuera") == suma(antes, "resueltos", "fuera")


def test_admin_de_clase_que_registra_mfa_es_resuelto(conn):
    ini, fin = fechas(conn, "mfa_usuarios")
    tenant, upn = conn.execute("SELECT tenant, upn FROM vw_mfa_detalle WHERE snapshot_date = ? AND es_admin = 1 AND "
                               "en_alcance = 1 LIMIT 1", (fin,)).fetchone()
    conn.execute("UPDATE mfa_usuarios SET es_admin = 1, habilitado = 1, mfa_capaz = 0 WHERE tenant = ? AND upn = ?", (tenant, upn))
    conn.execute("UPDATE mfa_usuarios SET mfa_capaz = 1, estado_mfa = 'enabled' WHERE tenant = ? AND upn = ? "
                 "AND snapshot_date = ?", (tenant, upn, fin))
    antes = trim(conn).json()
    conn.execute("INSERT INTO excepcion (tipo_objeto, clave, tenant, afecta, clasificacion, motivo, vigente_desde, permanente, "
                 "creado_por) VALUES ('USUARIO', ?, ?, 'mfa', 'cuenta_servicio', 'Cuenta de servicio de la prueba', ?, 1, 'x')",
                 (upn, tenant, ini))
    d = trim(conn).json()
    assert suma(d, "resueltos", "mfa_admin") == suma(antes, "resueltos", "mfa_admin")
    assert suma(d, "salidos", "mfa_admin") == 0


def test_los_problemas_de_usuarios_no_cuentan_como_equipos_distintos(conn):
    cl = cliente(conn)
    de_usuarios = {p for p, i in riesgo.PROBLEMAS.items() if i.familia in ("mfa", "licencia")}
    equipos = {c["caso"] for p in riesgo.PROBLEMAS if p not in de_usuarios for c in casos_de(cl, p)}
    assert casos_de(cl, "mfa_licencia") and cl.get("/api/riesgo").json()["equipos_distintos"] == len(equipos)


def test_quitar_la_licencia_a_una_cuenta_deshabilitada_es_resuelto(conn):
    ini, fin = fechas(conn, "mfa_usuarios")
    tenant, upn = conn.execute("SELECT tenant, upn FROM mfa_usuarios WHERE snapshot_date = ? AND habilitado = 1 LIMIT 1", (fin,)).fetchone()
    conn.execute("UPDATE mfa_usuarios SET habilitado = 0, con_licencia = 1 WHERE tenant = ? AND upn = ?", (tenant, upn))
    antes = trim(conn).json()
    assert upn in [c["caso"] for c in casos_de(cliente(conn), "mfa_licencia")]
    conn.execute("UPDATE mfa_usuarios SET con_licencia = 0 WHERE tenant = ? AND upn = ? AND snapshot_date = ?", (tenant, upn, fin))
    d = trim(conn).json()
    assert suma(d, "resueltos", "mfa_licencia") == suma(antes, "resueltos", "mfa_licencia") + 1
    assert suma(d, "salidos", "mfa_licencia") == suma(antes, "salidos", "mfa_licencia")
    assert upn not in [c["caso"] for c in casos_de(cliente(conn), "mfa_licencia")]


def test_capturas_sin_tipo_de_buzon_no_cuentan(conn):
    conn.execute("UPDATE mfa_usuarios SET tipo_buzon = NULL WHERE snapshot_date < ?", (HOY.isoformat(),))
    d = cliente(conn).get("/api/riesgo").json()
    assert d["fuentes"]["mfa"]["desde_datos"] == HOY.isoformat()


def test_los_legacy_son_los_del_trimestre_elegido(conn):
    conn.execute("CREATE TEMP TABLE viejos AS SELECT * FROM parches_equipo ORDER BY snapshot_date, host LIMIT 2")
    conn.execute("UPDATE viejos SET snapshot_date = '2026-09-30', es_legacy = 1, ad_vigente = 1")
    conn.execute("INSERT INTO parches_equipo SELECT * FROM viejos")
    assert trim(conn, t="2026-T3").json()["legacy"] == 2 != trim(conn).json()["legacy"]


def test_trimestre_sin_datos_es_404(conn):
    assert trim(conn, t="2020-T1").status_code == 404


def test_el_historico_se_lee_una_vez_por_version(conn):
    cl = cliente(conn)
    db = cl.app.state.riesgo_db
    leidas, original = [], db.query
    db.query = lambda sql, params=(): leidas.append(sql) or original(sql, params)
    detalle = lambda: sum("vw_mfa_detalle" in q for q in leidas)   # noqa: E731
    cl.get("/api/riesgo"), cl.get("/api/riesgo/trimestre"), cl.get("/api/riesgo/casos", params={"problema": "mfa_admin"})
    assert detalle() == 1
    conn.execute("UPDATE parches_equipo SET cargado_en = '2099-01-01 00:00:00'")   # recarga: hay que volver a leer
    cl.get("/api/riesgo")
    assert detalle() == 2


# ---- serie diaria para la curva
def total(d):
    return sum(p["casos"] for p in d["problemas"])


def test_la_serie_termina_en_los_casos_abiertos_y_empieza_cuando_estan_todas_las_fuentes(conn):
    d = cliente(conn).get("/api/riesgo").json()
    fechas_serie = [p["fecha"] for p in d["serie"]]
    assert fechas_serie == sorted(set(fechas_serie)) and len(fechas_serie) > 1
    assert d["serie"][-1] == {"fecha": HOY.isoformat(), "casos": total(d)}
    # antes de que exista parches o MFA la curva daria un salto que no es real
    assert fechas_serie[0] == max(f["desde_datos"] for f in d["fuentes"].values())


def test_el_tenant_que_no_publico_hoy_sigue_contando_en_la_serie(conn):
    conn.execute("DELETE FROM mfa_usuarios WHERE tenant = 'bona' AND snapshot_date = ?", (HOY.isoformat(),))
    d = cliente(conn).get("/api/riesgo").json()
    assert d["serie"][-1] == {"fecha": HOY.isoformat(), "casos": total(d)}


def test_el_trimestre_trae_su_serie(conn):
    s = trim(conn).json()["serie"]
    assert s and all("2026-10-01" <= p["fecha"] <= "2026-12-31" for p in s)
