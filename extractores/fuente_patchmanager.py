"""
Extractor Patch Manager Plus / Endpoint Central API 1.4 (SoM).

VERIFICADO CONTRA PRODUCCION (catsrvwsus01:8443, 2026-09-16):
  GET /api/1.4/som/computers?page=1&pagelimit=1000
  Header: Authorization: <API Key>
  Respuesta: { "message_response": { "total": 300, "computers": [...] } }

NOMBRES DE CAMPO REALES (distintos a la documentacion generica)
---------------------------------------------------------------
    DOC / ASUMIDO          REAL EN TU TENANT
    -----------------------------------------------
    last_contact_time  ->  agent_last_contact_time
    live_status        ->  computer_live_status
    name               ->  resource_name / full_name
    MessageResponse    ->  message_response  (minusculas)
    Total              ->  total             (minusculas)

Con los nombres viejos, dias_sin_contacto sale NULL en los 300 equipos
y AGENTE_MUDO nunca se dispara.

LA CORRECCION MAS IMPORTANTE DEL DISENO
---------------------------------------
SoM lista TODOS los equipos en el alcance de gestion, incluidos aquellos
donde el agente nunca se instalo o fallo:

    installation_status: 21 = pendiente de instalar
                         22 = instalado    <- unico que cuenta como cobertura
                         23 = desinstalado
                         24 = pendiente de desinstalar
                         29 = fallo de instalacion

    computer_live_status: 1 = activo, 2 = caido, 3 = desconocido

Estar en SoM NO significa tener agente. De ahi nace AGENTE_FALLIDO.

OTROS HALLAZGOS
---------------
1. Fechas: epoch en MILISEGUNDOS. Vacio = -1 (no null).
2. service_tag viene URL-encoded: "VMware-42%200c%205d..." -> se decodifica.
3. mac_address e ip_address pueden traer VARIAS separadas por coma (string).
4. fqdn_name disponible como respaldo del hostname.
5. branch_office_name agrupa por sitio ("Servers", "Centro Distribucion").
6. SoM NO devuelve parches faltantes (vive en api/1.4/patch/...).

AUTENTICACION
-------------
PREFERIR API Key (Admin > API Key Management): permisos por modulo,
solo lectura, no le afecta el 2FA y no caduca por sesion.
El login clasico requiere la clave en BASE64.
"""
import base64
import logging
from urllib.parse import unquote

import requests
import urllib3

from http_util import sesion_con_reintentos
from normalizar import (normalizar_host, parsear_fecha, dias_desde, limpio,
                        lista_csv, clasificar_tipo, es_virtual)

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
log = logging.getLogger("patchmanager")

RUTA_LOGIN = "/api/1.4/desktop/authentication"
RUTA_EQUIPOS = "/api/1.4/som/computers"
MAX_PAGELIMIT = 1000
INSTALADO = 22

ESTADO_INSTALACION = {
    21: "Pendiente de instalar",
    22: "Instalado",
    23: "Desinstalado",
    24: "Pendiente de desinstalar",
    29: "Fallo de instalacion",
}
ESTADO_VIVO = {1: "Activo", 2: "Caido", 3: "Desconocido"}


class ExtractorPatchManager:
    def __init__(self, cfg, timeout: int = 120):
        self.cfg = cfg
        self.timeout = timeout
        self.token = None
        self.sesion = sesion_con_reintentos()
        self.sesion.verify = cfg.verificar_ssl
        self.sesion.headers.update({"Accept": "application/json"})

    def autenticar(self):
        if getattr(self.cfg, "authtoken", ""):
            self.token = self.cfg.authtoken
            self.sesion.headers["Authorization"] = self.token
            log.info("Patch Manager: usando API Key preconfigurada")
            return self.token

        if not self.cfg.usuario:
            raise RuntimeError(
                "Patch Manager sin credenciales. Define PMP_AUTHTOKEN (API Key) "
                "o PMP_USUARIO/PMP_CLAVE en el .env")

        url = f"{self.cfg.base_url.rstrip('/')}{RUTA_LOGIN}"
        clave_b64 = base64.b64encode(self.cfg.clave.encode()).decode()
        respuesta = self.sesion.post(
            url,
            params={"username": self.cfg.usuario, "password": clave_b64,
                    "auth_type": self.cfg.tipo_auth},
            timeout=self.timeout)
        respuesta.raise_for_status()

        token = self._buscar_token(respuesta.json())
        if not token:
            raise RuntimeError(
                "No se obtuvo auth_token. Si tienes 2FA activo el login por API "
                "no funciona: genera una API Key en Admin > API Key Management.")
        self.token = token
        self.sesion.headers["Authorization"] = token
        log.info("Patch Manager: autenticacion exitosa")
        return token

    @staticmethod
    def _buscar_token(nodo):
        """El token viene anidado en auth_data y el guion varia entre builds."""
        claves = {"auth_token", "auth-token", "authtoken", "AUTHTOKEN"}
        if isinstance(nodo, dict):
            for clave, valor in nodo.items():
                if clave in claves and isinstance(valor, str) and valor:
                    return valor
                encontrado = ExtractorPatchManager._buscar_token(valor)
                if encontrado:
                    return encontrado
        elif isinstance(nodo, list):
            for elemento in nodo:
                encontrado = ExtractorPatchManager._buscar_token(elemento)
                if encontrado:
                    return encontrado
        return None

    @staticmethod
    def _cuerpo(payload):
        if not isinstance(payload, dict):
            return {}
        for clave in ("message_response", "MessageResponse"):
            if isinstance(payload.get(clave), dict):
                return payload[clave]
        return payload

    def extraer(self, por_pagina: int = MAX_PAGELIMIT, max_paginas: int = 200):
        if not self.token:
            self.autenticar()
        por_pagina = min(por_pagina, MAX_PAGELIMIT)
        url = f"{self.cfg.base_url.rstrip('/')}{RUTA_EQUIPOS}"

        equipos, pagina, total = [], 1, None
        while pagina <= max_paginas:
            respuesta = self.sesion.get(
                url, params={"page": pagina, "pagelimit": por_pagina},
                timeout=self.timeout)
            respuesta.raise_for_status()
            cuerpo = self._cuerpo(respuesta.json())

            if total is None:
                total = cuerpo.get("total") or cuerpo.get("Total")

            lote = cuerpo.get("computers") or cuerpo.get("Computers") or []
            if not lote:
                break
            equipos.extend(lote)
            log.info("Patch Manager: pagina %s -> %s registros (acumulado %s de %s)",
                     pagina, len(lote), len(equipos), total or "?")

            if len(lote) < por_pagina or (total and len(equipos) >= int(total)):
                break
            pagina += 1

        log.info("Patch Manager: %s equipos extraidos", len(equipos))
        return [self._mapear(e) for e in equipos]

    @staticmethod
    def _entero(valor):
        try:
            return int(valor)
        except (TypeError, ValueError):
            return None

    def _mapear(self, r: dict) -> dict:
        nombre = (limpio(r.get("resource_name")) or limpio(r.get("full_name"))
                  or limpio(r.get("fqdn_name")))
        host = normalizar_host(nombre)

        contacto = parsear_fecha(r.get("agent_last_contact_time"))
        instalado_en = parsear_fecha(r.get("agent_installed_on"))
        arranque = parsear_fecha(r.get("agent_last_bootup_time"))

        cod_inst = self._entero(r.get("installation_status"))
        cod_vivo = self._entero(r.get("computer_live_status"))

        serial_crudo = limpio(r.get("managedcomputerextn.service_tag"))
        serial = unquote(serial_crudo).strip() if serial_crudo else None

        return {
            "host": host,
            "host_original": nombre,
            "fqdn": limpio(r.get("fqdn_name")),
            "resource_id": r.get("resource_id"),
            # Distincion clave: presencia en SoM != agente instalado
            "agente_instalado": cod_inst == INSTALADO,
            "codigo_instalacion": cod_inst,
            "estado_instalacion": ESTADO_INSTALACION.get(cod_inst, "Desconocido"),
            "codigo_vivo": cod_vivo,
            "estado_vivo": ESTADO_VIVO.get(cod_vivo, "Desconocido"),
            "ultimo_contacto": contacto.isoformat() if contacto else None,
            "dias_sin_contacto": dias_desde(contacto),
            "agente_instalado_en": instalado_en.isoformat() if instalado_en else None,
            "ultimo_arranque": arranque.isoformat() if arranque else None,
            "version_agente": limpio(r.get("agent_version")),
            "sistema_operativo": limpio(r.get("os_name")),
            "version_so": limpio(r.get("os_version")),
            "service_pack": limpio(r.get("service_pack")),
            "arquitectura": limpio(r.get("processorarchtype.processor_arch_name")),
            "dominio": limpio(r.get("domain_netbios_name")),
            "oficina": limpio(r.get("branch_office_name")),
            "usuarios": lista_csv(r.get("agent_logged_on_users")),
            "observaciones": limpio(r.get("remarks")),
            "etiqueta_estado": limpio(r.get("status_label")),
            "managed_status": r.get("managed_status"),
            "agent_status": r.get("managedcomputer.agent_status"),
            # Solo auditoria: NO usar como llave
            "serial": serial,
            "macs": [m.upper().replace(":", "") for m in lista_csv(r.get("mac_address"))],
            "ips": lista_csv(r.get("ip_address")),
            "ip": (lista_csv(r.get("ip_address")) or [None])[0],
            "parches_faltantes": None,   # SoM no lo devuelve
            "tipo_equipo": clasificar_tipo(host),
            "es_virtual": es_virtual(host),
        }
