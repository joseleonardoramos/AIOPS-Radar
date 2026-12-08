"""Carga de la postura de parches (sql/09_parches.sql). Una transaccion por corrida.

Solo escribe parches_equipo y parches_pendientes. Lee inventario_conciliado (snapshot de compliance del dia)
y nunca lo escribe: si esta carga falla, compliance y MFA quedan como estaban.
Sin el nombre de esquema: SQL Server resuelve a dbo y SQLite (pruebas) no acepta el prefijo.
"""
from __future__ import annotations

import datetime as dt

COLS_EQUIPO = ("snapshot_date", "host", "resource_id", "tipo_equipo", "en_ad", "ad_vigente", "es_legacy", "legacy_motivo",
               "sistema_operativo", "ultimo_escaneo", "dias_sin_escaneo", "escaneo_estado", "salud_pmp", "estado_parches",
               "dias_atraso", "estado_parches_con_net", "dias_atraso_con_net", "kb_pendiente_mas_antiguo",
               "fecha_pendiente_mas_antiguo", "pend_cuentan", "pend_net", "pend_terceros", "pend_otros", "pend_reinicio",
               "errores_instalacion", "ultima_vez_parchado")
COLS_PEND = ("snapshot_date", "host", "resource_id", "patch_id", "kb", "titulo", "fabricante", "tipo_actualizacion",
             "gravedad", "boletin", "publicado", "dias_desde_publicacion", "cuenta_indicador", "cuenta_indicador_con_net",
             "es_net", "es_acumulativo", "aprobado", "reinicio", "codigo_error", "cve")
# Anchos de sql/09_parches.sql (PROVISIONALES hasta confirmar con Patch Manager): mas largo = SQL rechaza la carga entera.
ANCHO = {"host": 64, "resource_id": 32, "tipo_equipo": 40, "legacy_motivo": 120, "sistema_operativo": 200,
         "estado_parches": 20, "estado_parches_con_net": 20, "kb_pendiente_mas_antiguo": 12, "kb": 12,
         "patch_id": 32, "titulo": 400, "fabricante": 120, "tipo_actualizacion": 80, "gravedad": 20, "boletin": 40,
         "aprobado": 20, "reinicio": 40, "codigo_error": 20, "cve": 40}


def conectar():
    from sql_util import conectar as conectar_sql   # misma cadena ODBC que conciliacion y MFA (variables SQL_*)
    return conectar_sql("aiops-radar-parches")


# Columnas INT de sql/09_parches.sql: un texto aqui hace que SQL Server rechace la carga entera (22018).
ENTEROS = {"dias_sin_escaneo", "escaneo_estado", "salud_pmp", "dias_atraso", "dias_atraso_con_net", "pend_cuentan",
           "pend_net", "pend_terceros", "pend_otros", "pend_reinicio", "errores_instalacion", "dias_desde_publicacion"}


def _validar_enteros(filas):
    for f in filas:
        for c in ENTEROS & f.keys():
            v = f[c]
            if v is not None and not isinstance(v, int):
                raise ValueError(f"{c} no es entero: {type(v).__name__} {str(v)[:40]!r} (host {f.get('host')})")


def _valor(columna, x):
    if isinstance(x, bool):
        return int(x)
    if isinstance(x, dt.datetime):                 # SQLite y pyodbc aceptan texto ISO; sin adaptador implicito
        return x.isoformat(sep=" ", timespec="seconds")
    if isinstance(x, dt.date):
        return x.isoformat()
    if isinstance(x, str) and columna in ANCHO:
        return x[:ANCHO[columna]]
    return x


def compliance_del_dia(conn, fecha: str) -> dict:
    """{host: {tipo_equipo, en_ad, ad_vigente, ad_so}} del snapshot de compliance de `fecha`. Vacio = no hay snapshot."""
    cur = conn.cursor()
    cur.execute("SELECT host, tipo_equipo, en_ad, ad_vigente, ad_so FROM inventario_conciliado WHERE snapshot_date = ?",
                (fecha,))
    return {h: {"tipo_equipo": t, "en_ad": bool(ea), "ad_vigente": bool(av), "ad_so": so}
            for h, t, ea, av, so in cur.fetchall()}


def metricas_previas(conn, fecha: str) -> dict | None:
    """Equipos vigentes con datos y DESCONOCIDO del ultimo snapshot de parches ANTERIOR a `fecha` (None si no hay)."""
    cur = conn.cursor()
    cur.execute("SELECT MAX(snapshot_date) FROM parches_equipo WHERE snapshot_date < ?", (fecha,))
    previa = cur.fetchone()[0]
    if previa is None:
        return None
    cur.execute("SELECT SUM(CASE WHEN estado_parches IN ('AL_DIA', 'ATRASADO', 'MUY_ATRASADO') THEN 1 ELSE 0 END), "
                "SUM(CASE WHEN estado_parches = 'DESCONOCIDO' THEN 1 ELSE 0 END), "
                "SUM(CASE WHEN estado_parches = 'DESCONOCIDO' AND resource_id <> '' THEN 1 ELSE 0 END) "
                "FROM parches_equipo WHERE snapshot_date = ? AND ad_vigente = 1 AND es_legacy = 0", (previa,))
    con, des, des_agente = cur.fetchone()
    return {"con_datos": int(con or 0), "desconocidos": int(des or 0), "desconocidos_con_agente": int(des_agente or 0)}


def cargar(conn, fecha: str, equipos: list[dict], pendientes: list[dict], retencion_dias: int) -> tuple[int, int]:
    """Reemplaza el snapshot de `fecha` y aplica la retencion a pendientes. Cualquier error: rollback y se relanza."""
    cur = conn.cursor()
    if hasattr(cur, "fast_executemany"):
        cur.fast_executemany = True
    try:
        _validar_enteros(equipos)
        _validar_enteros(pendientes)
        cur.execute("DELETE FROM parches_pendientes WHERE snapshot_date = ?", (fecha,))
        cur.execute("DELETE FROM parches_equipo WHERE snapshot_date = ?", (fecha,))
        cur.executemany(f"INSERT INTO parches_equipo ({', '.join(COLS_EQUIPO)}) VALUES ({', '.join('?' * len(COLS_EQUIPO))})",
                        [tuple(_valor(c, f[c]) for c in COLS_EQUIPO) for f in equipos])
        cur.executemany(f"INSERT INTO parches_pendientes ({', '.join(COLS_PEND)}) VALUES ({', '.join('?' * len(COLS_PEND))})",
                        [tuple(_valor(c, f[c]) for c in COLS_PEND) for f in pendientes])
        corte = (dt.date.fromisoformat(fecha) - dt.timedelta(days=retencion_dias)).isoformat()
        cur.execute("DELETE FROM parches_pendientes WHERE snapshot_date < ?", (corte,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return len(equipos), len(pendientes)
