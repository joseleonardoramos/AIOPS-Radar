"""Mundo de parches para el modo demo (Fase 6 de docs/PARCHES_PLAN_IMPLEMENTACION.md).

Igual que mundo.py: NO escribe filas SQL a mano. Fabrica las respuestas CRUDAS de Patch Manager (systemreport y
scandetails) para los equipos del mundo y las pasa por ExtractorParches, construir y cargar REALES. Lo que llega a la base
demo es lo que produciria el modulo de parches con esos datos.

Como en produccion, un equipo sin agente de parches no aparece en Patch Manager y no tiene fila en parches_equipo.
"""
from __future__ import annotations

import datetime as dt
import zlib
from zoneinfo import ZoneInfo

from . import mundo

DIAS_PARCHES = 14   # historia de parches para la tendencia; el inventario del demo tiene mundo.DIAS dias
PAGE_LIMIT = 300
SO_LEGACY = ["Windows Server 2012 R2", "Windows 7", "Windows 8"]   # mismo valor por defecto que .env.ejemplo
TZ = ZoneInfo("America/Santo_Domingo")
_DESPLAZAMIENTO = {"cu": 0, "preview": 1, "net": 2, "fallo": 3}   # evita repetir patch_id dentro de un mismo equipo


def _h(host: str, clave: str, mod: int) -> int:
    """Valor estable por equipo: la misma semilla siempre produce el mismo mundo."""
    return zlib.crc32(f"{host}|{clave}".encode()) % mod


def _ms(dia: dt.date) -> int:
    """Mediodia local del dia en epoch ms (formato de Patch Manager)."""
    return int(dt.datetime(dia.year, dia.month, dia.day, 12, tzinfo=TZ).timestamp() * 1000)


def _kb(publicado: dt.date, tipo: str) -> int:
    return 5_000_000 + (publicado.toordinal() % 100_000) * 5 + _DESPLAZAMIENTO[tipo]


def _parche(tipo: str, descripcion: str, gravedad: str, publicado: dt.date, estado: str = "Missing",
            instalado: dt.date | None = None, error: str = "--") -> dict:
    kb = _kb(publicado, tipo)
    return {"patch_id": str(kb), "patchname": f"Windows-KB{kb}-x64.msu", "patch_description": descripcion.format(kb=kb),
            "severity": gravedad, "update_type": "Security Updates", "bulletinid": f"MS{publicado:%y}-{publicado:%m}",
            "vendor_name": "Microsoft", "platform_name": "Windows", "patch_released_time": str(_ms(publicado)),
            "patch_status": estado, "installed_time": str(_ms(instalado)) if instalado else "--",
            "patch_approval_status": "unapproved", "reboot_required": "required", "install_error_code": error,
            "deployment_remarks": "--"}


def _atraso(host: str, servidor: bool) -> int | None:
    """Dias de antiguedad del pendiente mas viejo que cuenta (None = al dia, sin pendientes)."""
    r = _h(host, "perfil", 100)
    if r < 62:
        return None
    if r < 80:
        return 10 + _h(host, "reciente", 19)                                                  # AL_DIA
    if r < 92:
        return 55 + _h(host, "atrasado", 30) if servidor else 35 + _h(host, "atrasado", 21)   # ATRASADO
    return 95 + _h(host, "muy", 45) if servidor else 65 + _h(host, "muy", 26)                 # MUY_ATRASADO


def _parches_del_equipo(host: str, servidor: bool, hoy: dt.date, d: dt.date) -> list[dict]:
    """Parches que Patch Manager reporta para el equipo el dia `d`. La historia se calcula desde `hoy`."""
    lugar = "Windows Server 2022" if servidor else "Windows 11 Version 24H2"
    salida = []

    base = hoy - dt.timedelta(days=45 + _h(host, "base", 30))           # actualizacion instalada hace tiempo: da datos al equipo
    if base + dt.timedelta(days=10) <= d:
        salida.append(_parche("cu", f"{base:%Y-%m} Cumulative Update for {lugar} for x64-based Systems (KB{{kb}})",
                              "Critical", base, "Installed", base + dt.timedelta(days=10)))

    atraso = _atraso(host, servidor)
    if atraso is not None and hoy - dt.timedelta(days=atraso) <= d:
        publicado = hoy - dt.timedelta(days=atraso)
        corrige = hoy - dt.timedelta(days=_h(host, "corrige", 14))      # algunos atrasados se ponen al dia en la historia
        gravedad = "Critical" if _h(host, f"sev{publicado.toordinal()}", 4) else "Important"
        desc = f"{publicado:%Y-%m} Cumulative Update for {lugar} for x64-based Systems (KB{{kb}})"
        if atraso > (50 if servidor else 30) and _h(host, "cor", 100) < 25 and d >= corrige:
            salida.append(_parche("cu", desc, gravedad, publicado, "Installed", corrige))
        else:
            salida.append(_parche("cu", desc, gravedad, publicado))

    if hoy - dt.timedelta(days=5) <= d and _h(host, "preview", 3) == 0:   # Preview: no cuenta para el indicador
        publicado = hoy - dt.timedelta(days=5)
        salida.append(_parche("preview", f"{publicado:%Y-%m} Cumulative Update Preview for {lugar} (KB{{kb}})",
                              "Unrated", publicado))

    if servidor and hoy - dt.timedelta(days=70) <= d and _h(host, "net", 4) == 0:   # .NET: solo en la variante con .NET
        publicado = hoy - dt.timedelta(days=70)
        salida.append(_parche("net", f"{publicado:%Y-%m} Cumulative Update for .NET Framework 4.8 for Windows Server 2022 "
                              "(KB{kb})", "Important", publicado))

    if hoy - dt.timedelta(days=20) <= d and _h(host, "fallo", 40) == 0:    # instalacion fallida: entra en errores_instalacion
        publicado = hoy - dt.timedelta(days=20)
        salida.append(_parche("fallo", f"{publicado:%Y-%m} Cumulative Update for {lugar} for x64-based Systems (KB{{kb}})",
                              "Critical", publicado, "Failed", error="0x80070643"))
    return salida


def _escaneo(rid: str, host: str, dia: dt.date) -> dict:
    return {"resource_id": rid, "resource_name": host, "last_scan_time": str(_ms(dia)),
            "last_successful_scan": str(_ms(dia)), "scan_status": 228, "patch_status_label": "Completado",
            "patch_scan_error_code": -1, "resource_health_status": 1}


def _crudo_dia(m: mundo.Mundo, d: dt.date, hoy: dt.date, k: int) -> tuple[list, list]:
    """systemreport y scandetails del dia `d` (k dias antes de hoy), con el estado de SoM de ese dia."""
    sr, sd = [], []

    def agregar(host: str, tipo: str, edad: int):
        rid = str(1000 + len(sr))
        sr.append({"resource_id": rid, "patches": _parches_del_equipo(host, tipo == "Servidor", hoy, d)})
        sd.append(_escaneo(rid, host, d - dt.timedelta(days=edad)))

    for h in m.hosts:
        st = mundo.estado_en(h, k)
        if st is None or mundo.ESTADOS[st]["pmp"] is None:
            continue
        edad = mundo.ESTADOS[st]["pmp"][1]
        agregar(h["host"], h["tipo"], edad if isinstance(edad, int) else _h(h["host"], "escaneo", 3))
    for host, tipo, _ou, _desc, _so, _logon, en_pmp, _epdr in mundo.FUERA:
        if en_pmp:
            agregar(host, tipo, _h(host, "escaneo", 3))
    for host, tipo, en_pmp, _epdr in mundo.SIN_AD:
        if en_pmp:
            agregar(host, tipo, _h(host, "escaneo", 3))
    return sr, sd


class _Respuesta:
    def __init__(self, cuerpo: dict):
        self._cuerpo = cuerpo

    def json(self) -> dict:
        return self._cuerpo

    def raise_for_status(self) -> None:
        return None


class _SesionPmp:
    """Hace de sesion HTTP de Patch Manager: sirve las paginas tal como las devuelve la API (misma forma que el simulador)."""

    def __init__(self, ex, sr: list, sd: list):
        self.ex, self.sr, self.sd = ex, sr, sd
        self.verify, self.headers = False, {}

    def get(self, url, params=None, timeout=None):
        p = params or {}
        if url.endswith(self.ex.fuente_parches.RUTA_PARCHES):
            lim, pag = p["pageLimit"], p["page"]
            paginas = max(1, -(-len(self.sr) // lim))
            return _Respuesta({"metadata": {"totalRecords": str(len(self.sr)), "totalPages": paginas, "page": pag},
                               "message_response": {"systemreport": self.sr[(pag - 1) * lim:pag * lim]}})
        lim, pag = p["pagelimit"], p["page"]
        return _Respuesta({"message_response": {"total": len(self.sd), "limit": lim,
                                                "scandetails": self.sd[(pag - 1) * lim:pag * lim]}})


def build(conn, hoy: dt.date, dias: int = DIAS_PARCHES) -> int:
    """Carga `dias` snapshots de parches (el ultimo es `hoy`). El inventario de esos dias debe estar ya insertado."""
    ex = mundo.extractores()
    m = mundo.Mundo()
    legado = next(h["host"] for h in m.hosts if h["tipo"] == "Desktop" and h["st"] == "CUMPLE")
    cfg = ex.config.ConfigParches(base_url="https://patch-manager.demo.invalid", token="demo", verificar_ssl=False,
                                  page_limit=PAGE_LIMIT, so_legacy=SO_LEGACY, equipos_legacy=[legado],
                                  gravedades=list(ex.reglas.GRAVEDADES), incluir_net=False, escaneo_dias_max=7,
                                  retencion_dias=90, max_desconocido_pct=20.0)
    total = 0
    for k in range(dias - 1, -1, -1):
        d = hoy - dt.timedelta(days=k)
        sr, sd = _crudo_dia(m, d, hoy, k)
        extraccion = ex.fuente_parches.ExtractorParches(cfg, sesion=_SesionPmp(ex, sr, sd)).extraer()
        compliance = ex.parches_sql.compliance_del_dia(conn, d.isoformat())
        filas = ex.parches_main.construir(extraccion, compliance, d, cfg)
        ex.parches_sql.cargar(conn, d.isoformat(), filas["equipos"], filas["pendientes"], cfg.retencion_dias)
        total += len(filas["equipos"])
    return total
