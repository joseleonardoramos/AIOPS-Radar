"""Pestana Riesgo: API sobre las vistas de detalle (reglas en app/riesgo.py) y el seguimiento de cada problema y caso (app/seguimiento.py).

Cada fuente (equipos, parches, mfa) tiene su historico y su ultimo dia, por empresa: en MFA es el tenant; en equipos y parches
sale del prefijo del nombre (riesgo.empresa_de_host). Asi una empresa que no publico hoy conserva sus casos. Una fuente sin vistas o sin datos sale null: nunca se muestra como "0 problemas".
"""
from __future__ import annotations

import datetime as dt
import threading
from bisect import bisect_right
from collections import Counter, defaultdict
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from . import mfa_routes, parches_routes, riesgo, seguimiento
from .db import DbError
from .gestion_routes import _admin, _escribir, _hoy

router = APIRouter(prefix="/api/riesgo", tags=["Riesgo"])
CODIGO = Literal[tuple(riesgo.PROBLEMAS)]
EMPRESA = Query(None, pattern="^(" + "|".join(riesgo.EMPRESAS) + ")$", description="Una empresa; sin valor, todas")
GRAVES = ("Crítico", "Alto")
_CARGANDO = threading.Lock()   # una sola lectura del historico a la vez: es lo que mas memoria pide


def _db(request: Request):
    """(db, esquema). riesgo_db: pruebas sobre SQLite, sin esquema."""
    db = getattr(request.app.state, "riesgo_db", None)
    if db is not None:
        return db, ""
    svc = request.app.state.svc
    return svc.repo.db, svc.repo.s


class Historico:
    """Casos de una fuente por particion (la empresa)."""

    def __init__(self):
        self.fechas = defaultdict(set)     # tenant -> dias con datos
        self.casos = defaultdict(set)      # (tenant, problema, caso) -> dias en ese problema
        self.alcance = defaultdict(set)    # (tenant, dia) -> {(familia, tenant, caso)}
        self.quien: dict = {}              # (tenant, caso) -> de quien es, segun el dia mas reciente
        self._claves: dict = {}            # la misma tupla en todos los dias: ahorra memoria

    def fila(self, tenant, dia: str, caso: str, problema: Optional[str], familias: tuple):
        self.fechas[tenant].add(dia)
        for f in familias:
            clave = (f, tenant, caso)
            self.alcance[tenant, dia].add(self._claves.setdefault(clave, clave))
        if problema:
            self.casos[tenant, problema, caso].add(dia)

    def dias(self, tenant) -> list[str]:
        return sorted(self.fechas[tenant])

    def mismos_dias(self):
        """Equipos y parches capturan a todas las empresas a la vez: cada dia de la fuente vale para todas desde su primero.
        Sin esto, una empresa cuyo ultimo equipo desaparece se quedaria parada en ese dia, con sus casos abiertos."""
        todos = set().union(*self.fechas.values())
        for tenant, dias in list(self.fechas.items()):
            primero = min(dias)
            self.fechas[tenant] = {d for d in todos if d >= primero}

    def solo(self, tenant) -> Optional["Historico"]:
        """La parte de una empresa; None si esa fuente no tiene datos suyos."""
        if tenant not in self.fechas:
            return None
        h = Historico()
        h.fechas[tenant] = self.fechas[tenant]
        h.casos.update({k: v for k, v in self.casos.items() if k[0] == tenant})
        h.alcance.update({k: v for k, v in self.alcance.items() if k[0] == tenant})
        h.quien = {k: v for k, v in self.quien.items() if k[0] == tenant}
        return h

    def en(self, tenant, dia: str) -> set:
        """{(problema, caso)} abiertos ese dia."""
        return {(p, c) for (t, p, c), d in self.casos.items() if t == tenant and dia in d}


def _version(request: Request, db, s: str) -> tuple:
    """Cambia cuando cambian los datos. La version del dashboard no incluye la carga de parches: se anade aqui."""
    svc = getattr(request.app.state, "svc", None)
    try:
        parches = str(db.query(f"SELECT ultima_carga FROM {s}vw_parches_estado")[0]["ultima_carga"])
    except (DbError, IndexError):
        parches = None
    return (svc.version().tag if svc is not None else None, parches)


# shortcut: guarda en memoria todo el historico (unos 280 MB con un ano de datos); antes de eso, filtrar en SQL
def _fuentes(request: Request) -> dict[str, Optional[Historico]]:
    db, s = _db(request)
    with _CARGANDO:
        version = _version(request, db, s)
        guardado = getattr(request.app.state, "riesgo_cache", None)
        if guardado and guardado[0] == version:
            return guardado[1]
        fuentes, fallo = _cargar(db, s)
        if not fallo:                       # un error pasajero no se queda guardado como "sin datos"
            request.app.state.riesgo_cache = (version, fuentes)
        return fuentes


def _de(fuentes: dict, empresa: Optional[str]) -> dict[str, Optional[Historico]]:
    return fuentes if not empresa else {n: h and h.solo(empresa) for n, h in fuentes.items()}


def _cargar(db, s: str) -> tuple[dict[str, Optional[Historico]], bool]:
    fallos = []

    def fuente(fn) -> Optional[Historico]:
        h = Historico()
        try:
            fn(h)
        except DbError:
            fallos.append(fn)
            return None          # vistas sin desplegar o consulta fallida
        return h if h.fechas else None

    def equipos(h):
        for r in db.query(f"SELECT snapshot_date, host, tipo_equipo, en_ad, en_alcance, protegido_epdr, asignado_a, "
                          f"excepcion_clasificacion FROM {s}vw_compliance_detalle ORDER BY snapshot_date"):
            # un no gobernado excluido sale del alcance: no cuenta como resuelto
            familias = (() if not r["en_ad"] and r["excepcion_clasificacion"] else ("gobierno",)) \
                + (("epdr",) if r["en_alcance"] else ())
            emp = riesgo.empresa_de_host(r["host"])
            h.fila(emp, str(r["snapshot_date"])[:10], r["host"], riesgo.problema_equipo(r), familias)
            h.quien[emp, r["host"]] = r["asignado_a"]
        h.mismos_dias()

    def parches(h):
        est = parches_routes.COLS["con" if parches_routes.INCLUIR_NET else "sin"][2]   # nombres fijos, no del usuario
        for r in db.query(f"SELECT snapshot_date, host, resource_id, tipo_equipo, en_indicador, {est} AS estado "
                          f"FROM {s}vw_parches_detalle ORDER BY snapshot_date"):
            h.fila(riesgo.empresa_de_host(r["host"]), str(r["snapshot_date"])[:10], r["host"], riesgo.problema_parches(r, r["estado"]),
                   ("parches",) if r["en_indicador"] else ())
        h.mismos_dias()

    def mfa(h):
        # alcance_ad o tipo_buzon NULL = capturas anteriores a las reglas actuales: cifras infladas, no cuentan
        for r in db.query(f"SELECT snapshot_date, tenant, upn, nombre, departamento, tipo_usuario, habilitado, es_admin, "
                          f"en_alcance, cumple, mfa_ok, alcance_ad, buzon_no_personal, con_licencia, excepcion_clasificacion "
                          f"FROM {s}vw_mfa_detalle WHERE alcance_ad IS NOT NULL AND tipo_buzon IS NOT NULL ORDER BY snapshot_date"):
            admin_de_clase = (r["es_admin"] and r["excepcion_clasificacion"] in mfa_routes.CLASES and r["habilitado"]
                              and r["tipo_usuario"] != "Guest")            # sigue vigilado: registrarse es resolver
            dentro = r["en_alcance"] or riesgo.buzon_habilitado(r) or admin_de_clase
            # cualquier cuenta deshabilitada es "alcance" de licencias: quitarle la licencia cuenta como resuelto
            familias = (("mfa",) if dentro else ()) + (("licencia",) if not r["habilitado"] else ())
            h.fila(r["tenant"], str(r["snapshot_date"])[:10], r["upn"], riesgo.problema_mfa(r), familias)
            h.quien[r["tenant"], r["upn"]] = " · ".join(x for x in (r["nombre"], r["departamento"]) if x)

    out = {"equipos": fuente(equipos), "parches": fuente(parches), "mfa": fuente(mfa)}
    if out["equipos"] and out["parches"]:
        out["parches"].quien = out["equipos"].quien          # el dueno del equipo esta en compliance
    return out, bool(fallos)


def _abiertos(fuentes: dict) -> dict[str, list[dict]]:
    """problema -> casos abiertos en el ultimo dia de su fuente."""
    out = defaultdict(list)
    for h in filter(None, fuentes.values()):
        for tenant in list(h.fechas):
            dias = h.dias(tenant)
            for problema, caso in h.en(tenant, dias[-1]):
                out[problema].append({"caso": caso, "tenant": tenant, "de_quien": h.quien.get((tenant, caso)) or None,
                                      "desde": riesgo.desde(dias, h.casos[tenant, problema, caso])})
    return out


def _anotado(regs: dict, problema: str, filas: list[dict], hoy: dt.date) -> list[dict]:
    """Los casos de un problema con lo que les aplica: lo suyo manda sobre lo del problema."""
    del_problema = regs.get((problema, "", ""))
    out = []
    for c in filas:
        suya = seguimiento.propia(regs, problema, c)
        out.append({**c, "propio": suya is not None, "seguimiento": seguimiento.efectivo(suya or del_problema, hoy)})
    return out


def _serie(fuentes: dict, t: str) -> list[dict]:
    """Casos abiertos por dia del trimestre. Empieza cuando todas las fuentes tienen datos (antes habria un salto
    que no es real); un tenant que no publico un dia cuenta con su ultima captura."""
    a, b = riesgo.limites(t)
    partes = [(n, h, tenant, h.dias(tenant)) for n, h in fuentes.items() if h for tenant in list(h.fechas)]
    partes = [x for x in partes if x[3][0] <= b]
    if not partes:
        return []
    # una fuente empieza con su empresa mas antigua: una empresa que se suma tarde no recorta la serie de las demas
    primero = {n: min(x[3][0] for x in partes if x[0] == n) for n in {x[0] for x in partes}}
    ini = max(a, max(primero.values()))
    eje = sorted({d for _, _, _, dias in partes for d in dias if ini <= d <= b})
    total: Counter = Counter()
    for _, h, tenant, dias in partes:
        abiertos = Counter(d for (tn, _, _), suyos in h.casos.items() if tn == tenant for d in suyos)
        for d in eje:
            i = bisect_right(dias, d) - 1
            if i >= 0:                                    # antes de su primer dia esa empresa aun no existe
                total[d] += abiertos[dias[i]]
    return [{"fecha": d, "casos": total[d]} for d in eje]


def _linea(codigo: str, **extra) -> dict:
    p = riesgo.PROBLEMAS[codigo]
    return {"codigo": codigo, "problema": codigo, "titulo": p.titulo, "gravedad": p.gravedad, "accion": p.accion, **extra}


def _ordenar(lineas: list[dict]) -> list[dict]:
    orden = list(riesgo.PROBLEMAS)
    return sorted(lineas, key=lambda x: (("Crítico", "Alto", "Medio").index(x["gravedad"]), -x["casos"],
                                         orden.index(x["codigo"])))


def _legacy(db, s: str, fecha: Optional[str], empresa: Optional[str] = None) -> Optional[int]:
    """Equipos legacy de ese dia; None = sin dato (no es lo mismo que cero)."""
    if fecha is None:
        return None
    try:
        if empresa:
            filas = db.query(f"SELECT host FROM {s}vw_parches_detalle WHERE snapshot_date = ? AND ad_vigente = 1 AND es_legacy = 1",
                             (fecha,))
            return sum(riesgo.empresa_de_host(f["host"]) == empresa for f in filas)
        r = db.query(f"SELECT SUM(legacy) AS n FROM {s}vw_parches_kpi WHERE snapshot_date = ?", (fecha,))
    except DbError:
        return None
    return int(r[0]["n"] or 0)


@router.get("", summary="Problemas abiertos, por gravedad, con desde cuando y cuantos casos")
def resumen(request: Request, empresa: Optional[str] = EMPRESA, hoy: dt.date = Depends(_hoy)):
    db, s = _db(request)
    fuentes = _de(_fuentes(request), empresa)
    abiertos = _abiertos(fuentes)
    info = {}
    for nombre, h in fuentes.items():
        # la fecha es la mas vieja entre tenants: si uno se quedo atras, se ve
        info[nombre] = None if h is None else {"fecha": min(h.dias(t)[-1] for t in list(h.fechas)),
                                               "desde_datos": min(h.dias(t)[0] for t in list(h.fechas))}
    equipos = {c["caso"] for p, casos in abiertos.items() if riesgo.PROBLEMAS[p].familia not in ("mfa", "licencia") for c in casos}
    ultimo = max((d for h in filter(None, fuentes.values()) for dias in h.fechas.values() for d in dias), default=None)
    leido = seguimiento.leer(db, s)
    regs = leido or {}
    lineas = _ordenar([_linea(p, casos=len(c), desde=min(x["desde"] for x in c),
                              seguimiento=seguimiento.efectivo(regs.get((p, "", "")), hoy),
                              propios=sum(seguimiento.propia(regs, p, x) is not None for x in c)) for p, c in abiertos.items()])
    return {"seguimiento_disponible": leido is not None,
            "responsables": sorted({r["responsable"] for r in regs.values() if r["responsable"] and not r["quitado"]}),
            "fuentes": info, "equipos_distintos": len(equipos),
            "serie": _serie(fuentes, riesgo.trimestre(ultimo)) if ultimo else [],
            "legacy": _legacy(db, s, info["parches"] and info["parches"]["fecha"], empresa),
            "problemas": lineas}


@router.get("/casos", summary="Casos abiertos de un problema: equipo o usuario, de quien es y desde cuando")
def casos(request: Request, problema: CODIGO, empresa: Optional[str] = EMPRESA, hoy: dt.date = Depends(_hoy)):
    db, s = _db(request)
    filas = _abiertos(_de(_fuentes(request), empresa)).get(problema, [])
    filas = _anotado(seguimiento.leer(db, s) or {}, problema, filas, hoy)
    return sorted(filas, key=lambda c: (c["desde"], c["caso"], c["tenant"] or ""))


@router.post("/seguimiento", status_code=201, summary="Anota responsable, estado y fecha de un problema o de un caso (solo Admin)")
def anotar(request: Request, a: seguimiento.Anotacion, ctx=Depends(_admin), hoy: dt.date = Depends(_hoy)):
    db, s, quien = ctx
    seguimiento.validar(a, hoy)
    abiertos = _abiertos(_fuentes(request)).get(a.problema, [])
    racha = None
    if a.caso:
        racha = next((c["desde"] for c in abiertos if c["caso"] == a.caso and c["tenant"] == a.tenant), None)
        if racha is None:
            raise HTTPException(422, f"{a.caso} no está abierto en ese problema")
    else:
        a = a.model_copy(update={"tenant": ""})     # lo del problema vale para todas las empresas
        if not abiertos:
            raise HTTPException(422, "Ese problema no tiene casos abiertos")
    return {"id": _escribir(request, "seguimiento", lambda rid: seguimiento.crear(db, s, a, racha, quien, rid), quien)}


def _aceptados(regs: dict, abiertos: dict, hoy: dt.date) -> list[dict]:
    """Riesgos aceptados y sin vencer, sobre lo que hoy sigue abierto."""
    out = []
    for p, info in riesgo.PROBLEMAS.items():
        if not abiertos.get(p):
            continue
        filas = [(None, regs.get((p, "", "")))] + [(c["caso"], seguimiento.propia(regs, p, c)) for c in abiertos[p]]
        for caso, r in filas:
            v = seguimiento.efectivo(r, hoy)
            if v and v["estado"] == "Aceptado":
                out.append({"titulo": info.titulo, "caso": caso, "motivo": v["nota"], "fecha": v["fecha"]})
    return out


def _rango(rangos: dict, fuente: str) -> Optional[tuple]:
    """(primer dia, ultimo dia) de una fuente entre sus empresas."""
    r = [v for (n, _), v in rangos.items() if n == fuente]
    return (min(i for i, _ in r), max(f for _, f in r)) if r else None


def _pct(filas, empresa: str, base: str, ok: str) -> Optional[float]:
    """% de una empresa desde las filas del detalle: el mismo calculo que las vistas (cumplen / en alcance)."""
    suyas = [x for x in filas if riesgo.empresa_de_host(x["host"]) == empresa]
    n = sum(int(x[base] or 0) for x in suyas)
    return 100.0 * sum(int(x[ok] or 0) for x in suyas) / n if n else None


def _indicadores(request: Request, db, s: str, rangos: dict, empresa: Optional[str]) -> list[dict]:
    """Los mismos numeros que ensenan las pestanas, al primer y al ultimo dia del trimestre. Todas = las vistas de KPI;
    una empresa = el detalle filtrado por su prefijo (MFA ya viene por tenant)."""
    out = []
    if r := _rango(rangos, "equipos"):
        ini, fin = r
        if empresa:
            v = [_pct(db.query(f"SELECT host, en_alcance, cumple FROM {s}vw_compliance_detalle WHERE snapshot_date = ?", (d,)),
                      empresa, "en_alcance", "cumple") for d in (ini, fin)]
        else:
            v = [db.query(f"SELECT compliance_pct FROM {s}vw_compliance_kpi WHERE snapshot_date = ?", (d,))[0]["compliance_pct"]
                 for d in (ini, fin)]
        ajustes = getattr(request.app.state, "settings", None)
        out.append({"nombre": "Equipos (compliance)", "desde": ini, "hasta": fin, "inicio": v[0], "fin": v[1],
                    "meta": getattr(ajustes, "meta_compliance", 98.0)})
    if r := _rango(rangos, "parches"):
        col = parches_routes.COLS["con" if parches_routes.INCLUIR_NET else "sin"][1]
        ok = "cumple_con_net" if parches_routes.INCLUIR_NET else "cumple"           # nombres fijos, no del usuario
        ini, fin = r
        if empresa:
            v = []
            for d in (ini, fin):
                filas = [x for x in db.query(f"SELECT host, tipo_equipo, en_indicador, {ok} AS cumple FROM {s}vw_parches_detalle "
                                             "WHERE snapshot_date = ?", (d,)) if riesgo.empresa_de_host(x["host"]) == empresa]
                v.append({t: _pct([x for x in filas if x["tipo_equipo"] == t], empresa, "en_indicador", "cumple")
                          for t in {x["tipo_equipo"] for x in filas if int(x["en_indicador"] or 0)}})
        else:
            # por tipo, como la pestana: servidores y equipos tienen metas distintas
            v = [{r["tipo_equipo"]: r[col] for r in db.query(
                  f"SELECT tipo_equipo, {col} FROM {s}vw_parches_kpi WHERE snapshot_date = ? AND en_indicador > 0", (d,))}
                 for d in (ini, fin)]
        for tipo in sorted(v[1]):
            out.append({"nombre": f"Parches · {tipo}", "desde": ini, "hasta": fin, "inicio": v[0].get(tipo), "fin": v[1][tipo],
                        "meta": parches_routes.META.get(tipo, parches_routes.META_ENDPOINT)})
    for (fuente, tenant), dias in sorted((k, v) for k, v in rangos.items() if k[0] == "mfa"):
        r = [db.query(f"SELECT tenant_nombre, compliance_pct FROM {s}vw_mfa_kpi WHERE tenant = ? AND snapshot_date = ?",
                      (tenant, d))[0] for d in dias]
        out.append({"nombre": f"MFA · {r[1]['tenant_nombre'] or tenant}", "desde": dias[0], "hasta": dias[1],
                    "inicio": r[0]["compliance_pct"], "fin": r[1]["compliance_pct"], "meta": mfa_routes.META})
    for i in out:
        i["inicio"], i["fin"] = (None if x is None else round(float(x), 2) for x in (i["inicio"], i["fin"]))
    return out


@router.get("/trimestre", summary="Resumen de un trimestre: inicio frente a fin")
def trimestre(request: Request, t: Optional[str] = Query(None, pattern=r"^\d{4}-T[1-4]$"), empresa: Optional[str] = EMPRESA,
              hoy: dt.date = Depends(_hoy)):
    db, s = _db(request)
    fuentes = _de(_fuentes(request), empresa)
    disponibles = sorted({riesgo.trimestre(d) for h in filter(None, fuentes.values()) for dias in h.fechas.values() for d in dias})
    if t and t not in disponibles:
        raise HTTPException(404, f"No hay datos del trimestre {t}")
    t = t or (disponibles[-1] if disponibles else None)
    rangos = {}                                       # (fuente, tenant) -> (primer dia, ultimo dia) dentro del trimestre
    if t:
        a, b = riesgo.limites(t)
        for nombre, h in fuentes.items():
            for tenant in list(h.fechas) if h else []:
                dias = [d for d in h.dias(tenant) if a <= d <= b]
                if dias:
                    rangos[nombre, tenant] = (dias[0], dias[-1])
    resueltos, salidos, nuevos, graves, abiertos = Counter(), Counter(), Counter(), Counter(), Counter()
    for (nombre, tenant), (ini, fin) in rangos.items():
        h = fuentes[nombre]
        al_fin = h.en(tenant, fin)
        abiertos.update(riesgo.PROBLEMAS[p].gravedad for p, _ in al_fin)
        graves.update(p for p, _ in al_fin if riesgo.PROBLEMAS[p].gravedad in GRAVES)
        if ini == fin:
            continue                                  # un solo dia: no hay con que comparar
        # por (familia, caso): pasar de atrasado a muy atrasado no es resolver ni estrenar un problema
        antes = {(riesgo.PROBLEMAS[p].familia, tenant, c): p for p, c in h.en(tenant, ini)}
        despues = {(riesgo.PROBLEMAS[p].familia, tenant, c): p for p, c in al_fin}
        r, sa, n = riesgo.comparar(set(antes), set(despues), h.alcance[tenant, fin])
        resueltos.update(antes[k] for k in r)
        salidos.update(antes[k] for k in sa)
        nuevos.update(despues[k] for k in n)

    def bloque(c: Counter) -> list[dict]:
        return _ordenar([_linea(p, casos=n) for p, n in c.items()])

    return {"t": t, "disponibles": disponibles, "fuentes": {n: h is not None for n, h in fuentes.items()}, "comparable": any(i < f for i, f in rangos.values()),
            "inicio": min((i for i, _ in rangos.values()), default=None),
            "fin": max((f for _, f in rangos.values()), default=None),
            "serie": _serie(fuentes, t) if t else [], "indicadores": _indicadores(request, db, s, rangos, empresa), "abiertos": dict(abiertos), "graves": bloque(graves), "resueltos": bloque(resueltos),
            "salidos": bloque(salidos), "nuevos": bloque(nuevos),
            "legacy": _legacy(db, s, (_rango(rangos, "parches") or (None, None))[1], empresa),
            "aceptados": _aceptados(seguimiento.leer(db, s) or {}, _abiertos(fuentes), hoy)}
