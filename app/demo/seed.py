"""Base de datos de demostracion: SQLite en memoria con las mismas tablas/vistas que SQL Server, cargada con lo que produce el
pipeline REAL sobre el "mundo" sintetico (ver mundo.py). Se usa con MODO_DEMO=true y en las pruebas."""
from __future__ import annotations

import datetime as dt
import sqlite3
import threading
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

from . import mfa, mundo, parches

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
    excepciones(conn, hoy)
    mfa.build(conn, hoy, min(dias, mfa.DIAS_MFA))
    return n


def excepciones(conn: sqlite3.Connection, hoy: dt.date) -> None:
    """Una excepcion por estado para la pestana Excepciones. Solo objetos ya fuera del indicador (AD no vigente), asi las
    cifras del demo no cambian; en el contador de excluidos salen 0, como CATCLDB01 en produccion."""
    d = lambda n: (hoy + dt.timedelta(days=n)).isoformat()   # noqa: E731
    filas = [
        ("CATSRVFS02", "compliance", "infraestructura", "Servidor Laserfiche en retiro, sin logon desde la migracion", d(-30), None, 1, None),
        ("CATNASQNAP01", "compliance", "sistema_legacy", "NAS QNAP sin soporte de agente EPDR ni de parches", d(-60), d(10), 0, None),
        ("WORKSTATIONOLD", "compliance", "fuera_de_alcance_aprobado", "Equipo de laboratorio aprobado por gerencia", d(-120), d(-5), 0, None),
        ("LAPTOPCAT31", "compliance", "otro", "Laptop en reparacion externa con el proveedor", d(-40), d(50), 0, d(-10) + " 15:00:00"),
    ]
    conn.executemany("INSERT INTO excepcion (tipo_objeto, clave, afecta, clasificacion, motivo, vigente_desde, vigente_hasta, permanente, "
                     "creado_por, revocado_por, revocado_en) VALUES ('EQUIPO', ?, ?, ?, ?, ?, ?, ?, 'dba@elcatador.com', "
                     "CASE WHEN ? IS NULL THEN NULL ELSE 'dba@elcatador.com' END, ?)",
                     [(*f[:7], f[7], f[7]) for f in filas])
    conn.commit()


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

    factory.master, factory.hoy, factory.nombre = master, hoy, name                               # type: ignore[attr-defined]
    return factory
