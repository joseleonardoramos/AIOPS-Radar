"""Usuarios de ADManager para el alcance de MFA (CLAUDE §9.3.1).

Lee GET /api/v2/users de los dominios de ADM_DOMINIOS_USUARIOS, cruza con los usuarios de Entra
(primero por correo, luego por UPN) y clasifica cada cuenta de Entra:
  en_alcance       activa en AD y dentro de la OU de su tenant
  ad_fuera_de_ou   existe en AD pero fuera de las OU de alcance
  ad_deshabilitado existe en AD pero la cuenta esta deshabilitada
  solo_nube        no hay coincidencia en AD
El cruce usa todos los usuarios de los dominios; el filtro de OU se aplica despues.
Sin base de datos: el resultado lo consume la carga de MFA.
"""
import json
import ssl
import urllib.parse
import urllib.request

# OU de alcance por tenant (aprobado 2026-12-04)
OUS = {"El Catador": "OU=ElCatador,DC=elcatador,DC=local", "Bona": "OU=Bona SA,DC=bona,DC=com,DC=do"}
CAMPOS = "DISTINGUISHED_NAME,LOGON_NAME,EMAIL_ADDRESS,DOMAIN_NAME,USER_ACCOUNT_CONTROL"
BIT_DESHABILITADA = 0x2          # userAccountControl: ACCOUNTDISABLE
PAGINA = 100                     # limite por peticion (CLAUDE: limit <= 100)


def tenant_de(dn):
    """Nombre del tenant si el DN esta dentro de una OU de alcance; None si no."""
    dn = (dn or "").lower()
    for nombre, ou in OUS.items():
        if dn.endswith("," + ou.lower()):
            return nombre
    return None


def habilitado(uac):
    """userAccountControl llega como texto; el bit 0x2 indica cuenta deshabilitada."""
    return not (int(uac or 0) & BIT_DESHABILITADA)


def normalizar(r):
    upn = (r.get("LOGON_NAME") or "").strip()
    return {
        "upn": "" if upn in ("", "-") else upn,          # LOGON_NAME puede venir como '-'
        "correo": (r.get("EMAIL_ADDRESS") or "").strip(),
        "dominio": r.get("DOMAIN_NAME"),
        "tenant": tenant_de(r.get("DISTINGUISHED_NAME")),
        "habilitado": habilitado(r.get("USER_ACCOUNT_CONTROL")),
    }


def cruzar(entra, ad):
    """entra: [{upn, correo}] del modulo de MFA. ad: usuarios normalizados (todos los dominios)."""
    por_correo, por_upn = {}, {}
    for u in ad:
        if u["correo"]:
            por_correo.setdefault(u["correo"].lower(), u)
        if u["upn"]:
            por_upn.setdefault(u["upn"].lower(), u)
    salida = []
    for e in entra:
        correo = (e.get("correo") or "").strip().lower()
        upn = (e.get("upn") or "").strip().lower()
        m, criterio = (por_correo.get(correo), "correo") if correo else (None, None)
        if m is None and upn:
            m, criterio = por_upn.get(upn), "upn"
        if m is None:
            cat, tenant = "solo_nube", None
        elif m["tenant"] is None:
            cat, tenant = "ad_fuera_de_ou", None
        elif not m["habilitado"]:
            cat, tenant = "ad_deshabilitado", m["tenant"]
        else:
            cat, tenant = "en_alcance", m["tenant"]
        salida.append({"upn": e.get("upn") or "", "correo": e.get("correo") or "",
                       "categoria": cat, "tenant": tenant, "criterio": criterio})
    return salida


def leer_usuarios(base_url, token, dominios, verificar_ssl=True, pedir=None):
    """Pagina GET /api/v2/users para los dominios dados. `pedir(desde)` se inyecta en las pruebas."""
    if pedir is None:
        ctx = ssl.create_default_context()
        if not verificar_ssl:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE

        def pedir(desde):
            q = urllib.parse.urlencode({"domains": dominios, "limit": PAGINA, "from": desde, "fields": CAMPOS})
            req = urllib.request.Request(f"{base_url.rstrip('/')}/api/v2/users?{q}", headers={
                "Authorization": token, "X-Module": "External API", "Accept": "application/json"})
            with urllib.request.urlopen(req, context=ctx, timeout=120) as r:
                return json.load(r)

    usuarios, desde = [], 1
    while True:
        d = pedir(desde)
        recs = d.get("data", [])
        usuarios += recs
        total = int((d.get("meta") or {}).get("total_no_of_objects", 0))
        if not recs or len(usuarios) >= total:
            break
        desde += len(recs)
    return [normalizar(r) for r in usuarios]


__all__ = ["OUS", "tenant_de", "habilitado", "normalizar", "cruzar", "leer_usuarios"]
