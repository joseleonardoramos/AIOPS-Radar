"""Pestana Excepciones (fase E1): API de solo lectura sobre dbo.vw_excepcion y los contadores excluidos_por_excepcion.

Diseno: docs/DISENO_EXCEPCIONES.md §5, §7 y §8. La gestion (crear, extender, revocar) es E2 y vive en /api/gestion/*.
Cada contador tiene su drill-down con el mismo criterio que la vista KPI que lo produce, para que numero y lista coincidan.
Un indicador cuyas vistas no existen (MFA en el demo, parches sin desplegar) se omite del resumen; la lista no depende de el.
"""
from __future__ import annotations

import os
from typing import Literal, Optional

from fastapi import APIRouter, Query, Request

from .db import DbError

router = APIRouter(prefix="/api/excepciones", tags=["Excepciones"])
AVISO_PCT = float(os.environ.get("EXCEPCIONES_AVISO_PCT", "5"))
ESTADOS = ("VIGENTE", "POR_VENCER", "VENCIDA", "REVOCADA")
ESTADO = Literal["VIGENTE", "POR_VENCER", "VENCIDA", "REVOCADA"]
AFECTA = Literal["compliance", "parches", "mfa"]
COLS = ("id, tipo_objeto, clave, tenant, afecta, clasificacion, motivo, vigente_desde, vigente_hasta, permanente, "
        "creado_por, creado_en, revocado_por, revocado_en, hasta_efectiva, estado")

# afecta -> (vista KPI, vista detalle, columna clave, columna del denominador, condicion del contador en el detalle).
# La condicion copia la de excluidos_por_excepcion en 05, 09 y 08: si cambia alli, cambia aqui.
INDICADORES = {
    "compliance": ("vw_compliance_kpi", "vw_compliance_detalle", "host", "equipos_en_alcance", "en_ad = 1 AND ad_vigente = 1"),
    "parches": ("vw_parches_kpi", "vw_parches_detalle", "host", "en_indicador",
                "ad_vigente = 1 AND es_legacy = 0 AND estado_parches IS NOT NULL"),
    "mfa": ("vw_mfa_kpi", "vw_mfa_detalle", "upn", "en_alcance", "habilitado = 1 AND tipo_usuario <> 'Guest'"),
}


def _db(request: Request):
    """(db, esquema). excepciones_db: pruebas sobre SQLite, sin esquema."""
    db = getattr(request.app.state, "excepciones_db", None)
    if db is not None:
        return db, ""
    svc = request.app.state.svc
    return svc.repo.db, svc.repo.s


def _resumen(db, s: str, afecta: str) -> list[dict]:
    """Ultimo snapshot del indicador (por tenant en MFA): en_indicador, excluidos y su porcentaje del universo."""
    kpi, _, _, den, _ = INDICADORES[afecta]
    if afecta == "mfa":
        filas = db.query(f"SELECT k.snapshot_date, k.tenant, k.tenant_nombre, k.{den} AS en_indicador, "
                         f"k.excluidos_por_excepcion AS excluidos FROM {s}{kpi} k WHERE k.snapshot_date = "
                         f"(SELECT MAX(k2.snapshot_date) FROM {s}{kpi} k2 WHERE k2.tenant = k.tenant) ORDER BY k.tenant")
    else:
        filas = db.query(f"SELECT snapshot_date, NULL AS tenant, NULL AS tenant_nombre, SUM({den}) AS en_indicador, "
                         f"SUM(excluidos_por_excepcion) AS excluidos FROM {s}{kpi} "
                         f"WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM {s}{kpi}) GROUP BY snapshot_date")
    out = []
    for f in filas:
        en, ex = int(f["en_indicador"] or 0), int(f["excluidos"] or 0)
        pct = round(100.0 * ex / (en + ex), 2) if en + ex else 0.0
        out.append({"afecta": afecta, "tenant": f["tenant"], "tenant_nombre": f["tenant_nombre"],
                    "fecha": str(f["snapshot_date"])[:10], "en_indicador": en, "excluidos": ex, "pct": pct, "aviso": pct > AVISO_PCT})
    return out


@router.get("", summary="Excepciones con su estado, conteo por estado y contador de excluidos por indicador")
def listar(request: Request, estado: Optional[ESTADO] = None, afecta: Optional[AFECTA] = None):
    db, s = _db(request)
    filas = db.query(f"SELECT {COLS} FROM {s}vw_excepcion ORDER BY id DESC")
    estados = {e: sum(1 for f in filas if f["estado"] == e) for e in ESTADOS}
    indicadores = []
    for a in INDICADORES:
        try:
            indicadores += _resumen(db, s, a)
        except DbError:
            pass   # vistas del indicador no desplegadas: se omite
    lista = [f for f in filas if (estado is None or f["estado"] == estado) and (afecta is None or f["afecta"] == afecta)]
    return {"aviso_pct": AVISO_PCT, "estados": estados, "indicadores": indicadores, "excepciones": lista}


@router.get("/excluidos", summary="Objetos que una excepcion saca hoy del indicador (drill-down del contador)")
def excluidos(request: Request, afecta: AFECTA, tenant: Optional[str] = Query(None, max_length=40)):
    db, s = _db(request)
    _, det, clave, _, cond = INDICADORES[afecta]
    filtro, params = "", []
    if afecta == "mfa" and tenant:
        filtro, params = " AND d.tenant = ?", [tenant]
    fecha = db.query(f"SELECT MAX(snapshot_date) AS f FROM {s}{det} d WHERE 1 = 1{filtro}", params)[0]["f"]
    filas = db.query(f"SELECT d.{clave} AS clave, d.excepcion_id, d.excepcion_clasificacion AS clasificacion, e.motivo, e.creado_por, "
                     f"e.vigente_desde, e.hasta_efectiva, e.estado FROM {s}{det} d JOIN {s}vw_excepcion e ON e.id = d.excepcion_id "
                     f"WHERE d.snapshot_date = ? AND {cond}{filtro} ORDER BY d.{clave}", [fecha, *params])
    return {"afecta": afecta, "fecha": str(fecha)[:10] if fecha else None, "filas": filas}
