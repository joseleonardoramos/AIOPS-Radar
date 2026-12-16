"""Escritura de excepciones con svc_aiops_gestion (fase E2). Cada cambio y su fila en excepcion_evento van en UNA transaccion.

El id sale de OUTPUT INSERTED.id (T-SQL) o RETURNING id (SQLite), nunca de SCOPE_IDENTITY(): en la validacion de E0 un alta
rechazada dejo un evento sobre otra excepcion porque SCOPE_IDENTITY() devolvio el id de una ejecucion anterior.
Errores: LookupError = el id no existe; ValueError = el estado actual no lo permite; DbError(duplicado=True) = ya hay una activa.
"""
from __future__ import annotations

import datetime as dt

from .db import DUPLICADO, Database, DbError
from .excepciones_routes import INDICADORES

COLS = "tipo_objeto, clave, tenant, afecta, clasificacion, motivo, vigente_desde, vigente_hasta, permanente, creado_por"
AHORA = {"mssql": "SYSUTCDATETIME()", "sqlite": "datetime('now')"}
EVENTO = ("INSERT INTO {s}excepcion_evento (excepcion_id, accion, antes, despues, motivo, actor, request_id) "
          "VALUES (?, ?, ?, ?, ?, ?, ?)")


def sql_crear(dialecto: str, s: str = "dbo.") -> str:
    marcas = ", ".join("?" * len(COLS.split(", ")))
    if dialecto == "mssql":
        return f"INSERT INTO {s}excepcion ({COLS}) OUTPUT INSERTED.id VALUES ({marcas})"
    return f"INSERT INTO {s}excepcion ({COLS}) VALUES ({marcas}) RETURNING id"


def _iso(d) -> str | None:
    return str(d)[:10] if d else None


def existe_objeto(db: Database, s: str, afecta: str, clave: str, tenant: str | None) -> bool:
    """El objeto esta en el ultimo snapshot de la vista de detalle de su indicador (consulta con el usuario de lectura)."""
    _, det, col, _, _ = INDICADORES[afecta]
    por_tenant, params = ("tenant = ? AND ", [tenant]) if afecta == "mfa" else ("", [])
    sql = (f"SELECT COUNT(*) AS n FROM {s}{det} WHERE {por_tenant}{col} = ? AND snapshot_date = "
           f"(SELECT MAX(snapshot_date) FROM {s}{det}{' WHERE tenant = ?' if por_tenant else ''})")
    return db.query(sql, [*params, clave, *params])[0]["n"] > 0


def crear(db: Database, s: str, fila: dict, actor: str, rid: str) -> int:
    with db.transaction() as cur:
        if db.dialecto == "sqlite":      # en SQL Server lo impide UX_excepcion_activa
            cur.execute(f"SELECT 1 FROM {s}excepcion WHERE tipo_objeto = ? AND clave = ? AND COALESCE(tenant, '') = COALESCE(?, '') "
                        "AND afecta = ? AND revocado_en IS NULL", (fila["tipo_objeto"], fila["clave"], fila["tenant"], fila["afecta"]))
            if cur.fetchone():
                raise DbError(DUPLICADO, duplicado=True)
        cur.execute(sql_crear(db.dialecto, s), (fila["tipo_objeto"], fila["clave"], fila["tenant"], fila["afecta"],
                                                fila["clasificacion"], fila["motivo"], _iso(fila["vigente_desde"]),
                                                _iso(fila["vigente_hasta"]), fila["permanente"], actor))
        nuevo = int(cur.fetchone()[0])
        despues = f"{fila['afecta']} {fila['clave']} hasta {_iso(fila['vigente_hasta']) or 'permanente'}"
        cur.execute(EVENTO.format(s=s), (nuevo, "crear", None, despues, fila["motivo"], actor, rid))
    return nuevo


def _actual(cur, s: str, id_: int):
    cur.execute(f"SELECT vigente_hasta, permanente, revocado_en FROM {s}excepcion WHERE id = ?", (id_,))
    fila = cur.fetchone()
    if fila is None:
        raise LookupError(f"No existe la excepcion {id_}")
    if fila[2] is not None:
        raise ValueError("La excepcion ya esta revocada")
    return fila


def extender(db: Database, s: str, id_: int, hasta: dt.date, motivo: str, actor: str, rid: str, hoy: dt.date) -> None:
    with db.transaction() as cur:
        vigente_hasta, permanente, _ = _actual(cur, s, id_)
        if permanente:
            raise ValueError("Una excepcion permanente no se extiende")
        if _iso(vigente_hasta) < hoy.isoformat():   # las vistas cruzan por fecha: extenderla excluiria tambien el hueco
            raise ValueError("La excepcion ya vencio: revocala y crea una nueva")
        if hasta.isoformat() <= _iso(vigente_hasta):
            raise ValueError("La nueva fecha debe ser posterior a la actual")
        cur.execute(f"UPDATE {s}excepcion SET vigente_hasta = ?, modificado_en = {AHORA[db.dialecto]} "
                    "WHERE id = ? AND revocado_en IS NULL", (hasta.isoformat(), id_))
        if cur.rowcount != 1:
            raise ValueError("La excepcion ya esta revocada")
        cur.execute(EVENTO.format(s=s), (id_, "extender", f"hasta {_iso(vigente_hasta)}", f"hasta {hasta.isoformat()}", motivo, actor, rid))


def revocar(db: Database, s: str, id_: int, motivo: str, actor: str, rid: str) -> None:
    with db.transaction() as cur:
        _actual(cur, s, id_)
        cur.execute(f"UPDATE {s}excepcion SET revocado_por = ?, revocado_en = {AHORA[db.dialecto]}, modificado_en = {AHORA[db.dialecto]} "
                    "WHERE id = ? AND revocado_en IS NULL", (actor, id_))
        if cur.rowcount != 1:          # otra peticion la revoco entre la lectura y el UPDATE
            raise ValueError("La excepcion ya esta revocada")
        cur.execute(EVENTO.format(s=s), (id_, "revocar", "activa", "revocada", motivo, actor, rid))
