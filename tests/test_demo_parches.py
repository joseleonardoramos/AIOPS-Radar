"""Mundo de parches del demo (Fase 6): pasa por las reglas reales, es coherente con el inventario y con la API.
Modulo bajo prueba: app/demo/parches.py (llamado desde seed.build). No hay otras pruebas del demo de parches."""
import datetime as dt
import os
import sqlite3
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ["SQL_SCHEMA"] = ""   # SQLite no tiene el esquema dbo (ver test_parches_api)

from app.demo import parches, seed  # noqa: E402
import test_parches_api as tpa  # noqa: E402  (cliente() y DbFalsa del API de parches)

HOY = dt.date(2026, 12, 3)
DIAS = 20   # inventario corto para que la prueba sea rapida; la historia de parches son DIAS_PARCHES dias


def _demo() -> sqlite3.Connection:
    c = sqlite3.connect(":memory:", check_same_thread=False)   # el TestClient atiende en otro hilo
    seed.build(c, HOY, dias=DIAS)
    return c


@pytest.fixture(scope="module")
def demo():
    return _demo()


def test_hay_un_snapshot_de_parches_por_dia(demo):
    dias = demo.execute("SELECT COUNT(DISTINCT snapshot_date) FROM parches_equipo").fetchone()[0]
    assert dias == parches.DIAS_PARCHES


def test_el_indicador_de_hoy_cubre_los_estados_y_el_legacy(demo):
    estados = {r[0] for r in demo.execute(
        "SELECT estado_parches FROM vw_parches_detalle WHERE snapshot_date = ? AND en_indicador = 1", (HOY.isoformat(),))}
    assert {"AL_DIA", "ATRASADO", "MUY_ATRASADO", "DESCONOCIDO"} <= estados
    legacy = demo.execute("SELECT COUNT(*) FROM vw_parches_detalle WHERE snapshot_date = ? AND estado_parches = 'LEGACY'",
                          (HOY.isoformat(),)).fetchone()[0]
    assert legacy == 1


def test_cada_equipo_de_parches_existe_en_el_inventario_del_mismo_dia(demo):
    sobran = demo.execute("""
        SELECT p.host FROM parches_equipo p
        WHERE p.snapshot_date = ? AND NOT EXISTS (SELECT 1 FROM inventario_conciliado i
                                                   WHERE i.host = p.host AND i.snapshot_date = p.snapshot_date)""",
                          (HOY.isoformat(),)).fetchall()
    assert sobran == []


def test_la_api_responde_lo_mismo_que_la_base(demo):
    en_indicador = demo.execute("SELECT SUM(en_indicador) FROM vw_parches_detalle WHERE snapshot_date = ?",
                                (HOY.isoformat(),)).fetchone()[0]
    r = tpa.cliente(demo).get("/api/parches/resumen").json()
    assert sum(t["en_indicador"] for t in r["tipos"]) == en_indicador
    assert r["legacy"] == 1


def test_es_determinista():
    a, b = _demo(), _demo()
    kpi = ("SELECT snapshot_date, tipo_equipo, en_indicador, cumplen, compliance_pct, atrasados, muy_atrasados, desconocidos, legacy "
           "FROM vw_parches_kpi ORDER BY snapshot_date, tipo_equipo")   # sin cargado_en: es la hora de pared
    assert a.execute(kpi).fetchall() == b.execute(kpi).fetchall()


def test_la_api_usa_el_esquema_del_repositorio_aunque_la_variable_diga_dbo(demo, monkeypatch):
    """Regresion: en el demo el repositorio usa esquema vacio; la ruta no debe usar SQL_SCHEMA=dbo. (fallaba con 503)."""
    from types import SimpleNamespace
    from fastapi import FastAPI
    from app import parches_routes
    monkeypatch.setattr(parches_routes, "S", "dbo.")
    app = FastAPI()
    app.include_router(parches_routes.router)
    app.state.svc = SimpleNamespace(repo=SimpleNamespace(db=tpa.DbFalsa(demo), s=""))
    r = tpa.TestClient(app).get("/api/parches/resumen")
    assert r.status_code == 200 and r.json()["legacy"] == 1
