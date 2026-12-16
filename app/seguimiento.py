"""Tablero de riesgo, entrega 2: responsable, estado y fecha (docs/superpowers/specs/2026-12-14-tablero-riesgo-design.md §5).

La tabla es de solo insercion: cada cambio es una fila y la vigente es la ultima por problema, tenant y caso (vw_riesgo_seguimiento).
tenant y caso vacios = lo anotado en el problema. Se lee con el usuario de lectura y se escribe con el de gestion.
"""
from __future__ import annotations

import datetime as dt
from typing import Literal, Optional

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import riesgo
from .db import Database, DbError

MIN_MOTIVO, MAX_DIAS = 15, 365
CONTRATO_SEGUIMIENTO = {"vw_riesgo_seguimiento": ("problema", "tenant", "caso", "racha", "responsable", "estado", "fecha", "nota",
                                                  "quitado", "creado_por", "creado_en")}
COLS = "problema, tenant, caso, racha, responsable, estado, fecha, nota, quitado, creado_por, request_id"


class Anotacion(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    problema: Literal[tuple(riesgo.PROBLEMAS)]
    caso: str = Field("", max_length=256)
    tenant: str = Field("", max_length=40)
    responsable: str = Field("", max_length=100)
    estado: Literal["Pendiente", "En curso", "Aceptado"] = "Pendiente"
    fecha: Optional[dt.date] = None
    nota: str = Field("", max_length=500)
    quitar: bool = False              # un caso vuelve a lo anotado en su problema


def validar(a: Anotacion, hoy: dt.date) -> None:
    if a.quitar and not a.caso:
        raise HTTPException(422, "Solo un caso puede volver a lo anotado en su problema")
    if a.estado == "Aceptado" and not a.quitar:
        if len(a.nota) < MIN_MOTIVO:
            raise HTTPException(422, f"Aceptar un riesgo exige un motivo de {MIN_MOTIVO} caracteres o más")
        if a.fecha is None or not hoy < a.fecha <= hoy + dt.timedelta(days=MAX_DIAS):
            raise HTTPException(422, f"Aceptar un riesgo exige una fecha de revisión futura, a {MAX_DIAS} días como máximo")


def leer(db, s: str) -> Optional[dict]:
    """(problema, tenant, caso) -> fila vigente; None si la vista no esta desplegada o no se pudo leer."""
    try:
        filas = db.query(f"SELECT {', '.join(CONTRATO_SEGUIMIENTO['vw_riesgo_seguimiento'])} FROM {s}vw_riesgo_seguimiento")
    except DbError:
        return None
    return {(f["problema"], f["tenant"], f["caso"]): f for f in filas}


def crear(db: Database, s: str, a: Anotacion, racha: Optional[str], actor: str, rid: Optional[str]) -> int:
    marcas = ", ".join("?" * len(COLS.split(", ")))
    sql = (f"INSERT INTO {s}riesgo_seguimiento ({COLS}) OUTPUT INSERTED.id VALUES ({marcas})" if db.dialecto == "mssql"
           else f"INSERT INTO {s}riesgo_seguimiento ({COLS}) VALUES ({marcas}) RETURNING id")
    with db.transaction() as cur:
        cur.execute(sql, (a.problema, a.tenant, a.caso, racha, a.responsable, a.estado, a.fecha.isoformat() if a.fecha else None,
                          a.nota, int(a.quitar), actor, rid))
        return int(cur.fetchone()[0])


def efectivo(r: Optional[dict], hoy: dt.date) -> Optional[dict]:
    """Lo que se muestra: una aceptacion vencida vuelve a Pendiente; una fecha comprometida pasada se marca vencida."""
    if r is None:
        return None
    fecha = str(r["fecha"])[:10] if r["fecha"] else None
    pasada = bool(fecha and fecha < hoy.isoformat())
    revision = pasada and r["estado"] == "Aceptado"
    return {"responsable": r["responsable"], "estado": "Pendiente" if revision else r["estado"], "fecha": fecha,
            "nota": r["nota"], "vencida": pasada and not revision, "revision_vencida": revision}


def propia(regs: dict, problema: str, caso: dict) -> Optional[dict]:
    """La anotacion del caso, si sigue valiendo: no quitada y de la racha actual (si reaparecio, ya no le aplica)."""
    r = regs.get((problema, caso["tenant"], caso["caso"]))
    return r if r and not r["quitado"] and str(r["racha"])[:10] == caso["desde"] else None
