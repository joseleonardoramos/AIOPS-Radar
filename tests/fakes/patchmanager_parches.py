"""Constructores de parches para las pruebas de reglas (PARCHES_ESPECIFICACION §9).

Producen dicts ya normalizados, con las claves que lee extractores/parches_reglas.py:
  vendor, descripcion, gravedad, publicado_ms, estado, codigo_error.
El extractor real (Fase 2) convierte la forma cruda de Patch Manager a esta forma.
"""
import datetime as dt
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Santo_Domingo")
HOY = dt.date(2026, 12, 3)
DESC_CU_SERVIDOR = "2026-11 Cumulative Update for Windows Server 2019 for x64-based Systems (KB5131085)"
DESC_CU_ENDPOINT = "2026-11 Cumulative Update for Windows 11 Version 24H2 for x64-based Systems (KB5131001)"
DESC_NET = "2026-11 Cumulative Update for .NET Framework 4.8 for Windows 11 (KB5131200)"
DESC_PREVIEW = "2026-11 Cumulative Update Preview for Windows 11 Version 24H2 (KB5131300)"


def publicado_ms(dias_atras, hoy=HOY):
    """Milisegundos del inicio del día local en que se publicó (hoy - dias_atras)."""
    dia = hoy - dt.timedelta(days=dias_atras)
    return int(dt.datetime(dia.year, dia.month, dia.day, tzinfo=TZ).timestamp() * 1000)


def parche(dias=0, descripcion=DESC_CU_ENDPOINT, gravedad="Critical", vendor="Microsoft",
           estado="Missing", codigo_error=None, hoy=HOY):
    """Parche publicado hace `dias` días. estado 'Missing' = pendiente."""
    return {
        "vendor": vendor,
        "descripcion": descripcion,
        "gravedad": gravedad,
        "publicado_ms": publicado_ms(dias, hoy),
        "estado": estado,
        "codigo_error": codigo_error,
    }
