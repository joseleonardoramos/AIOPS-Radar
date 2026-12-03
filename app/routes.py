"""Endpoints HTTP (solo GET, solo lectura). Delgados: validan, llaman al servicio y devuelven el modelo."""
from __future__ import annotations

import csv
import datetime as dt
import io
import logging
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from . import schemas as S
from .service import RECURSOS_CSV, BadRequest, Compliance, NotFound

log = logging.getLogger("compliance.audit")
router = APIRouter(prefix="/api")


def get_service(request: Request) -> Compliance:
    return request.app.state.svc


Svc = Depends(get_service)
Fecha = Query(None, description="Snapshot (YYYY-MM-DD). Sin valor = el mas reciente.")


def _fecha(svc: Compliance, fecha: Optional[dt.date]) -> str:
    try:
        return svc.resolver(fecha)
    except NotFound as e:
        raise HTTPException(404, str(e)) from e


def _limite(svc: Compliance, n: int) -> int:
    return min(n, svc.cfg.cola_limite_max)


@router.get("/salud", response_model=S.Salud, summary="Estado del pipeline y frescura de los datos")
def salud(svc: Compliance = Svc):
    return svc.salud()


@router.get("/fechas", response_model=List[S.Fecha], summary="Catalogo de snapshots disponibles")
def fechas(limite: int = Query(400, ge=1, le=5000), svc: Compliance = Svc):
    return svc.fechas(limite)


@router.get("/overview", response_model=S.Overview, summary="KPI + cortes + motivos + antiguedad en una sola llamada")
def overview(fecha: Optional[dt.date] = Fecha, svc: Compliance = Svc):
    return svc.overview(_fecha(svc, fecha))


@router.get("/kpi", response_model=S.Kpi, summary="KPIs con variacion vs. dia anterior y brecha a meta")
@router.get("/kpi-fecha", response_model=S.Kpi, include_in_schema=False)
def kpi(fecha: Optional[dt.date] = Fecha, svc: Compliance = Svc):
    return svc.kpi(_fecha(svc, fecha))


@router.get("/por-tipo", response_model=List[S.CorteTipo], summary="Compliance por tipo de equipo")
@router.get("/por-tipo-fecha", response_model=List[S.CorteTipo], include_in_schema=False)
def por_tipo(fecha: Optional[dt.date] = Fecha, svc: Compliance = Svc):
    return svc.por_tipo(_fecha(svc, fecha))


@router.get("/por-ou", response_model=List[S.CorteOu], summary="Compliance por OU raiz")
@router.get("/por-ou-fecha", response_model=List[S.CorteOu], include_in_schema=False)
def por_ou(fecha: Optional[dt.date] = Fecha, svc: Compliance = Svc):
    return svc.por_ou(_fecha(svc, fecha))


@router.get("/motivos", response_model=List[S.Motivo], summary="Pareto de motivos de incumplimiento")
@router.get("/motivos-fecha", response_model=List[S.Motivo], include_in_schema=False)
def motivos(fecha: Optional[dt.date] = Fecha, svc: Compliance = Svc):
    return svc.motivos(_fecha(svc, fecha))


@router.get("/antiguedad", response_model=List[S.Antiguedad], summary="Distribucion del incumplimiento por rango de dias")
def antiguedad(fecha: Optional[dt.date] = Fecha, svc: Compliance = Svc):
    return svc.antiguedad(_fecha(svc, fecha))


@router.get("/tendencia", response_model=List[S.Punto], summary="Serie de los ultimos N dias (compat. v1)")
def tendencia(dias: int = Query(30, ge=1, le=3650), svc: Compliance = Svc):
    return svc.tendencia_dias(dias)


@router.get("/tendencia-rango", response_model=List[S.Punto], summary="Serie por dia, semana o mes")
def tendencia_rango(granularidad: Literal["dia", "semana", "mes"] = "dia", desde: Optional[dt.date] = None,
                    hasta: Optional[dt.date] = None, svc: Compliance = Svc):
    return svc.tendencia_rango(granularidad, desde, hasta)


@router.get("/cola", response_model=List[S.Equipo], summary="Cola de trabajo priorizada")
def cola(fecha: Optional[dt.date] = Fecha, prioridad: str = Query("", max_length=10), tipo: str = Query("", max_length=60),
         ou: str = Query("", max_length=120), q: str = Query("", max_length=80), limite: int = Query(5000, ge=1), svc: Compliance = Svc):
    return svc.cola(_fecha(svc, fecha), prioridad, tipo, ou, q, _limite(svc, limite))


@router.get("/equipos", response_model=List[S.Equipo], summary="Lista de equipos detras de un numero (drill-down)")
def equipos(filtro: Literal["incumplen", "sin_epdr", "sin_parches", "motivo", "antiguedad", "alcance", "cumplen", "fuente",
                            "grupo", "combo"], fecha: Optional[dt.date] = Fecha, valor: str = Query("", max_length=120),
            tipo: str = Query("", max_length=60), ou: str = Query("", max_length=120), limite: int = Query(5000, ge=1),
            svc: Compliance = Svc):
    try:
        return svc.equipos(_fecha(svc, fecha), filtro, valor, tipo, ou, _limite(svc, limite))
    except BadRequest as e:
        raise HTTPException(422, str(e)) from e


@router.get("/diferencias", response_model=S.Diferencias, summary="Brechas entre Active Directory, Patch Manager y EPDR")
def diferencias(fecha: Optional[dt.date] = Fecha, svc: Compliance = Svc):
    return svc.diferencias(_fecha(svc, fecha))


@router.get("/no-gobernados", response_model=List[S.NoGobernado], summary="Equipos con agente que no estan en AD")
def no_gobernados(fecha: Optional[dt.date] = Fecha, svc: Compliance = Svc):
    return svc.no_gobernados(_fecha(svc, fecha))


@router.get("/higiene", response_model=List[S.Higiene], summary="Objetos de AD candidatos a limpieza")
def higiene(fecha: Optional[dt.date] = Fecha, limite: int = Query(2000, ge=1, le=20000), svc: Compliance = Svc):
    return svc.higiene(_fecha(svc, fecha), limite)


@router.get("/reincidentes", response_model=List[S.Reincidente], summary="Equipos con mas dias incumpliendo")
def reincidentes(limite: int = Query(60, ge=1, le=1000), minimo_dias: int = Query(3, ge=1), svc: Compliance = Svc):
    return svc.reincidentes(limite, minimo_dias)


@router.get("/comparar", response_model=S.Comparacion, summary="Que cambio entre dos fechas")
def comparar(fecha_a: dt.date, fecha_b: dt.date, svc: Compliance = Svc):
    try:
        return svc.comparar(fecha_a.isoformat(), fecha_b.isoformat())
    except NotFound as e:
        raise HTTPException(404, str(e)) from e


@router.get("/buscar-equipo", response_model=List[S.Busqueda], summary="Autocompletado de equipos")
def buscar_equipo(q: str = Query(..., min_length=2, max_length=64), svc: Compliance = Svc):
    return svc.buscar(q)


@router.get("/trayectoria/{host}", response_model=List[S.DiaTrayectoria], summary="Historial dia a dia de un equipo")
def trayectoria(host: str, solo_cambios: bool = False, svc: Compliance = Svc):
    if not host or len(host) > 128:
        raise HTTPException(422, "host invalido")
    return svc.trayectoria(host, solo_cambios)


@router.get("/consistencia", response_model=S.Consistencia, summary="¿Las vistas SQL cuadran entre si y con el detalle?")
def consistencia(fecha: Optional[dt.date] = Fecha, svc: Compliance = Svc):
    return svc.consistencia(_fecha(svc, fecha))


@router.get("/diagnostico", summary="Verifica que la BD cumple el contrato que la app espera")
def diagnostico(svc: Compliance = Svc):
    return svc.diagnostico()


def _csv_cell(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Sí" if v else "No"
    s = str(v)
    return "'" + s if isinstance(v, str) and s[:1] in ("=", "+", "-", "@", "\t", "\r") else s     # anti CSV-injection


@router.get("/exportar/{recurso}", summary="CSV con BOM para Excel (queda en el log de auditoria)")
def exportar(recurso: str, request: Request, fecha: Optional[dt.date] = Fecha, svc: Compliance = Svc):
    if recurso not in RECURSOS_CSV:
        raise HTTPException(404, f"Recurso desconocido. Disponibles: {', '.join(sorted(RECURSOS_CSV))}")
    f = _fecha(svc, fecha)
    rows = {"cola": lambda: svc.cola(f, limite=svc.cfg.cola_limite_max), "higiene": lambda: svc.higiene(f, 20000),
            "no-gobernados": lambda: svc.no_gobernados(f), "reincidentes": lambda: svc.reincidentes(1000, 1)}[recurso]()
    log.info("EXPORT recurso=%s fecha=%s filas=%d usuario=%s ip=%s", recurso, f, len(rows),
             getattr(request.state, "user", "-"), request.client.host if request.client else "-")
    buf = io.StringIO()
    if rows:
        cols = list(rows[0].keys())
        w = csv.writer(buf, lineterminator="\r\n")
        w.writerow(cols)
        for r in rows:
            w.writerow([_csv_cell(r.get(c)) for c in cols])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{recurso}_{f}.csv"', "Cache-Control": "no-store"})
