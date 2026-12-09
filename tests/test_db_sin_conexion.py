"""Si no se puede CONECTAR (SQL apagandose, 2026-12-09) es un DbError -> 503, no un error sin controlar."""
import pytest

from app.db import Database, DbError, Pool


def caida():
    raise RuntimeError("[42000] SHUTDOWN is in progress. (6005) (SQLDriverConnect)")


def test_fallo_al_conectar_es_dberror_y_no_agota_el_pool():
    db = Database(Pool(caida, size=1, acquire_timeout=0.1))
    for _ in range(3):
        with pytest.raises(DbError, match="No hay conexion con SQL Server"):
            db.query("SELECT 1")
    with pytest.raises(DbError, match="No hay conexion"):
        with db.transaction():
            pass
    assert db.ping() is False
