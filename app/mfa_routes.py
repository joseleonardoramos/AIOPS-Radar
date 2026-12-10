"""Pestana MFA: API de solo lectura sobre dbo.vw_mfa_kpi y dbo.vw_mfa_detalle.

Se enchufa en app/main.py con:   from .mfa_routes import router as mfa_router ;  app.include_router(mfa_router)
Usa la misma conexion de solo lectura del dashboard (request.app.state.svc.repo.db).
"""
from __future__ import annotations

import datetime as dt
import json
import os
from collections import Counter
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Query, Request

router = APIRouter(prefix="/api/mfa", tags=["MFA"])
S = os.environ.get("SQL_SCHEMA", "dbo.")
META = float(os.environ.get("META_MFA", "100"))
KPI_COLS = ("snapshot_date, tenant, tenant_nombre, total_usuarios, invitados, deshabilitados, en_alcance, cumplen, sin_mfa, "
            "registrados, admins, admins_sin_mfa, sin_contrasena, solo_nube, solo_nube_con_licencia, "
            "solo_nube_con_mfa, solo_nube_sin_mfa, solo_nube_mfa_pct, sin_mfa_sin_metodo, sin_mfa_sin_registrar, "
            "sin_mfa_estado_off, solo_nube_sin_metodo, solo_nube_sin_registrar, solo_nube_estado_off, buzones_no_personales, "
            "deshabilitados_con_licencia, "
            "cta_servicio, cta_tecnica, cta_compartida, cta_break_glass, cta_otra, cta_admins_sin_mfa, "
            "compliance_pct")
DET_COLS = ("tenant, tenant_nombre, upn, nombre, tipo_usuario, habilitado, sincronizado_ad, es_admin, mfa_registrado, "
            "mfa_capaz, sin_contrasena, metodo_predeterminado, metodos, sin_datos_registro, en_alcance, cumple, motivo, "
            "alcance_ad, con_licencia, creado_en, mfa_ok, cargo, departamento, causa_sin_mfa, tipo_buzon, buzon_no_personal, "
            "excepcion_clasificacion")
#: clasificaciones de excepcion que son clase de identidad (las demas solo excluyen)
CLASES = ("cuenta_servicio", "cuenta_tecnica", "cuenta_compartida", "break_glass", "otro")
INT_K = ("total_usuarios", "invitados", "deshabilitados", "en_alcance", "cumplen", "sin_mfa", "registrados", "admins",
         "admins_sin_mfa", "sin_contrasena", "solo_nube", "solo_nube_con_licencia", "solo_nube_con_mfa", "solo_nube_sin_mfa",
         "sin_mfa_sin_metodo", "sin_mfa_sin_registrar", "sin_mfa_estado_off",
         "solo_nube_sin_metodo", "solo_nube_sin_registrar", "solo_nube_estado_off", "buzones_no_personales",
         "deshabilitados_con_licencia",
         "cta_servicio", "cta_tecnica", "cta_compartida", "cta_break_glass", "cta_otra", "cta_admins_sin_mfa")
#: vistas MFA -> columnas que usa la pestana (lo verifican /api/diagnostico, tools/verificar_bd.py y sql/07_verificar_contrato.sql)
CONTRATO_MFA = {"vw_mfa_kpi": tuple(c.strip() for c in KPI_COLS.split(",")),
                "vw_mfa_detalle": ("snapshot_date", "cargado_en") + tuple(c.strip() for c in DET_COLS.split(","))}
CAUSAS = ("sin_metodo", "sin_registrar", "estado_off")
BOOL_K = ("habilitado", "sincronizado_ad", "es_admin", "mfa_registrado", "mfa_capaz", "sin_contrasena", "sin_datos_registro",
          "en_alcance", "cumple", "con_licencia", "mfa_ok", "buzon_no_personal")


def _db(request: Request):
    db = getattr(request.app.state, "mfa_db", None)                 # pruebas
    return db or request.app.state.svc.repo.db


def _schema(request: Request) -> str:
    """Como parches_routes: el del servicio ("" en el demo, SQL_SCHEMA en produccion); S solo en pruebas sin servicio."""
    svc = getattr(request.app.state, "svc", None)
    return getattr(request.app.state, "mfa_schema", None) or (svc.repo.s if svc is not None else S)


def _kpi(r: dict) -> dict:
    out = {k: int(r[k] or 0) if k in INT_K else r[k] for k in r}
    out["snapshot_date"] = str(r["snapshot_date"])[:10]
    out["compliance_pct"] = None if r["compliance_pct"] is None else round(float(r["compliance_pct"]), 2)
    out["solo_nube_mfa_pct"] = None if r["solo_nube_mfa_pct"] is None else round(float(r["solo_nube_mfa_pct"]), 2)
    return out


def _corrida(request: Request) -> Optional[dict]:
    """Como salio la ultima carga MFA por tenant (la escribe mfa_main.py). Solo estado y motivo: las cifras salen de SQL."""
    svc = getattr(request.app.state, "svc", None)
    salida = getattr(request.app.state, "mfa_salida", None) or (svc.cfg.pipeline_salida if svc else None)
    try:
        with open(os.path.join(salida, "ultima_corrida_mfa.json"), encoding="utf-8") as fh:
            d = json.load(fh)
        ts = d["tenants"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return {"fecha": d.get("fecha"), "fin": d.get("fin"),
            "tenants": [{"tenant": k, "nombre": v.get("nombre"), "estado": v.get("estado"), "motivo": v.get("motivo")}
                        for k, v in sorted(ts.items())]}


def _fechas(db, s) -> list[str]:
    return [str(r["snapshot_date"])[:10] for r in db.query(
        f"SELECT DISTINCT snapshot_date FROM {s}vw_mfa_kpi ORDER BY snapshot_date DESC")]


def _resolver(db, s, fecha: Optional[dt.date]) -> str:
    fechas = _fechas(db, s)
    if not fechas:
        raise HTTPException(404, "Aun no hay datos de MFA: ejecuta  mfa_main.py  al menos una vez")
    if fecha is None:
        return fechas[0]
    if fecha.isoformat() not in fechas:
        raise HTTPException(404, f"No hay snapshot de MFA para {fecha.isoformat()}")
    return fecha.isoformat()


@router.get("/fechas", summary="Fechas con snapshot de MFA")
def fechas(request: Request):
    return _fechas(_db(request), _schema(request))


@router.get("/resumen", summary="Cumplimiento MFA por tenant (habilitados, sin invitados)")
def resumen(request: Request, fecha: Optional[dt.date] = None):
    db, s = _db(request), _schema(request)
    f = _resolver(db, s, fecha)
    hoy = {r["tenant"]: _kpi(r) for r in db.query(f"SELECT {KPI_COLS} FROM {s}vw_mfa_kpi WHERE snapshot_date = ?", (f,))}
    prev_f = db.query(f"SELECT MAX(snapshot_date) AS f FROM {s}vw_mfa_kpi WHERE snapshot_date < ?", (f,))[0]["f"]
    prev = {r["tenant"]: _kpi(r) for r in db.query(
        f"SELECT {KPI_COLS} FROM {s}vw_mfa_kpi WHERE snapshot_date = ?", (prev_f,))} if prev_f else {}
    met = db.query(f"SELECT tenant, metodos FROM {s}vw_mfa_detalle WHERE snapshot_date = ? AND en_alcance = 1", (f,))
    tenants = []
    for t, k in sorted(hoy.items(), key=lambda kv: kv[1]["tenant_nombre"] or kv[0]):
        p = prev.get(t)
        c = Counter(m for r in met if r["tenant"] == t for m in (r["metodos"] or "").split(",") if m)
        k["delta_pct"] = round(k["compliance_pct"] - p["compliance_pct"], 2) if p and p["compliance_pct"] is not None \
            and k["compliance_pct"] is not None else None
        k["metodos"] = [{"metodo": m, "usuarios": n} for m, n in c.most_common()]
        k["meta_pct"] = META
        k["brecha_a_meta"] = max(0, -(-int(k["en_alcance"] * META) // 100) - k["cumplen"])
        tenants.append(k)
    return {"fecha": f, "es_ultimo": f == _fechas(db, s)[0], "meta_pct": META, "tenants": tenants, "corrida": _corrida(request)}


FILTROS = Literal["sin_mfa", "cumplen", "alcance", "admins_sin_mfa", "registrado_sin_fuerte", "sin_datos",
                  "invitados", "deshabilitados", "solo_nube", "solo_nube_sin_mfa", "metodo", "sin_mfa_causa", "solo_nube_causa",
                  "buzones_no_personales", "deshabilitados_con_licencia", "clase", "clase_admins_sin_mfa"]


@router.get("/usuarios", summary="Usuarios detras de cada numero (drill-down)")
def usuarios(request: Request, tenant: str = Query(..., max_length=40), filtro: FILTROS = "sin_mfa",
             valor: str = Query("", max_length=60), fecha: Optional[dt.date] = None):
    db, s = _db(request), _schema(request)
    f = _resolver(db, s, fecha)
    rows = db.query(f"SELECT {DET_COLS} FROM {s}vw_mfa_detalle WHERE snapshot_date = ? AND tenant = ?", (f, tenant))
    if not rows and not db.query(f"SELECT 1 AS x FROM {s}vw_mfa_kpi WHERE tenant = ?", (tenant,)):
        raise HTTPException(404, "Tenant desconocido")
    for r in rows:
        for k in BOOL_K:
            r[k] = bool(r[k])
    def nube(r):                       # persona activa solo en la nube; mismo criterio que vw_mfa_detalle.solo_nube_revisar
        return r["habilitado"] and r["tipo_usuario"] != "Guest" and r["alcance_ad"] == "solo_nube" and not r["buzon_no_personal"] \
            and r["excepcion_clasificacion"] is None

    def de_clase(r):                   # cuenta no personal; mismo criterio que las columnas cta_* de vw_mfa_kpi
        return r["habilitado"] and r["tipo_usuario"] != "Guest" and r["excepcion_clasificacion"] in CLASES

    def admin_de_clase_sin_mfa(r):
        return de_clase(r) and r["es_admin"] and not r["mfa_ok"]

    pred = {
        "clase": lambda r: de_clase(r) and r["excepcion_clasificacion"] == valor,
        "clase_admins_sin_mfa": admin_de_clase_sin_mfa,
        "sin_mfa": lambda r: r["en_alcance"] and not r["cumple"],
        "cumplen": lambda r: r["cumple"],
        "alcance": lambda r: r["en_alcance"],
        "admins_sin_mfa": lambda r: (r["en_alcance"] and r["es_admin"] and not r["cumple"]) or admin_de_clase_sin_mfa(r)
        or (nube(r) and r["es_admin"] and not r["mfa_ok"]),
        "registrado_sin_fuerte": lambda r: r["en_alcance"] and r["mfa_registrado"] and not r["mfa_capaz"],
        "sin_datos": lambda r: r["en_alcance"] and r["sin_datos_registro"],
        "invitados": lambda r: r["tipo_usuario"] == "Guest",
        "deshabilitados": lambda r: r["tipo_usuario"] != "Guest" and not r["habilitado"],
        "solo_nube": nube,
        "solo_nube_sin_mfa": lambda r: nube(r) and not r["mfa_ok"],
        "metodo": lambda r: r["en_alcance"] and valor in (r["metodos"] or "").split(","),
        "sin_mfa_causa": lambda r: r["en_alcance"] and r["causa_sin_mfa"] == valor,
        "solo_nube_causa": lambda r: nube(r) and r["causa_sin_mfa"] == valor,
        "buzones_no_personales": lambda r: r["habilitado"] and r["tipo_usuario"] != "Guest" and r["buzon_no_personal"],
        "deshabilitados_con_licencia": lambda r: not r["habilitado"] and r["con_licencia"],
    }[filtro]
    if filtro == "metodo" and not valor:
        raise HTTPException(422, "El filtro 'metodo' requiere 'valor'")
    if filtro == "clase" and valor not in CLASES:
        raise HTTPException(422, f"El filtro 'clase' requiere 'valor' en {', '.join(CLASES)}")
    if filtro.endswith("_causa") and valor not in CAUSAS:
        raise HTTPException(422, f"El filtro '{filtro}' requiere 'valor' en {', '.join(CAUSAS)}")
    out = [r for r in rows if pred(r)]
    out.sort(key=lambda r: (not r["es_admin"], r["cumple"], (r["nombre"] or r["upn"]).lower()))
    return out


@router.get("/tendencia", summary="Serie diaria del % de cumplimiento de un tenant")
def tendencia(request: Request, tenant: str = Query(..., max_length=40), dias: int = Query(90, ge=1, le=3650)):
    db, s = _db(request), _schema(request)
    desde = (dt.date.today() - dt.timedelta(days=dias)).isoformat()
    rows = db.query(f"SELECT snapshot_date, compliance_pct, en_alcance, cumplen FROM {s}vw_mfa_kpi "
                    "WHERE tenant = ? AND snapshot_date >= ? ORDER BY snapshot_date", (tenant, desde))
    return [{"snapshot_date": str(r["snapshot_date"])[:10], "periodo": str(r["snapshot_date"])[:10],
             "compliance_pct": None if r["compliance_pct"] is None else float(r["compliance_pct"]),
             "en_alcance": int(r["en_alcance"] or 0), "cumplen": int(r["cumplen"] or 0)} for r in rows]
