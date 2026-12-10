"""Pestana Parches: API de solo lectura sobre dbo.vw_parches_* (PARCHES_ESPECIFICACION §7).

Se enchufa en app/main.py con:   from .parches_routes import router as parches_router ;  app.include_router(parches_router)
Los porcentajes salen de las vistas. Aqui solo se elige la variante: sin .NET ("sin") o con .NET ("con").
net=oficial usa PARCHES_INCLUIR_NET (false = "sin"). Errores: 404 sin datos, 422 parametro invalido, 503 si faltan las vistas.
El esquema es el del repositorio que sirve la API (vacio en el demo, "dbo." en SQL Server), igual que el resto de rutas.
"""
from __future__ import annotations

import datetime as dt
import os
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Path, Query, Request

router = APIRouter(prefix="/api/parches", tags=["Parches"])
S = os.environ.get("SQL_SCHEMA", "dbo.")      # respaldo cuando no hay servicio (pruebas con parches_db)
INCLUIR_NET = os.environ.get("PARCHES_INCLUIR_NET", "false").strip().lower() in ("true", "1", "yes", "si")
ESCANEO_DIAS_MAX = int(os.environ.get("PARCHES_ESCANEO_DIAS_MAX", "7"))   # el mismo umbral que usa el pipeline


def _sin_datos_motivo(fila: dict, resource_id) -> Optional[str]:
    """Por que un equipo esta "Sin datos"; None en los demas estados."""
    if fila["estado"] != "DESCONOCIDO":
        return None
    dias = fila["dias_sin_escaneo"]
    if not resource_id:
        return "Sin agente de parches"
    if dias is None:
        return "Nunca escaneado"
    return f"Escaneo de hace {dias} días" if dias > ESCANEO_DIAS_MAX else "Escaneo sin datos de parches"
META = {"Servidor": float(os.environ.get("META_PARCHES_SERVIDORES", "98"))}
META_ENDPOINT = float(os.environ.get("META_PARCHES_ENDPOINTS", "95"))
NET = Literal["oficial", "sin", "con"]
ESTADO = Literal["AL_DIA", "ATRASADO", "MUY_ATRASADO", "DESCONOCIDO", "LEGACY"]
# variante -> columnas de las vistas (nombres fijos: nunca vienen del usuario)
COLS = {"sin": ("cumplen", "compliance_pct", "estado_parches", "dias_atraso"),
        "con": ("cumplen_con_net", "compliance_pct_con_net", "estado_parches_con_net", "dias_atraso_con_net")}


def _db(request: Request):
    return getattr(request.app.state, "parches_db", None) or request.app.state.svc.repo.db   # parches_db: pruebas


def _esquema(request: Request) -> str:
    svc = getattr(request.app.state, "svc", None)
    return svc.repo.s if svc is not None else S


def _variante(net: str) -> str:
    if net == "oficial":
        return "con" if INCLUIR_NET else "sin"
    return net


def _fechas(db, s: str) -> list[str]:
    return [str(r["snapshot_date"])[:10] for r in db.query(
        f"SELECT DISTINCT snapshot_date FROM {s}vw_parches_kpi ORDER BY snapshot_date DESC")]


def _resolver(db, s: str, fecha: Optional[dt.date]) -> str:
    fechas = _fechas(db, s)
    if not fechas:
        raise HTTPException(404, "Aun no hay datos de parches: ejecuta  parches_main.py  al menos una vez")
    if fecha is None:
        return fechas[0]
    if fecha.isoformat() not in fechas:
        raise HTTPException(404, f"No hay snapshot de parches para {fecha.isoformat()}")
    return fecha.isoformat()


@router.get("/fechas", summary="Fechas con snapshot de parches")
def fechas(request: Request):
    return _fechas(_db(request), _esquema(request))


@router.get("/resumen", summary="KPI de parches por tipo de equipo, en la variante pedida")
def resumen(request: Request, fecha: Optional[dt.date] = None, net: NET = "oficial"):
    db, v, s = _db(request), _variante(net), _esquema(request)
    f = _resolver(db, s, fecha)
    cum, pct, est, _ = COLS[v]
    tipos = db.query(f"SELECT tipo_equipo, en_indicador, {cum} AS cumplen, {pct} AS compliance_pct, legacy "
                     f"FROM {s}vw_parches_kpi WHERE snapshot_date = ? ORDER BY tipo_equipo", (f,))
    conteos = db.query(f"SELECT tipo_equipo, {est} AS estado, COUNT(*) AS equipos FROM {s}vw_parches_detalle "
                       f"WHERE snapshot_date = ? AND en_indicador = 1 GROUP BY tipo_equipo, {est}", (f,))
    for t in tipos:
        t["meta_pct"] = META.get(t["tipo_equipo"], META_ENDPOINT)
        t["estados"] = {c["estado"]: int(c["equipos"]) for c in conteos if c["tipo_equipo"] == t["tipo_equipo"]}
    return {"fecha": f, "variante_oficial": "con" if INCLUIR_NET else "sin", "variante_mostrada": v,
            "legacy": sum(int(t["legacy"] or 0) for t in tipos), "tipos": tipos}


@router.get("/equipos", summary="Equipos con su estado de parches (drill-down)")
def equipos(request: Request, fecha: Optional[dt.date] = None, net: NET = "oficial",
            estado: Optional[ESTADO] = None, tipo: Optional[str] = Query(None, max_length=40)):
    db, v, s = _db(request), _variante(net), _esquema(request)
    f = _resolver(db, s, fecha)
    _, _, est, dias = COLS[v]
    filtros, params = ["snapshot_date = ?"], [f]
    if estado:
        filtros.append(f"{est} = ?")
        params.append(estado)
    if tipo:
        filtros.append("tipo_equipo = ?")
        params.append(tipo)
    filas = db.query(f"SELECT host, resource_id, tipo_equipo, en_ad, ad_vigente, en_indicador, es_legacy, legacy_motivo, "
                     f"sistema_operativo, {est} AS estado, {dias} AS dias_atraso, kb_pendiente_mas_antiguo, ultima_vez_parchado, "
                     f"ultimo_escaneo, dias_sin_escaneo, pend_cuentan, pend_terceros FROM {s}vw_parches_detalle "
                     f"WHERE {' AND '.join(filtros)} ORDER BY host", params)
    for fila in filas:
        fila["sin_datos_motivo"] = _sin_datos_motivo(fila, fila.pop("resource_id"))
    return filas


@router.get("/equipo/{host}", summary="Pendientes y trayectoria de atraso de un equipo")
def equipo(request: Request, host: str = Path(..., max_length=64), fecha: Optional[dt.date] = None, net: NET = "oficial"):
    db, v, s = _db(request), _variante(net), _esquema(request)
    f = _resolver(db, s, fecha)
    _, _, est, dias = COLS[v]
    actual = db.query(f"SELECT host, tipo_equipo, ad_vigente, es_legacy, legacy_motivo, {est} AS estado, {dias} AS dias_atraso, "
                      f"ultimo_escaneo, dias_sin_escaneo FROM {s}vw_parches_detalle WHERE snapshot_date = ? AND host = ?", (f, host))
    if not actual:
        raise HTTPException(404, f"El equipo {host} no tiene datos de parches en {f}")
    desde = (dt.date.fromisoformat(f) - dt.timedelta(days=90)).isoformat()
    pendientes = db.query(f"SELECT kb, titulo, fabricante, gravedad, publicado, dias_desde_publicacion, cuenta_indicador, "
                          f"cuenta_indicador_con_net, es_net, reinicio, codigo_error, cve FROM {s}vw_parches_pendientes "
                          "WHERE snapshot_date = ? AND host = ? ORDER BY publicado", (f, host))
    trayectoria = db.query(f"SELECT snapshot_date, {dias} AS dias_atraso, {est} AS estado FROM {s}vw_parches_detalle "
                           "WHERE host = ? AND snapshot_date >= ? ORDER BY snapshot_date", (host, desde))
    return {"equipo": actual[0], "pendientes": pendientes, "trayectoria": trayectoria}


@router.get("/por-kb", summary="KB pendientes que mas equipos afectan")
def por_kb(request: Request, fecha: Optional[dt.date] = None):
    """Lista todos los KB pendientes del dia (incluye .NET y terceros); no depende de net."""
    db, s = _db(request), _esquema(request)
    f = _resolver(db, s, fecha)
    return db.query(f"SELECT kb, titulo, gravedad, equipos_afectados, publicado FROM {s}vw_parches_por_kb "
                    "WHERE snapshot_date = ? ORDER BY equipos_afectados DESC, kb", (f,))


@router.get("/legacy", summary="Sistemas legacy: riesgo aceptado, fuera del indicador")
def legacy(request: Request, fecha: Optional[dt.date] = None):
    db, s = _db(request), _esquema(request)
    f = _resolver(db, s, fecha)
    return db.query(f"SELECT host, tipo_equipo, sistema_operativo, legacy_motivo, ultimo_escaneo, dias_sin_escaneo, dias_atraso, "
                    f"dias_atraso_con_net, pend_cuentan, kb_pendiente_mas_antiguo, fecha_pendiente_mas_antiguo "
                    f"FROM {s}vw_parches_legacy WHERE snapshot_date = ? ORDER BY host", (f,))


@router.get("/tendencia", summary="Serie diaria del % de parcheo por tipo de equipo")
def tendencia(request: Request, desde: Optional[dt.date] = None, net: NET = "oficial"):
    db, v, s = _db(request), _variante(net), _esquema(request)
    _, pct, _, _ = COLS[v]
    inicio = (desde or dt.date.today() - dt.timedelta(days=90)).isoformat()
    return db.query(f"SELECT snapshot_date, tipo_equipo, en_indicador, {pct} AS compliance_pct FROM {s}vw_parches_kpi "
                    "WHERE snapshot_date >= ? ORDER BY snapshot_date, tipo_equipo", (inicio,))
