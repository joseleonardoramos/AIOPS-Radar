"""Gestion de excepciones (fase E2): quien escribe, si puede, y defensa CSRF. docs/DISENO_EXCEPCIONES.md §5 y §6.

La identidad sale SOLO de la cabecera de oauth2-proxy y SOLO si CONFIAR_CABECERAS_PROXY=true: sin el proxy delante,
cualquiera podria enviar esa cabecera. Nunca del login Basic, que es compartido y no identifica a nadie.
"""
from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import HTTPException
from starlette.requests import Request

from .config import Settings

CABECERA_ACTOR = "x-auth-request-email"
CABECERA_CSRF = "x-aiops-gestion"


def actor(request: Request, s: Settings) -> str | None:
    if not s.confiar_cabeceras_proxy:
        return None
    correo = request.headers.get(CABECERA_ACTOR, "").strip().lower()
    return correo[:256] or None


def es_admin(correo: str | None, s: Settings) -> bool:
    return bool(correo) and correo in s.gestion_admins


def verificar_csrf(request: Request) -> None:
    """JSON + cabecera propia + Origin del mismo host. Un formulario de otro sitio no puede producir las tres."""
    tipo = request.headers.get("content-type", "").split(";")[0].strip().lower()
    origen = request.headers.get("origin", "")
    # Se compara solo el host: detras del proxy TLS el esquema interno es http aunque el navegador vea https
    if tipo != "application/json" or request.headers.get(CABECERA_CSRF) != "1" or not origen \
            or urlsplit(origen).netloc.lower() != request.headers.get("host", "").lower():
        raise HTTPException(403, "Peticion rechazada (CSRF)")
