"""Conexion a SQL Server del pipeline: conciliacion, MFA y parches usan esta unica cadena ODBC (CLAUDE §10 P3-20).

Variables: SQL_SERVIDOR, SQL_PUERTO (opcional), SQL_BASE_DATOS (AIOPS), SQL_USUARIO, SQL_CLAVE,
SQL_DRIVER (ODBC Driver 17 for SQL Server), SQL_ENCRYPT (no), SQL_TRUST_CERT (yes) — los mismos valores por defecto
que el dashboard (app/config.py). El dashboard arma la suya en app/db.py porque su imagen no lleva extractores/.
"""
from __future__ import annotations

from config import _env


def cadena(app: str) -> str:
    puerto = _env("SQL_PUERTO", obligatorio=False)
    clave = _env("SQL_CLAVE")
    if any(c in clave for c in ";{}"):                  # ODBC: un ; o una llave sin escapar cortan la cadena
        clave = "{" + clave.replace("}", "}}") + "}"
    return (f"DRIVER={{{_env('SQL_DRIVER', False, 'ODBC Driver 17 for SQL Server')}}};"
            f"SERVER={_env('SQL_SERVIDOR')}{',' + puerto if puerto else ''};"
            f"DATABASE={_env('SQL_BASE_DATOS', False, 'AIOPS')};UID={_env('SQL_USUARIO')};PWD={clave};"
            f"Encrypt={_env('SQL_ENCRYPT', False, 'no')};TrustServerCertificate={_env('SQL_TRUST_CERT', False, 'yes')};APP={app}")


def conectar(app: str):
    import pyodbc          # import diferido: el modo diagnostico no necesita el driver
    return pyodbc.connect(cadena(app), autocommit=False, timeout=30)
