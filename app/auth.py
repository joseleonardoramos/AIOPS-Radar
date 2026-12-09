"""Login (fase L): /api/login, /api/logout, /api/sesion y limite de intentos. La identidad vive en una cookie firmada (app/sesion.py)."""
from __future__ import annotations

import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import sesion
from .gestion import verificar_csrf

log = logging.getLogger("aiops.login")
COOKIE = "aiops_sesion"
router = APIRouter(prefix="/api", tags=["sesion"])


class LimitadorIntentos:
    """Fallos seguidos por clave (usuario, IP). shortcut: en memoria y por worker, con 2 workers el tope real es hasta el doble; AD sigue siendo la ultima barrera."""

    def __init__(self, max_fallos: int, bloqueo_min: int, reloj=time.monotonic):
        self.max, self.ventana, self.reloj = max_fallos, bloqueo_min * 60, reloj
        self._d: dict[str, list[float]] = {}  # clave -> [fallos, inicio, bloqueado_hasta]

    def _vivo(self, clave: str) -> list[float] | None:
        e, t = self._d.get(clave), self.reloj()
        if e and (t >= e[2] if e[2] else t - e[1] > self.ventana):
            del self._d[clave]
            return None
        return e

    def bloqueado(self, *claves: str) -> bool:
        return any((e := self._vivo(c)) and e[2] for c in claves)

    def fallo(self, *claves: str) -> None:
        for c in claves:
            e = self._vivo(c) or self._d.setdefault(c, [0, self.reloj(), 0])
            e[0] += 1
            if e[0] >= self.max:
                e[2] = self.reloj() + self.ventana

    def exito(self, *claves: str) -> None:
        for c in claves:
            self._d.pop(c, None)


class Credenciales(BaseModel):
    usuario: str = Field(max_length=128)
    clave: str = Field(max_length=256)


def usuario_de_sesion(request: Request) -> tuple[str, str] | None:
    s = request.app.state.settings
    return sesion.leer(request.cookies.get(COOKIE), s.sesion_secreto) if s.modo_login else None


def _csrf(request: Request) -> None:
    """Va como dependencia para que corra antes de validar el cuerpo: login apagado es 404 y sin CSRF 403, nunca 422."""
    if not request.app.state.settings.modo_login:
        raise HTTPException(404, "Login desactivado")
    verificar_csrf(request)


@router.post("/login", summary="Entra con usuario y clave de AD; pone la cookie de sesion")
def login(request: Request, response: Response, cred: Credenciales, _=Depends(_csrf)):
    s, lim = request.app.state.settings, request.app.state.limitador
    claves = (f"u:{cred.usuario.strip().lower()}", f"ip:{request.client.host if request.client else '-'}")
    if lim.bloqueado(*claves):
        log.warning("login bloqueado usuario=%s ip=%s", cred.usuario[:64], claves[1][3:])
        raise HTTPException(429, "Demasiados intentos. Espere unos minutos")
    r = request.app.state.directorio.autenticar(cred.usuario.strip(), cred.clave)
    if r.motivo == "no_disponible":
        log.error("login: directorio no disponible usuario=%s", cred.usuario[:64])
        raise HTTPException(503, "Servicio de acceso no disponible")
    if r.motivo == "sin_permiso":
        log.warning("login sin permiso usuario=%s ip=%s", r.usuario, claves[1][3:])
        raise HTTPException(403, "Su usuario no tiene permiso para este tablero")
    if not r.ok:
        lim.fallo(*claves)
        log.warning("login fallido usuario=%s ip=%s", cred.usuario[:64], claves[1][3:])
        raise HTTPException(401, "Usuario o contraseña incorrectos")
    lim.exito(*claves)
    response.set_cookie(COOKIE, sesion.emitir(r.usuario, r.rol, s.sesion_secreto, s.sesion_horas), max_age=s.sesion_horas * 3600,
                        httponly=True, samesite="strict", secure=s.hsts, path="/")
    log.info("login ok usuario=%s rol=%s ip=%s", r.usuario, r.rol, claves[1][3:])
    return {"usuario": r.usuario, "rol": r.rol}


@router.post("/logout", status_code=204, summary="Cierra la sesion (borra la cookie)")
def logout(_=Depends(_csrf)):
    resp = Response(status_code=204)  # con 204 FastAPI descarta las cabeceras del Response inyectado
    resp.delete_cookie(COOKIE, path="/")
    return resp


@router.get("/sesion", summary="Quien soy: si el login esta activo, mi usuario y mi rol")
def quien(request: Request):
    u = usuario_de_sesion(request)
    return {"login_habilitado": request.app.state.settings.modo_login, "usuario": u[0] if u else None, "rol": u[1] if u else None}
