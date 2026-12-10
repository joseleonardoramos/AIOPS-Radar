"""Excepciones gestionadas, fase E0 (docs/DISENO_EXCEPCIONES.md, CLAUDE §9.2).

Una excepcion vigente en la fecha de cada snapshot saca el objeto del indicador sin borrarlo ni reescribir el historico.
La logica se prueba en SQLite (app/demo/views_sqlite.sql), cuyas columnas test_sql_contract mantiene iguales a las del T-SQL.
"""
import datetime as dt
import re
import sqlite3
from pathlib import Path

import pytest

from app.demo import seed

RAIZ = Path(__file__).resolve().parent.parent
SQL10 = (RAIZ / "sql" / "10_excepciones.sql").read_text(encoding="utf-8")
D1, D2, D3 = "2026-12-01", "2026-12-02", "2026-12-03"


@pytest.fixture
def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    seed.crear_esquema(conn)
    for d in (D1, D2, D3):
        conn.execute("INSERT INTO inventario_conciliado (snapshot_date, host, estado, en_ad, en_pmp, en_epdr, ad_vigente, "
                     "epdr_efectivo, pmp_efectivo) VALUES (?, 'CATCLDB01', 'SIN_EPDR', 1, 0, 0, 1, 0, 0)", (d,))
        conn.execute("INSERT INTO inventario_conciliado (snapshot_date, host, estado, en_ad, en_pmp, en_epdr, ad_vigente, "
                     "epdr_efectivo, pmp_efectivo) VALUES (?, 'LAPTOPCAT01', 'COMPLETO', 1, 1, 1, 1, 1, 1)", (d,))
        conn.execute("INSERT INTO parches_equipo (snapshot_date, host, resource_id, tipo_equipo, en_ad, ad_vigente, es_legacy, "
                     "estado_parches, estado_parches_con_net, pend_cuentan, pend_net, pend_terceros, pend_otros, pend_reinicio, "
                     "errores_instalacion) VALUES (?, 'CATCLDB01', 'r1', 'Servidor', 1, 1, 0, 'MUY_ATRASADO', 'MUY_ATRASADO', "
                     "1, 0, 0, 0, 0, 0)", (d,))
    return conn


def excepcion(conn, **kw):
    fila = {"tipo_objeto": "EQUIPO", "clave": "CATCLDB01", "tenant": None, "afecta": "compliance",
            "clasificacion": "nombre_virtual_cluster", "motivo": "Nombre virtual del cluster SQL, no es un equipo",
            "vigente_desde": D2, "vigente_hasta": None, "permanente": 1, "creado_por": "dba@elcatador.com",
            "creado_en": "2026-12-02 12:00:00", "revocado_por": None, "revocado_en": None, **kw}
    conn.execute(f"INSERT INTO excepcion ({', '.join(fila)}) VALUES ({', '.join('?' * len(fila))})", tuple(fila.values()))


def detalle(conn, vista="vw_compliance_detalle"):
    return {r["snapshot_date"]: dict(r) for r in conn.execute(f"SELECT * FROM {vista} WHERE host = 'CATCLDB01'")}


# ------------------------------------------------------------------ cobertura por fecha
def test_sin_excepcion_el_equipo_cuenta_como_hoy(db):
    d = detalle(db)
    assert all(d[f]["en_alcance"] == 1 and d[f]["excepcion_id"] is None for f in (D1, D2, D3))


def test_excepcion_saca_al_equipo_desde_su_fecha_y_no_cambia_el_pasado(db):
    excepcion(db)
    d = detalle(db)
    assert d[D1]["en_alcance"] == 1 and d[D1]["motivo_incumplimiento"] == "Sin ningun control"
    for f in (D2, D3):
        assert (d[f]["en_alcance"], d[f]["cumple"], d[f]["cumple_minimo"], d[f]["severidad"]) == (0, 0, 0, 9)
        assert d[f]["excepcion_clasificacion"] == "nombre_virtual_cluster"
        assert d[f]["motivo_incumplimiento"] == "Excluido por excepcion (nombre_virtual_cluster)"


def test_el_kpi_cuenta_los_excluidos_y_no_los_esconde(db):
    excepcion(db)
    kpi = {r["snapshot_date"]: dict(r) for r in db.execute("SELECT * FROM vw_compliance_kpi")}
    assert (kpi[D1]["equipos_en_alcance"], kpi[D1]["excluidos_por_excepcion"]) == (2, 0)
    assert (kpi[D2]["equipos_en_alcance"], kpi[D2]["cumplen"], kpi[D2]["excluidos_por_excepcion"]) == (1, 1, 1)
    assert kpi[D2]["compliance_pct"] == 100.0


def test_excepcion_vencida_devuelve_el_equipo_al_indicador(db):
    excepcion(db, vigente_hasta=D2, permanente=0)
    d = detalle(db)
    assert (d[D1]["en_alcance"], d[D2]["en_alcance"], d[D3]["en_alcance"]) == (1, 0, 1)


def test_excepcion_revocada_cubre_hasta_el_dia_anterior_en_hora_local(db):
    # revocada el 3 de diciembre a las 21:00 de Santo Domingo = 01:00 UTC del 4
    excepcion(db, revocado_por="dba@elcatador.com", revocado_en="2026-12-04 01:00:00")
    d = detalle(db)
    assert (d[D1]["en_alcance"], d[D2]["en_alcance"], d[D3]["en_alcance"]) == (1, 0, 1)


def test_la_excepcion_solo_afecta_al_indicador_que_dice(db):
    excepcion(db, afecta="parches")
    assert detalle(db)[D2]["en_alcance"] == 1                           # compliance no cambia
    p = detalle(db, "vw_parches_detalle")
    assert (p[D1]["en_indicador"], p[D2]["en_indicador"], p[D2]["cumple_con_net"]) == (1, 0, 0)
    assert p[D2]["excepcion_clasificacion"] == "nombre_virtual_cluster"
    kpi = {r["snapshot_date"]: dict(r) for r in db.execute("SELECT * FROM vw_parches_kpi")}
    assert (kpi[D2]["en_indicador"], kpi[D2]["muy_atrasados"], kpi[D2]["excluidos_por_excepcion"]) == (0, 0, 1)


def test_dos_excepciones_que_se_solapan_no_duplican_filas(db):
    excepcion(db, revocado_por="dba@elcatador.com", revocado_en="2026-12-10 12:00:00")
    excepcion(db, clasificacion="infraestructura")
    filas = db.execute("SELECT excepcion_clasificacion FROM vw_compliance_detalle WHERE host = 'CATCLDB01' "
                       "AND snapshot_date = ?", (D2,)).fetchall()
    assert [r[0] for r in filas] == ["infraestructura"]                # gana la mas reciente


# ------------------------------------------------------------------ vw_excepcion
def test_estado_de_cada_excepcion():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    seed.crear_esquema(conn)
    hoy = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=4)
    f = lambda dias: (hoy + dt.timedelta(days=dias)).date().isoformat()   # noqa: E731
    excepcion(conn, clave="A", vigente_desde=f(-10), vigente_hasta=f(60), permanente=0)
    excepcion(conn, clave="B", vigente_desde=f(-10), vigente_hasta=f(7), permanente=0)
    excepcion(conn, clave="C", vigente_desde=f(-10), vigente_hasta=f(-1), permanente=0)
    excepcion(conn, clave="D", vigente_desde=f(-10), revocado_por="x",
              revocado_en=(hoy + dt.timedelta(hours=4)).strftime("%Y-%m-%d %H:%M:%S"))
    excepcion(conn, clave="E", vigente_desde=f(-10))
    estados = {r["clave"]: (r["estado"], r["hasta_efectiva"]) for r in conn.execute("SELECT * FROM vw_excepcion")}
    assert estados == {"A": ("VIGENTE", f(60)), "B": ("POR_VENCER", f(7)), "C": ("VENCIDA", f(-1)),
                       "D": ("REVOCADA", f(-1)), "E": ("VIGENTE", None)}


# ------------------------------------------------------------------ T-SQL (estructura; la logica se valida arriba)
def test_10_es_idempotente_y_crea_tabla_eventos_y_vista():
    assert "IF OBJECT_ID('dbo.excepcion', 'U') IS NULL" in SQL10
    assert "IF OBJECT_ID('dbo.excepcion_evento', 'U') IS NULL" in SQL10
    assert "CREATE OR ALTER VIEW dbo.vw_excepcion" in SQL10
    assert re.search(r"CREATE UNIQUE INDEX \w+ ON dbo\.excepcion \(tipo_objeto, clave, tenant, afecta\)\s+WHERE revocado_en IS NULL", SQL10)


def test_10_impone_las_reglas_en_la_base():
    for regla in ("tipo_objeto IN ('EQUIPO', 'USUARIO')", "afecta IN ('compliance', 'parches', 'mfa')",
                  "LEN(motivo) >= 15", "vigente_hasta IS NULL OR vigente_hasta >= vigente_desde",
                  "'nombre_virtual_cluster'", "'break_glass'", "'cuenta_servicio'", "'cuenta_tecnica'", "'cuenta_compartida'",
                  # la tabla ya existe en produccion: sin rehacer las reglas, las clases nuevas no entrarian
                  "DROP CONSTRAINT CK_excepcion_clasif", "DROP CONSTRAINT CK_excepcion_matriz"):
        assert regla in SQL10, regla


def test_10_permisos_sin_delete_y_eventos_solo_insercion():
    assert "GRANT SELECT ON dbo.vw_excepcion TO svc_aiops_lectura" in SQL10
    assert "GRANT SELECT, INSERT, UPDATE ON dbo.excepcion TO svc_aiops_gestion" in SQL10
    assert "GRANT INSERT ON dbo.excepcion_evento TO svc_aiops_gestion" in SQL10
    assert not re.search(r"(?i)GRANT[^;]*\bDELETE\b", SQL10)


def test_las_tres_vistas_del_indicador_cruzan_con_la_excepcion_de_su_indicador():
    for archivo, afecta in (("05_compliance.sql", "compliance"), ("09_parches.sql", "parches"), ("08_mfa.sql", "mfa")):
        sql = (RAIZ / "sql" / archivo).read_text(encoding="utf-8")
        assert "OUTER APPLY" in sql and "dbo.vw_excepcion" in sql and f"e.afecta = '{afecta}'" in sql, archivo
    mfa = (RAIZ / "sql" / "08_mfa.sql").read_text(encoding="utf-8")
    assert "e.tipo_objeto = 'USUARIO'" in mfa and "e.tenant = m.tenant" in mfa and "e.clave = m.upn" in mfa


def test_desplegar_ejecuta_10_antes_de_las_vistas_que_lo_usan():
    for nombre in ("desplegar.sh", "desplegar.ps1"):
        texto = (RAIZ / "sql" / nombre).read_text(encoding="utf-8")
        assert texto.index("10_excepciones") < texto.index("05_compliance") < texto.index("09_parches"), nombre


# ------------------------------------------------------------------ E2: ultimo_cambio, bitacora SQLite y usuario de gestion
def test_vw_excepcion_expone_ultimo_cambio(db):
    excepcion(db)
    assert db.execute("SELECT ultimo_cambio FROM vw_excepcion").fetchone()[0] == "2026-12-02 12:00:00"
    db.execute("UPDATE excepcion SET modificado_en = '2026-12-03 09:00:00', revocado_por = 'x', revocado_en = '2026-12-03 09:00:00'")
    assert db.execute("SELECT ultimo_cambio FROM vw_excepcion").fetchone()[0] == "2026-12-03 09:00:00"


def test_sqlite_tiene_la_bitacora(db):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO excepcion_evento (excepcion_id, accion, actor) VALUES (NULL, 'crear', 'x')")


def test_10_agrega_modificado_en_de_forma_idempotente():
    assert "COL_LENGTH('dbo.excepcion', 'modificado_en') IS NULL" in SQL10
    assert "ALTER TABLE dbo.excepcion ADD modificado_en" in SQL10


def test_03_crea_svc_aiops_gestion_sin_permisos_propios():
    sql03 = (RAIZ / "sql" / "03_usuarios.sql").read_text(encoding="utf-8")
    assert "CREATE LOGIN svc_aiops_gestion" in sql03 and "CREATE USER svc_aiops_gestion" in sql03
    assert "TO svc_aiops_gestion" not in sql03      # sus permisos viven en 10_excepciones.sql
