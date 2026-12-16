"""
Fuente MFA SIN licencia Entra ID P1/P2.

En lugar del informe /reports/authenticationMethods/userRegistrationDetails (exige P1/P2) lee los metodos
de cada usuario con  GET /users/{id}/authentication/methods , agrupados de 20 en 20 con /$batch.
Devuelve registros con la MISMA forma que userRegistrationDetails, asi consolidar() y todo lo demas no cambia.

Permisos de APLICACION (no Delegated) + consentimiento de administrador, en cada tenant:
  User.Read.All                       (lista de usuarios)
  UserAuthenticationMethod.Read.All   (metodos de cada usuario)
  RoleManagement.Read.Directory       (OPCIONAL: marcar administradores; sin el, nadie sale como admin)
  Policy.Read.All                     (estado MFA por usuario, perUserMfaState; sin el la guardia de mfa_main no publica)
  MailboxSettings.Read                (tipo de buzon, userPurpose; sin el la guardia de mfa_main no publica)
"""
from __future__ import annotations

import logging
import os
import time

from fuente_entra_mfa import GraphError

log = logging.getLogger("mfa.metodos")

# @odata.type de Graph -> nombre igual al de userRegistrationDetails (la pantalla ya los traduce y marca los debiles)
TIPOS = {
    "microsoftAuthenticatorAuthenticationMethod": "microsoftAuthenticatorPush",
    "softwareOathAuthenticationMethod": "softwareOneTimePasscode",
    "hardwareOathAuthenticationMethod": "hardwareOneTimePasscode",
    "fido2AuthenticationMethod": "fido2SecurityKey",
    "windowsHelloForBusinessAuthenticationMethod": "windowsHelloForBusiness",
    "platformCredentialAuthenticationMethod": "macOsSecureEnclaveKey",
    "emailAuthenticationMethod": "email",
    "temporaryAccessPassAuthenticationMethod": "temporaryAccessPass",
    "passwordAuthenticationMethod": None,                       # la contrasena no es un segundo factor
}
TELEFONO = {"mobile": "mobilePhone", "alternateMobile": "alternateMobilePhone", "office": "officePhone"}
# Que metodos cuentan como "puede hacer MFA". El correo y el TAP nunca cuentan.
FUERTES_DEFECTO = ("microsoftAuthenticatorPush,softwareOneTimePasscode,hardwareOneTimePasscode,fido2SecurityKey,"
                   "windowsHelloForBusiness,macOsSecureEnclaveKey,mobilePhone,alternateMobilePhone,officePhone")
SIN_CONTRASENA = {"fido2SecurityKey", "windowsHelloForBusiness", "macOsSecureEnclaveKey"}


def metodos_validos() -> set[str]:
    return {m.strip() for m in os.environ.get("MFA_METODOS_VALIDOS", FUERTES_DEFECTO).split(",") if m.strip()}


def traducir(metodos: list[dict]) -> list[str]:
    out = set()
    for m in metodos:
        tipo = str(m.get("@odata.type", "")).rsplit(".", 1)[-1]
        if tipo == "phoneAuthenticationMethod":
            out.add(TELEFONO.get(m.get("phoneType"), "mobilePhone"))
        elif TIPOS.get(tipo):
            out.add(TIPOS[tipo])
        elif tipo not in TIPOS and tipo:
            out.add(tipo)                                             # metodo nuevo de Microsoft: se muestra tal cual
    return sorted(out)


def _batch(g, ids: list[str], ruta: str = "authentication/methods", version: str = "v1.0",
           clave: str | None = "value", permiso: str = "UserAuthenticationMethod.Read.All") -> dict:
    """Un POST /$batch con hasta 20 usuarios. Reintenta solo los que vuelvan 429/5xx. None = no se pudo leer.
    clave=None devuelve el cuerpo completo de cada respuesta."""
    pendientes, resultado, espera = list(ids), {}, 2.0
    for intento in range(1, g.reintentos + 1):
        cuerpo = {"requests": [{"id": str(i), "method": "GET", "url": f"/users/{u}/{ruta}"}
                               for i, u in enumerate(pendientes)]}
        resp = g.post_json(f"{g.base}/{version}/$batch", cuerpo)
        por_id = {r["id"]: r for r in resp.get("responses", [])}
        reintentar, pausa = [], 0.0
        for i, u in enumerate(pendientes):
            r = por_id.get(str(i), {})
            st = int(r.get("status", 0))
            if st == 200:
                cuerpo_u = r.get("body", {})
                resultado[u] = cuerpo_u.get(clave, []) if clave else cuerpo_u
            elif st in (429, 500, 502, 503, 504) and intento < g.reintentos:
                reintentar.append(u)
                try:
                    pausa = max(pausa, float((r.get("headers") or {}).get("Retry-After", espera)))
                except ValueError:
                    pausa = max(pausa, espera)
            elif st == 403:
                raise GraphError(f"Graph HTTP 403 leyendo {ruta}: falta el permiso de APLICACION "
                                 f"{permiso} (con consentimiento de administrador)")
            else:
                resultado[u] = None
                if st != 404:
                    log.warning("No se pudieron leer los metodos de %s (HTTP %s)", u, st)
        if not reintentar:
            return resultado
        log.warning("Graph limito %s usuarios, reintento %s/%s en %.0fs", len(reintentar), intento, g.reintentos, pausa)
        time.sleep(min(pausa, 120)); espera *= 2
        pendientes = reintentar
    for u in pendientes:
        resultado[u] = None
    return resultado


def admins(g) -> set[str]:
    """Ids de usuarios con algun rol de directorio activo. Sin el permiso opcional (403) devuelve vacio y avisa;
    cualquier otro fallo sube: publicar cero administradores por un 503 ocultaria a los que no tienen MFA."""
    try:
        roles = list(g.paginar(f"{g.base}/v1.0/directoryRoles?$select=id"))
        ids = set()
        for r in roles:
            for m in g.paginar(f"{g.base}/v1.0/directoryRoles/{r['id']}/members?$select=id"):
                if str(m.get("@odata.type", "")).endswith("user"):
                    ids.add(m["id"])
        return ids
    except GraphError as e:
        if "HTTP 403" not in str(e):
            raise
        log.warning("Sin permiso para leer roles (RoleManagement.Read.Directory): no se marcaran administradores. %s",
                    str(e).split(":")[0])
        return set()


def _ids_en_alcance(usuarios: list[dict]) -> list[str]:
    """Habilitados y no invitados: los demas no cuentan y ahorra llamadas."""
    return [u["id"] for u in usuarios if u.get("accountEnabled") and str(u.get("userType") or "").lower() != "guest"]


def estados_mfa(g, usuarios: list[dict]) -> dict[str, str]:
    """perUserMfaState (disabled | enabled | enforced) por usuario, de beta /authentication/requirements.
    Exige el permiso de APLICACION Policy.Read.All. Sin el devuelve {} y avisa: la guardia de mfa_main lo detecta."""
    ids, estados = _ids_en_alcance(usuarios), {}
    try:
        for i in range(0, len(ids), 20):
            leidos = _batch(g, ids[i:i + 20], "authentication/requirements", "beta", None, "Policy.Read.All")
            for uid, cuerpo in leidos.items():
                if cuerpo and cuerpo.get("perUserMfaState"):
                    estados[uid] = str(cuerpo["perUserMfaState"]).lower()
    except GraphError as e:
        log.warning("No se pudo leer el estado MFA por usuario: %s", e)
        return {}
    return estados


def tipos_buzon(g, usuarios: list[dict]) -> dict[str, str] | None:
    """userPurpose de /mailboxSettings (user | shared | room | equipment | others | linked) por usuario, o 'sin_buzon'.
    Exige el permiso de APLICACION MailboxSettings.Read. Sin el devuelve None y avisa: la guardia de mfa_main lo detecta."""
    ids, tipos = _ids_en_alcance(usuarios), {}
    try:
        for i in range(0, len(ids), 20):
            leidos = _batch(g, ids[i:i + 20], "mailboxSettings", "v1.0", None, "MailboxSettings.Read")
            for uid, cuerpo in leidos.items():
                tipos[uid] = str((cuerpo or {}).get("userPurpose") or "sin_buzon").lower()   # 404: sin buzon de Exchange
    except GraphError as e:
        log.warning("No se pudo leer el tipo de buzon: %s", e)
        return None
    return tipos


def registro_por_metodos(g, usuarios: list[dict]) -> list[dict]:
    """Solo consulta a los usuarios EN ALCANCE (habilitados, no invitados): los demas no cuentan y ahorra llamadas."""
    validos = metodos_validos()
    ids = _ids_en_alcance(usuarios)
    adm = admins(g)
    registros = []
    for i in range(0, len(ids), 20):
        for uid, metodos in _batch(g, ids[i:i + 20]).items():
            if metodos is None:
                continue                                              # queda como "sin datos": lo vigila la guardia
            nombres = traducir(metodos)
            fuertes = [m for m in nombres if m in validos]
            registros.append({
                "id": uid, "isAdmin": uid in adm, "methodsRegistered": nombres,
                "isMfaRegistered": bool([m for m in nombres if m not in ("email", "temporaryAccessPass")]),
                "isMfaCapable": bool(fuertes), "isPasswordlessCapable": any(m in SIN_CONTRASENA for m in nombres),
                "defaultMfaMethod": None, "lastUpdatedDateTime": None,
            })
        if (i // 20) % 10 == 9:
            log.info("Metodos leidos: %s/%s usuarios", min(i + 20, len(ids)), len(ids))
    return registros
