"""Tablero de riesgo: reglas puras (docs/superpowers/specs/2026-12-14-tablero-riesgo-design.md §3).

Clasifica filas que ya traen las vistas de detalle; no recalcula si algo cumple. Los booleanos llegan como 0/1 o bool.
"""
from __future__ import annotations

import datetime as dt
import os
from typing import NamedTuple, Optional

from .mfa_routes import CLASES


#: claves de empresa = claves de tenant de MFA (MFA_TENANTS); un equipo es de Bona si su nombre empieza por uno de estos prefijos
EMPRESAS = ("catador", "bona")
PREFIJOS_BONA = tuple(x.strip().upper() for x in os.environ.get("EMPRESA_BONA_PREFIJOS", "BONA,BN").strip("\"' ").split(",") if x.strip())


def empresa_de_host(host: str, prefijos_bona: tuple = PREFIJOS_BONA) -> str:
    return "bona" if (host or "").upper().startswith(prefijos_bona) else "catador"


class Problema(NamedTuple):
    titulo: str
    gravedad: str   # Crítico | Alto | Medio: etiqueta, no puntuacion
    accion: str
    familia: str    # epdr | gobierno | parches | mfa


#: en orden de gravedad: es el orden de la lista
PROBLEMAS: dict[str, Problema] = {
    "mfa_admin": Problema("Administradores sin MFA", "Crítico", "Registrar MFA hoy o quitarle el rol", "mfa"),
    "epdr_servidor": Problema("Servidores sin antivirus funcionando", "Crítico", "Instalar o reparar el antivirus", "epdr"),
    "parches_muy_servidor": Problema("Servidores muy atrasados en parches", "Crítico",
                                     "Instalar los parches en la próxima ventana", "parches"),
    "epdr_equipo": Problema("Laptops y desktops sin antivirus funcionando", "Alto", "Instalar o reparar el antivirus", "epdr"),
    "fuera_gobierno": Problema("Equipos con agente que no están en AD", "Alto", "Unirlo al dominio o retirarlo", "gobierno"),
    "parches_sin_agente": Problema("Equipos sin agente de parches", "Alto", "Instalar el agente de parches", "parches"),
    "parches_muy_equipo": Problema("Laptops y desktops muy atrasados", "Alto", "Instalar los parches pendientes", "parches"),
    "mfa_usuario": Problema("Usuarios sin MFA", "Alto", "Que complete el registro de MFA", "mfa"),
    "mfa_solo_nube": Problema("Cuentas solo en la nube sin MFA", "Alto",
                              "Confirmar que la cuenta se usa; activar MFA o bloquearla", "mfa"),
    "parches_sin_escaneo": Problema("Equipos sin escaneo reciente", "Medio", "Revisar el agente y lanzar un escaneo", "parches"),
    "parches_atrasado": Problema("Equipos atrasados en parches", "Medio", "Instalar los parches pendientes", "parches"),
    "mfa_buzon": Problema("Buzones compartidos o salas con inicio de sesión habilitado", "Medio",
                          "Bloquear el inicio de sesión en Entra", "mfa"),
}


def problema_equipo(fila: dict) -> Optional[str]:
    if not fila["en_ad"]:
        return None if fila["excepcion_clasificacion"] else "fuera_gobierno"
    if fila["en_alcance"] and not fila["protegido_epdr"]:
        return "epdr_servidor" if fila["tipo_equipo"] == "Servidor" else "epdr_equipo"
    return None


def problema_parches(fila: dict, estado: str) -> Optional[str]:
    """`estado` es el de la variante oficial (con o sin .NET)."""
    if not fila["en_indicador"]:
        return None
    if estado == "DESCONOCIDO":
        return "parches_sin_escaneo" if fila["resource_id"] else "parches_sin_agente"
    if estado == "MUY_ATRASADO":
        return "parches_muy_servidor" if fila["tipo_equipo"] == "Servidor" else "parches_muy_equipo"
    return "parches_atrasado" if estado == "ATRASADO" else None


def en_solo_nube(u: dict) -> bool:
    """Mismo criterio que vw_mfa_detalle.solo_nube_revisar."""
    return bool(u["habilitado"] and u["tipo_usuario"] != "Guest" and u["alcance_ad"] == "solo_nube"
                and not u["buzon_no_personal"] and not u["excepcion_clasificacion"])


def buzon_habilitado(u: dict) -> bool:
    return bool(u["habilitado"] and u["tipo_usuario"] != "Guest" and u["buzon_no_personal"])


def problema_mfa(u: dict) -> Optional[str]:
    """Un usuario sale en un solo problema; el orden decide. La condicion de admin es la de vw_mfa_kpi.admins_sin_mfa."""
    nube = en_solo_nube(u)
    de_clase = (u["excepcion_clasificacion"] in CLASES and not u["mfa_ok"] and u["habilitado"]
                and u["tipo_usuario"] != "Guest")
    if u["es_admin"] and ((u["en_alcance"] and not u["cumple"]) or (nube and not u["mfa_ok"]) or de_clase):
        return "mfa_admin"
    if u["en_alcance"] and not u["cumple"]:
        return "mfa_usuario"
    if nube and not u["mfa_ok"]:
        return "mfa_solo_nube"
    return "mfa_buzon" if buzon_habilitado(u) else None


def desde(fechas_fuente: list[str], fechas_caso: set[str]) -> Optional[str]:
    """Primer dia de la racha que llega al ultimo dia de la fuente; None si hoy no esta. `fechas_fuente` va ordenada."""
    primero = None
    for f in reversed(fechas_fuente):
        if f not in fechas_caso:
            break
        primero = f
    return primero


def comparar(inicio: set, fin: set, alcance_fin: set) -> tuple[set, set, set]:
    """(resueltos, salidos del alcance, nuevos) sobre casos (familia, tenant, caso)."""
    ya_no = inicio - fin
    resueltos = ya_no & alcance_fin
    return resueltos, ya_no - resueltos, fin - inicio


def trimestre(fecha: str) -> str:
    return f"{fecha[:4]}-T{(int(fecha[5:7]) - 1) // 3 + 1}"


def limites(t: str) -> tuple[str, str]:
    anio, n = int(t[:4]), int(t[-1])
    sig = dt.date(anio + (n == 4), n * 3 % 12 + 1, 1)
    return dt.date(anio, n * 3 - 2, 1).isoformat(), (sig - dt.timedelta(days=1)).isoformat()
