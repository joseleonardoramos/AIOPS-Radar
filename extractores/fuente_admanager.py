"""
Extractor ADManager Plus API v2.

VERIFICADO CONTRA PRODUCCION (catsrvadmad01:8444, build 8012+, 2026-09-16):
  GET /api/v2/computers?domains=elcatador.local&from=1&limit=100&fields=...
  Header: Authorization: <authtoken>   (sin prefijo Bearer)
          X-Module: External API
  Respuesta: { "data": [...], "meta": {"total_no_of_objects": 353} }

TRAMPAS CONFIRMADAS
-------------------
1. limit TIENE TOPE 100. Con mas devuelve:
     {"error":{"code":"00000107","detail":"limit is out of the valid range..."}}

2. LAS FECHAS TRAEN CORCHETES y NO son ISO valido:
     "LAST_LOGON_TIME": "2026-09-15T17:12:38[.273][-04:00]"
   datetime.fromisoformat() lanza ValueError. Si no se limpian,
   dias_sin_logon queda NULL en los 353 equipos y FANTASMA_AD nunca
   se dispara: el reporte se ve perfecto ocultando el problema.

3. El campo es COMPUTER_STATUS ("Enabled"/"Disabled"), NO ACCOUNT_STATUS.

4. "0" en LAST_LOGON_TIME significa NUNCA hizo logon (no es epoch).

5. Hay DOS campos de fecha con significado distinto:
     LAST_LOGON_TIME      -> lastLogon (NO se replica entre DCs)
     LAST_LOGON_TIMESTAMP -> lastLogonTimestamp (replicado, rezago <= 14 dias)
   Se toma el MAS RECIENTE para no marcar como fantasma un equipo que
   autentico contra otro DC.

6. OU_NAME ya viene con barras: "Desktop Computers/Finanzas/Tecnologia".

7. DESCRIPTION trae el usuario asignado ("Kelvin Mendoza") o la funcion
   del servidor ("Servidor Laserfiche").

8. El filtro SCIM NO acepta valores con espacios. Por eso el filtrado
   por OU se hace del lado del cliente (ver conciliar.py).
"""
import logging
import re

import requests
import urllib3

from http_util import sesion_con_reintentos
from normalizar import (normalizar_host, parsear_fecha, dias_desde, limpio,
                        clasificar_tipo, es_virtual)

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
log = logging.getLogger("admanager")

RUTA_EQUIPOS = "/api/v2/computers"
MAX_LIMIT = 100          # tope duro verificado en produccion

CAMPOS = ",".join([
    "COMPUTER_NAME", "SAM_ACCOUNT_NAME", "DISTINGUISHED_NAME", "OU_NAME",
    "COMPUTER_STATUS", "LAST_LOGON_TIME", "LAST_LOGON_TIMESTAMP",
    "OPERATING_SYSTEM", "VERSION", "SERVICE_PACK",
    "DESCRIPTION", "OBJECT_GUID", "SID_STRING", "DEPARTMENT",
])

# Cuentas que legitimamente nunca hacen logon: no son objetos muertos. La marca las deja VIGENTES (cuentan en el
# KPI y deben cumplir), no las excluye. Servidores de la DMZ, fuera del dominio pero con objeto en AD (docs/DECISIONES.md P1-9).
# Confirmado (snapshot 2026-12-08): AZUREADSSOACC, CATSRVWEB01, CATSRVDMZ01, CATSRVDMZ02, CATSRVOS01 (letra O, OU Servers/Preproduccion)
SIN_LOGON_ESPERADO = re.compile(r"^(AZUREADSSOACC|.*DMZ\d*|.*WEB\d*|.*OS01\d*)$", re.IGNORECASE)


class ExtractorADManager:
    def __init__(self, cfg, timeout: int = 120):
        self.cfg = cfg
        self.timeout = timeout
        self.sesion = sesion_con_reintentos()
        self.sesion.verify = cfg.verificar_ssl
        self.sesion.headers.update({
            "Authorization": cfg.authtoken,
            "Accept": "application/json",
            "X-Module": "External API",
        })

    def extraer(self, por_pagina: int = MAX_LIMIT, max_paginas: int = 500):
        por_pagina = min(por_pagina, MAX_LIMIT)
        url = f"{self.cfg.base_url.rstrip('/')}{RUTA_EQUIPOS}"

        equipos, desde, pagina, total = [], 1, 0, None
        campos = CAMPOS

        while pagina < max_paginas:
            parametros = {"domains": self.cfg.dominios,
                          "from": desde, "limit": por_pagina}
            if campos:
                parametros["fields"] = campos

            respuesta = self.sesion.get(url, params=parametros, timeout=self.timeout)

            # Si alguna columna no esta habilitada en Admin > Integrations >
            # Rest API, reintenta sin 'fields' para no perder la corrida.
            if respuesta.status_code == 400 and campos:
                detalle = respuesta.text[:300]
                if "fields" in detalle or "column" in detalle.lower():
                    log.warning("ADManager rechazo 'fields'. Reintentando sin filtro. %s",
                                detalle)
                    campos = None
                    continue

            respuesta.raise_for_status()
            payload = respuesta.json()

            if total is None:
                total = (payload.get("meta") or {}).get("total_no_of_objects")

            lote = payload.get("data") or []
            if not lote:
                break
            equipos.extend(lote)
            pagina += 1
            log.info("ADManager: lote %s -> %s registros (acumulado %s de %s)",
                     pagina, len(lote), len(equipos), total or "?")

            if len(lote) < por_pagina or (total and len(equipos) >= int(total)):
                break
            desde += por_pagina

        log.info("ADManager: %s equipos extraidos", len(equipos))
        if total and len(equipos) < int(total):
            raise RuntimeError(f"ADManager: descarga incompleta, {len(equipos)} de {total}")
        return [self._mapear(e) for e in equipos]

    def _mapear(self, r: dict) -> dict:
        nombre = limpio(r.get("COMPUTER_NAME")) or limpio(r.get("SAM_ACCOUNT_NAME"))
        host = normalizar_host(nombre)
        dn = limpio(r.get("DISTINGUISHED_NAME")) or ""

        f1 = parsear_fecha(r.get("LAST_LOGON_TIME"))
        f2 = parsear_fecha(r.get("LAST_LOGON_TIMESTAMP"))
        ultimo_logon = max([f for f in (f1, f2) if f], default=None)

        estado = str(r.get("COMPUTER_STATUS") or "").strip().lower()
        habilitado = estado != "disabled"

        so = limpio(r.get("OPERATING_SYSTEM")) or ""

        return {
            "host": host,
            "host_original": nombre,
            "habilitado": habilitado,
            "estado_cuenta": limpio(r.get("COMPUTER_STATUS")),
            "ultimo_logon": ultimo_logon.isoformat() if ultimo_logon else None,
            "dias_sin_logon": dias_desde(ultimo_logon),
            "nunca_logon": ultimo_logon is None,
            "sin_logon_esperado": bool(SIN_LOGON_ESPERADO.match(host or "")),
            "sistema_operativo": so,
            "es_servidor_so": "SERVER" in so.upper(),
            "version_so": limpio(r.get("VERSION")),
            "service_pack": limpio(r.get("SERVICE_PACK")),
            "distinguished_name": dn,
            "ou": limpio(r.get("OU_NAME")) or "",
            "descripcion": limpio(r.get("DESCRIPTION")),
            "object_guid": limpio(r.get("OBJECT_GUID")),
            "sid": limpio(r.get("SID_STRING")),
            "departamento": limpio(r.get("DEPARTMENT")),
            "tipo_equipo": clasificar_tipo(host),
            "es_virtual": es_virtual(host),
        }
