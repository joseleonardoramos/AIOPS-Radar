"""Sesion sin estado: token = base64url(json{u,r,e}) + "." + base64url(HMAC-SHA256). Se revoca solo al vencer o cambiando el secreto."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

ROLES = ("admin", "viewer")
COOKIE = "aiops_sesion"


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _firma(cuerpo: str, secreto: str) -> str:
    return _b64(hmac.new(secreto.encode(), cuerpo.encode(), hashlib.sha256).digest())


def emitir(usuario: str, rol: str, secreto: str, horas: int, ahora: float | None = None) -> str:
    t = time.time() if ahora is None else ahora
    cuerpo = _b64(json.dumps({"u": usuario, "r": rol, "e": t + horas * 3600}, separators=(",", ":")).encode())
    return f"{cuerpo}.{_firma(cuerpo, secreto)}"


def leer(token: str | None, secreto: str, ahora: float | None = None) -> tuple[str, str] | None:
    try:
        cuerpo, firma = token.split(".")
        if not hmac.compare_digest(firma, _firma(cuerpo, secreto)):
            return None
        d = json.loads(base64.urlsafe_b64decode(cuerpo + "=" * (-len(cuerpo) % 4)))
        if d["r"] not in ROLES or not d["u"] or (time.time() if ahora is None else ahora) > float(d["e"]):
            return None
        return str(d["u"]), d["r"]
    except Exception:  # noqa: BLE001 - cualquier token mal formado es "sin sesion"
        return None
