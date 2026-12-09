"""
Fuente: Microsoft Entra ID (Graph) - cliente HTTP y consolidacion, un tenant a la vez.

Dos formas de obtener el estado MFA (MFA_FUENTE en el .env):
  metodos  (por defecto)  GET /users + /users/{id}/authentication/methods via $batch   -> NO requiere licencia P1/P2
  informe                 GET /users + /reports/authenticationMethods/userRegistrationDetails -> requiere Entra ID P1/P2

Permisos de APLICACION (no Delegated) con consentimiento de administrador en CADA tenant:
  metodos : User.Read.All, UserAuthenticationMethod.Read.All  (+ opcional RoleManagement.Read.Directory para admins)
  informe : User.Read.All, AuditLog.Read.All
  ambos   : Policy.Read.All para el estado MFA por usuario (perUserMfaState, beta); sin el, la guardia no publica
            MailboxSettings.Read para el tipo de buzon (userPurpose); sin el, la guardia no publica
"""
from __future__ import annotations

import logging
import os
import time
from typing import Iterator

import requests

log = logging.getLogger("mfa.graph")

SELECT_USERS = ("id,displayName,userPrincipalName,mail,accountEnabled,userType,onPremisesSyncEnabled,"
                "assignedLicenses,createdDateTime,jobTitle,department")


class GraphError(Exception):
    """Error ya sanitizado (nunca incluye el client secret ni el token)."""


class Graph:
    def __init__(self, tenant_id: str, client_id: str, client_secret: str, *, timeout: int = 60,
                 reintentos: int = 5, sesion: requests.Session | None = None):
        self.tenant_id, self.client_id, self._secret = tenant_id, client_id, client_secret
        self.timeout, self.reintentos = timeout, reintentos
        self.s = sesion or requests.Session()
        self._token, self._expira = None, 0.0
        self.base = os.environ.get("GRAPH_BASE", "https://graph.microsoft.com").rstrip("/")
        self.login = os.environ.get("LOGIN_BASE", "https://login.microsoftonline.com").rstrip("/")

    # ---------------------------------------------------------------- token
    def _obtener_token(self) -> str:
        if self._token and time.time() < self._expira - 120:
            return self._token
        try:
            r = self.s.post(f"{self.login}/{self.tenant_id}/oauth2/v2.0/token", timeout=self.timeout, data={
                "client_id": self.client_id, "client_secret": self._secret,
                "scope": "https://graph.microsoft.com/.default", "grant_type": "client_credentials"})
        except requests.RequestException as e:
            raise GraphError(f"Sin conexion con login.microsoftonline.com: {type(e).__name__}") from e
        if r.status_code != 200:
            try:
                err = r.json().get("error_description", "") or r.json().get("error", "")
            except ValueError:
                err = r.text[:200]
            raise GraphError(f"No se obtuvo token del tenant {self.tenant_id}: HTTP {r.status_code} "
                             f"{err.splitlines()[0] if err else ''}")
        j = r.json()
        self._token, self._expira = j["access_token"], time.time() + int(j.get("expires_in", 3600))
        return self._token

    # ------------------------------------------------------------ peticiones
    def _pedir(self, metodo: str, url: str, cuerpo: dict | None = None) -> dict:
        espera = 2.0
        for intento in range(1, self.reintentos + 1):
            try:
                r = self.s.request(metodo, url, json=cuerpo, timeout=self.timeout,
                                   headers={"Authorization": f"Bearer {self._obtener_token()}"})
            except requests.RequestException as e:
                if intento == self.reintentos:
                    raise GraphError(f"Sin conexion con Graph: {type(e).__name__}") from e
                time.sleep(espera); espera *= 2
                continue
            if r.status_code == 200:
                try:
                    return r.json()
                except ValueError as e:  # 200 con JSON roto: se reintenta. El cuerpo lleva datos de usuarios y no va al log.
                    detalle = f"{url.split('?')[0].replace(self.base, '')}: {e.msg} (caracter {e.pos})"
                    if intento == self.reintentos:
                        raise GraphError(f"Graph devolvio JSON ilegible en {detalle}") from None
                    log.warning("Graph devolvio JSON ilegible en %s, reintento %s/%s", detalle, intento, self.reintentos)
                    time.sleep(espera); espera *= 2
                    continue
            if r.status_code == 401 and intento == 1:                      # token caducado: renovar una vez
                self._token = None
                continue
            if r.status_code in (429, 500, 502, 503, 504) and intento < self.reintentos:
                try:
                    pausa = float(r.headers.get("Retry-After", espera))
                except ValueError:
                    pausa = espera
                log.warning("Graph respondio %s, reintento %s/%s en %.0fs", r.status_code, intento, self.reintentos, pausa)
                time.sleep(min(pausa, 120)); espera *= 2
                continue
            try:
                e = r.json().get("error", {})
                msg = f"{e.get('code', '')}: {e.get('message', '')}"
            except ValueError:
                msg = r.text[:200]
            if r.status_code == 403:
                msg += ("  (los permisos deben ser de tipo APLICACION, no Delegated, con consentimiento de administrador; "
                        "ver docs/MFA.md)")
            raise GraphError(f"Graph HTTP {r.status_code} en {url.split('?')[0].replace(self.base, '')}: {msg}")
        raise GraphError("Graph: reintentos agotados")

    def _get(self, url: str) -> dict:
        return self._pedir("GET", url)

    def post_json(self, url: str, cuerpo: dict) -> dict:
        return self._pedir("POST", url, cuerpo)

    def paginar(self, url: str) -> Iterator[dict]:
        while url:
            j = self._get(url)
            yield from j.get("value", [])
            url = j.get("@odata.nextLink")

    # --------------------------------------------------------------- datos
    def usuarios(self) -> list[dict]:
        self._usuarios = list(self.paginar(f"{self.base}/v1.0/users?$select={SELECT_USERS}&$top=999"))
        return self._usuarios

    def registro_mfa(self) -> list[dict]:
        """Registros con la forma de userRegistrationDetails, salga de donde salga, mas perUserMfaState."""
        from fuente_metodos_mfa import estados_mfa, registro_por_metodos, tipos_buzon
        usuarios = getattr(self, "_usuarios", None)
        if usuarios is None:
            usuarios = self.usuarios()
        if os.environ.get("MFA_FUENTE", "metodos").strip().lower() == "informe":
            registros = list(self.paginar(f"{self.base}/v1.0/reports/authenticationMethods/userRegistrationDetails"))
        else:
            registros = registro_por_metodos(self, usuarios)
        estados, buzones = estados_mfa(self, usuarios), tipos_buzon(self, usuarios) or {}
        for r in registros:
            r["perUserMfaState"] = estados.get(r.get("id"))
            r["userPurpose"] = buzones.get(r.get("id"))
        return registros


def consolidar(usuarios: list[dict], registros: list[dict]) -> tuple[list[dict], dict]:
    """Une /users con los registros por id. Devuelve (filas, metricas)."""
    reg = {r.get("id"): r for r in registros if r.get("id")}
    filas, sin_registro = [], 0
    for u in usuarios:
        r = reg.get(u.get("id"))
        tipo = (u.get("userType") or "Member").strip()
        habilitado = bool(u.get("accountEnabled"))
        if r is None and habilitado and tipo.lower() != "guest":
            sin_registro += 1
        metodos = (r or {}).get("methodsRegistered") or []
        filas.append({
            "user_id": u["id"], "upn": u.get("userPrincipalName") or "", "correo": u.get("mail") or "",
            "nombre": u.get("displayName") or "",
            "tipo_usuario": "Guest" if tipo.lower() == "guest" else "Member",
            "habilitado": habilitado, "sincronizado_ad": bool(u.get("onPremisesSyncEnabled")),
            "con_licencia": bool(u.get("assignedLicenses")), "creado_en": u.get("createdDateTime") or None,
            "cargo": u.get("jobTitle") or None, "departamento": u.get("department") or None,
            "es_admin": bool((r or {}).get("isAdmin")),
            "mfa_registrado": bool((r or {}).get("isMfaRegistered")),
            "mfa_capaz": bool((r or {}).get("isMfaCapable")),
            "sin_contrasena": bool((r or {}).get("isPasswordlessCapable")),
            "estado_mfa": str((r or {}).get("perUserMfaState") or "desconocido").lower(),
            "tipo_buzon": str((r or {}).get("userPurpose") or "desconocido").lower(),
            "metodo_predeterminado": (r or {}).get("defaultMfaMethod") or None,
            "metodos": ",".join(sorted(m for m in metodos if m))[:400] or None,
            "sin_datos_registro": r is None,
            "registro_actualizado": ((r or {}).get("lastUpdatedDateTime") or None),
        })
    alcance = sum(1 for f in filas if f["habilitado"] and f["tipo_usuario"] == "Member")
    return filas, {"usuarios": len(filas), "en_alcance": alcance, "registros": len(registros), "sin_datos_registro": sin_registro}
