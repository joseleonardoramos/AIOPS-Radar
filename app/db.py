"""Acceso a datos: pool de conexiones y consultas parametrizadas (solo lectura, solo vistas)."""
from __future__ import annotations

import datetime as dt
import decimal
import logging
import threading
import time
from collections import deque
from contextlib import contextmanager
from typing import Any, Callable, Iterator, Sequence

from .config import Settings

log = logging.getLogger("compliance.db")


class DbError(Exception):
    """Error de base de datos ya sanitizado (sin credenciales ni texto SQL)."""

    def __init__(self, mensaje: str = "", duplicado: bool = False):
        super().__init__(mensaje)
        self.duplicado = duplicado      # violacion de UX_excepcion_activa: la API responde 409


class PoolTimeout(DbError):
    pass


def _escape_odbc(value: str) -> str:
    return "{" + value.replace("}", "}}") + "}" if any(c in value for c in ";{}") else value


def connection_string(s: Settings) -> str:
    server = s.sql_servidor + (f",{s.sql_puerto}" if s.sql_puerto else "")
    return ";".join([f"DRIVER={{{s.sql_driver}}}", f"SERVER={server}", f"DATABASE={s.sql_base_datos}", f"UID={s.sql_usuario}",
                     f"PWD={_escape_odbc(s.sql_clave)}", f"Encrypt={s.sql_encrypt}",
                     f"TrustServerCertificate={s.sql_trust_cert}", "APP=aiops-radar-dashboard"])


def normalize(value: Any) -> Any:
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, dt.datetime):
        return value.date().isoformat() if value.time() == dt.time(0) else value.isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    return value


class Pool:
    """Pool minimo y seguro entre hilos. Descarta la conexion ante cualquier error."""

    def __init__(self, factory: Callable[[], Any], size: int = 8, max_idle: float = 300.0, acquire_timeout: float = 15.0):
        self._factory, self._size, self._max_idle, self._timeout = factory, size, max_idle, acquire_timeout
        self._sem = threading.BoundedSemaphore(size)
        self._idle: deque[tuple[Any, float]] = deque()
        self._lock = threading.Lock()
        self.created = self.discarded = 0
        self.closed = False

    @contextmanager
    def connection(self) -> Iterator[Any]:
        if self.closed:
            raise DbError("El pool esta cerrado")
        if not self._sem.acquire(timeout=self._timeout):
            raise PoolTimeout("Sin conexiones disponibles (pool saturado)")
        conn = None
        try:
            conn = self._take()
            yield conn
        except BaseException:
            self._discard(conn)
            conn = None
            raise
        finally:
            if conn is not None:
                self._give(conn)
            self._sem.release()

    def _take(self) -> Any:
        now = time.monotonic()
        while True:
            with self._lock:
                item = self._idle.pop() if self._idle else None
            if item is None:
                break
            conn, since = item
            if now - since > self._max_idle:
                self._discard(conn)
                continue
            return conn
        try:
            conn = self._factory()
        except Exception as exc:  # noqa: BLE001
            log.error("Sin conexion SQL: %s | %s", type(exc).__name__, " ".join(str(exc).split())[:500])
            raise DbError("No hay conexion con SQL Server") from exc
        with self._lock:
            self.created += 1
        return conn

    def _give(self, conn: Any) -> None:
        if self.closed:
            self._discard(conn)
            return
        with self._lock:
            self._idle.append((conn, time.monotonic()))

    def _discard(self, conn: Any) -> None:
        if conn is None:
            return
        with self._lock:
            self.discarded += 1
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass

    def close(self) -> None:
        self.closed = True
        with self._lock:
            items, self._idle = list(self._idle), deque()
        for conn, _ in items:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    def stats(self) -> dict:
        with self._lock:
            return {"size": self._size, "idle": len(self._idle), "created": self.created, "discarded": self.discarded}


class Database:
    def __init__(self, pool: Pool, query_timeout: int = 30, dialecto: str = "mssql"):
        self.pool, self.query_timeout, self.dialecto = pool, query_timeout, dialecto

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[dict]:
        with self.pool.connection() as conn:
            try:
                cur = conn.cursor()
                try:
                    cur.execute(sql, tuple(params))
                    cols = [c[0].lower() for c in cur.description]
                    return [{k: normalize(v) for k, v in zip(cols, r)} for r in cur.fetchall()]
                finally:
                    try:
                        cur.close()
                    except Exception:  # noqa: BLE001
                        pass
            except DbError:
                raise
            except Exception as exc:  # noqa: BLE001
                log.error("Error SQL: %s | %s", type(exc).__name__, " ".join(str(exc).split())[:500])
                raise DbError(_public_message(exc)) from exc

    @contextmanager
    def transaction(self) -> Iterator[Any]:
        """Cursor dentro de una transaccion: COMMIT al salir bien, ROLLBACK ante cualquier error (gestion de excepciones)."""
        with self.pool.connection() as conn:
            previo = conn.autocommit
            conn.autocommit = False
            cur = conn.cursor()
            try:
                yield cur
                conn.commit()
            except Exception as exc:
                conn.rollback()
                if type(exc).__module__ in ("pyodbc", "sqlite3"):       # error del driver: se sanea; los de la logica pasan tal cual
                    log.error("Error SQL: %s | %s", type(exc).__name__, " ".join(str(exc).split())[:500])
                    msg = _public_message(exc)
                    raise DbError(msg, duplicado=msg == DUPLICADO) from exc
                raise
            finally:
                try:
                    cur.close()
                finally:
                    conn.autocommit = previo

    def ping(self) -> bool:
        try:
            self.query("SELECT 1 AS ok")
            return True
        except DbError:
            return False


DUPLICADO = "Ya existe una excepcion activa para ese objeto e indicador"


def _public_message(exc: Exception) -> str:
    text = str(exc)
    if "(2601)" in text or "(2627)" in text:
        return DUPLICADO
    if "(229)" in text or "permission was denied" in text.lower():
        return "Permiso denegado en la base de datos"
    if "(208)" in text or "Invalid object name" in text or "no such table" in text:
        return "Falta un objeto en la base de datos (¿se ejecutaron sql/05_compliance.sql y sql/06_estado_pipeline.sql?)"
    if "(207)" in text or "Invalid column name" in text or "no such column" in text:
        return "Falta una columna esperada en la base de datos"
    if "08001" in text or "08S01" in text or "HYT00" in text or "timeout" in text.lower():
        return "No hay conexion con SQL Server"
    return "Error consultando la base de datos"


def make_database(s: Settings) -> Database:
    if s.modo_demo:
        try:
            from .demo.seed import demo_factory
        except ImportError as exc:
            raise RuntimeError("MODO_DEMO=true pero esta imagen se construyo sin demo (INCLUDE_DEMO=false)") from exc
        factory = demo_factory(s.tz)
    else:
        import pyodbc
        cs = connection_string(s)

        def factory():
            conn = pyodbc.connect(cs, timeout=s.login_timeout, autocommit=True)
            conn.timeout = s.query_timeout
            return conn
    return Database(Pool(factory, size=s.pool_size), s.query_timeout, "sqlite" if s.modo_demo else "mssql")


def make_gestion_database(s: Settings) -> Database | None:
    """Pool de escritura con svc_aiops_gestion. None (gestion apagada) sin GESTION_SQL_USUARIO o en el demo, que es de solo lectura."""
    if not s.gestion_sql_usuario or s.modo_demo:
        return None
    import dataclasses

    import pyodbc
    cs = connection_string(dataclasses.replace(s, sql_usuario=s.gestion_sql_usuario, sql_clave=s.gestion_sql_clave))

    def factory():
        conn = pyodbc.connect(cs, timeout=s.login_timeout, autocommit=True)
        conn.timeout = s.query_timeout
        return conn
    return Database(Pool(factory, size=2), s.query_timeout)
