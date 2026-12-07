"""
Configuracion central. Todo desde variables de entorno (.env).
Nunca escribir credenciales en el codigo.
"""
import os
from dataclasses import dataclass, field


def _env(nombre: str, obligatorio: bool = True, defecto: str = "") -> str:
    valor = os.getenv(nombre, defecto).strip()
    # Docker env_file conserva las comillas como texto; bash las consume.
    # Se limpian aqui para que ambos mecanismos funcionen igual.
    if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in ("'", '"'):
        valor = valor[1:-1]
    if obligatorio and not valor:
        raise RuntimeError(f"Falta la variable de entorno: {nombre}")
    return valor

def _bool(nombre: str, defecto: str = "false") -> bool:
    return os.getenv(nombre, defecto).strip().lower() in ("true", "1", "yes", "si")


def _int(nombre: str, defecto: int) -> int:
    try:
        return int(os.getenv(nombre, str(defecto)))
    except ValueError:
        return defecto


def _lista_ous(nombre: str) -> list:
    """Lista de OUs separadas por coma, normalizadas a MAYUSCULAS."""
    return [x.strip().upper() for x in _env(nombre, False, "").split(",") if x.strip()]


@dataclass
class ConfigADManager:
    """ADManager Plus API v2 - https://servidor:8444/api/v2"""
    base_url: str
    authtoken: str          # header Authorization, sin prefijo Bearer
    dominios: str           # OBLIGATORIO: "elcatador.local,bona.com.do"
    verificar_ssl: bool
    dominios_usuarios: str = ""   # ADM_DOMINIOS_USUARIOS: dominios para usuarios (MFA); no cambia el alcance de equipos


@dataclass
class ConfigPatchManager:
    """Patch Manager Plus / Endpoint Central API 1.4"""
    base_url: str
    authtoken: str          # API Key (Admin > API Key Management) - PREFERIDO
    usuario: str            # respaldo si no hay API Key
    clave: str
    tipo_auth: str          # local_authentication | ad_authentication
    verificar_ssl: bool


@dataclass
class ConfigEPDR:
    """WatchGuard Endpoint Security Management API v1"""
    base_url: str           # api.usa / api.deu / api.jpn .cloud.watchguard.com
    auth_url: str
    api_key: str            # header WatchGuard-API-Key
    access_id: str          # Access ID de Managed Access
    access_password: str
    account_id: str
    audience: str = ""      # solo service providers


@dataclass
class ConfigSQL:
    servidor: str
    base_datos: str
    usuario: str
    clave: str
    driver: str


@dataclass
class ConfigUmbrales:
    dias_inactivo_ad: int           # sobre esto, objeto AD = fantasma
    dias_agente_mudo: int           # sobre esto, agente no cuenta como cobertura
    excluir_servidores: bool
    excluir_deshabilitados: bool    # objetos Disabled fuera del KPI
    ou_excluidas: list = field(default_factory=list)
    # Lista blanca. Si esta definida, SOLO estas OUs entran al reporte.
    ou_incluidas: list = field(default_factory=list)
    # Guardia de carga: si una fuente cae mas que esto (%) contra el ultimo snapshot, no se publica.
    umbral_caida_pct: float = 30.0
    # Zona horaria para la fecha del snapshot (la corrida de las 02:00 es "hoy" en Santo Domingo).
    zona_horaria: str = "America/Santo_Domingo"
    # Objetos de AD que no son equipos reales y no pueden tener agente (p. ej. el nombre de red virtual de un cluster
    # de conmutacion: "Failover cluster virtual network name account"). Si la DESCRIPCION de AD contiene alguno de
    # estos textos (sin distinguir mayusculas), el objeto se excluye del reporte. Vacio = no se excluye nada.
    descripcion_excluidas: list = field(default_factory=list)



@dataclass
class ConfigParches:
    """Postura de parches (PARCHES_ESPECIFICACION §4). Reusa PMP_BASE_URL y PMP_VERIFICAR_SSL de Patch Manager."""
    base_url: str
    token: str              # PMP_PATCH_AUTHTOKEN: API Key de solo lectura, modulo de parches (no la de SoM)
    verificar_ssl: bool
    page_limit: int
    so_legacy: list         # textos de SO legacy; coincidencia por subcadena
    equipos_legacy: list    # lista provisional de hostnames legacy
    gravedades: list
    incluir_net: bool
    escaneo_dias_max: int
    retencion_dias: int = 90            # pendientes de snapshots mas viejos se borran; parches_equipo no
    max_desconocido_pct: float = 20.0   # guardia: % DESCONOCIDO maximo si el dia anterior no lo superaba


def _quitar_comillas(valor: str) -> str:
    """Mismo criterio que _env: Docker conserva las comillas del .env."""
    valor = valor.strip()
    if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in ("'", '"'):
        valor = valor[1:-1]
    return valor.strip()


def _lista_env(env, nombre: str, defecto: str = "") -> list:
    return [x.strip() for x in _quitar_comillas(env.get(nombre, defecto)).split(",") if x.strip()]


def parches_desde_entorno(env=None) -> ConfigParches:
    e = os.environ if env is None else env

    def texto(nombre, defecto=""):
        return _quitar_comillas(e.get(nombre, defecto))

    def booleano(nombre, defecto):
        return texto(nombre, defecto).lower() in ("true", "1", "yes", "si")

    def entero(nombre, defecto):
        try:
            return int(texto(nombre, str(defecto)))
        except ValueError:
            return defecto

    return ConfigParches(
        base_url=texto("PMP_BASE_URL"),
        token=texto("PMP_PATCH_AUTHTOKEN"),
        verificar_ssl=booleano("PMP_VERIFICAR_SSL", "false"),
        page_limit=entero("PARCHES_PAGE_LIMIT", 300),
        so_legacy=_lista_env(e, "PARCHES_SO_LEGACY"),
        equipos_legacy=_lista_env(e, "PARCHES_EQUIPOS_LEGACY"),
        gravedades=_lista_env(e, "PARCHES_GRAVEDADES", "Critical,Important,Unrated"),
        incluir_net=booleano("PARCHES_INCLUIR_NET", "false"),
        escaneo_dias_max=entero("PARCHES_ESCANEO_DIAS_MAX", 7),
        retencion_dias=entero("PARCHES_RETENCION_DIAS", 90),
        max_desconocido_pct=float(entero("PARCHES_MAX_DESCONOCIDO_PCT", 20)),
    )


def cargar():
    return {
        "parches": parches_desde_entorno(),
        "admanager": ConfigADManager(
            base_url=_env("ADM_BASE_URL"),
            authtoken=_env("ADM_AUTHTOKEN"),
            dominios=_env("ADM_DOMINIOS"),
            verificar_ssl=_bool("ADM_VERIFICAR_SSL"),
            dominios_usuarios=_env("ADM_DOMINIOS_USUARIOS", False, ""),
        ),
        "patchmanager": ConfigPatchManager(
            base_url=_env("PMP_BASE_URL"),
            authtoken=_env("PMP_AUTHTOKEN", obligatorio=False),
            usuario=_env("PMP_USUARIO", obligatorio=False),
            clave=_env("PMP_CLAVE", obligatorio=False),
            tipo_auth=_env("PMP_TIPO_AUTH", False, "local_authentication"),
            verificar_ssl=_bool("PMP_VERIFICAR_SSL"),
        ),
        "epdr": ConfigEPDR(
            base_url=_env("EPDR_BASE_URL"),
            auth_url=_env("EPDR_AUTH_URL", False) or _env("EPDR_BASE_URL"),
            api_key=_env("EPDR_API_KEY"),
            access_id=_env("EPDR_ACCESS_ID"),
            access_password=_env("EPDR_ACCESS_PASSWORD"),
            account_id=_env("EPDR_ACCOUNT_ID"),
            audience=_env("EPDR_AUDIENCE", obligatorio=False),
        ),
        "sql": ConfigSQL(
            servidor=_env("SQL_SERVIDOR", obligatorio=False),
            base_datos=_env("SQL_BASE_DATOS", False, "AIOPS"),
            usuario=_env("SQL_USUARIO", obligatorio=False),
            clave=_env("SQL_CLAVE", obligatorio=False),
            driver=_env("SQL_DRIVER", False, "ODBC Driver 17 for SQL Server"),
        ),
        "umbrales": ConfigUmbrales(
            dias_inactivo_ad=_int("UMBRAL_DIAS_INACTIVO_AD", 90),
            dias_agente_mudo=_int("UMBRAL_DIAS_AGENTE_MUDO", 30),
            excluir_servidores=_bool("EXCLUIR_SERVIDORES"),
            excluir_deshabilitados=_bool("EXCLUIR_DESHABILITADOS", "true"),
            ou_excluidas=_lista_ous("OU_EXCLUIDAS"),
            ou_incluidas=_lista_ous("OU_INCLUIDAS"),
            umbral_caida_pct=float(_int("UMBRAL_CAIDA_PCT", 30)),
            zona_horaria=_env("TZ", False, "America/Santo_Domingo"),
            descripcion_excluidas=_lista_ous("DESCRIPCION_EXCLUIDAS"),
        ),
    }
