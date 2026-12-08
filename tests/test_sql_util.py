"""P3-20: conciliacion, MFA y parches conectan con la MISMA cadena ODBC (extractores/sql_util.py).
Antes cargar_sql armaba la suya: no escapaba la clave e ignoraba SQL_PUERTO, SQL_ENCRYPT y SQL_TRUST_CERT."""
import sys
import types

import cargar_sql
import mfa_sql
import parches_sql

ENV = {"SQL_SERVIDOR": "catsrvdev01.elcatador.local", "SQL_PUERTO": "1433", "SQL_BASE_DATOS": "AIOPS",
       "SQL_USUARIO": '"svc_aiops_carga"',            # env_file de Docker conserva las comillas
       "SQL_CLAVE": "a;b}c", "SQL_ENCRYPT": "yes", "SQL_TRUST_CERT": "no", "SQL_DRIVER": "ODBC Driver 18 for SQL Server"}


def _cadenas(monkeypatch) -> dict:
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    vistas = []
    falso = types.SimpleNamespace(connect=lambda cadena, **kw: vistas.append(cadena) or types.SimpleNamespace(close=lambda: None))
    monkeypatch.setitem(sys.modules, "pyodbc", falso)
    out = {}
    for nombre, fn in (("conciliacion", cargar_sql.conectar), ("mfa", mfa_sql.conectar), ("parches", parches_sql.conectar)):
        fn().close()
        out[nombre] = vistas[-1]
    return out


def test_las_tres_cargas_usan_la_misma_cadena(monkeypatch):
    c = _cadenas(monkeypatch)
    sin_app = {n: v.rsplit(";APP=", 1)[0] for n, v in c.items()}
    assert len(set(sin_app.values())) == 1, sin_app


def test_la_cadena_escapa_la_clave_y_respeta_las_variables(monkeypatch):
    base = _cadenas(monkeypatch)["conciliacion"]
    for parte in ("DRIVER={ODBC Driver 18 for SQL Server}", "SERVER=catsrvdev01.elcatador.local,1433", "DATABASE=AIOPS",
                  "UID=svc_aiops_carga;", "PWD={a;b}}c}", "Encrypt=yes", "TrustServerCertificate=no"):
        assert parte in base, (parte, base)
