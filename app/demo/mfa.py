"""Mundo MFA para el modo demo y las pruebas (CLAUDE.md §10 P2-14/P2-15).

Igual que mundo.py y parches.py: NO escribe filas SQL a mano. Fabrica respuestas CRUDAS de Microsoft Graph (/users y el
registro de metodos) y de ADManager (/api/v2/users) y las pasa por consolidar, aplicar_alcance y mfa_sql.cargar REALES.
Lo que llega a la base demo es lo que produciria mfa_main.py con esos datos. Hay de todo lo que la pestana muestra:
invitados, deshabilitados, solo nube, fuera de OU, buzones no personales, administradores y las tres causas de "sin MFA".
"""
from __future__ import annotations

import datetime as dt
import uuid
import zlib

from . import mundo

DIAS_MFA = 14
TENANTS = (  # clave, nombre, sufijo UPN, OU de alcance (cruce_usuarios_ad.OUS), usuarios
    ("catador", "El Catador", "elcatador.com", "OU=ElCatador,DC=elcatador,DC=local", 90),
    ("bona", "Bona", "bona.com.do", "OU=Bona SA,DC=bona,DC=com,DC=do", 45),
)
DEPARTAMENTOS = ("Ventas", "Finanzas", "Operaciones", "Logistica", "TI", "Recursos Humanos", None)
FUERTES = (["microsoftAuthenticatorPush", "softwareOneTimePasscode"], ["microsoftAuthenticatorPush"], ["fido2SecurityKey", "windowsHelloForBusiness"])


def _h(*partes, mod: int) -> int:
    """Valor estable: la misma semilla siempre produce el mismo mundo."""
    return zlib.crc32("|".join(map(str, partes)).encode()) % mod


def _perfil(clave: str, i: int) -> dict:
    """Que es el usuario i del tenant (no cambia con los dias)."""
    p = {"invitado": i % 15 == 14, "apagado": i % 23 == 22, "buzon": "shared" if i % 13 == 12 else "room" if i % 29 == 28 else "user",
         "solo_nube": i % 9 == 8, "fuera_ou": i % 31 == 30, "ad_apagado": i % 37 == 36, "admin": i % 11 == 5}
    p["adopta"] = _h(clave, i, "adopta", mod=DIAS_MFA * 3)   # dia en que completa MFA; los que pasan de DIAS_MFA siguen sin MFA
    p["causa"] = ("sin_metodo", "sin_registrar", "estado_off")[_h(clave, i, "causa", mod=3)]
    return p


def _graph(clave: str, sufijo: str, i: int, p: dict, dia: int) -> tuple[dict, dict]:
    """Un usuario de /users y su registro de metodos para el dia `dia` (0 = el mas antiguo)."""
    uid = str(uuid.UUID(int=zlib.crc32(f"{clave}{i}".encode()) << 64 | i))
    upn = f"usuario{i:03d}@{sufijo}" if not p["invitado"] else f"externo{i:03d}_proveedor.com#EXT#@{sufijo}"
    u = {"id": uid, "userPrincipalName": upn, "mail": upn if not p["invitado"] else None,
         "displayName": f"Usuario {i:03d} ({clave})", "userType": "Guest" if p["invitado"] else "Member",
         "accountEnabled": not p["apagado"], "onPremisesSyncEnabled": not (p["solo_nube"] or p["invitado"]),
         "assignedLicenses": [{"skuId": "demo"}] if i % 4 else [], "createdDateTime": f"20{20 + i % 6}-0{1 + i % 9}-15T12:00:00Z",
         "jobTitle": None if i % 7 == 6 else ("Analista", "Coordinador", "Gerente", "Asistente")[i % 4],
         "department": DEPARTAMENTOS[i % len(DEPARTAMENTOS)]}
    ok = dia >= p["adopta"]
    metodos = FUERTES[i % 3] if ok or p["causa"] == "estado_off" else (["email"] if i % 2 else [])
    r = {"id": uid, "isAdmin": p["admin"], "isMfaRegistered": bool(metodos), "isMfaCapable": ok or p["causa"] == "estado_off",
         "isPasswordlessCapable": metodos == FUERTES[2], "methodsRegistered": metodos,
         "defaultMfaMethod": "microsoftAuthenticatorPush" if "microsoftAuthenticatorPush" in metodos else None,
         "perUserMfaState": "enforced" if ok and i % 2 else "enabled" if ok or p["causa"] == "sin_registrar" else "disabled",
         "userPurpose": p["buzon"], "lastUpdatedDateTime": "2026-12-01T10:00:00Z"}
    return u, r


def _ad(clave: str, sufijo: str, ou: str, i: int, p: dict) -> dict | None:
    """Registro crudo de ADManager (/api/v2/users) o None si la cuenta solo existe en la nube."""
    if p["solo_nube"] or p["invitado"]:
        return None
    contenedor = f"OU=Otros,{ou.split(',', 1)[1]}" if p["fuera_ou"] else f"OU=Usuarios,{ou}"
    return {"DISTINGUISHED_NAME": f"CN=Usuario {i:03d},{contenedor}", "LOGON_NAME": f"usuario{i:03d}@{sufijo}",
            "EMAIL_ADDRESS": f"usuario{i:03d}@{sufijo}", "DOMAIN_NAME": sufijo, "USER_ACCOUNT_CONTROL": "514" if p["ad_apagado"] else "66048"}


def build(conn, hoy: dt.date, dias: int = DIAS_MFA) -> int:
    """Carga `dias` snapshots MFA por tenant con el codigo real de mfa_main. Devuelve las filas cargadas."""
    mundo.extractores()                                  # pone extractores/ en sys.path
    import cruce_usuarios_ad as cu
    import mfa_main
    import mfa_sql
    from fuente_entra_mfa import consolidar

    total = 0
    for clave, nombre, sufijo, ou, n in TENANTS:
        perfiles = [_perfil(clave, i) for i in range(n)]
        ad_users = [cu.normalizar(r) for i, p in enumerate(perfiles) if (r := _ad(clave, sufijo, ou, i, p))]
        for d in range(dias):
            fecha = (hoy - dt.timedelta(days=dias - 1 - d)).isoformat()
            usuarios, registros = zip(*(_graph(clave, sufijo, i, p, d) for i, p in enumerate(perfiles)))
            filas, _ = consolidar(list(usuarios), list(registros))
            mfa_main.aplicar_alcance(filas, ad_users)
            total += mfa_sql.cargar(conn, clave, nombre, fecha, filas)
    return total
