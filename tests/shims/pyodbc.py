"""
pyodbc de mentira respaldado por SQLite, SOLO para pruebas. Permite ejecutar el codigo de PRODUCCION (cargar_sql.py, db.py,
repo.py...) sin SQL Server. Imita lo que importa del comportamiento real:
  * `execute(sql, p1, p2)` y `execute(sql, (p1, p2))`; `?` como marcador; `dbo.` se ignora.
  * rowcount, description, fetchone/fetchall, commit/rollback, autocommit.
  * RECHAZA los textos mas largos que la columna VARCHAR de 01_tabla.sql ("String or binary data would be truncated"):
    exactamente el error que tumba la carga real si no se recorta.
Variables: FAKE_PYODBC_DB (ruta del archivo SQLite), FAKE_PYODBC_FALLA=executemany (fuerza un error a mitad de la carga).
"""
import os
import re
import sqlite3
from pathlib import Path

_SQL_TABLA = Path(__file__).resolve().parents[2] / "sql" / "01_tabla.sql"
LIMITES = {m.group(1): int(m.group(2)) for m in re.finditer(r"^\s*(\w+)\s+VARCHAR\((\d+)\)", _SQL_TABLA.read_text(encoding="utf-8"), re.M)}
ULTIMAS_CADENAS = []          # cadenas de conexion recibidas (para verificar que no se filtran secretos ni parametros erroneos)


class Error(Exception):
    pass


class Cursor:
    def __init__(self, conn):
        self._cur = conn._c.cursor()
        self.fast_executemany = False
        self.rowcount = -1

    @staticmethod
    def _sql(s):
        return s.replace("dbo.", "")

    def execute(self, sql, *params):
        if len(params) == 1 and isinstance(params[0], (list, tuple)):
            params = tuple(params[0])
        self._cur.execute(self._sql(sql), params)
        self.rowcount = self._cur.rowcount
        return self

    def executemany(self, sql, seq):
        if os.environ.get("FAKE_PYODBC_FALLA") == "executemany":
            raise Error("[HY000] fallo simulado a mitad de la carga")
        seq = [tuple(r) for r in seq]
        m = re.search(r"INSERT INTO\s+[\w.]+\s*\(([^)]*)\)", sql, re.I)
        if m:
            cols = [c.strip() for c in m.group(1).split(",")]
            for fila in seq:
                for c, v in zip(cols, fila):
                    if isinstance(v, str) and c in LIMITES and len(v) > LIMITES[c]:
                        raise Error(f"[22001] [Microsoft][ODBC Driver 17 for SQL Server][SQL Server]String or binary data would be "
                                    f"truncated in column '{c}' ({len(v)} > {LIMITES[c]}). (8152)")
        self._cur.executemany(self._sql(sql), seq)
        self.rowcount = self._cur.rowcount
        return self

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()

    @property
    def description(self):
        return self._cur.description

    def close(self):
        self._cur.close()


class Connection:
    def __init__(self, path, autocommit):
        self._c = sqlite3.connect(path, timeout=30, check_same_thread=False, isolation_level=None if autocommit else "")
        self.autocommit = autocommit
        self.timeout = None

    def cursor(self):
        return Cursor(self)

    def commit(self):
        self._c.commit()

    def rollback(self):
        self._c.rollback()

    def close(self):
        self._c.close()


def connect(cadena, timeout=None, autocommit=False):
    ULTIMAS_CADENAS.append(cadena)
    ruta = os.environ.get("FAKE_PYODBC_DB")
    if not ruta:
        raise Error("[08001] FAKE_PYODBC_DB no definido")
    return Connection(ruta, autocommit)
