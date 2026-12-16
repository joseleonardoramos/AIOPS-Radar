"""El codigo y el SQL entregado tienen que decir lo mismo. Si alguien cambia 01_tabla.sql o 05_compliance.sql sin tocar el codigo
(o al reves), una de estas pruebas falla ANTES de llegar a produccion."""
import re
import sqlite3
from pathlib import Path

import pytest

import cargar_sql
from app.demo import seed
from app.mfa_routes import CONTRATO_MFA
from app.repo import CONTRATO
from app.seguimiento import CONTRATO_SEGUIMIENTO

SQL = Path(__file__).resolve().parent.parent / "sql"
sqlglot = pytest.importorskip("sqlglot", reason="pip install sqlglot para validar el T-SQL")


def lotes(nombre):
    texto = (SQL / nombre).read_text(encoding="utf-8")
    return [b.strip() for b in re.split(r"(?im)^\s*GO\s*$", texto) if b.strip()]


def columnas_tabla():
    cols = {}
    for m in re.finditer(r"^\s*(\w+)\s+(BIGINT|INT|BIT|DATE|DATETIME2\(\d\)|VARCHAR\((\d+)\))", (SQL / "01_tabla.sql").read_text(encoding="utf-8"), re.M):
        cols[m.group(1)] = int(m.group(3)) if m.group(3) else None
    return cols


def columnas_de_vistas():
    """{vista: [columnas]} que producen las vistas T-SQL REALES de 05, 06 y 09, leidas con un parser de T-SQL."""
    out = {}
    for archivo in ("05_compliance.sql", "06_estado_pipeline.sql", "08_mfa.sql", "09_parches.sql", "10_excepciones.sql", "11_riesgo.sql"):
        for lote in lotes(archivo):
            m = re.search(r"CREATE OR ALTER VIEW dbo\.(\w+)\s+AS(.*)", lote, re.S | re.I)
            if m:
                out[m.group(1)] = sqlglot.parse_one(m.group(2), read="tsql").named_selects
    return out


def test_todo_el_t_sql_entregado_se_parsea_sin_errores():
    for f in sorted(SQL.glob("0*.sql")) + sorted(SQL.glob("1*.sql")) + [SQL / "90_OPCIONAL_rendimiento.sql"]:
        for lote in lotes(f.name):
            sqlglot.parse(lote, read="tsql")                      # lanza ParseError si hay sintaxis invalida


def test_la_tabla_y_el_cargador_coinciden():
    tabla = columnas_tabla()
    assert set(cargar_sql.COLUMNAS) == set(tabla) - {"id", "cargado_en"}, "columnas que el cargador no escribe o que no existen"
    assert len(cargar_sql.COLUMNAS) == len(set(cargar_sql.COLUMNAS))


def test_los_anchos_de_recorte_son_los_de_01_tabla():
    anchos = {c: n for c, n in columnas_tabla().items() if n}
    assert cargar_sql.LONGITUDES == anchos


def test_las_columnas_not_null_sin_valor_por_defecto_siempre_se_cargan():
    sql = (SQL / "01_tabla.sql").read_text(encoding="utf-8")
    obligatorias = {m.group(1) for m in re.finditer(r"^\s*(\w+)\s+[A-Z0-9()]+\s+NOT NULL\s*(?:,|$)", sql, re.M)} - {"id", "cargado_en"}   # cargado_en: DEFAULT SYSUTCDATETIME()
    assert obligatorias <= set(cargar_sql.COLUMNAS), obligatorias - set(cargar_sql.COLUMNAS)


def test_el_esquema_sqlite_de_prueba_tiene_la_misma_tabla_que_sql_server():
    conn = sqlite3.connect(":memory:")
    seed.crear_esquema(conn)
    sqlite_cols = {r[1] for r in conn.execute("PRAGMA table_info(inventario_conciliado)")}
    assert sqlite_cols == set(columnas_tabla())


def test_las_vistas_de_sqlite_producen_las_mismas_columnas_que_las_vistas_reales_de_t_sql():
    reales = columnas_de_vistas()
    conn = sqlite3.connect(":memory:")
    seed.crear_esquema(conn)
    for vista, cols in reales.items():
        if vista in ("vw_compliance_cola_trabajo", "vw_compliance_no_gobernados", "vw_diferencias_detalle"):
            continue                                              # el dashboard no las usa; no tienen port en SQLite
        propias = [r[1] for r in conn.execute(f"PRAGMA table_info({vista})")]
        assert propias == cols, f"{vista}: SQLite {propias} != T-SQL {cols}"


def test_el_contrato_del_dashboard_esta_cubierto_por_las_vistas_reales():
    reales = columnas_de_vistas()
    for vista, cols in CONTRATO.items():
        assert vista in reales, f"{vista} no la crea ningun script (05 / 06 / 09 / 10)"
        faltan = set(cols) - set(reales[vista])
        assert not faltan, f"{vista}: la app pide {faltan} y la vista real no lo produce"


def test_07_verificar_esta_sincronizado_con_el_contrato():
    sql = (SQL / "07_verificar_contrato.sql").read_text(encoding="utf-8")
    pares = set(re.findall(r"\('(\w+)', '(\w+)'\)", sql))
    assert pares == {(v, c) for v, cols in {**CONTRATO, **CONTRATO_MFA, **CONTRATO_SEGUIMIENTO}.items() for c in cols}
    assert not re.search(r"(?i)\b(DROP|DELETE|UPDATE|INSERT\s+INTO\s+dbo|ALTER\s+TABLE|TRUNCATE|CREATE\s+(TABLE|VIEW|LOGIN))\b", sql), "07 debe ser solo lectura"


def test_el_contrato_mfa_esta_cubierto_por_08_y_lectura_puede_leerlo():
    sql = (SQL / "08_mfa.sql").read_text(encoding="utf-8")
    reales = {}
    for lote in lotes("08_mfa.sql"):
        m = re.search(r"CREATE OR ALTER VIEW dbo\.(\w+)\s+AS(.*)", lote, re.S | re.I)
        if m:
            reales[m.group(1)] = sqlglot.parse_one(m.group(2), read="tsql").named_selects
    for vista, cols in CONTRATO_MFA.items():
        assert not set(cols) - set(reales[vista]), (vista, set(cols) - set(reales[vista]))
        assert f"GRANT SELECT ON dbo.{vista}" in sql, vista


def test_el_dashboard_nunca_consulta_la_tabla_base():
    import ast
    src = (Path(__file__).resolve().parent.parent / "app" / "repo.py").read_text(encoding="utf-8")
    assert "inventario_conciliado" not in src.split("class Repo")[1]
    for nodo in ast.walk(ast.parse(src)):
        if isinstance(nodo, ast.Call) and getattr(nodo.func, "attr", "") == "query" and nodo.args:
            a = nodo.args[0]
            assert not isinstance(a, ast.BinOp) and not (isinstance(a, ast.Call) and getattr(a.func, "attr", "") == "format")   # sin concatenar valores


def test_06_crea_la_vista_que_usa_el_dashboard_y_da_permiso_al_usuario_de_lectura():
    sql = (SQL / "06_estado_pipeline.sql").read_text(encoding="utf-8")
    assert "CREATE OR ALTER VIEW dbo.vw_estado_pipeline" in sql and "GRANT SELECT ON dbo.vw_estado_pipeline TO svc_aiops_lectura" in sql
    assert "DROP" not in sql.upper() and "DELETE" not in sql.upper()


def test_05_concede_a_lectura_todas_las_vistas_que_usa_el_dashboard():
    sql = "".join((SQL / f).read_text(encoding="utf-8") for f in ("05_compliance.sql", "09_parches.sql", "10_excepciones.sql"))
    for vista in CONTRATO:
        if vista != "vw_estado_pipeline":
            assert f"GRANT SELECT ON dbo.{vista}" in sql, vista


def test_el_usuario_de_carga_puede_leer_la_tabla_para_la_guardia():
    """cargar_sql.conteos_snapshot_previo hace SELECT sobre la tabla: 03_usuarios.sql debe permitirlo a svc_aiops_carga."""
    sql = (SQL / "03_usuarios.sql").read_text(encoding="utf-8")
    assert re.search(r"GRANT\s+SELECT,\s*INSERT,\s*DELETE\s+ON\s+dbo\.inventario_conciliado\s+TO\s+svc_aiops_carga", sql)
