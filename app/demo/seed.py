"""Base de datos de demostracion: SQLite en memoria con las mismas tablas/vistas que SQL Server, cargada con lo que produce el
pipeline REAL sobre el "mundo" sintetico (ver mundo.py). Se usa con MODO_DEMO=true y en las pruebas."""
from __future__ import annotations

import datetime as dt
import sqlite3
import threading
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

from . import mundo, parches

SQL = Path(__file__).with_name("views_sqlite.sql")


def crear_esquema(conn: sqlite3.Connection) -> None:
    conn.executescript(SQL.read_text(encoding="utf-8"))


def insertar(conn: sqlite3.Connection, filas: list[dict]) -> int:
    ex = mundo.extractores()
    cols = ex.cargar_sql.COLUMNAS
    datos = [tuple(ex.cargar_sql._valor(f.get(c), c) for c in cols) for f in filas]      # mismo recorte/booleanos que la carga real
    conn.executemany(f"INSERT INTO inventario_conciliado ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", datos)
    conn.commit()
    return len(datos)


def build(conn: sqlite3.Connection, hoy: dt.date, dias: int = mundo.DIAS) -> int:
    crear_esquema(conn)
    n = insertar(conn, mundo.filas_historicas(hoy, dias))
    parches.build(conn, hoy, min(dias, parches.DIAS_PARCHES))             # necesita el inventario de esos dias
    return n


def demo_factory(tz: str = "America/Santo_Domingo", dias: int = mundo.DIAS):
    """Crea la BD demo una vez y devuelve una funcion que abre conexiones nuevas hacia ella (solo lectura)."""
    hoy = dt.datetime.now(ZoneInfo(tz)).date()
    name = f"file:compliance_demo_{uuid.uuid4().hex}?mode=memory&cache=shared"
    master = sqlite3.connect(name, uri=True, check_same_thread=False)       # mantiene viva la BD en memoria
    build(master, hoy, dias)
    lock = threading.Lock()

    def factory():
        with lock:
            c = sqlite3.connect(name, uri=True, check_same_thread=False)
        c.execute("PRAGMA query_only = ON")                                 # solo lectura, como svc_aiops_lectura
        return c

    factory.master, factory.hoy = master, hoy                               # type: ignore[attr-defined]
    return factory
