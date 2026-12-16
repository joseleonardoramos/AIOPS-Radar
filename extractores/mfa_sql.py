"""Carga del snapshot MFA en SQL Server (dbo.mfa_usuarios). Un tenant = una transaccion."""
from __future__ import annotations

import datetime as dt

COLS = ("snapshot_date", "tenant", "tenant_nombre", "user_id", "upn", "nombre", "tipo_usuario", "habilitado",
        "sincronizado_ad", "es_admin", "mfa_registrado", "mfa_capaz", "sin_contrasena", "metodo_predeterminado",
        "metodos", "sin_datos_registro", "registro_actualizado", "alcance_ad", "estado_mfa", "con_licencia", "creado_en",
        "cargo", "departamento", "tipo_buzon")
ANCHO = {"upn": 256, "nombre": 256, "cargo": 256, "departamento": 256, "tipo_buzon": 20, "metodo_predeterminado": 60, "metodos": 400, "tenant_nombre": 80}


def conectar():
    from sql_util import conectar as conectar_sql   # misma cadena ODBC que conciliacion y parches (variables SQL_*)
    return conectar_sql("aiops-radar-mfa")


def ultimo_en_ad(conn, tenant: str, antes_de: str) -> int | None:
    """Usuarios cruzados con AD (sin los solo nube) del ultimo snapshot ANTERIOR (para la guardia de caida brusca)."""
    cur = conn.cursor()
    cur.execute("SELECT MAX(snapshot_date) FROM mfa_usuarios WHERE tenant = ? AND snapshot_date < ?", (tenant, antes_de))
    f = cur.fetchone()[0]
    if f is None:
        return None
    # vw_mfa_detalle.en_alcance sin los solo nube; los snapshots anteriores a alcance_ad o tipo_buzon son NULL y cuentan como antes
    cur.execute("SELECT COUNT(*) FROM mfa_usuarios WHERE tenant = ? AND snapshot_date = ? AND habilitado = 1 "
                "AND tipo_usuario <> 'Guest' AND (alcance_ad IS NULL OR alcance_ad = 'en_alcance') "
                "AND (tipo_buzon IS NULL OR tipo_buzon NOT IN ('shared', 'room', 'equipment', 'others'))", (tenant, f))
    return int(cur.fetchone()[0])


def cargar(conn, tenant: str, tenant_nombre: str, fecha: str, filas: list[dict]) -> int:
    def v(f, c):
        x = {"snapshot_date": fecha, "tenant": tenant, "tenant_nombre": tenant_nombre}.get(c, f.get(c))
        if isinstance(x, bool):
            return int(x)
        if c in ("registro_actualizado", "creado_en") and x:
            return str(x).replace("T", " ").replace("Z", "")[:26]
        if isinstance(x, str) and c in ANCHO:
            return x[:ANCHO[c]]
        return x
    datos = [tuple(v(f, c) for c in COLS) for f in filas]
    cur = conn.cursor()
    if hasattr(cur, "fast_executemany"):
        cur.fast_executemany = True
    try:
        cur.execute("DELETE FROM mfa_usuarios WHERE snapshot_date = ? AND tenant = ?", (fecha, tenant))
        cur.executemany(f"INSERT INTO mfa_usuarios ({', '.join(COLS)}) VALUES ({', '.join('?' * len(COLS))})", datos)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return len(datos)


def hoy(tz: str = "America/Santo_Domingo") -> str:
    from zoneinfo import ZoneInfo
    try:
        return dt.datetime.now(ZoneInfo(tz)).date().isoformat()
    except Exception:  # noqa: BLE001
        return dt.datetime.now(dt.timezone.utc).date().isoformat()
