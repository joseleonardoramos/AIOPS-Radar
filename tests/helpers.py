"""Utilidades compartidas por las pruebas del pipeline."""
import datetime as dt
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.demo import mundo, seed          # noqa: E402

TZ = "America/Santo_Domingo"


def hoy_local() -> dt.date:
    return dt.datetime.now(ZoneInfo(TZ)).date()


def crear_bd(ruta, dias_previos=0):
    """SQLite con el esquema real; opcionalmente con `dias_previos` snapshots ANTERIORES a hoy (los que dejaria el pipeline)."""
    conn = sqlite3.connect(ruta)
    seed.crear_esquema(conn)
    if dias_previos:
        m, ahora, ex, memo, filas = mundo.Mundo(), dt.datetime.now(dt.timezone.utc), mundo.extractores(), {}, []
        for k in range(dias_previos, 0, -1):
            filas.extend(m.filas(k, (hoy_local() - dt.timedelta(days=k)).isoformat(), ahora, ex, memo=memo))
        seed.insertar(conn, filas)
    conn.close()
    return ruta


def contar(ruta, sql, *params):
    conn = sqlite3.connect(ruta)
    try:
        return conn.execute(sql, params).fetchone()[0]
    finally:
        conn.close()


def correr_pipeline(entorno, salida, *args, db=None, falla=None, timeout=120):
    """Ejecuta extractores/main.py EN UN PROCESO APARTE (igual que el contenedor) con el pyodbc de mentira. -> (codigo, stdout, stderr)"""
    # En Windows el hijo necesita SYSTEMROOT/APPDATA/USERPROFILE para hallar los paquetes instalados por usuario.
    env = {k: v for k, v in os.environ.items() if k.startswith(("PATH", "HOME", "LANG", "LC_", "SYSTEMROOT", "USERPROFILE", "APPDATA", "LOCALAPPDATA"))}
    env.update(entorno)
    env["PYTHONPATH"] = str(RAIZ / "tests" / "shims")
    if db:
        env["FAKE_PYODBC_DB"] = str(db)
    if falla:
        env["FAKE_PYODBC_FALLA"] = falla
    p = subprocess.run([sys.executable, str(RAIZ / "extractores" / "main.py"), *args, "--salida", str(salida)],
                       capture_output=True, text=True, env=env, timeout=timeout, cwd=str(RAIZ))
    return p.returncode, p.stdout, p.stderr


def leer_estado(salida):
    return json.loads((Path(salida) / "ultima_corrida.json").read_text(encoding="utf-8"))
