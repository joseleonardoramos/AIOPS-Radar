"""Reglas puras de postura de parches (docs/PARCHES_ESPECIFICACION.md §3). Sin red ni base de datos.

Entrada: parches ya normalizados por el extractor (Fase 2), con las claves:
  vendor, descripcion, gravedad, publicado_ms (int | None), estado ("Missing" = pendiente),
  codigo_error (str | None).
"""
import datetime as dt
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Santo_Domingo")
GRAVEDADES = ("Critical", "Important", "Unrated")
# tipo de indicador -> (días para AL_DIA, días máximos para ATRASADO)
LIMITES = {"endpoint": (30, 60), "servidor": (50, 90)}
TIPO_INDICADOR = {"Laptop": "endpoint", "Desktop": "endpoint", "Servidor": "servidor"}
CODIGOS_SIN_ERROR = (None, "", "--", "-1", "0")


def tipo_indicador(tipo_equipo):
    """endpoint | servidor | None. Los tipos sin indicador (Almacenamiento, Cuenta de servicio...) dan None."""
    return TIPO_INDICADOR.get(tipo_equipo)


def es_net(parche):
    return ".net" in parche["descripcion"].lower()


def cuenta_indicador(parche, incluir_net=False):
    """Acumulativo de Windows de Microsoft, sin Preview, de gravedad contable; .NET solo con incluir_net."""
    desc = parche["descripcion"].lower()
    if not parche["vendor"].startswith("Microsoft"):
        return False
    if "cumulative update" not in desc or "preview" in desc:
        return False
    if parche["gravedad"] not in GRAVEDADES:
        return False
    return incluir_net or not es_net(parche)


def pendientes_que_cuentan(parches, incluir_net=False):
    return [p for p in parches if p["estado"] == "Missing" and cuenta_indicador(p, incluir_net)]


def atraso_dias(pendientes, hoy):
    """Días desde la publicación del pendiente más antiguo; 0 si no hay pendientes que cuenten."""
    fechas = [dt.datetime.fromtimestamp(p["publicado_ms"] / 1000, TZ).date()
              for p in pendientes if p["publicado_ms"] is not None]
    return max(0, (hoy - min(fechas)).days) if fechas else 0


def estado(tipo, dias_atraso, con_datos, dias_sin_escaneo, es_legacy, escaneo_max=7):
    """LEGACY -> DESCONOCIDO -> por atraso. None si el tipo no tiene indicador."""
    if tipo not in LIMITES:
        return None
    if es_legacy:
        return "LEGACY"
    if not con_datos or dias_sin_escaneo is None or dias_sin_escaneo > escaneo_max:
        return "DESCONOCIDO"
    dias, dias_max = LIMITES[tipo]
    if dias_atraso <= dias:
        return "AL_DIA"
    if dias_atraso <= dias_max:
        return "ATRASADO"
    return "MUY_ATRASADO"


def motivo_legacy(so, host, textos_so=(), hosts=()):
    """'so:<texto>' si el SO contiene un texto legacy (coincidencia por subcadena), 'manual:lista' si el
    host está en la lista provisional, o None."""
    so_bajo = (so or "").lower()
    for texto in textos_so:
        if texto.lower() in so_bajo:
            return f"so:{texto}"
    if (host or "").upper() in {h.upper() for h in hosts}:
        return "manual:lista"
    return None


def es_error_instalacion(codigo):
    return codigo not in CODIGOS_SIN_ERROR


def errores_instalacion(parches):
    return [p["codigo_error"] for p in parches if es_error_instalacion(p["codigo_error"])]


def porcentaje_al_dia(filas):
    """% AL_DIA sobre vigentes en AD, sin LEGACY y sin filas sin indicador. None si no hay base.
    Cada fila: {"ad_vigente": bool, "estado": str | None}."""
    base = [f for f in filas if f["ad_vigente"] and f["estado"] not in (None, "LEGACY")]
    if not base:
        return None
    return 100.0 * sum(f["estado"] == "AL_DIA" for f in base) / len(base)
