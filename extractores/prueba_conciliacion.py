#!/usr/bin/env python3
"""
Pruebas de la logica sin tocar ninguna API.
Usa nombres, OUs y formatos REALES del entorno El Catador.

    python extractores/prueba_conciliacion.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from normalizar import (normalizar_host, parsear_fecha, dias_desde,
                        clasificar_tipo, ou_desde_canonical, ou_coincide)
from conciliar import conciliar, resumir
from config import ConfigUmbrales

UMBRALES = ConfigUmbrales(dias_inactivo_ad=90, dias_agente_mudo=30,
                          excluir_servidores=False,
                          excluir_deshabilitados=False,
                          ou_excluidas=[], ou_incluidas=[])

OU_FILTRO = ["DESKTOP COMPUTERS", "SERVERS", "LAPTOP COMPUTERS"]
UMBRALES_FILTRO = ConfigUmbrales(dias_inactivo_ad=90, dias_agente_mudo=30,
                                 excluir_servidores=False,
                                 excluir_deshabilitados=False,
                                 ou_excluidas=[], ou_incluidas=OU_FILTRO)

CASOS_HOST = [
    ("LAPTOPCAT26", "LAPTOPCAT26"),
    ("catsrvdev2b", "CATSRVDEV2B"),
    ("CATSRVMON01.ELCATADOR.LOCAL", "CATSRVMON01"),
    ("WORKSTATIONM45$", "WORKSTATIONM45"),
    ("  iworkstation04  ", "IWORKSTATION04"),
    ("px6-300d-tijx58", "PX6-300D-TIJX58"),
    (None, ""),
]

CASOS_FECHA = [
    ("ADManager con corchetes", "2026-09-15T17:12:38[.273][-04:00]", True),
    ("ADManager nunca logon", "0", False),
    ("Patch Manager epoch ms", 1789518743000, True),
    ("Patch Manager vacio", -1, False),
    ("WatchGuard ISO Z", "2026-09-15T22:53:56.646Z", True),
    ("WatchGuard ISO Z corto", "2026-09-16T00:55:15.56Z", True),
    ("Vacio ManageEngine", "--", False),
]

CASOS_TIPO = [
    ("CATSRVPS01", "Servidor"), ("catsrvdev2b", "Servidor"),
    ("LAPTOPCAT26", "Laptop"),
    ("WORKSTATIONM45", "Desktop"), ("VWORKSTATIONTI2", "Desktop"),
    ("iworkstation04", "Desktop"),
    ("TESTAPP01", "Servidor"), ("CATNASQNAP01", "Almacenamiento"),
    ("AZUREADSSOACC", "Cuenta de servicio"),
]

CASOS_OU_CANONICAL = [
    ("elcatador.local\\Laptop Computers\\Finanzas\\Auditoria\\LAPTOPCAT137",
     "Laptop Computers/Finanzas/Auditoria"),
    ("elcatador.local\\Servers\\CATSRVPS01", "Servers"),
    ("", ""),
]

# OUs REALES de tu AD. Verifica que el filtro no capture OUs hermanas.
CASOS_OU_FILTRO = [
    ("Servers",                                       True),
    ("Servers/Preproduccion",                         True),
    ("Servers/Test GPO",                              True),
    ("Servers/Workstation",                           True),
    ("Desktop Computers/Finanzas/Tecnologia",         True),
    ("Desktop Computers/Diseño",                      True),
    ("Laptop Computers/Mercadeo",                     True),
    ("Laptop Computers/Finanzas/Tecnologia/Disponible/Prestamo TI", True),
    # Las que NO deben pasar aunque compartan prefijo
    ("Servers Unix",                                  False),
    ("Servers Deshabilitados",                        False),
    ("Domain Controllers",                            False),
    ("Computers",                                     False),
    ("",                                              False),
]


def ad(nombre, dias_logon=1, habilitado=True, nunca=False, esperado=False,
       ou="Servers"):
    return {"host": normalizar_host(nombre), "host_original": nombre,
            "habilitado": habilitado, "dias_sin_logon": None if nunca else dias_logon,
            "nunca_logon": nunca, "sin_logon_esperado": esperado,
            "sistema_operativo": "Windows 11 Pro", "ou": ou,
            "distinguished_name": f"CN={nombre},OU={ou},DC=elcatador,DC=local",
            "descripcion": "Usuario Prueba", "object_guid": "{GUID}",
            "tipo_equipo": clasificar_tipo(nombre), "es_virtual": False,
            "estado_cuenta": "Enabled" if habilitado else "Disabled"}


def pmp(nombre, dias=2, cod=22):
    et = {21: "Pendiente de instalar", 22: "Instalado", 23: "Desinstalado",
          29: "Fallo de instalacion"}
    return {"host": normalizar_host(nombre), "host_original": nombre,
            "resource_id": 907, "agente_instalado": cod == 22,
            "codigo_instalacion": cod, "estado_instalacion": et.get(cod),
            "codigo_vivo": 1, "estado_vivo": "Activo",
            "dias_sin_contacto": dias, "version_agente": "11.5.2600.16.W",
            "oficina": "Servers", "serial": "VMware-42 0c", "ip": "192.168.69.100",
            "tipo_equipo": clasificar_tipo(nombre)}


def epdr(nombre, dias=1, dups=1, ou="Servers"):
    return {"host": normalizar_host(nombre), "host_original": nombre,
            "device_id": "b45e9fb7", "dias_sin_ver": dias,
            "version_agente": "1.25.13.0000", "sitio": "El Catador, S.A.",
            "ou_epdr": ou, "en_dominio": True, "codigo_licencia": 0,
            "duplicados_epdr": dups, "ip": "192.168.6.18",
            "tipo_equipo": clasificar_tipo(nombre)}


ESCENARIOS = {
    "CATSRVMON01":    ("COMPLETO",          ad("CATSRVMON01"), pmp("CATSRVMON01"), epdr("CATSRVMON01")),
    "LAPTOPCAT26":    ("SIN_EPDR",          ad("LAPTOPCAT26", ou="Laptop Computers/Mercadeo"), pmp("LAPTOPCAT26"), None),
    "LAPTOPCAT110":   ("SIN_PARCHES",       ad("LAPTOPCAT110", ou="Laptop Computers/Ventas"), None, epdr("LAPTOPCAT110")),
    "LAPTOPCAT99":    ("SIN_AMBOS_AGENTES", ad("LAPTOPCAT99", ou="Laptop Computers/Ventas"), None, None),
    "CATSRVDMZ99":    ("NO_GOBERNADO",      None, pmp("CATSRVDMZ99"), epdr("CATSRVDMZ99")),
    "CATSRVDB01":     ("FANTASMA_AD",       ad("CATSRVDB01", dias_logon=1096, habilitado=False), None, None),
    # Caso real: WORKSTATION05 sin reportar desde 2026-02-03
    "WORKSTATION05":  ("AGENTE_MUDO",       ad("WORKSTATION05", ou="Desktop Computers/Ventas Directa"), pmp("WORKSTATION05"), epdr("WORKSTATION05", dias=224)),
    "CATSRVDEV2B":    ("AGENTE_MUDO",       ad("CATSRVDEV2B", ou="Servers/Preproduccion"), pmp("CATSRVDEV2B", dias=105), epdr("CATSRVDEV2B")),
    # SoM lista el equipo pero el agente no quedo operativo
    "WORKSTATIONM23": ("AGENTE_FALLIDO",    ad("WORKSTATIONM23", ou="Desktop Computers/Operaciones"), pmp("WORKSTATIONM23", cod=29), epdr("WORKSTATIONM23")),
    "WORKSTATIONM24": ("AGENTE_FALLIDO",    ad("WORKSTATIONM24", ou="Desktop Computers/Operaciones"), pmp("WORKSTATIONM24", cod=21), epdr("WORKSTATIONM24")),
    "LAPTOPCAT18":    ("AGENTE_FALLIDO",    ad("LAPTOPCAT18", ou="Laptop Computers/Ventas"), pmp("LAPTOPCAT18", cod=23), None),
    # DMZ: nunca hace logon pero NO es fantasma
    "CATSRVDMZ01":    ("COMPLETO",          ad("CATSRVDMZ01", nunca=True, esperado=True), pmp("CATSRVDMZ01"), epdr("CATSRVDMZ01")),
    "AZUREADSSOACC":  ("SIN_AMBOS_AGENTES", ad("AZUREADSSOACC", nunca=True, esperado=True, ou="Computers"), None, None),
}


def main():
    fallos = 0

    print("=" * 70)
    print("1. NORMALIZACION DE HOSTNAMES")
    print("=" * 70)
    for entrada, esperado in CASOS_HOST:
        obtenido = normalizar_host(entrada)
        ok = obtenido == esperado
        fallos += 0 if ok else 1
        print(f"  [{'OK ' if ok else 'X  '}] {str(entrada)!r:32} -> {obtenido!r}")

    print("\n" + "=" * 70)
    print("2. PARSEO DE FECHAS (3 formatos distintos)")
    print("=" * 70)
    for nombre, valor, debe in CASOS_FECHA:
        d = parsear_fecha(valor)
        ok = (d is not None) == debe
        fallos += 0 if ok else 1
        res = f"{d} ({dias_desde(d)} dias)" if d else "None"
        print(f"  [{'OK ' if ok else 'X  '}] {nombre:28} {res}")

    print("\n" + "=" * 70)
    print("3. CLASIFICACION POR CONVENCION DE NOMBRES")
    print("=" * 70)
    for nombre, esperado in CASOS_TIPO:
        obtenido = clasificar_tipo(nombre)
        ok = obtenido == esperado
        fallos += 0 if ok else 1
        print(f"  [{'OK ' if ok else 'X  '}] {nombre:20} -> {obtenido}")

    print("\n" + "=" * 70)
    print("4. RUTA DE OU DESDE EPDR")
    print("=" * 70)
    for entrada, esperado in CASOS_OU_CANONICAL:
        obtenido = ou_desde_canonical(entrada)
        ok = obtenido == esperado
        fallos += 0 if ok else 1
        print(f"  [{'OK ' if ok else 'X  '}] {obtenido!r}")

    print("\n" + "=" * 70)
    print("5. FILTRO DE OU (lista blanca)")
    print(f"   OU_INCLUIDAS = {OU_FILTRO}")
    print("=" * 70)
    for ou, esperado in CASOS_OU_FILTRO:
        obtenido = ou_coincide(ou, OU_FILTRO)
        ok = obtenido == esperado
        fallos += 0 if ok else 1
        marca = "INCLUIDA" if obtenido else "excluida"
        print(f"  [{'OK ' if ok else 'X  '}] {ou[:48]:50} {marca}")

    print("\n" + "=" * 70)
    print("6. ESTADOS DE COBERTURA")
    print("=" * 70)
    l_ad = [v[1] for v in ESCENARIOS.values() if v[1]]
    l_pmp = [v[2] for v in ESCENARIOS.values() if v[2]]
    l_epdr = [v[3] for v in ESCENARIOS.values() if v[3]]

    filas, _ = conciliar(l_ad, l_pmp, l_epdr, UMBRALES)
    por_host = {f["host"]: f for f in filas}

    for host, (esperado, *_) in ESCENARIOS.items():
        obtenido = por_host.get(host, {}).get("estado")
        ok = obtenido == esperado
        fallos += 0 if ok else 1
        print(f"  [{'OK ' if ok else 'X  '}] {host:16} esperado={esperado:18} obtenido={obtenido}")

    print("\n" + "=" * 70)
    print("7. CONCILIACION CON FILTRO DE OU ACTIVO")
    print("=" * 70)
    filas_f, desc = conciliar(l_ad, l_pmp, l_epdr, UMBRALES_FILTRO)
    hosts_f = {f["host"] for f in filas_f}

    # AZUREADSSOACC esta en OU 'Computers' -> debe quedar fuera
    ok = "AZUREADSSOACC" not in hosts_f
    fallos += 0 if ok else 1
    print(f"  [{'OK ' if ok else 'X  '}] AZUREADSSOACC (OU=Computers) excluido")

    ok = "CATSRVMON01" in hosts_f
    fallos += 0 if ok else 1
    print(f"  [{'OK ' if ok else 'X  '}] CATSRVMON01 (OU=Servers) incluido")

    ok = "LAPTOPCAT26" in hosts_f
    fallos += 0 if ok else 1
    print(f"  [{'OK ' if ok else 'X  '}] LAPTOPCAT26 (OU=Laptop Computers/...) incluido")

    print(f"\n  Sin filtro: {len(filas)} equipos")
    print(f"  Con filtro: {len(filas_f)} equipos")
    print(f"  Descartados: {desc}")

    print("\n" + "=" * 70)
    print("8. RESUMEN EJECUTIVO")
    print("=" * 70)
    print(json.dumps(resumir(filas_f, desc), indent=2, ensure_ascii=False))

    print()
    print("=" * 70)
    print("TODAS LAS PRUEBAS PASARON" if fallos == 0 else f"{fallos} PRUEBAS FALLARON")
    print("=" * 70)
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
