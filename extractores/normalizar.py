"""
Normalizacion de hostnames, fechas, OUs y clasificacion de equipos.

REGLA DE ORO: normalizar_host() se aplica en las TRES ramas de extraccion,
nunca despues. Si la logica se dispersa, las fuentes divergen con el tiempo.

FORMATOS DE FECHA REALES (verificados contra produccion El Catador):

    ADManager v2 : "2026-09-15T17:12:38[.273][-04:00]"   <- CON CORCHETES
                   "0"  = nunca hizo logon
    Patch Manager: 1789518743000                          <- epoch milisegundos
                   -1   = vacio
    WatchGuard   : "2026-09-15T22:53:56.646Z"             <- ISO 8601 con Z

Los corchetes de ADManager rompen datetime.fromisoformat().
"""
import re
from datetime import datetime, timezone

_INVALIDOS = re.compile(r"[^A-Z0-9\-_]")
_VACIOS_TEXTO = (None, "", "-", "--", "-,-", "0")
_VACIOS_NUM = (None, "", 0, "0", -1, "-1", "-", "--")

_FORMATOS = (
    "%Y-%m-%dT%H:%M:%S.%f%z",
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%S.%fZ",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
)


# ---------------------------------------------------------------- hostnames
def normalizar_host(nombre) -> str:
    """
    Llave canonica de cruce entre las tres fuentes.

        LAPTOPCAT26$                  -> LAPTOPCAT26
        catsrvdev2b                   -> CATSRVDEV2B
        CATSRVMON01.ELCATADOR.LOCAL   -> CATSRVMON01
        \\\\WORKSTATION02             -> WORKSTATION02
    """
    if not nombre:
        return ""
    texto = str(nombre).strip().upper().lstrip("\\/")
    texto = texto.split(".")[0].rstrip("$")
    return _INVALIDOS.sub("", texto)


def normalizar_mac(mac) -> str:
    """Solo para auditoria. NO usar como llave: hay MACs virtuales repetidas."""
    if not mac:
        return ""
    return _INVALIDOS.sub("", str(mac).upper().replace(":", "").replace("-", ""))


# ------------------------------------------------------------------- fechas
def parsear_fecha(valor):
    """Parser universal para las tres fuentes."""
    if valor in _VACIOS_NUM:
        return None

    # Epoch numerico (Patch Manager)
    try:
        numero = float(valor)
        if numero <= 0:
            return None
        if numero > 1e12:          # milisegundos
            numero = numero / 1000
        if numero < 1e8:           # no plausible como epoch
            return None
        return datetime.fromtimestamp(numero, tz=timezone.utc)
    except (TypeError, ValueError):
        pass

    # Texto: ADManager trae corchetes, WatchGuard trae Z
    texto = str(valor).strip().replace("[", "").replace("]", "")
    if texto in _VACIOS_TEXTO:
        return None
    for formato in _FORMATOS:
        try:
            fecha = datetime.strptime(texto, formato)
            return fecha if fecha.tzinfo else fecha.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def dias_desde(fecha):
    if not fecha:
        return None
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - fecha).days


def limpio(valor):
    """Convierte los marcadores de vacio de ManageEngine ('-', '--') en None."""
    return None if valor in _VACIOS_TEXTO else valor


def lista_csv(valor):
    """'a,b,c' -> ['a','b','c'] ignorando marcadores de vacio."""
    if valor in _VACIOS_TEXTO:
        return []
    return [p.strip() for p in str(valor).split(",")
            if p.strip() and p.strip() not in ("-", "--")]


# ----------------------------------------------------------------- OU / DN
def ou_desde_dn(dn: str) -> str:
    """CN=PC01,OU=Ventas,OU=Sedes,DC=... -> Sedes/Ventas"""
    if not dn:
        return ""
    partes = [p.strip()[3:] for p in str(dn).split(",")
              if p.strip().upper().startswith("OU=")]
    return "/".join(reversed(partes))


def ou_desde_canonical(canonical: str) -> str:
    """
    EPDR entrega la ruta de AD asi:
      'elcatador.local\\Laptop Computers\\Finanzas\\Auditoria\\LAPTOPCAT137'
      -> 'Laptop Computers/Finanzas/Auditoria'
    """
    if not canonical:
        return ""
    partes = [p for p in str(canonical).split("\\") if p]
    return "/".join(partes[1:-1]) if len(partes) > 2 else ""


def ou_coincide(ou: str, lista_ous) -> bool:
    """
    Coincidencia EXACTA o seguida de '/', para incluir sub-OUs sin capturar
    OUs hermanas que comparten prefijo.

    Con lista = ['SERVERS']:
        'Servers'                 -> True
        'Servers/Preproduccion'   -> True
        'Servers/Test GPO'        -> True
        'Servers Unix'            -> False   <- OU distinta
        'Servers Deshabilitados'  -> False   <- papelera de AD

    Un startswith() simple habria incluido las dos ultimas.
    """
    if not lista_ous:
        return True            # lista vacia = sin filtro
    u = str(ou or "").strip().upper()
    if not u:
        return False
    return any(u == x or u.startswith(x + "/") for x in lista_ous)


# ------------------------------------------------------- tipo de equipo
# Convencion El Catador:
#   CATSRV*      -> Servidor
#   LAPTOPCAT*   -> Laptop
#   WORKSTATION* -> Desktop
# Variantes reales: VWORKSTATIONTI2 (virtual), iworkstation04 (macOS),
# WORKSTATIONM45 (sufijo M), catsrvdev2b (minusculas en EPDR).
REGLAS_TIPO = (
    ("Servidor", re.compile(r"^CATSRV")),
    ("Laptop",   re.compile(r"^LAPTOPCAT")),
    ("Desktop",  re.compile(r"^V?WORKSTATION|^IWORKSTATION")),
)

# Equipos reales que no siguen la convencion. Se declaran explicitamente
# en lugar de ensuciar las reglas generales.
EXCEPCIONES_TIPO = {
    "TESTAPP01": "Servidor",                # Windows Server 2012 R2 en OU=Servers
    "CATNASQNAP01": "Almacenamiento",       # NAS QNAP
    "PX6-300D-TIJX58": "Almacenamiento",    # NAS Lenovo Iomega
    "AZUREADSSOACC": "Cuenta de servicio",  # Azure AD Seamless SSO
}


def clasificar_tipo(nombre: str) -> str:
    """Servidor | Laptop | Desktop | Almacenamiento | Cuenta de servicio | Sin clasificar"""
    host = normalizar_host(nombre)
    if not host:
        return "Sin clasificar"
    if host in EXCEPCIONES_TIPO:
        return EXCEPCIONES_TIPO[host]
    for tipo, patron in REGLAS_TIPO:
        if patron.match(host):
            return tipo
    return "Sin clasificar"


def es_virtual(nombre: str) -> bool:
    """VWORKSTATIONTI2 -> True. Separa VDI de equipos fisicos."""
    return normalizar_host(nombre).startswith("VWORKSTATION")
