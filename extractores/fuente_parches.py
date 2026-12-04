"""
Extractor de postura de parches (docs/PARCHES_ESPECIFICACION.md §2). Solo lectura.

Usa PMP_PATCH_AUTHTOKEN (API Key del modulo de parches), no la de SoM.
  - systemreport/patches: parches por equipo (fuente principal).
  - patch/scandetails: nombre de host y datos del escaneo. Cruce por resource_id.
No calcula estados: eso es parches_reglas.py. No guarda nada: eso es parches_sql.py (Fase 4).

Si una fuente falla, la excepcion sube al orquestador; aqui no se reintenta a mano
(lo hace http_util.sesion_con_reintentos).
"""
import logging
import re
from datetime import datetime, timezone

from http_util import sesion_con_reintentos
from normalizar import limpio, normalizar_host

log = logging.getLogger("parches")

RUTA_PARCHES = "/dcapi/threats/systemreport/patches"
RUTA_ESCANEO = "/api/1.4/patch/scandetails"
MAX_PAGELIMIT = 1000
CAMPOS_OBLIGATORIOS = ("patch_id", "patch_description", "patch_status")
_KB = re.compile(r"KB\d{6,7}", re.IGNORECASE)


class SinCredencialParches(RuntimeError):
    """PMP_PATCH_AUTHTOKEN vacia: el modulo de parches se omite; la conciliacion sigue."""


def _entero(valor):
    try:
        return int(str(valor).strip())
    except (TypeError, ValueError):
        return None


def _fecha_ms(valor):
    """Epoch en milisegundos a datetime UTC. Vacio o -1 = None."""
    ms = _entero(valor)
    if ms is None or ms <= 0:
        return None
    return datetime.fromtimestamp(ms / 1000, timezone.utc)


def _ms(valor):
    ms = _entero(valor)
    return ms if ms is not None and ms > 0 else None


def normalizar_parche(r: dict) -> dict:
    """Forma cruda de Patch Manager -> forma que leen parches_reglas.py y la carga SQL."""
    descripcion = r.get("patch_description") or ""
    kb = _KB.search(f"{descripcion} {r.get('patchname') or ''}")
    codigo = str(r.get("install_error_code") or "").strip()
    return {
        "patch_id": str(r["patch_id"]),
        "kb": kb.group(0).upper() if kb else None,
        "vendor": limpio(r.get("vendor_name")) or "",
        "descripcion": descripcion,
        "gravedad": limpio(r.get("severity")) or "",
        "tipo_actualizacion": limpio(r.get("update_type")),
        "boletin": limpio(r.get("bulletinid")),
        "publicado_ms": _ms(r.get("patch_released_time")),
        "instalado_ms": _ms(r.get("installed_time")),
        "estado": limpio(r.get("patch_status")) or "",
        "codigo_error": codigo if codigo not in ("", "--") else None,   # "-1" queda como texto; las reglas lo tratan
        "reinicio": limpio(r.get("reboot_required")),
    }


def _lista_escaneo(mensaje: dict) -> list:
    """La clave de la lista no esta documentada: se toma la primera lista de dicts con resource_id."""
    for valor in mensaje.values():
        if isinstance(valor, list) and valor and isinstance(valor[0], dict) and "resource_id" in valor[0]:
            return valor
    return []


def _equipo(rid: str) -> dict:
    return {"resource_id": rid, "host": None, "ultimo_escaneo": None,
            "escaneo_estado": None, "salud_pmp": None, "parches": []}


class ExtractorParches:
    def __init__(self, cfg, sesion=None, timeout: int = 120):
        if not cfg.token:
            raise SinCredencialParches("PMP_PATCH_AUTHTOKEN vacia: el modulo de parches se omite")
        self.cfg = cfg
        self.timeout = timeout
        self.sesion = sesion or sesion_con_reintentos()
        self.sesion.verify = cfg.verificar_ssl
        self.sesion.headers.update({"Authorization": cfg.token, "Accept": "application/json"})

    def _get(self, ruta: str, params: dict):
        respuesta = self.sesion.get(f"{self.cfg.base_url.rstrip('/')}{ruta}", params=params, timeout=self.timeout)
        respuesta.raise_for_status()
        return respuesta

    def _paginar_parches(self):
        registros, pagina, paginas, declarado = [], 1, 1, None
        while pagina <= paginas:
            cuerpo = self._get(RUTA_PARCHES, {"page": pagina, "pageLimit": self.cfg.page_limit}).json()
            meta = cuerpo.get("metadata") or {}
            paginas = _entero(meta.get("totalPages")) or 1
            if declarado is None:
                declarado = _entero(meta.get("totalRecords"))
            lote = (cuerpo.get("message_response") or {}).get("systemreport") or []
            if not lote:
                break
            registros.extend(lote)
            log.info("Parches: pagina %s, %s equipos (acumulado %s de %s)", pagina, len(lote), len(registros), declarado)
            pagina += 1
        return registros, declarado

    def _paginar_escaneos(self) -> list:
        filas, pagina = [], 1
        while True:
            mensaje = (self._get(RUTA_ESCANEO, {"page": pagina, "pagelimit": MAX_PAGELIMIT}).json()
                       .get("message_response") or {})
            lote = _lista_escaneo(mensaje)
            if not lote:
                break
            filas.extend(lote)
            if len(filas) >= (_entero(mensaje.get("total")) or 0):
                break
            pagina += 1
        return filas

    def extraer(self) -> dict:
        registros, declarado = self._paginar_parches()
        equipos, omitidos = {}, 0

        for item in registros:
            rid = str(item.get("resource_id"))
            eq = equipos.setdefault(rid, _equipo(rid))
            for raw in item.get("patches") or []:
                faltan = [c for c in CAMPOS_OBLIGATORIOS if c not in raw]
                if faltan:
                    omitidos += 1
                    log.warning("Parche omitido en equipo %s: falta %s", rid, ", ".join(faltan))
                    continue
                eq["parches"].append(normalizar_parche(raw))

        for esc in self._paginar_escaneos():
            rid = str(esc.get("resource_id"))
            eq = equipos.setdefault(rid, _equipo(rid))
            eq.update(host=normalizar_host(esc.get("resource_name")) or None,
                      ultimo_escaneo=_fecha_ms(esc.get("last_successful_scan")),
                      escaneo_estado=_entero(esc.get("scan_status")),        # "--" = sin estado (LAPTOPCAT156, 2026-12-04)
                      salud_pmp=_entero(esc.get("resource_health_status")))

        return {"equipos": list(equipos.values()), "total_declarado": declarado,
                "descargados": len(registros), "omitidos": omitidos}
