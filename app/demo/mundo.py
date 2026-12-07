"""
Un "mundo" sintetico de 355 equipos con 120 dias de historia, para el modo demo y las pruebas.

NO fabrica filas de SQL a mano: genera respuestas CRUDAS con el formato real de las tres APIs (ADManager con fechas entre
corchetes, Patch Manager con epoch en milisegundos, WatchGuard con ISO-Z) y las pasa por los extractores y el motor de
conciliacion REALES (carpeta `extractores/`). Lo que llega a la base de demostracion es lo que el pipeline de produccion
produciria con esos datos.

Cifras de hoy: 344 equipos en alcance (211 laptops, 81 desktops, 43 servidores, 9 sin clasificar) · 282 cumplen · 62 incumplen ·
16 sin EPDR operativo · 49 sin gestion de parches · 9 objetos de AD fuera de alcance · 2 con agente que no estan en AD.
"""
from __future__ import annotations

import datetime as dt
import random
import sys
import zlib
from pathlib import Path
from types import SimpleNamespace

DIAS = 120
SEMILLA = 20261022
_EXTRACTORES = Path(__file__).resolve().parents[2] / "extractores"

NOMBRES = ["Ana Pérez", "Luis Soriano", "María Rijo", "Carlos Vidal", "Elena del Carmen", "Rafael Rijo", "Yohanna Peña",
           "Alvin Espinal", "Dahiana Martínez", "Eric Rosario", "Ruth Guzmán", "Kendry Presinal", "Nairoby Gil",
           "Francisco Ruiz", "Ivelisse Rondón", "Gladys Rijo"]
AREAS = ["Ventas", "Mercadeo", "Operaciones", "Administracion", "Finanzas/Contabilidad", "Servicios Generales", "Diseno"]

# estado -> agente de parches (None = no esta en SoM; (installation_status, edad del contacto)) y edad del EPDR.
# "ok" = contacto reciente. Una edad > 30 dias es "mudo" (umbral del pipeline). Edad None = sin fecha (-1 en la API real).
ESTADOS = {
    "CUMPLE": {"pmp": (22, "ok"), "epdr": "ok"}, "PARCHES": {"pmp": None, "epdr": "ok"},
    "EPDR": {"pmp": (22, "ok"), "epdr": None}, "NINGUNO": {"pmp": None, "epdr": None},
    "FALLIDO": {"pmp": (29, None), "epdr": "ok"}, "MUDO": {"pmp": (22, "ok"), "epdr": 45},
    "PMUDO": {"pmp": (22, 45), "epdr": "ok"},
}
ALCANCE = {"Laptop": 211, "Desktop": 81, "Servidor": 43, None: 9}
INCUMPLEN = {"Laptop": 43, "Desktop": 11, "Servidor": 2, None: 6}
FIJOS = {"Servidor": ["MUDO", "EPDR"], None: ["NINGUNO", "NINGUNO", "NINGUNO", "EPDR", "EPDR", "EPDR"]}
POOL = {"PARCHES": 43, "EPDR": 12, "NINGUNO": 3, "FALLIDO": 2, "MUDO": 1, "PMUDO": 1}
PREFIJO = {"Laptop": "LAPTOPCAT", "Desktop": "WORKSTATION", "Servidor": "CATSRV", None: "NODO"}
# Objetos de AD habilitados sin logon reciente (higiene): host, tipo, OU, descripcion, SO, dias sin logon, en SoM, en EPDR
FUERA = [
    ("CATNASQNAP01", "Almacenamiento", "Servers Unix", "NAS QNAP", "QNAP", 1266, 0, 0),
    ("iworkstation04", "Desktop", "Desktop Computers/Diseno", "Disponible Diseno", "macOS", 958, 0, 0),
    ("CATSRVFS02", "Servidor", "Servers", "Servidor Laserfiche", "Windows Server 2019 Standard", 405, 1, 1),
    ("LAPTOPCAT31", "Laptop", "Laptop Computers/Ventas", "Alvin Espinal", "Windows 11 Pro", 293, 1, 0),
    ("LAPTOPCAT59", "Laptop", "Laptop Computers/Ventas", "Yohanna Peña", "Windows 11 Pro", 117, 1, 1),
    ("CATSRVDEV2B", "Servidor", "Servers/Preproduccion", "SRV Desarrollo", "Windows Server 2022 Standard", 104, 1, 1),
    ("LAPTOPCAT07", "Laptop", "Laptop Computers/Operaciones", "", "Windows 11 Pro", 98, 1, 1),
    ("LAPTOPCAT12", "Laptop", "Laptop Computers/Mercadeo", "", "Windows 11 Pro", 96, 0, 1),
    ("WORKSTATIONOLD", "Desktop", "Desktop Computers", "", "Windows 10 Pro", 92, 0, 0),
]
SIN_AD = [("CATSRVWEB01", "Servidor", 1, 1), ("CATSRVDMZ01", "Servidor", 0, 1)]      # host, tipo, en SoM, en EPDR
TIPO_EPDR = {"Desktop": 1, "Laptop": 2, "Servidor": 3}
UMBRALES = SimpleNamespace(ou_incluidas=[], ou_excluidas=[], excluir_deshabilitados=True, excluir_servidores=False,
                           dias_agente_mudo=30, dias_inactivo_ad=90, zona_horaria="America/Santo_Domingo")


def _crc(texto: str, mod: int) -> int:
    return zlib.crc32(texto.encode()) % mod


def extractores():
    """Importa los modulos reales del pipeline (carpeta `extractores/`, imports planos)."""
    if not _EXTRACTORES.is_dir():
        raise ImportError(f"No se encontro la carpeta de extractores: {_EXTRACTORES}")
    if str(_EXTRACTORES) not in sys.path:
        sys.path.insert(0, str(_EXTRACTORES))
    import cargar_sql
    import conciliar
    import config
    import fuente_admanager
    import fuente_epdr
    import fuente_parches
    import fuente_patchmanager
    import parches_main
    import parches_reglas
    import parches_sql
    return SimpleNamespace(cargar_sql=cargar_sql, conciliar=conciliar, ad=fuente_admanager, pmp=fuente_patchmanager, epdr=fuente_epdr,
                           config=config, fuente_parches=fuente_parches, parches_main=parches_main, parches_sql=parches_sql,
                           reglas=parches_reglas)


def _hosts(rnd: random.Random):
    pool = [k for k, n in POOL.items() for _ in range(n)]
    for fijos in FIJOS.values():
        for k in fijos:
            pool.remove(k)
    rnd.shuffle(pool)
    out, seq = [], 100
    for tipo, total in ALCANCE.items():
        malos = list(FIJOS[tipo]) if tipo in FIJOS else [pool.pop() for _ in range(INCUMPLEN[tipo])]
        for i in range(total):
            st = malos[i] if i < len(malos) else "CUMPLE"
            host = (f"CATSRV{rnd.choice(['APP', 'DB', 'FS', 'WMS', 'DEV', 'RDP'])}{str(seq)[1:]}" if tipo == "Servidor" else f"{PREFIJO[tipo]}{seq}")
            seq += 1
            ou = "Computers" if tipo is None else ("Servers" if tipo == "Servidor" else f"{tipo} Computers/{rnd.choice(AREAS)}")
            asignado = ("SRV " + rnd.choice(["Desarrollo", "Aplicaciones", "Datos"])) if tipo == "Servidor" else ("" if rnd.random() < .45 else rnd.choice(NOMBRES))
            h = {"host": host, "tipo": tipo, "ou": ou, "asignado": asignado, "st": st, "dias": 0, "malo": None, "alta": None}
            if st != "CUMPLE":
                h["dias"] = rnd.randint(60, DIAS + 40) if rnd.random() < .08 else rnd.randint(1, 70)
            elif rnd.random() < .16:
                ini = rnd.randint(8, DIAS - 5)
                h["malo"] = (ini, max(1, ini - rnd.randint(2, 18)), rnd.choice(["PARCHES", "EPDR", "PMUDO"]))
            out.append(h)
    for h in rnd.sample([h for h in out if h["st"] == "CUMPLE" and not h["malo"]], 5):
        h["alta"] = rnd.randint(3, 25)
    return out


def estado_en(h: dict, k: int):
    """Estado del equipo hace k dias (None = todavia no existia)."""
    if h["alta"] is not None and k > h["alta"]:
        return None
    if h["st"] != "CUMPLE":
        return h["st"] if k < h["dias"] else "CUMPLE"
    return h["malo"][2] if h["malo"] and h["malo"][1] < k <= h["malo"][0] else "CUMPLE"


# ------------------------------------------------ respuestas CRUDAS con el formato real de cada API
def _ad_fecha(f: dt.datetime) -> str:
    return f"{f:%Y-%m-%dT%H:%M:%S}[.{f.microsecond // 1000:03d}][+00:00]"          # con corchetes: NO es ISO valido


def _epoch_ms(f: dt.datetime) -> int:
    return int(f.timestamp() * 1000)


def ad_crudo(host, ou, descripcion, so, dias_logon, ahora, habilitado=True):
    ultimo = ahora - dt.timedelta(days=dias_logon)
    dn = f"CN={host}," + ",".join(f"OU={p}" for p in reversed([p for p in ou.split("/") if p])) + ",DC=elcatador,DC=local"
    return {"COMPUTER_NAME": host, "SAM_ACCOUNT_NAME": host.upper() + "$", "DISTINGUISHED_NAME": dn, "OU_NAME": ou,
            "COMPUTER_STATUS": "Enabled" if habilitado else "Disabled", "LAST_LOGON_TIME": _ad_fecha(ultimo),
            "LAST_LOGON_TIMESTAMP": _ad_fecha(ultimo - dt.timedelta(days=1)), "OPERATING_SYSTEM": so, "VERSION": "10.0 (22631)",
            "SERVICE_PACK": "-", "DESCRIPTION": descripcion or "", "OBJECT_GUID": "{%08X-0000-4000-8000-%012X}" % (zlib.crc32(host.encode()), zlib.crc32(host[::-1].encode())),
            "SID_STRING": f"S-1-5-21-1000-{zlib.crc32(host.encode()) % 100000}", "DEPARTMENT": "-"}


def pmp_crudo(host, codigo, dias_contacto, ahora):
    c = _epoch_ms(ahora - dt.timedelta(days=dias_contacto)) if dias_contacto is not None else -1
    h = zlib.crc32(host.encode())
    return {"resource_name": host, "full_name": f"{host.lower()}.elcatador.local", "fqdn_name": f"{host.lower()}.elcatador.local",
            "resource_id": 1000 + h % 90000, "installation_status": codigo, "computer_live_status": 1 if c > 0 else 3,
            "agent_last_contact_time": c, "agent_installed_on": c, "agent_last_bootup_time": c, "agent_version": "11.5.2600.16.W",
            "os_name": "Windows 11 Pro", "os_version": "10.0.22631", "service_pack": "-", "processorarchtype.processor_arch_name": "x64",
            "domain_netbios_name": "ELCATADOR", "branch_office_name": "Local", "agent_logged_on_users": "-", "remarks": "-",
            "status_label": "Healthy", "managed_status": 1, "managedcomputer.agent_status": 1 if codigo == 22 else 0,
            "managedcomputerextn.service_tag": "VMware-42%200c%205d", "mac_address": "00:50:56:%02X:%02X:%02X" % tuple(h.to_bytes(4, "big")[1:]),
            "ip_address": f"192.168.69.{10 + h % 200}"}


def epdr_crudo(host, tipo, canonical, dias_visto, ahora, minusculas=False):
    v = ahora - dt.timedelta(days=dias_visto)
    h = zlib.crc32(host.encode())
    return {"device_id": "%08x-0000-4000-8000-%012x" % (h, zlib.crc32(host[::-1].encode())), "account_id": "WGC-1-fake", "site_id": "site-1",
            "site_name": "El Catador, S.A.", "host_name": host.lower() if minusculas else host, "type": TIPO_EPDR.get(tipo, 1),
            "domain": "elcatador.local" if canonical else None, "platform_id": 1, "ip_address": f"192.168.6.{10 + h % 200}",
            "mac_addresses": ["00:09:0F:FE:00:01", "00:FF:%02X:72:F5:03" % (h % 256)], "operating_system": "Windows 11 Pro",
            "license_status": 0, "isolation_state": 0, "encryption": 0, "agent_version": "1.25.13.0000",
            "last_connection": f"{v:%Y-%m-%dT%H:%M:%S}.{v.microsecond // 1000:03d}Z", "logged_on_users_list": [],
            "custom_group_folder_path": "All\\Laptop", "active_directory_canonical_name": canonical or ""}


def _canonical(host, ou):
    return "elcatador.local\\" + "\\".join([p for p in ou.split("/") if p] + [host])


class Mundo:
    def __init__(self, semilla: int = SEMILLA):
        self.hosts = _hosts(random.Random(semilla))

    # Cada "entrada" es un equipo (con su estado de ese dia) y sabe fabricar sus 3 registros crudos (o None).
    def entradas(self, k: int):
        for h in self.hosts:
            st = estado_en(h, k)
            if st is not None:
                yield ("h", h["host"], st), lambda ahora, h=h, st=st: self._equipo(h, st, ahora)
        for t in FUERA:
            yield ("f", t[0]), lambda ahora, t=t: self._fuera(t, ahora)
        for t in SIN_AD:
            yield ("s", t[0]), lambda ahora, t=t: self._sin_ad(t, ahora)

    @staticmethod
    def _equipo(h, st, ahora):
        cfg, host = ESTADOS[st], h["host"]
        ad = ad_crudo(host, h["ou"], h["asignado"], "Windows Server 2022 Standard" if h["tipo"] == "Servidor" else "Windows 11 Pro", _crc(host, 21), ahora)
        pmp = epdr = None
        if cfg["pmp"] is not None:
            codigo, edad = cfg["pmp"]
            pmp = pmp_crudo(host, codigo, _crc(host + "p", 4) if edad == "ok" else edad, ahora)
        if cfg["epdr"] is not None:
            edad = _crc(host + "e", 2) if cfg["epdr"] == "ok" else cfg["epdr"]
            epdr = epdr_crudo(host, h["tipo"], _canonical(host, h["ou"]), edad, ahora, minusculas=_crc(host, 17) == 0)
        return ad, pmp, epdr

    @staticmethod
    def _fuera(t, ahora):
        host, tipo, ou, desc, so, logon, en_pmp, en_epdr = t
        return (ad_crudo(host, ou, desc, so, logon, ahora), pmp_crudo(host, 22, 3, ahora) if en_pmp else None,
                epdr_crudo(host, tipo, _canonical(host, ou), 1, ahora) if en_epdr else None)

    @staticmethod
    def _sin_ad(t, ahora):
        host, tipo, en_pmp, en_epdr = t
        return None, pmp_crudo(host, 22, 1, ahora) if en_pmp else None, epdr_crudo(host, tipo, None, 0, ahora) if en_epdr else None

    def crudo(self, k: int, ahora: dt.datetime):
        """Respuestas crudas (AD, PatchManager, EPDR) tal como las devolveria cada API hace k dias."""
        listas = ([], [], [])
        for _, fabricar in self.entradas(k):
            for lista, registro in zip(listas, fabricar(ahora)):
                if registro is not None:
                    lista.append(registro)
        return listas

    def filas(self, k: int, fecha: str, ahora: dt.datetime, ex=None, umbrales=None, memo=None):
        """Lo crudo pasa por los extractores y la conciliacion REALES. Devuelve filas de `inventario_conciliado`.
        `memo` reutiliza el mapeo de un mismo equipo en el mismo estado entre dias (los registros crudos son identicos)."""
        ex = ex or extractores()
        cfg = SimpleNamespace(base_url="", authtoken="", dominios="", verificar_ssl=False, usuario="", clave="", tipo_auth="",
                              api_key="", access_id="", access_password="", account_id="", auth_url="", audience="")
        mappers = (ex.ad.ExtractorADManager(cfg)._mapear, ex.pmp.ExtractorPatchManager(cfg)._mapear, ex.epdr.ExtractorEPDR(cfg)._mapear)
        memo = {} if memo is None else memo
        listas = ([], [], [])
        for clave, fabricar in self.entradas(k):
            if clave not in memo:
                memo[clave] = tuple(m(r) if r is not None else None for m, r in zip(mappers, fabricar(ahora)))
            for lista, mapeado in zip(listas, memo[clave]):
                if mapeado is not None:
                    lista.append(mapeado)
        filas, _ = ex.conciliar.conciliar(listas[0], listas[1], listas[2], umbrales or UMBRALES, fecha=fecha)
        return filas


_CACHE: dict = {}


def filas_historicas(hoy: dt.date, dias: int = DIAS):
    """Todas las filas (dias x equipos) listas para insertar. Se calcula una vez por proceso."""
    if (hoy, dias) not in _CACHE:
        ex, mundo, ahora, memo, filas = extractores(), Mundo(), dt.datetime.now(dt.timezone.utc), {}, []
        for k in range(dias - 1, -1, -1):
            filas.extend(mundo.filas(k, (hoy - dt.timedelta(days=k)).isoformat(), ahora, ex, memo=memo))
        _CACHE[(hoy, dias)] = filas
    return _CACHE[(hoy, dias)]
