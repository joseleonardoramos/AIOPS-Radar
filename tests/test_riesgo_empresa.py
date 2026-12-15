"""Riesgo por empresa: los equipos de Bona se reconocen por el prefijo de su nombre (BONA, BN); MFA ya viene por tenant."""
import pytest

from test_riesgo_api import HOY, base, casos_de, cliente, conn, lineas, trim   # noqa: F401  (fixtures)


def bonificar(conn, n=25, desde=None):
    """Renombra n equipos como de Bona, en inventario y parches (opcional: solo desde un dia)."""
    todos = [r[0] for r in conn.execute("SELECT DISTINCT host FROM inventario_conciliado WHERE host LIKE 'LAPTOPCAT%' ORDER BY host")]
    hosts = todos[::max(1, len(todos) // n)][:n]               # repartidos: unos cumplen y otros no
    for h in hosts:
        for tabla in ("inventario_conciliado", "parches_equipo"):
            conn.execute(f"UPDATE {tabla} SET host = ? WHERE host = ?" + (" AND snapshot_date >= ?" if desde else ""),
                         (f"BONA{h[9:]}", h) + ((desde,) if desde else ()))
    return hosts


def por_empresa(conn, empresa):
    return {k: v["casos"] for k, v in
            ((p["codigo"], p) for p in cliente(conn).get("/api/riesgo", params={"empresa": empresa}).json()["problemas"])}


def test_las_dos_empresas_suman_el_total(conn):
    antes = {k: v["casos"] for k, v in lineas(cliente(conn)).items()}
    bonificar(conn)
    todas = {k: v["casos"] for k, v in lineas(cliente(conn)).items()}
    assert todas == antes                                   # renombrar no cambia el total
    cat, bona = por_empresa(conn, "catador"), por_empresa(conn, "bona")
    assert any(k.startswith(("epdr", "parches")) for k in bona)
    for codigo, n in todas.items():
        assert cat.get(codigo, 0) + bona.get(codigo, 0) == n, codigo


def test_bona_sin_equipos_cargados_dice_sin_datos_no_cero(conn):
    d = cliente(conn).get("/api/riesgo", params={"empresa": "bona"}).json()
    assert d["fuentes"]["equipos"] is None and d["fuentes"]["parches"] is None and d["fuentes"]["mfa"] is not None
    assert not any(p["codigo"].startswith(("epdr", "parches", "fuera")) for p in d["problemas"])
    t = trim(conn, empresa="bona").json()
    assert t["fuentes"]["equipos"] is False and not any(i["nombre"].startswith(("Equipos", "Parches")) for i in t["indicadores"])


def test_empresa_desconocida_es_422(conn):
    assert cliente(conn).get("/api/riesgo", params={"empresa": "otra"}).status_code == 422


def test_los_casos_se_filtran_por_empresa(conn):
    bonificar(conn)
    cl = cliente(conn)
    todos = casos_de(cl, "epdr_equipo")
    bona = cl.get("/api/riesgo/casos", params={"problema": "epdr_equipo", "empresa": "bona"}).json()
    assert bona and all(c["caso"].startswith("BONA") for c in bona) and len(bona) < len(todos)


def test_indicador_de_equipos_por_empresa_sale_de_sus_filas(conn):
    bonificar(conn)
    ind = lambda **p: {i["nombre"]: i for i in trim(conn, **p).json()["indicadores"]}   # noqa: E731
    fin = HOY.isoformat()
    n, c = conn.execute("SELECT SUM(en_alcance), SUM(cumple) FROM vw_compliance_detalle WHERE snapshot_date = ? "
                        "AND host LIKE 'BONA%'", (fin,)).fetchone()
    assert ind(empresa="bona")["Equipos (compliance)"]["fin"] == round(100 * c / n, 2)
    total = conn.execute("SELECT compliance_pct FROM vw_compliance_kpi WHERE snapshot_date = ?", (fin,)).fetchone()[0]
    assert ind()["Equipos (compliance)"]["fin"] == round(total, 2)          # Todas sigue siendo la vista
    assert not any(k.startswith("MFA") for k in ind(empresa="bona") if "Catador" in k)


def test_bona_que_empieza_tarde_no_recorta_la_serie_de_todas(conn):
    antes = cliente(conn).get("/api/riesgo/trimestre").json()["serie"]
    bonificar(conn, desde=HOY.isoformat())                    # Bona aparece solo el ultimo dia
    despues = cliente(conn).get("/api/riesgo/trimestre").json()["serie"]
    assert despues and despues[0]["fecha"] == antes[0]["fecha"] and len(despues) == len(antes)
    solo = cliente(conn).get("/api/riesgo/trimestre", params={"empresa": "bona"}).json()["serie"]
    assert solo and all(s["casos"] >= 0 for s in solo)


def test_el_trimestre_dice_cuantos_casos_hay_por_gravedad(conn):
    bonificar(conn)
    for empresa in (None, "catador", "bona"):
        d = trim(conn, **({"empresa": empresa} if empresa else {})).json()
        assert sum(d["abiertos"].values()) == d["serie"][-1]["casos"] > 0, empresa
        assert d["abiertos"].get("Crítico", 0) == sum(x["casos"] for x in d["graves"] if x["gravedad"] == "Crítico")


def test_un_equipo_que_desaparece_no_queda_abierto_para_siempre(conn):
    """Era el ultimo de su empresa: el ultimo dia de la fuente vale para todas, no el ultimo dia en que se vio esa empresa."""
    hoy = HOY.isoformat()
    caso = casos_de(cliente(conn), "epdr_equipo")[0]["caso"]
    for tabla in ("inventario_conciliado", "parches_equipo"):
        conn.execute(f"UPDATE {tabla} SET host = 'BNVIEJO' WHERE host = ? AND snapshot_date < ?", (caso, hoy))
        conn.execute(f"DELETE FROM {tabla} WHERE host = ? AND snapshot_date = ?", (caso, hoy))
    cl = cliente(conn)
    assert not any(c["caso"] == "BNVIEJO" for c in casos_de(cl, "epdr_equipo"))
    assert cl.get("/api/riesgo", params={"empresa": "bona"}).json()["fuentes"]["equipos"]["fecha"] == hoy


def test_los_parches_de_una_empresa_solo_traen_sus_tipos(conn):
    host = conn.execute("SELECT host FROM vw_parches_detalle WHERE snapshot_date = ? AND tipo_equipo = 'Laptop' AND en_indicador = 1",
                        (HOY.isoformat(),)).fetchone()[0]
    for tabla in ("inventario_conciliado", "parches_equipo"):
        conn.execute(f"UPDATE {tabla} SET host = 'BONA01' WHERE host = ?", (host,))
    nombres = [i["nombre"] for i in trim(conn, empresa="bona").json()["indicadores"] if i["nombre"].startswith("Parches")]
    assert nombres == ["Parches · Laptop"]
