"""Validacion de usuario, clave y grupos contra el Domain Controller por LDAPS. La clave solo viaja en el bind; nunca se guarda ni se registra."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from .config import Settings

log = logging.getLogger("aiops.ldap")
USUARIO_OK = re.compile(r"^[A-Za-z0-9._@-]{1,64}$")
CADENA = "1.2.840.113556.1.4.1941"  # LDAP_MATCHING_RULE_IN_CHAIN: incluye grupos anidados


class ErrorCredenciales(Exception):
    """El DC rechazo el bind (clave mala, cuenta deshabilitada, expirada o bloqueada)."""


class ErrorRed(Exception):
    """El DC no respondio o el certificado no valida."""


@dataclass(frozen=True)
class ResultadoLogin:
    ok: bool
    usuario: str = ""
    rol: str = ""
    motivo: str = ""  # "", credenciales, sin_permiso, no_disponible, entrada_invalida


def _escapar(v: str) -> str:
    """Escape de valores en filtros LDAP (RFC 4515)."""
    return v.replace("\\", "\\5c").replace("*", "\\2a").replace("(", "\\28").replace(")", "\\29").replace("\0", "\\00")


def _fabrica_ldap3(s: Settings):
    """Unica funcion que importa ldap3 (las pruebas inyectan otra fabrica)."""
    def abrir(servidor: str, usuario_bind: str, clave: str):
        import ssl

        from ldap3 import Connection, Server, Tls
        from ldap3.core.exceptions import LDAPBindError, LDAPException, LDAPInvalidCredentialsResult
        try:
            tls = Tls(validate=ssl.CERT_REQUIRED, ca_certs_file=s.ldap_ca_file or None, valid_names=[servidor])  # valid_names: sin el, ldap3 no compara el nombre
            srv = Server(servidor, port=s.ldap_puerto, use_ssl=True, tls=tls, get_info="NO_INFO", connect_timeout=10)
            return Connection(srv, user=usuario_bind, password=clave, auto_bind=True, receive_timeout=10)
        except (LDAPBindError, LDAPInvalidCredentialsResult) as exc:
            raise ErrorCredenciales() from exc
        except (LDAPException, OSError) as exc:
            raise ErrorRed(str(exc)) from exc
    return abrir


class Directorio:
    def __init__(self, s: Settings, fabrica=None):
        self.s, self._abrir = s, fabrica or _fabrica_ldap3(s)

    def autenticar(self, usuario: str, clave: str) -> ResultadoLogin:
        # Clave vacia = bind anonimo, que "funciona": se corta antes de tocar la red.
        if not USUARIO_OK.fullmatch(usuario or "") or not (clave or "").strip():
            return ResultadoLogin(False, motivo="entrada_invalida")
        upn = usuario if "@" in usuario else f"{usuario}@{self.s.ldap_sufijo_upn}"
        for servidor in self.s.ldap_servidores:
            try:
                conn = self._abrir(servidor, upn, clave)
            except ErrorCredenciales:
                return ResultadoLogin(False, motivo="credenciales")  # no probar otro DC: sumaria fallos en AD
            except ErrorRed as exc:
                log.warning("LDAP: %s no responde (%s)", servidor, exc)
                continue
            try:
                return self._rol(conn, usuario, upn)
            finally:
                conn.unbind()
        return ResultadoLogin(False, motivo="no_disponible")

    def _rol(self, conn, usuario: str, upn: str) -> ResultadoLogin:
        s = self.s
        nombre = upn.split("@")[0].lower()
        # Sin "@" se entro como usuario@dominio: AD lo acepta aunque el UPN de la cuenta sea otro (@elcatador.com), asi que se busca por nombre de cuenta.
        buscar = f"userPrincipalName={_escapar(usuario)}" if "@" in usuario else f"sAMAccountName={_escapar(usuario)}"
        if not conn.search(s.ldap_base_dn, f"(&(objectClass=user)({buscar}))", attributes=["distinguishedName"]):
            return ResultadoLogin(False, nombre, motivo="sin_permiso")
        dn = _escapar(conn.entries[0].entry_dn)
        for rol, grupo in (("admin", s.ldap_grupo_admin_dn), ("viewer", s.ldap_grupo_viewer_dn)):
            if conn.search(grupo, f"(&(objectClass=group)(member:{CADENA}:={dn}))", attributes=["cn"]):
                return ResultadoLogin(True, nombre, rol)
        return ResultadoLogin(False, nombre, motivo="sin_permiso")
