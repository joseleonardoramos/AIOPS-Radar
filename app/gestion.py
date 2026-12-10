"""Gestion de excepciones (fase E2): quien escribe, si puede, y defensa CSRF. docs/DISENO_EXCEPCIONES.md §5 y §6.

La identidad sale SOLO de la cabecera de oauth2-proxy y SOLO si CONFIAR_CABECERAS_PROXY=true: sin el proxy delante,
cualquiera podria enviar esa cabecera. Nunca del login Basic, que es compartido y no identifica a nadie.
"""
from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal, Optional
from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import BaseModel, StringConstraints
from starlette.requests import Request

from extractores.normalizar import normalizar_host

from .config import Settings

CABECERA_ACTOR = "x-auth-request-email"
CABECERA_CSRF = "x-aiops-gestion"


def actor(request: Request, s: Settings) -> str | None:
    if s.modo_login:  # la identidad es la sesion que el middleware dejo en request.state
        return getattr(request.state, "rol", None) and request.state.user
    if not s.confiar_cabeceras_proxy:
        return None
    correo = request.headers.get(CABECERA_ACTOR, "").strip().lower()
    return correo[:256] or None


def es_admin(correo: str | None, s: Settings, rol: str | None = None) -> bool:
    if s.modo_login:
        return rol == "admin"
    return bool(correo) and correo in s.gestion_admins


def verificar_csrf(request: Request) -> None:
    """JSON + cabecera propia + Origin del mismo host. Un formulario de otro sitio no puede producir las tres."""
    tipo = request.headers.get("content-type", "").split(";")[0].strip().lower()
    origen = request.headers.get("origin", "")
    # Se compara solo el host: detras del proxy TLS el esquema interno es http aunque el navegador vea https
    if tipo != "application/json" or request.headers.get(CABECERA_CSRF) != "1" or not origen \
            or urlsplit(origen).netloc.lower() != request.headers.get("host", "").lower():
        raise HTTPException(403, "Peticion rechazada (CSRF)")


# ------------------------------------------------------------------ reglas (el navegador las repite solo como ayuda)
Clasificacion = Literal["nombre_virtual_cluster", "infraestructura", "sistema_legacy", "fuera_de_alcance_aprobado",
                        "falso_positivo", "cuenta_servicio", "cuenta_tecnica", "cuenta_compartida", "break_glass", "otro"]
Motivo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=15, max_length=500)]
SOLO_USUARIO, SOLO_EQUIPO = {"cuenta_servicio", "cuenta_tecnica", "cuenta_compartida", "break_glass"}, {"nombre_virtual_cluster"}
MAX_DIAS = 365


class Alta(BaseModel):
    tipo_objeto: Literal["EQUIPO", "USUARIO"]
    clave: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
    tenant: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]] = None
    afecta: Literal["compliance", "parches", "mfa"]
    clasificacion: Clasificacion
    motivo: Motivo
    caducidad: Literal["30", "90", "fecha", "permanente"]
    vigente_hasta: Optional[dt.date] = None


class Extension(BaseModel):
    caducidad: Literal["30", "90", "fecha"]
    vigente_hasta: Optional[dt.date] = None
    motivo: Motivo


class Revocacion(BaseModel):
    motivo: Motivo


def fecha_fin(caducidad: str, vigente_hasta: dt.date | None, hoy: dt.date) -> dt.date | None:
    """Ultimo dia de vigencia; None = permanente."""
    if caducidad == "permanente":
        return None
    if caducidad in ("30", "90"):
        return hoy + dt.timedelta(days=int(caducidad))
    if vigente_hasta is None or not hoy <= vigente_hasta <= hoy + dt.timedelta(days=MAX_DIAS):
        raise HTTPException(422, f"La fecha de caducidad debe estar entre hoy y {MAX_DIAS} dias")
    return vigente_hasta


def validar_alta(a: Alta, hoy: dt.date) -> dict:
    """Fila lista para dbo.excepcion, con las reglas de la matriz de 10_excepciones.sql (CK_excepcion_objeto y _matriz)."""
    equipo = a.tipo_objeto == "EQUIPO"
    if equipo and (a.afecta == "mfa" or a.tenant):
        raise HTTPException(422, "Un equipo solo se excluye de compliance o parches, sin tenant")
    if not equipo and (a.afecta != "mfa" or not a.tenant):
        raise HTTPException(422, "Un usuario solo se excluye de MFA y requiere su tenant")
    if (equipo and a.clasificacion in SOLO_USUARIO) or (not equipo and a.clasificacion in SOLO_EQUIPO):
        raise HTTPException(422, "Esa clasificacion no aplica a este tipo de objeto")
    objeto = normalizar_host(a.clave) if equipo else a.clave.lower()
    if not objeto:
        raise HTTPException(422, "Falta el objeto")
    hasta = fecha_fin(a.caducidad, a.vigente_hasta, hoy)
    return {"tipo_objeto": a.tipo_objeto, "clave": objeto, "tenant": None if equipo else a.tenant, "afecta": a.afecta,
            "clasificacion": a.clasificacion, "motivo": a.motivo, "vigente_desde": hoy, "vigente_hasta": hasta,
            "permanente": int(hasta is None)}
