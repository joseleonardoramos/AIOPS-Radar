"""
Extractor WatchGuard Endpoint Security Management API v1.

VERIFICADO CONTRA PRODUCCION (tenant El Catador, 2026-09-16):
  POST {auth_url}/oauth/token
       Authorization: Basic base64(AccessID:Password)
       Body: grant_type=client_credentials & scope=api-access
       -> { "access_token", "token_type":"Bearer", "expires_in":3600 }

  GET {base_url}/rest/endpoint-security/management/api/v1/accounts/{id}/devices
      ?top=1000&skip=0&count=true&config=false
      Authorization: Bearer <token>
      WatchGuard-API-Key: <api key>
      -> { "data": [...], "total_items": N }

El token dura 60 MINUTOS: por eso se pide en cada corrida, no se cachea.

CAMPOS REALES (snake_case)
--------------------------
  device_id, account_id, site_id, site_name, host_name, type, domain,
  platform_id, ip_address, mac_addresses[], operating_system,
  license_status, isolation_state, encryption, agent_version,
  last_connection, logged_on_users_list[],
  custom_group_folder_path, active_directory_canonical_name

NO EXISTE serial_number en la respuesta.

HALLAZGOS CLAVE
---------------
1. last_connection es ISO 8601 con Z: "2026-09-15T22:53:56.646Z". NO es epoch.

2. active_directory_canonical_name trae la ruta de OU completa:
     "elcatador.local\\Laptop Computers\\Finanzas\\Auditoria\\LAPTOPCAT137"
   Permite filtrar por OU incluso sin ADManager.

3. Los equipos FUERA DEL DOMINIO no traen 'domain' ni canonical_name
   (ej. CATSRVWEB01 y CATSRVDMZ01, ambos con custom_group_folder_path
   "All\\DMZ"). Se detectan como no gobernados desde EPDR solo.

4. host_name llega en NetBIOS pero con mayusculas inconsistentes
   ("catsrvdev2b" vs "CATSRVDEV2B"). La normalizacion lo resuelve.

5. mac_addresses trae VARIAS por equipo e incluye adaptadores virtuales
   COMPARTIDOS entre maquinas distintas:
     00:09:0F:FE:00:01  -> LAPTOPCAT15, LAPTOPCAT137 y LAPTOPCAT133
     00:FF:92:72:F5:03  -> WORKSTATIONM45 y LAPTOPCAT127
   CONFIRMA que la MAC NO sirve como llave de cruce.

6. type observado: 1=Desktop, 2=Laptop, 3=Servidor.

7. license_status = 0 en el 100% de los equipos -> 0 es el estado normal.
   Los demas enums se guardan crudos: la documentacion publica no los define.
"""
import base64
import logging

import requests

from http_util import sesion_con_reintentos
from normalizar import (normalizar_host, normalizar_mac, parsear_fecha,
                        dias_desde, ou_desde_canonical, clasificar_tipo, es_virtual)

log = logging.getLogger("epdr")

RUTA_TOKEN = "/oauth/token"
RUTA_DEVICES = "/rest/endpoint-security/management/api/v1/accounts/{account_id}/devices"
MAX_TOP = 1000

TIPO_DISPOSITIVO = {1: "Desktop", 2: "Laptop", 3: "Servidor"}
LICENCIA_OK = 0


class ExtractorEPDR:
    def __init__(self, cfg, timeout: int = 120):
        self.cfg = cfg
        self.timeout = timeout
        self.sesion = sesion_con_reintentos()
        self.token = None

    def autenticar(self):
        """
        Credenciales = Access ID + password de WatchGuard Cloud >
        Administration > Managed Access. NO es un client_id/secret tipico.
        """
        url = f"{self.cfg.auth_url.rstrip('/')}{RUTA_TOKEN}"
        basico = base64.b64encode(
            f"{self.cfg.access_id}:{self.cfg.access_password}".encode()).decode()

        cuerpo = {"grant_type": "client_credentials", "scope": "api-access"}
        if getattr(self.cfg, "audience", ""):
            cuerpo["audience"] = self.cfg.audience   # solo service providers

        respuesta = self.sesion.post(
            url,
            headers={"Authorization": f"Basic {basico}",
                     "Content-Type": "application/x-www-form-urlencoded",
                     "Accept": "application/json"},
            data=cuerpo, timeout=self.timeout)
        respuesta.raise_for_status()
        datos = respuesta.json()

        self.token = datos.get("access_token")
        if not self.token:
            raise RuntimeError(f"WatchGuard no devolvio access_token: {datos}")

        self.sesion.headers.update({
            "Authorization": f"Bearer {self.token}",
            "WatchGuard-API-Key": self.cfg.api_key,
            "Accept": "application/json",
        })
        log.info("EPDR: token obtenido (expira en %s s)", datos.get("expires_in"))
        return self.token

    def extraer(self, por_pagina: int = MAX_TOP, max_paginas: int = 200):
        if not self.token:
            self.autenticar()
        por_pagina = min(por_pagina, MAX_TOP)
        ruta = RUTA_DEVICES.format(account_id=self.cfg.account_id)
        url = f"{self.cfg.base_url.rstrip('/')}{ruta}"

        equipos, saltar, pagina, total = [], 0, 0, None
        while pagina < max_paginas:
            parametros = {"top": por_pagina, "skip": saltar, "config": "false"}
            if pagina == 0:
                parametros["count"] = "true"

            respuesta = self.sesion.get(url, params=parametros, timeout=self.timeout)
            respuesta.raise_for_status()
            payload = respuesta.json()

            if total is None and isinstance(payload, dict):
                total = payload.get("total_items")

            lote = payload.get("data") if isinstance(payload, dict) else payload
            if not lote:
                break
            equipos.extend(lote)
            pagina += 1
            log.info("EPDR: lote %s -> %s registros (acumulado %s de %s)",
                     pagina, len(lote), len(equipos), total or "?")

            if len(lote) < por_pagina or (total and len(equipos) >= int(total)):
                break
            saltar += por_pagina

        log.info("EPDR: %s dispositivos extraidos", len(equipos))
        if total and len(equipos) < int(total):
            raise RuntimeError(f"EPDR: descarga incompleta, {len(equipos)} de {total}")
        return self._deduplicar([self._mapear(e) for e in equipos])

    @staticmethod
    def _deduplicar(equipos):
        """Tras una reimagen el mismo host_name aparece con otro device_id."""
        por_host = {}
        for equipo in equipos:
            host = equipo["host"]
            if not host:
                continue
            actual = por_host.get(host)
            if actual is None:
                por_host[host] = equipo
                continue
            equipo["duplicados_epdr"] = actual.get("duplicados_epdr", 1) + 1
            nuevo, viejo = equipo.get("dias_sin_ver"), actual.get("dias_sin_ver")
            if viejo is None or (nuevo is not None and nuevo < viejo):
                por_host[host] = equipo
            else:
                actual["duplicados_epdr"] = equipo["duplicados_epdr"]
        return list(por_host.values())

    def _mapear(self, r: dict) -> dict:
        nombre = r.get("host_name")
        host = normalizar_host(nombre)
        canonical = r.get("active_directory_canonical_name") or ""
        ultima = parsear_fecha(r.get("last_connection"))
        macs = r.get("mac_addresses") or []
        if isinstance(macs, str):
            macs = [macs]
        tipo = r.get("type")

        return {
            "host": host,
            "host_original": nombre,
            "device_id": r.get("device_id"),
            "ultima_conexion": ultima.isoformat() if ultima else None,
            "dias_sin_ver": dias_desde(ultima),
            "version_agente": r.get("agent_version"),
            "sistema_operativo": r.get("operating_system"),
            "ip": r.get("ip_address"),
            "sitio": r.get("site_name"),
            # Contexto de dominio y OU: EPDR lo entrega directo
            "dominio": r.get("domain"),
            "en_dominio": bool(r.get("domain") and canonical),
            "canonical_ad": canonical,
            "ou_epdr": ou_desde_canonical(canonical),
            "grupo_epdr": r.get("custom_group_folder_path"),
            # Enums: crudos salvo 'type' cuyo patron es claro
            "codigo_tipo": tipo,
            "tipo_epdr": TIPO_DISPOSITIVO.get(tipo, "Desconocido"),
            "codigo_licencia": r.get("license_status"),
            "licencia_ok": r.get("license_status") == LICENCIA_OK,
            "codigo_cifrado": r.get("encryption"),
            "codigo_aislamiento": r.get("isolation_state"),
            "codigo_plataforma": r.get("platform_id"),
            # Solo auditoria: NO usar como llave
            "macs": [normalizar_mac(m) for m in macs],
            "usuarios": r.get("logged_on_users_list") or [],
            "reinicio_pendiente": r.get("reboot_requested"),
            "reinstalar_agente": r.get("reinstall_agent_requested"),
            "duplicados_epdr": 1,
            "tipo_equipo": clasificar_tipo(host),
            "es_virtual": es_virtual(host),
        }
