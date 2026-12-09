"""Login L-1: token de sesion firmado y validacion de la configuracion del modo login."""
import base64
import json

import pytest

from app import sesion
from app.config import load_settings

SECRETO = "s" * 40


def test_emitir_y_leer_devuelven_usuario_y_rol():
    assert sesion.leer(sesion.emitir("jramos", "admin", SECRETO, 8), SECRETO) == ("jramos", "admin")


def test_token_vencido_se_rechaza():
    t = sesion.emitir("jramos", "viewer", SECRETO, 8, ahora=1000.0)
    assert sesion.leer(t, SECRETO, ahora=1000.0 + 8 * 3600 - 1) == ("jramos", "viewer")
    assert sesion.leer(t, SECRETO, ahora=1000.0 + 8 * 3600 + 1) is None


def test_token_con_otro_secreto_se_rechaza():
    assert sesion.leer(sesion.emitir("jramos", "admin", SECRETO, 8), "o" * 40) is None


def test_token_manipulado_no_escala_el_rol():
    cuerpo, firma = sesion.emitir("lector", "viewer", SECRETO, 8).split(".")
    datos = json.loads(base64.urlsafe_b64decode(cuerpo + "=" * (-len(cuerpo) % 4)))
    datos["r"] = "admin"
    nuevo = base64.urlsafe_b64encode(json.dumps(datos).encode()).decode().rstrip("=")
    assert sesion.leer(f"{nuevo}.{firma}", SECRETO) is None


@pytest.mark.parametrize("basura", ["", "x", "a.b", "%%%.%%%", "a.b.c", None])
def test_basura_y_vacio_dan_none(basura):
    assert sesion.leer(basura, SECRETO) is None


def test_rol_desconocido_se_rechaza():
    assert sesion.leer(sesion.emitir("x", "root", SECRETO, 8), SECRETO) is None


BASE = {"LDAP_SERVIDORES": "dc1", "SESION_SECRETO": SECRETO,
        "LDAP_GRUPO_ADMIN_DN": "CN=A,DC=x", "LDAP_GRUPO_VIEWER_DN": "CN=V,DC=x"}


@pytest.mark.parametrize("falta", ["SESION_SECRETO", "LDAP_GRUPO_ADMIN_DN", "LDAP_GRUPO_VIEWER_DN"])
def test_load_settings_modo_login_falla_cerrado(falta):
    env = {k: v for k, v in BASE.items() if k != falta}
    with pytest.raises(ValueError):
        load_settings(env)


def test_secreto_corto_falla_cerrado():
    with pytest.raises(ValueError):
        load_settings({**BASE, "SESION_SECRETO": "corto"})


def test_load_settings_sin_ldap_no_exige_nada():
    s = load_settings({})
    assert not s.modo_login and s.ldap_servidores == ()


def test_load_settings_lee_los_valores_y_el_secreto_de_archivo(tmp_path):
    f = tmp_path / "sesion"
    f.write_text(SECRETO + "\n", encoding="utf-8")
    env = {k: v for k, v in BASE.items() if k != "SESION_SECRETO"}
    s = load_settings({**env, "LDAP_SERVIDORES": "dc1, dc2", "SESION_SECRETO_FILE": str(f), "LDAP_PUERTO": "1636", "SESION_HORAS": "4"})
    assert s.modo_login and s.ldap_servidores == ("dc1", "dc2") and s.ldap_puerto == 1636
    assert s.sesion_secreto == SECRETO and s.sesion_horas == 4
    assert (s.ldap_sufijo_upn, s.login_max_fallos, s.login_bloqueo_min) == ("elcatador.local", 5, 15)
