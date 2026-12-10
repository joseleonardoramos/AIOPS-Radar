"""API de parches (PARCHES_ESPECIFICACION §7 y caso 26). Datos reales del pipeline de parches sobre SQLite en memoria."""
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tests" / "fakes"))
sys.path.insert(0, str(RAIZ / "tests"))
sys.path.insert(0, str(RAIZ))

import os  # noqa: E402

os.environ["SQL_SCHEMA"] = ""   # SQLite no tiene el esquema dbo; parches_routes lee esto al importarse

import test_parches_pipeline as tpp  # noqa: E402  (helpers de datos del pipeline)
from app.db import DbError  # noqa: E402
from app.demo import seed  # noqa: E402
from app.parches_routes import router  # noqa: E402
from patchmanager_parches import HOY, cruda_parche  # noqa: E402


class DbFalsa:
    """Misma firma que app.db.Database.query: lista de dicts; un error de SQL sale como DbError (503)."""

    def __init__(self, conn):
        self.conn = conn

    def query(self, sql, params=()):
        try:
            cur = self.conn.execute(sql, params)
        except sqlite3.OperationalError as e:
            raise DbError(str(e)) from e
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, fila)) for fila in cur.fetchall()]


def cliente(conn) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.parches_db = DbFalsa(conn)
    app.add_exception_handler(DbError, lambda _r, e: JSONResponse({"detail": str(e)}, status_code=503))
    return TestClient(app)


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:", check_same_thread=False)   # TestClient atiende en otro hilo
    seed.crear_esquema(c)
    fecha = HOY.isoformat()
    tpp.compliance(c, fecha, [
        ("PC1", "Laptop", True, True, "Windows 10"),
        ("PC2", "Laptop", True, True, "Windows 10"),
        ("SINDATOS", "Laptop", True, True, "Windows 11"),
        ("SRV1", "Servidor", True, True, "Windows Server 2019"),
        ("VIEJO", "Desktop", True, True, "Windows 7"),                      # legacy por SO (cfg de pruebas)
    ])
    ext = tpp.extraccion([
        tpp.equipo(1, "PC1", [cruda_parche("1", dias=5)]),                 # AL_DIA
        tpp.equipo(2, "PC2", [cruda_parche("2", dias=45)]),                # ATRASADO (31-60)
        tpp.equipo(3, "SINDATOS", []),                                     # DESCONOCIDO: sin datos
        tpp.equipo(4, "SRV1", [cruda_parche("3", dias=60)]),               # servidor ATRASADO (51-90)
        tpp.equipo(5, "VIEJO", [cruda_parche("4", dias=5)]),               # LEGACY
    ])
    tpp.cargar(c, ext, fecha, HOY)
    return c


def test_fechas_lista_el_snapshot_cargado(conn):
    assert cliente(conn).get("/api/parches/fechas").json() == [HOY.isoformat()]


def test_resumen_muestra_la_variante_oficial_sin_net_y_el_legacy_fuera(conn):
    r = cliente(conn).get("/api/parches/resumen").json()
    assert r["variante_oficial"] == "sin" and r["variante_mostrada"] == "sin" and r["legacy"] == 1
    laptop = next(t for t in r["tipos"] if t["tipo_equipo"] == "Laptop")
    assert (laptop["en_indicador"], laptop["cumplen"], laptop["compliance_pct"]) == (3, 1, 33.33)
    assert laptop["estados"] == {"AL_DIA": 1, "ATRASADO": 1, "DESCONOCIDO": 1}
    assert laptop["meta_pct"] == 95.0


def test_resumen_con_net_pide_la_variante_con_net(conn):
    r = cliente(conn).get("/api/parches/resumen?net=con").json()
    assert r["variante_mostrada"] == "con"


def test_equipos_filtra_por_estado_y_tipo(conn):
    c = cliente(conn)
    hosts = [e["host"] for e in c.get("/api/parches/equipos?estado=ATRASADO").json()]
    assert hosts == ["PC2", "SRV1"]
    assert [e["host"] for e in c.get("/api/parches/equipos?tipo=Servidor").json()] == ["SRV1"]


def test_equipos_con_estado_que_no_existe_es_422(conn):
    assert cliente(conn).get("/api/parches/equipos?estado=ROTO").status_code == 422
    assert cliente(conn).get("/api/parches/resumen?net=otro").status_code == 422


def test_equipo_trae_pendientes_y_trayectoria(conn):
    r = cliente(conn).get("/api/parches/equipo/PC2").json()
    assert r["equipo"]["estado"] == "ATRASADO" and len(r["pendientes"]) == 1 and len(r["trayectoria"]) == 1


def test_equipo_desconocido_es_404(conn):
    assert cliente(conn).get("/api/parches/equipo/NOEXISTE").status_code == 404


def test_legacy_lista_el_equipo_fuera_del_indicador(conn):
    assert [e["host"] for e in cliente(conn).get("/api/parches/legacy").json()] == ["VIEJO"]


def test_por_kb_y_tendencia_responden(conn):
    c = cliente(conn)
    kb = c.get("/api/parches/por-kb").json()
    assert kb and kb[0]["equipos_afectados"] >= 1
    tend = c.get("/api/parches/tendencia").json()
    assert tend and all("compliance_pct" in t for t in tend)


def test_fecha_sin_snapshot_es_404(conn):
    assert cliente(conn).get("/api/parches/resumen?fecha=2020-01-01").status_code == 404


def test_sin_ningun_snapshot_es_404_con_mensaje(conn):
    vacia = sqlite3.connect(":memory:", check_same_thread=False)   # TestClient atiende en otro hilo
    seed.crear_esquema(vacia)
    r = cliente(vacia).get("/api/parches/resumen")
    assert r.status_code == 404 and "Aun no hay datos" in r.json()["detail"]


def test_si_faltan_las_vistas_responde_503(conn):
    sin_vistas = sqlite3.connect(":memory:", check_same_thread=False)   # TestClient atiende en otro hilo
    assert cliente(sin_vistas).get("/api/parches/fechas").status_code == 503


@pytest.mark.parametrize("cambio,motivo", [
    ("resource_id = '', dias_sin_escaneo = NULL", "Sin agente de parches"),
    ("dias_sin_escaneo = NULL", "Nunca escaneado"),
    ("dias_sin_escaneo = 140", "Escaneo de hace 140 días"),
    ("dias_sin_escaneo = 2", "Escaneo sin datos de parches"),
])
def test_cada_equipo_sin_datos_dice_por_que(conn, cambio, motivo):
    conn.execute(f"UPDATE parches_equipo SET {cambio} WHERE host = 'SINDATOS'")
    filas = {r["host"]: r for r in cliente(conn).get("/api/parches/equipos").json()}
    assert filas["SINDATOS"]["sin_datos_motivo"] == motivo
    assert filas["PC1"]["sin_datos_motivo"] is None                 # solo los "Sin datos" llevan motivo
