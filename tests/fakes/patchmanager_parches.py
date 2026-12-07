"""Simulador de Patch Manager para parches (PARCHES_ESPECIFICACION §2 y §9).

Dos piezas:
- Constructores de forma CRUDA (la que devuelve Patch Manager) y de forma NORMALIZADA
  (la que leen las reglas de extractores/parches_reglas.py).
- SesionFalsa: sustituye la sesión HTTP y devuelve páginas o códigos de error preparados.

La clave real de la lista en /api/1.4/patch/scandetails no está documentada. El simulador usa
"scandetails" y el extractor la detecta por contenido (lista de dicts con resource_id).
"""
import datetime as dt
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import requests

TZ = ZoneInfo("America/Santo_Domingo")
HOY = dt.date(2026, 12, 3)
DESC_CU_SERVIDOR = "2026-11 Cumulative Update for Windows Server 2019 for x64-based Systems (KB5131085)"
DESC_CU_ENDPOINT = "2026-11 Cumulative Update for Windows 11 Version 24H2 for x64-based Systems (KB5131001)"
DESC_NET = "2026-11 Cumulative Update for .NET Framework 4.8 for Windows 11 (KB5131200)"
DESC_PREVIEW = "2026-11 Cumulative Update Preview for Windows 11 Version 24H2 (KB5131300)"


def publicado_ms(dias_atras, hoy=HOY):
    """Milisegundos del inicio del día local en que se publicó (hoy - dias_atras)."""
    dia = hoy - dt.timedelta(days=dias_atras)
    return int(dt.datetime(dia.year, dia.month, dia.day, tzinfo=TZ).timestamp() * 1000)


# ---------- forma normalizada (entrada de parches_reglas.py) ----------
def parche(dias=0, descripcion=DESC_CU_ENDPOINT, gravedad="Critical", vendor="Microsoft",
           estado="Missing", codigo_error=None, hoy=HOY):
    """Parche publicado hace `dias` días. estado 'Missing' = pendiente."""
    return {
        "vendor": vendor,
        "descripcion": descripcion,
        "gravedad": gravedad,
        "publicado_ms": publicado_ms(dias, hoy),
        "estado": estado,
        "codigo_error": codigo_error,
    }


# ---------- forma cruda (lo que devuelve Patch Manager) ----------
def cruda_parche(patch_id="45977", dias=0, descripcion=DESC_CU_ENDPOINT, severidad="Critical",
                 vendor="Microsoft", estado="Missing", error="--", hoy=HOY):
    return {
        "patch_id": str(patch_id),
        "patchname": f"Windows10.0-KB{patch_id}-x64.msu",
        "patch_description": descripcion,
        "severity": severidad,
        "update_type": "Security Updates",
        "bulletinid": "MS26-NOV3",
        "vendor_name": vendor,
        "platform_name": "Windows",
        "patch_released_time": str(publicado_ms(dias, hoy)),
        "patch_status": estado,
        "installed_time": "--",
        "patch_approval_status": "unapproved",
        "reboot_required": "required",
        "install_error_code": error,
        "deployment_remarks": "--",
    }


def cuerpo_systemreport(equipos, total_registros, pagina=1, total_paginas=1):
    """equipos: lista de (resource_id, [cruda_parche, ...])."""
    return {
        "metadata": {"pageLimit": 300, "totalRecords": str(total_registros), "totalPages": total_paginas,
                     "page": pagina, "links": {"next": None, "prev": None}},
        "response_code": 200, "message_type": "systemreport",
        "message_response": {"systemreport": [{"resource_id": str(rid), "patches": parches}
                                              for rid, parches in equipos]},
    }


def cruda_escaneo(resource_id, nombre, dias_escaneo=0, hoy=HOY, estado_escaneo=228):
    ms = publicado_ms(dias_escaneo, hoy)
    return {
        "resource_id": str(resource_id), "resource_name": nombre,
        "last_scan_time": str(ms), "last_successful_scan": str(ms),
        "scan_status": estado_escaneo, "patch_status_label": "Completado",
        "patch_scan_error_code": -1, "resource_health_status": 1,
    }


def cuerpo_scandetails(filas, total, limite):
    return {"message_response": {"total": total, "limit": limite, "scandetails": filas}}


# ---------- sesión falsa ----------
class RespuestaFalsa:
    def __init__(self, cuerpo, status=200):
        self._cuerpo = cuerpo
        self.status_code = status

    def json(self):
        return self._cuerpo

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Error simulado")


class SesionFalsa:
    """paginas: {(ruta, pagina): cuerpo}. estados: {(ruta, pagina): codigo_http}. Sin red."""

    def __init__(self, paginas, estados=None):
        self.paginas = paginas
        self.estados = estados or {}
        self.llamadas = []
        self.headers = {}
        self.verify = None

    def get(self, url, params=None, timeout=None):
        ruta = urlparse(url).path
        pagina = int((params or {}).get("page", 1))
        self.llamadas.append((ruta, pagina, dict(params or {})))
        clave = (ruta, pagina)
        if clave in self.estados:
            return RespuestaFalsa({}, self.estados[clave])
        if clave not in self.paginas:
            return RespuestaFalsa({}, 404)
        return RespuestaFalsa(self.paginas[clave])
