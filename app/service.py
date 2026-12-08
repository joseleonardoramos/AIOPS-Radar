"""Reglas de negocio del dashboard. Sin SQL (repo.py) y sin HTTP (routes.py).

Por cada fecha se leen UNA vez las ~350 filas de vw_compliance_detalle, se cachean por version del snapshot y de ahi salen las listas
(cola, equipos, higiene...). KPI y cortes salen de las vistas SQL (la regla de negocio vive en SQL) y se contrastan contra el detalle.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import threading
import time
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo

from .config import Settings
from .repo import CONTRATO, Repo

RANGOS_ORDEN = ["Nunca ha cumplido", "Mas de 30 dias", "8 a 30 dias", "Menos de 7 dias"]
PRIORIDAD = {1: "CRITICO", 2: "ALTO", 3: "ALTO", 4: "MEDIO"}
FILTROS_EQUIPOS = {"incumplen", "sin_epdr", "sin_parches", "motivo", "antiguedad", "alcance", "cumplen", "fuente", "grupo", "combo"}
FILTROS_CON_VALOR = {"motivo", "antiguedad", "fuente", "grupo", "combo"}
FUENTES = {"ad", "patch", "epdr"}
GRUPOS = {"ad_sin_patch", "ad_sin_epdr", "fuera_gobierno", "patch_sin_agente", "tres_fuentes"}
RECURSOS_CSV = {"cola", "higiene", "no-gobernados", "reincidentes"}


class NotFound(Exception):
    pass


class BadRequest(Exception):
    pass


def parse_date(v: Any) -> Optional[dt.date]:
    if v is None or v == "":
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    return dt.date.fromisoformat(str(v)[:10])


def iso(v: Any) -> Optional[str]:
    d = parse_date(v)
    return d.isoformat() if d else None


def _b(v: Any) -> bool:
    return bool(v) if v is not None else False


def _f(v: Any, nd: int = 2) -> Optional[float]:
    return None if v is None else round(float(v), nd)


def ou_raiz(ad_ou: Optional[str]) -> str:
    s = ad_ou or ""
    return s.split("/", 1)[0] if "/" in s else (s or "Sin OU")


def tipo_norm(t: Optional[str]) -> str:
    return "Sin clasificar" if t is None else t


def combinacion(r: dict) -> str:
    ad, pmp, ep = r["en_ad"], r["en_pmp"], r["en_epdr"]
    if ad and pmp and ep:
        return "AD + Patch + EPDR"
    if ad and pmp:
        return "AD + Patch (falta EPDR)"
    if ad and ep:
        return "AD + EPDR (falta Patch)"
    if ad:
        return "Solo AD"
    if pmp and ep:
        return "Patch + EPDR (falta AD)"
    return "Solo Patch Manager" if pmp else ("Solo EPDR" if ep else "Sin fuente")


def rango_de(dias: int) -> str:
    return "Mas de 30 dias" if dias > 30 else "8 a 30 dias" if dias > 7 else "Menos de 7 dias"


def _sort_equipos(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda r: (r["severidad"], -(r["dias_incumpliendo"] or 0), r["host"] or ""))


class TTLCache:
    """LRU con 'single-flight': 20 peticiones iguales a la vez producen 1 sola consulta a la BD."""

    def __init__(self, max_entries: int = 256):
        self.max = max_entries
        self._d: "OrderedDict[Any, Any]" = OrderedDict()
        self._lock = threading.Lock()
        self._klocks: dict[Any, threading.Lock] = {}
        self.hits = self.misses = 0

    def clear(self) -> None:
        with self._lock:
            self._d.clear()

    def get_or_compute(self, key: Any, fn: Callable[[], Any]) -> Any:
        with self._lock:
            if key in self._d:
                self._d.move_to_end(key)
                self.hits += 1
                return self._d[key]
            klock = self._klocks.setdefault(key, threading.Lock())
        with klock:
            with self._lock:
                if key in self._d:
                    self._d.move_to_end(key)
                    self.hits += 1
                    return self._d[key]
            value = fn()
            with self._lock:
                self.misses += 1
                self._d[key] = value
                self._d.move_to_end(key)
                while len(self._d) > self.max:
                    self._d.popitem(last=False)
                self._klocks.pop(key, None)
            return value

    def __len__(self) -> int:
        return len(self._d)


@dataclass(frozen=True)
class Version:
    ultimo: Optional[str]
    filas: int
    dias: int
    excepciones: Optional[str] = None     # huella de vw_excepcion: una excepcion nueva cambia los KPI del dia
    carga: Optional[str] = None           # MAX(cargado_en): una segunda carga del mismo dia cambia la version
    mfa: Optional[str] = None             # ultima carga MFA: se repite por tenant sin tocar compliance (P2-16)

    @property
    def tag(self) -> str:
        return f"{self.ultimo}:{self.filas}:{self.carga}:{self.excepciones}:{self.mfa}"


class Compliance:
    def __init__(self, repo: Repo, settings: Settings, now: Callable[[], dt.datetime] | None = None):
        self.repo, self.cfg = repo, settings
        self._tz = ZoneInfo(settings.tz)
        self._now = now or (lambda: dt.datetime.now(self._tz))
        self.cache = TTLCache(settings.cache_entries)
        self._ver: Optional[Version] = None
        self._ver_at = 0.0
        self._ver_lock = threading.Lock()
        self._clock = time.monotonic

    # ---------------------------------------------------------------- version / frescura
    def version(self, force: bool = False) -> Version:
        with self._ver_lock:
            now = self._clock()
            if force or self._ver is None or now - self._ver_at > self.cfg.version_ttl:
                row = self.repo.estado() or {}
                v = Version(iso(row.get("ultimo")), int(row.get("filas_totales") or 0), int(row.get("dias_historico") or 0),
                            self.repo.huella_excepciones(), str(row.get("ultima_carga") or "") or None, self.repo.huella_mfa())
                if self._ver is not None and v.tag != self._ver.tag:
                    self.cache.clear()                      # llego un snapshot nuevo (o se recargo el dia)
                self._ver, self._ver_at = v, now
            return self._ver

    def _c(self, name: str, *args: Any, fn: Callable[[], Any]) -> Any:
        return self.cache.get_or_compute((self.version().tag, name) + args, fn)

    def hoy(self) -> dt.date:
        return self._now().date()

    def pipeline(self) -> Optional[dict]:
        """Resultado de la ultima corrida del pipeline (lo deja main.py en ./salida/ultima_corrida.json)."""
        try:
            with open(os.path.join(self.cfg.pipeline_salida, "ultima_corrida.json"), encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            return None
        return {k: d.get(k) for k in ("estado", "mensaje", "inicio", "fin", "snapshot_date", "filas_cargadas", "motivos",
                                       "errores_extraccion", "conteos_crudos")}

    def salud(self) -> dict:
        v = self.version(force=True)
        hoy = self.hoy()
        base = {"modo_demo": self.cfg.modo_demo, "servidor_sql": self.cfg.servidor_publico,
                "consultado": self._now().isoformat(timespec="seconds"), "pipeline": self.pipeline(), "version_datos": v.tag}
        if not v.ultimo:
            return {**base, "ultimo_snapshot": None, "fresco": False, "mensaje": "Sin datos. El pipeline no ha corrido.",
                    "dias_historico": 0, "filas_totales": 0}
        edad = (hoy - parse_date(v.ultimo)).days
        fresco = edad <= self.cfg.frescura_dias_max
        if self.cfg.modo_demo:
            mensaje = "MODO DEMO - datos de ejemplo, no proceden de SQL Server"
        elif edad <= 0:
            mensaje = "Datos al dia"
        elif fresco:
            mensaje = "Ultimo snapshot de ayer" if edad == 1 else f"Ultimo snapshot de hace {edad} dias"
        else:
            mensaje = f"Datos desactualizados: ultimo snapshot {v.ultimo}"
        return {**base, "ultimo_snapshot": v.ultimo, "fresco": fresco, "mensaje": mensaje, "dias_historico": v.dias,
                "filas_totales": v.filas}

    # ---------------------------------------------------------------------- fechas
    def serie(self) -> list[dict]:
        def load() -> list[dict]:
            return [{"snapshot_date": iso(r["snapshot_date"]), "equipos_en_alcance": int(r["equipos_en_alcance"] or 0),
                     "cumplen": int(r["cumplen"] or 0), "incumplen": int(r["incumplen"] or 0),
                     "compliance_pct": _f(r["compliance_pct"]), "proteccion_pct": _f(r["proteccion_pct"]),
                     "parches_pct": _f(r["parches_pct"]), "no_gobernados": int(r["no_gobernados"] or 0),
                     "fuera_de_alcance": int(r["fuera_de_alcance"] or 0), "total_inventario": int(r["total_inventario"] or 0)}
                    for r in self.repo.kpi_serie()]
        return self._c("serie", fn=load)

    def ultima_fecha(self) -> Optional[str]:
        v = self.version().ultimo
        if v:
            return v
        s = self.serie()
        return s[-1]["snapshot_date"] if s else None

    def resolver(self, fecha: Optional[dt.date | str]) -> str:
        last = self.ultima_fecha()
        if last is None:
            raise NotFound("Sin datos: el pipeline todavia no ha cargado ningun snapshot")
        if fecha is None or fecha == "":
            return last
        f = iso(fecha)
        if f != last and f not in {r["snapshot_date"] for r in self.serie()}:
            raise NotFound(f"No hay snapshot para {f}")
        return f

    def fechas(self, limite: int = 400) -> list[dict]:
        serie = self.serie()
        last = serie[-1]["snapshot_date"] if serie else None
        return [{"snapshot_date": r["snapshot_date"], "compliance_pct": r["compliance_pct"], "es_ultimo": r["snapshot_date"] == last}
                for r in reversed(serie)][:limite]

    # --------------------------------------------------------------------- detalle
    def detalle(self, fecha: str) -> list[dict]:
        def load() -> list[dict]:
            return [{"host": r["host"], "tipo_equipo": r["tipo_equipo"], "ad_ou": r["ad_ou"], "asignado_a": r["asignado_a"] or None,
                     "ad_so": r["ad_so"], "estado": r["estado"], "accion": r["accion"], "en_alcance": _b(r["en_alcance"]),
                     "protegido_epdr": _b(r["protegido_epdr"]), "gestionado_parches": _b(r["gestionado_parches"]),
                     "cumple": _b(r["cumple"]), "cumple_minimo": _b(r["cumple_minimo"]),
                     "motivo_incumplimiento": r["motivo_incumplimiento"],
                     "severidad": int(r["severidad"]) if r["severidad"] is not None else 9, "en_ad": _b(r["en_ad"]),
                     "en_pmp": _b(r["en_pmp"]), "en_epdr": _b(r["en_epdr"]), "ad_vigente": _b(r["ad_vigente"]),
                     "pmp_instalado": _b(r["pmp_instalado"]), "ad_dias_sin_logon": r["ad_dias_sin_logon"],
                     "pmp_dias_sin_contacto": r["pmp_dias_sin_contacto"], "epdr_dias_sin_ver": r["epdr_dias_sin_ver"]}
                    for r in self.repo.detalle(fecha)]
        return self._c("detalle", fecha, fn=load)

    def _ultimo_ok(self, fecha: str) -> dict:
        return self._c("ultimo_ok", fecha, fn=lambda: {r["host"]: parse_date(r["ultimo_ok"]) for r in self.repo.ultimo_cumplimiento(fecha)})

    def _primera_fecha(self) -> dt.date:
        s = self.serie()
        return parse_date(s[0]["snapshot_date"]) if s else dt.date.today()

    def filas(self, fecha: str) -> list[dict]:
        """Detalle + antiguedad (misma formula que vw_compliance_antiguedad, pero para CUALQUIER fecha)."""
        def load() -> list[dict]:
            ok, f, minimo, out = self._ultimo_ok(fecha), parse_date(fecha), self._primera_fecha(), []
            for r in self.detalle(fecha):
                row = dict(r)
                row["prioridad"] = PRIORIDAD.get(r["severidad"], "BAJO")
                row["dias_incumpliendo"] = row["rango_antiguedad"] = None
                if r["en_alcance"] and not r["cumple"]:
                    last_ok = ok.get(r["host"])
                    if last_ok is None:
                        row["dias_incumpliendo"], row["rango_antiguedad"] = (f - minimo).days, "Nunca ha cumplido"
                    else:
                        row["dias_incumpliendo"] = (f - last_ok).days
                        row["rango_antiguedad"] = rango_de(row["dias_incumpliendo"])
                out.append(row)
            return out
        return self._c("filas", fecha, fn=load)

    # ------------------------------------------------------------------------- KPI
    def kpi(self, fecha: str) -> dict:
        serie = self.serie()
        idx = next((i for i, r in enumerate(serie) if r["snapshot_date"] == fecha), None)
        if idx is None:
            raise NotFound(f"No hay KPI para {fecha}")
        k, prev = dict(serie[idx]), (serie[idx - 1] if idx > 0 else None)

        def delta(key: str) -> Optional[float]:
            return None if prev is None or k[key] is None or prev[key] is None else round(k[key] - prev[key], 2)

        alcance, det, meta = k["equipos_en_alcance"], self.detalle(fecha), self.cfg.meta_compliance
        con_epdr = sum(1 for r in det if r["en_alcance"] and r["protegido_epdr"])
        con_parches = sum(1 for r in det if r["en_alcance"] and r["gestionado_parches"])
        k.update({"delta_compliance": delta("compliance_pct"), "delta_proteccion": delta("proteccion_pct"),
                  "delta_parches": delta("parches_pct"), "meta_pct": meta,
                  "brecha_a_meta": max(0, round(alcance * meta / 100 - k["cumplen"])), "con_epdr": con_epdr,
                  "con_parches": con_parches, "sin_epdr": alcance - con_epdr, "sin_parches": alcance - con_parches})
        return k

    def _corte(self, nombre: str, fecha: str, leer: Callable[[], list[dict]], campo: str) -> list[dict]:
        def load() -> list[dict]:
            rows = [{campo: r[campo], "en_alcance": int(r["en_alcance"] or 0), "cumplen": int(r["cumplen"] or 0),
                     "incumplen": int(r["incumplen"] or 0), "compliance_pct": _f(r["compliance_pct"], 1)}
                    for r in leer() if int(r["en_alcance"] or 0) > 0]     # sin equipos en alcance no hay indicador
            return sorted(rows, key=lambda r: (-r["en_alcance"], r[campo] or ""))
        return self._c(nombre, fecha, fn=load)

    def por_tipo(self, fecha: str) -> list[dict]:
        return self._corte("por_tipo", fecha, lambda: self.repo.por_tipo(fecha), "tipo_equipo")

    def por_ou(self, fecha: str) -> list[dict]:
        return self._corte("por_ou", fecha, lambda: self.repo.por_ou(fecha), "ou_raiz")

    def motivos(self, fecha: str) -> list[dict]:
        def load() -> list[dict]:
            rows = [{"motivo_incumplimiento": r["motivo_incumplimiento"], "severidad": int(r["severidad"] or 9),
                     "equipos": int(r["equipos"] or 0), "pct_del_total": _f(r["pct_del_total"], 1)} for r in self.repo.motivos(fecha)]
            return sorted(rows, key=lambda r: (-r["equipos"], r["severidad"]))
        return self._c("motivos", fecha, fn=load)

    def antiguedad(self, fecha: str) -> list[dict]:
        cont: dict[str, int] = defaultdict(int)
        for r in self.filas(fecha):
            if r["rango_antiguedad"]:
                cont[r["rango_antiguedad"]] += 1
        return [{"rango_antiguedad": k, "equipos": cont[k]} for k in RANGOS_ORDEN if cont.get(k)]

    # ------------------------------------------------------------------ tendencias
    def tendencia_rango(self, gran: str = "dia", desde: Optional[dt.date] = None, hasta: Optional[dt.date] = None) -> list[dict]:
        serie = [r for r in self.serie() if (desde is None or r["snapshot_date"] >= desde.isoformat())
                 and (hasta is None or r["snapshot_date"] <= hasta.isoformat())]
        if gran == "dia":
            return [{**r, "periodo": r["snapshot_date"]} for r in serie]
        grupos: "OrderedDict[str, list[dict]]" = OrderedDict()
        for r in serie:
            d = parse_date(r["snapshot_date"])
            key = d.replace(day=1).isoformat() if gran == "mes" else (d - dt.timedelta(days=d.weekday())).isoformat()
            grupos.setdefault(key, []).append(r)
        out = []
        for key, rows in grupos.items():
            vals = [r["compliance_pct"] for r in rows if r["compliance_pct"] is not None]
            if not vals:
                continue
            avg = lambda c: (round(sum(x) / len(x), 2) if (x := [r[c] for r in rows if r[c] is not None]) else None)  # noqa: E731
            out.append({"periodo": key, "compliance_pct": round(sum(vals) / len(vals), 2), "compliance_min": min(vals),
                        "compliance_max": max(vals), "proteccion_pct": avg("proteccion_pct"), "parches_pct": avg("parches_pct"),
                        "equipos_en_alcance": rows[-1]["equipos_en_alcance"], "dias": len(rows)})
        return out

    def tendencia_dias(self, dias: int) -> list[dict]:
        serie = self.serie()
        if not serie:
            return []
        corte = parse_date(serie[-1]["snapshot_date"]) - dt.timedelta(days=dias)
        return [{**r, "periodo": r["snapshot_date"]} for r in serie if parse_date(r["snapshot_date"]) >= corte]

    # --------------------------------------------------------------------- listas
    @staticmethod
    def _fila_equipo(r: dict) -> dict:
        keys = ("host", "tipo_equipo", "asignado_a", "ad_ou", "estado", "accion", "cumple", "protegido_epdr", "gestionado_parches",
                "motivo_incumplimiento", "severidad", "prioridad", "dias_incumpliendo", "rango_antiguedad", "en_alcance",
                "en_ad", "en_pmp", "en_epdr")
        return {k: r[k] for k in keys}

    def cola(self, fecha: str, prioridad: str = "", tipo: str = "", ou: str = "", q: str = "", limite: int = 5000) -> list[dict]:
        rows = [r for r in self.filas(fecha) if r["en_alcance"] and not r["cumple"]]
        if prioridad:
            rows = [r for r in rows if r["prioridad"] == prioridad.upper()]
        if tipo:
            rows = [r for r in rows if tipo_norm(r["tipo_equipo"]) == tipo]
        if ou:
            rows = [r for r in rows if ou.lower() in (r["ad_ou"] or "").lower()]
        if q:
            rows = [r for r in rows if q.lower() in f"{r['host']} {r['asignado_a'] or ''} {r['ad_ou'] or ''}".lower()]
        return [self._fila_equipo(r) for r in _sort_equipos(rows)[:limite]]

    def equipos(self, fecha: str, filtro: str, valor: str = "", tipo: str = "", ou: str = "", limite: int = 5000) -> list[dict]:
        if filtro not in FILTROS_EQUIPOS:
            raise BadRequest(f"filtro invalido: {filtro}")
        if filtro in FILTROS_CON_VALOR and not valor:
            raise BadRequest(f"el filtro '{filtro}' requiere 'valor'")
        rows = self.filas(fecha)
        if filtro == "incumplen":
            sel = [r for r in rows if r["en_alcance"] and not r["cumple"]]
        elif filtro == "sin_epdr":
            sel = [r for r in rows if r["en_alcance"] and not r["protegido_epdr"]]
        elif filtro == "sin_parches":
            sel = [r for r in rows if r["en_alcance"] and not r["gestionado_parches"]]
        elif filtro == "motivo":
            sel = [r for r in rows if r["en_alcance"] and not r["cumple"] and r["motivo_incumplimiento"] == valor]
        elif filtro == "antiguedad":
            sel = [r for r in rows if r["rango_antiguedad"] == valor]
        elif filtro == "alcance":
            sel = [r for r in rows if r["en_alcance"]]
        elif filtro == "cumplen":
            sel = [r for r in rows if r["en_alcance"] and r["cumple"]]
        elif filtro == "fuente":
            if valor not in FUENTES:
                raise BadRequest("fuente invalida")
            campo = {"ad": "en_ad", "patch": "en_pmp", "epdr": "en_epdr"}[valor]
            sel = [r for r in rows if r[campo]]
        elif filtro == "grupo":
            if valor not in GRUPOS:
                raise BadRequest("grupo invalido")
            pred = {"ad_sin_patch": lambda r: r["en_ad"] and not r["en_pmp"], "ad_sin_epdr": lambda r: r["en_ad"] and not r["en_epdr"],
                    "fuera_gobierno": lambda r: not r["en_ad"], "patch_sin_agente": lambda r: r["en_pmp"] and not r["pmp_instalado"],
                    "tres_fuentes": lambda r: r["en_ad"] and r["en_pmp"] and r["en_epdr"]}[valor]
            sel = [r for r in rows if pred(r)]
        else:
            sel = [r for r in rows if combinacion(r) == valor]
        if tipo:
            sel = [r for r in sel if tipo_norm(r["tipo_equipo"]) == tipo]
        if ou:
            sel = [r for r in sel if ou_raiz(r["ad_ou"]) == ou]
        return [self._fila_equipo(r) for r in _sort_equipos(sel)[:limite]]

    def diferencias(self, fecha: str) -> dict:
        det = self.detalle(fecha)
        n = lambda pred: sum(1 for r in det if pred(r))  # noqa: E731
        py = {"snapshot_date": fecha, "total_hosts_unicos": len(det), "en_ad": n(lambda r: r["en_ad"]),
              "en_patch_manager": n(lambda r: r["en_pmp"]), "en_epdr": n(lambda r: r["en_epdr"]),
              "en_las_tres": n(lambda r: r["en_ad"] and r["en_pmp"] and r["en_epdr"]),
              "ad_sin_patch": n(lambda r: r["en_ad"] and not r["en_pmp"]), "ad_sin_epdr": n(lambda r: r["en_ad"] and not r["en_epdr"]),
              "patch_sin_ad": n(lambda r: not r["en_ad"] and r["en_pmp"]), "epdr_sin_ad": n(lambda r: not r["en_ad"] and r["en_epdr"]),
              "patch_sin_agente_real": n(lambda r: r["en_pmp"] and not r["pmp_instalado"])}
        view = self._c("dif_vista", fecha, fn=lambda: self.repo.diferencias(fecha))
        resumen = dict(py)
        for k in py:
            if view and k != "snapshot_date" and view.get(k) is not None:
                resumen[k] = int(view[k])
        resumen["fuera_de_gobierno"] = n(lambda r: not r["en_ad"])          # UNION: un equipo en ambas consolas cuenta una vez
        cont: dict[str, int] = defaultdict(int)
        for r in det:
            cont[combinacion(r)] += 1
        return {"resumen": resumen, "combinaciones": [{"combinacion": k, "equipos": v} for k, v in sorted(cont.items(), key=lambda kv: -kv[1])]}

    def no_gobernados(self, fecha: str) -> list[dict]:
        rows = [{"host": r["host"], "tipo_equipo": r["tipo_equipo"], "en_pmp": int(r["en_pmp"]), "en_epdr": int(r["en_epdr"]),
                 "epdr_dias_sin_ver": r["epdr_dias_sin_ver"], "pmp_dias_sin_contacto": r["pmp_dias_sin_contacto"],
                 "riesgo": "Existe con agente(s) pero no esta en Active Directory"} for r in self.detalle(fecha) if not r["en_ad"]]
        return sorted(rows, key=lambda r: r["host"] or "")

    def higiene(self, fecha: str, limite: int = 2000) -> list[dict]:
        out = []
        for r in self.detalle(fecha):
            if not (r["en_ad"] and not r["ad_vigente"]):
                continue
            d = r["ad_dias_sin_logon"]
            motivo = ("Sin logon registrado" if d is None else "Sin logon mas de un ano" if d > 365 else
                      "Sin logon mas de 90 dias" if d > 90 else "Cuenta no vigente en AD")
            out.append({"host": r["host"], "tipo_equipo": r["tipo_equipo"], "ad_ou": r["ad_ou"], "ad_so": r["ad_so"],
                        "ad_descripcion": r["asignado_a"], "ad_dias_sin_logon": d, "en_pmp": int(r["en_pmp"]),
                        "en_epdr": int(r["en_epdr"]), "motivo": motivo})
        out.sort(key=lambda r: (-(r["ad_dias_sin_logon"] if r["ad_dias_sin_logon"] is not None else -1), r["host"] or ""))
        return out[:limite]

    def reincidentes(self, limite: int = 60, minimo_dias: int = 3) -> list[dict]:
        base = self._c("reincidencia", fn=self.repo.reincidencia)
        ultimo = self.ultima_fecha()
        attrs = {r["host"]: r for r in (self.detalle(ultimo) if ultimo else [])}
        out = []
        for r in base:
            dias_inc, total = int(r["dias_incumpliendo"] or 0), int(r["dias_en_historico"] or 0)
            if dias_inc < minimo_dias or total == 0:
                continue
            a = attrs.get(r["host"], {})
            out.append({"host": r["host"], "tipo_equipo": a.get("tipo_equipo"), "asignado_a": a.get("asignado_a"),
                        "dias_incumpliendo": dias_inc, "dias_en_historico": total,
                        "pct_cumplimiento": round(100.0 * (total - dias_inc) / total, 1), "ultimo_dia_ok": iso(r["ultimo_dia_ok"])})
        out.sort(key=lambda r: (-r["dias_incumpliendo"], r["host"] or ""))
        return out[:limite]

    def trayectoria(self, host: str, solo_cambios: bool = False) -> list[dict]:
        rows = self._c("tray", host.lower(), fn=lambda: self.repo.trayectoria(host))
        out, prev = [], None
        for r in reversed(rows):
            cambio = prev is not None and r["estado"] != prev
            prev = r["estado"]
            out.append({"snapshot_date": iso(r["snapshot_date"]), "tipo_equipo": r["tipo_equipo"], "asignado_a": r["asignado_a"] or None,
                        "ad_ou": r["ad_ou"], "estado": r["estado"], "cumple": _b(r["cumple"]), "protegido_epdr": _b(r["protegido_epdr"]),
                        "gestionado_parches": _b(r["gestionado_parches"]), "motivo_incumplimiento": r["motivo_incumplimiento"],
                        "pmp_dias_sin_contacto": r["pmp_dias_sin_contacto"], "cambio_estado": cambio})
        out.reverse()
        return [r for r in out if r["cambio_estado"]] if solo_cambios else out

    def buscar(self, q: str, limite: int = 30) -> list[dict]:
        ultimo = self.ultima_fecha()
        if not ultimo:
            return []
        t = q.lower()
        hits = sorted((r for r in self.detalle(ultimo) if t in (r["host"] or "").lower() or t in (r["asignado_a"] or "").lower()),
                      key=lambda r: r["host"] or "")
        return [{"host": r["host"], "asignado_a": r["asignado_a"], "ad_ou": r["ad_ou"]} for r in hits[:limite]]

    def comparar(self, a: str, b: str) -> dict:
        fa, fb = self.resolver(a), self.resolver(b)
        ra = {r["host"]: r for r in self.detalle(fa) if r["en_alcance"]}
        rb = {r["host"]: r for r in self.detalle(fb) if r["en_alcance"]}
        cambios = []
        for host in sorted(set(ra) | set(rb)):
            x, y = ra.get(host), rb.get(host)
            base = y or x
            if x is None:
                t = "NUEVO"
            elif y is None:
                t = "DESAPARECIDO"
            elif x["cumple"] and not y["cumple"]:
                t = "DEGRADADO"
            elif not x["cumple"] and y["cumple"]:
                t = "REMEDIADO"
            elif x["estado"] != y["estado"]:
                t = "CAMBIO"
            else:
                continue
            cambios.append({"tipo_cambio": t, "host": host, "tipo_equipo": base["tipo_equipo"], "asignado_a": base["asignado_a"],
                            "estado_inicio": x["estado"] if x else None, "estado_fin": y["estado"] if y else None})
        serie = {r["snapshot_date"]: r for r in self.serie()}
        ia, ib = serie.get(fa), serie.get(fb)
        cnt = lambda tp: sum(1 for c in cambios if c["tipo_cambio"] == tp)  # noqa: E731
        return {"fecha_inicio": fa, "fecha_fin": fb, "kpi_inicio": ia, "kpi_fin": ib,
                "variacion_compliance": round(ib["compliance_pct"] - ia["compliance_pct"], 2) if ia and ib else None, "cambios": cambios,
                "resumen": {"degradados": cnt("DEGRADADO"), "remediados": cnt("REMEDIADO"), "nuevos": cnt("NUEVO"),
                            "desaparecidos": cnt("DESAPARECIDO")}}

    # ------------------------------------------------------------------ consistencia
    def consistencia(self, fecha: str) -> dict:
        """Contrasta lo que dicen las vistas SQL contra lo que se recalcula desde el detalle."""
        k, det, filas, checks = self.kpi(fecha), self.detalle(fecha), self.filas(fecha), []

        def add(nombre: str, esperado: Any, obtenido: Any, tol: float = 0) -> None:
            ok = (esperado == obtenido) if tol == 0 else abs(float(esperado) - float(obtenido)) <= tol
            checks.append({"nombre": nombre, "esperado": esperado, "obtenido": obtenido, "ok": bool(ok)})

        alcance = sum(1 for r in det if r["en_alcance"])
        cumplen = sum(1 for r in det if r["cumple"] and r["en_alcance"])
        add("KPI: equipos en alcance = detalle", k["equipos_en_alcance"], alcance)
        add("KPI: cumplen = detalle", k["cumplen"], cumplen)
        add("KPI: incumplen = alcance - cumplen", k["incumplen"], k["equipos_en_alcance"] - k["cumplen"])
        if alcance:
            add("KPI: % compliance coincide con el detalle", k["compliance_pct"], round(100 * cumplen / alcance, 2), 0.011)
            add("KPI: % proteccion (EPDR) coincide con el detalle", k["proteccion_pct"], round(100 * k["con_epdr"] / alcance, 2), 0.011)
            add("KPI: % parches coincide con el detalle", k["parches_pct"], round(100 * k["con_parches"] / alcance, 2), 0.011)
        for nombre, rows in (("tipo de equipo", self.por_tipo(fecha)), ("unidad organizativa", self.por_ou(fecha))):
            add(f"Por {nombre}: suma de 'en alcance' = KPI", k["equipos_en_alcance"], sum(r["en_alcance"] for r in rows))
            add(f"Por {nombre}: suma de 'cumplen' = KPI", k["cumplen"], sum(r["cumplen"] for r in rows))
        add("Motivos: suma de equipos = KPI incumplen", k["incumplen"], sum(r["equipos"] for r in self.motivos(fecha)))
        add("Cola de trabajo: filas = KPI incumplen", k["incumplen"], sum(1 for r in filas if r["en_alcance"] and not r["cumple"]))
        add("No gobernados: KPI = detalle", k["no_gobernados"], sum(1 for r in det if not r["en_ad"]))
        add("Fuera de alcance: KPI = detalle", k["fuera_de_alcance"], sum(1 for r in det if r["en_ad"] and not r["ad_vigente"]))
        add("Inventario total: KPI = filas del detalle", k["total_inventario"], len(det))
        fallos = [c for c in checks if not c["ok"]]
        return {"fecha": fecha, "ok": not fallos, "checks": checks,
                "alertas": [f"{c['nombre']}: esperado {c['esperado']}, obtenido {c['obtenido']}" for c in fallos]}

    def overview(self, fecha: str) -> dict:
        cons = self.consistencia(fecha)
        return {"fecha": fecha, "es_ultimo": fecha == self.ultima_fecha(), "kpi": self.kpi(fecha), "por_tipo": self.por_tipo(fecha),
                "por_ou": self.por_ou(fecha), "motivos": self.motivos(fecha), "antiguedad": self.antiguedad(fecha), "alertas": cons["alertas"]}

    def _probar_vistas(self, contrato: dict) -> list[dict]:
        objetos = []
        for vista, cols in contrato.items():
            faltan, existe = [], True
            for c in cols:
                err = self.repo.probar_columna(vista, c)
                if err:
                    faltan.append(c)
                    if "Falta un objeto" in err:
                        faltan, existe = list(cols), False
                        break
            objetos.append({"vista": vista, "ok": not faltan, "faltan": faltan, "existe": existe})
        return objetos

    def diagnostico(self) -> dict:
        from .mfa_routes import CONTRATO_MFA
        objetos = self._probar_vistas(CONTRATO)
        mfa = self._probar_vistas(CONTRATO_MFA)
        # MFA sin desplegar (demo, 08_mfa.sql sin ejecutar) no es un error; desplegado e incompleto, si
        res_mfa = {"desplegado": any(v["existe"] for v in mfa), "ok": all(v["ok"] for v in mfa), "vistas": mfa}
        res: dict[str, Any] = {"vistas": objetos, "ok": all(o["ok"] for o in objetos) and (res_mfa["ok"] or not res_mfa["desplegado"]),
                               "mfa": res_mfa, "consistencia": None, "antiguedad": None}
        ultimo = self.ultima_fecha() if res["ok"] else None
        if ultimo:
            cons = self.consistencia(ultimo)
            res["consistencia"], res["ok"] = cons, cons["ok"]
            orig = self.repo.antiguedad_vista()
            if orig is not None:
                mine = {r["host"]: r["dias_incumpliendo"] for r in self.filas(ultimo) if r["dias_incumpliendo"] is not None}
                theirs = {r["host"]: int(r["dias_incumpliendo"]) for r in orig}
                difs = sorted(h for h in set(mine) | set(theirs) if mine.get(h) != theirs.get(h))
                res["antiguedad"] = {"ok": not difs, "equipos_vista": len(theirs), "equipos_app": len(mine), "diferencias": difs[:20]}
                res["ok"] = res["ok"] and not difs
        return res
