"""
HTTP robusto para las tres fuentes.

* Reintentos con espera creciente ante 429/5xx y cortes de red. Una caida de 30 s en
  ADManager o WatchGuard ya no tumba la corrida de las 02:00.
* Enmascarado de secretos: los mensajes de error de `requests` incluyen la URL completa;
  si el login clasico de Patch Manager se usa (sin API Key) la clave viaja en la URL.
"""
import os
import re

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

REINTENTOS = int(os.getenv("HTTP_REINTENTOS", "3"))
BACKOFF = float(os.getenv("HTTP_BACKOFF", "2"))
CODIGOS_REINTENTABLES = (429, 500, 502, 503, 504)


def sesion_con_reintentos(reintentos=None, backoff=None):
    reintentos = REINTENTOS if reintentos is None else reintentos
    backoff = BACKOFF if backoff is None else backoff
    politica = Retry(
        total=reintentos, connect=reintentos, read=reintentos, status=reintentos,
        backoff_factor=backoff, status_forcelist=CODIGOS_REINTENTABLES,
        allowed_methods=frozenset({"GET", "POST"}),   # el POST de OAuth es idempotente
        respect_retry_after_header=True,
        raise_on_status=False,        # agotados los reintentos devuelve la ultima respuesta
    )
    sesion = requests.Session()
    adaptador = HTTPAdapter(max_retries=politica)
    sesion.mount("https://", adaptador)
    sesion.mount("http://", adaptador)
    return sesion


_PATRONES_SECRETOS = (
    (re.compile(r"(?i)(password|passwd|pwd|clave|authtoken|auth_token|api[_-]?key|access_token|secret)=([^&\s'\")]+)"),
     r"\1=***"),
    (re.compile(r"(?i)(authorization['\"]?\s*[:=]\s*['\"]?)(basic|bearer)?\s*[A-Za-z0-9._~+/=-]{8,}"),
     r"\1***"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 ***"),
)


def ocultar_secretos(texto) -> str:
    """Quita contrasenas, tokens y API keys de un texto antes de loguearlo o guardarlo."""
    salida = str(texto)
    for patron, reemplazo in _PATRONES_SECRETOS:
        salida = patron.sub(reemplazo, salida)
    return salida
