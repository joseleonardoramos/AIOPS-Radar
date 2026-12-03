"""
Carga a SQL Server con snapshot historico.

Idempotente por dia: puedes correrlo varias veces sin duplicar.
NUNCA borra snapshots anteriores: el historico es el KPI de tendencia.
"""
import logging

log = logging.getLogger("sql")

COLUMNAS = [
    "snapshot_date", "host", "estado", "accion", "critico",
    "tipo_equipo", "es_virtual",
    "en_ad", "en_pmp", "en_epdr", "ad_vigente",
    "pmp_instalado", "pmp_efectivo", "epdr_efectivo",
    "ad_habilitado", "ad_dias_sin_logon", "ad_nunca_logon", "ad_ou", "ad_so",
    "ad_descripcion", "ad_object_guid",
    "pmp_resource_id", "pmp_estado_instalacion", "pmp_codigo_instalacion",
    "pmp_estado_vivo", "pmp_dias_sin_contacto", "pmp_version_agente", "pmp_oficina",
    "epdr_device_id", "epdr_dias_sin_ver", "epdr_version_agente", "epdr_sitio",
    "epdr_ou", "epdr_en_dominio", "epdr_codigo_licencia", "epdr_duplicados",
    "serial", "ip",
]


# Anchos de las columnas VARCHAR de dbo.inventario_conciliado (01_tabla.sql). Un valor mas largo
# hace que SQL Server rechace TODA la carga ("String or binary data would be truncated"):
# se recorta por columna y se avisa. Una prueba verifica que esta tabla coincide con 01_tabla.sql.
LONGITUDES = {
    "host": 64, "estado": 32, "accion": 80, "tipo_equipo": 24,
    "ad_ou": 255, "ad_so": 128, "ad_descripcion": 255, "ad_object_guid": 64,
    "pmp_resource_id": 32, "pmp_estado_instalacion": 48, "pmp_estado_vivo": 24,
    "pmp_version_agente": 48, "pmp_oficina": 96,
    "epdr_device_id": 64, "epdr_version_agente": 48, "epdr_sitio": 96, "epdr_ou": 255,
    "serial": 128, "ip": 64,
}


def conectar(cfg):
    import pyodbc          # import diferido: solo hace falta en --modo completo
    cadena = (f"DRIVER={{{cfg.driver}}};SERVER={cfg.servidor};"
              f"DATABASE={cfg.base_datos};UID={cfg.usuario};PWD={cfg.clave};"
              f"TrustServerCertificate=yes;")
    return pyodbc.connect(cadena, autocommit=False, timeout=30)


def conteos_snapshot_previo(cfg, fecha, tabla: str = "dbo.inventario_conciliado"):
    """
    Conteos del ultimo snapshot ANTERIOR a `fecha` (None si es la primera corrida).
    Solo SQL portable (CAST a INT dentro de SUM: un BIT no se puede sumar en T-SQL).
    Lo usa la guardia para detectar que una fuente "desaparecio" de golpe.
    """
    conexion = conectar(cfg)
    cursor = conexion.cursor()
    try:
        cursor.execute(f"SELECT MAX(snapshot_date) FROM {tabla} WHERE snapshot_date < ?", fecha)
        previa = cursor.fetchone()[0]
        if previa is None:
            return None
        cursor.execute(
            f"SELECT COUNT(*), SUM(CAST(en_ad AS INT)), SUM(CAST(en_pmp AS INT)), "
            f"SUM(CAST(en_epdr AS INT)) FROM {tabla} WHERE snapshot_date = ?", previa)
        total, en_ad, en_pmp, en_epdr = cursor.fetchone()
        return {"snapshot_date": str(previa)[:10], "filas": int(total or 0), "en_ad": int(en_ad or 0),
                "en_pmp": int(en_pmp or 0), "en_epdr": int(en_epdr or 0)}
    finally:
        cursor.close()
        conexion.close()


def cargar(filas, cfg, tabla: str = "dbo.inventario_conciliado"):
    if not filas:
        log.warning("Sin filas que cargar")
        return 0

    fecha = filas[0]["snapshot_date"]
    conexion = conectar(cfg)
    cursor = conexion.cursor()
    cursor.fast_executemany = True

    try:
        cursor.execute(f"DELETE FROM {tabla} WHERE snapshot_date = ?", fecha)
        log.info("Snapshot %s limpiado (%s filas previas)", fecha, cursor.rowcount)

        marcadores = ", ".join(["?"] * len(COLUMNAS))
        sql = f"INSERT INTO {tabla} ({', '.join(COLUMNAS)}) VALUES ({marcadores})"
        datos = [tuple(_valor(f.get(c), c) for c in COLUMNAS) for f in filas]
        recortados = sum(1 for f in filas for c, n in LONGITUDES.items()
                         if isinstance(f.get(c), str) and len(f[c]) > n)
        if recortados:
            log.warning("%s valores recortados al ancho de su columna", recortados)
        cursor.executemany(sql, datos)
        conexion.commit()
        log.info("Cargadas %s filas en %s (snapshot %s)", len(datos), tabla, fecha)
        return len(datos)
    except Exception:
        conexion.rollback()
        raise
    finally:
        cursor.close()
        conexion.close()


def _valor(v, columna=None):
    if isinstance(v, bool):
        return 1 if v else 0
    if v is None or isinstance(v, (int, float)):
        return v
    return str(v)[:LONGITUDES.get(columna, 255)]
