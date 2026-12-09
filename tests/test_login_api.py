"""Login L-3: /api/login, /api/logout, /api/sesion y limite de intentos (directorio falso, sin LDAP)."""
import dataclasses
import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import sesion
from app.auth import LimitadorIntentos, router
from app.config import Settings
from app.ldap_auth import ResultadoLogin

SECRETO = "s" * 40
CSRF = {"X-AIOPS-Gestion": "1", "Origin": "http://testserver"}
CLAVE = "Cl4ve-Secret@!"
GENERICO = "Usuario o contraseña incorrectos"


class Falso:
    """Directorio falso: usuario -> resultado; registra las llamadas."""

    def __init__(self, tabla=None):
        self.tabla, self.llamadas = tabla or {}, []

    def autenticar(self, usuario, clave):
        self.llamadas.append((usuario, clave))
        return self.tabla.get(usuario.lower(), ResultadoLogin(False, motivo="credenciales"))


OK_ADMIN = ResultadoLogin(True, "jramos", "admin")
OK_VIEWER = ResultadoLogin(True, "lector", "viewer")


def cliente(directorio=None, reloj=None, **kw):
    app = FastAPI()
    app.include_router(router)
    s = dataclasses.replace(Settings(), **{"ldap_servidores": ("dc1",), "sesion_secreto": SECRETO, **kw})
    app.state.settings, app.state.directorio = s, directorio
    app.state.limitador = LimitadorIntentos(s.login_max_fallos, s.login_bloqueo_min, **({"reloj": reloj} if reloj else {}))
    return TestClient(app)


def entrar(c, usuario="jramos", clave=CLAVE, headers=CSRF):
    return c.post("/api/login", json={"usuario": usuario, "clave": clave}, headers=headers)


def test_login_correcto_pone_cookie_httponly_samesite_strict_y_devuelve_rol():
    r = entrar(cliente(Falso({"jramos": OK_ADMIN})))
    assert r.status_code == 200 and r.json() == {"usuario": "jramos", "rol": "admin"}
    ck = r.headers["set-cookie"].lower()
    assert "aiops_sesion=" in ck and "httponly" in ck and "samesite=strict" in ck and "path=/" in ck and "secure" not in ck
    assert sesion.leer(r.cookies["aiops_sesion"], SECRETO) == ("jramos", "admin")


def test_cookie_secure_solo_con_hsts():
    r = entrar(cliente(Falso({"jramos": OK_ADMIN}), hsts=True))
    assert "secure" in r.headers["set-cookie"].lower()


@pytest.mark.parametrize("headers,json", [
    ({"Origin": "http://testserver"}, True),                       # sin cabecera propia
    ({**CSRF, "Origin": "http://otro.example"}, True),              # Origin ajeno
    ({"X-AIOPS-Gestion": "1"}, True),                              # sin Origin
])
def test_login_sin_csrf_es_403_y_no_consulta_el_directorio(headers, json):
    d = Falso({"jramos": OK_ADMIN})
    assert entrar(cliente(d), headers=headers).status_code == 403 and d.llamadas == []


def test_login_con_formulario_no_json_es_403():
    d = Falso({"jramos": OK_ADMIN})
    r = cliente(d).post("/api/login", data={"usuario": "jramos", "clave": CLAVE}, headers=CSRF)
    assert r.status_code == 403 and d.llamadas == []


def test_credenciales_malas_y_entrada_invalida_dan_el_mismo_401_y_texto():
    d = Falso({"x": ResultadoLogin(False, motivo="entrada_invalida")})
    a, b = entrar(cliente(d), "otro"), entrar(cliente(d), "x")
    assert a.status_code == b.status_code == 401 and a.json() == b.json() == {"detail": GENERICO}


def test_sin_permiso_es_403():
    r = entrar(cliente(Falso({"jramos": ResultadoLogin(False, "jramos", motivo="sin_permiso")})))
    assert r.status_code == 403 and "set-cookie" not in r.headers


def test_directorio_caido_es_503():
    assert entrar(cliente(Falso({"jramos": ResultadoLogin(False, motivo="no_disponible")}))).status_code == 503


def test_cinco_fallos_bloquean_con_429_sin_llamar_al_directorio():
    d = Falso()
    c = cliente(d)
    assert [entrar(c, "jramos", "mala").status_code for _ in range(5)] == [401] * 5
    assert entrar(c, "jramos", "mala").status_code == 429 and len(d.llamadas) == 5
    d.tabla["jramos"] = OK_ADMIN                                   # ni la clave buena entra durante el bloqueo
    assert entrar(c).status_code == 429 and len(d.llamadas) == 5


def test_el_bloqueo_por_usuario_no_depende_de_mayusculas():
    d = Falso()
    c = cliente(d)
    for u in ["JRamos", "jramos", "JRAMOS", "jRamos", "jramos"]:
        entrar(c, u, "mala")
    assert entrar(c, "jramos").status_code == 429


def test_el_bloqueo_por_ip_cubre_usuarios_distintos():
    d = Falso()
    c = cliente(d)
    for i in range(5):
        entrar(c, f"u{i}", "mala")
    assert entrar(c, "nuevo").status_code == 429 and len(d.llamadas) == 5


def test_el_exito_limpia_los_fallos():
    d = Falso({"jramos": OK_ADMIN})
    c = cliente(d)
    for _ in range(4):
        entrar(c, "otro", "mala")
    assert entrar(c).status_code == 200
    for _ in range(4):                                             # la IP volvio a cero: 4 fallos mas no la bloquean
        assert entrar(c, "otro2", "mala").status_code == 401


def test_sin_permiso_y_servicio_caido_no_cuentan_como_fallo():
    d = Falso({"jramos": ResultadoLogin(False, "jramos", motivo="sin_permiso"), "dc": ResultadoLogin(False, motivo="no_disponible")})
    c = cliente(d)
    for _ in range(6):
        assert entrar(c, "jramos").status_code == 403
        assert entrar(c, "dc").status_code == 503


def test_el_limitador_libera_tras_el_bloqueo():
    t = [1000.0]
    lim = LimitadorIntentos(3, 15, reloj=lambda: t[0])
    for _ in range(3):
        lim.fallo("a")
    assert lim.bloqueado("a")
    t[0] += 15 * 60 + 1
    assert not lim.bloqueado("a")
    lim.fallo("a")
    assert not lim.bloqueado("a")                                  # el contador arranco de cero


def test_login_apagado_es_404_y_sesion_dice_false():
    c = cliente(None, ldap_servidores=())
    assert entrar(c).status_code == 404
    assert c.get("/api/sesion").json() == {"login_habilitado": False, "usuario": None, "rol": None}
    assert c.post("/api/logout", headers=CSRF).status_code == 404


def test_sesion_devuelve_usuario_y_rol_con_cookie_valida():
    c = cliente(Falso({"lector": OK_VIEWER}))
    assert c.get("/api/sesion").json() == {"login_habilitado": True, "usuario": None, "rol": None}
    entrar(c, "lector")
    assert c.get("/api/sesion").json() == {"login_habilitado": True, "usuario": "lector", "rol": "viewer"}


def test_sesion_con_cookie_manipulada_es_anonima():
    c = cliente(Falso())
    c.cookies.set("aiops_sesion", "basura.basura")
    assert c.get("/api/sesion").json()["usuario"] is None


def test_logout_borra_la_cookie():
    c = cliente(Falso({"jramos": OK_ADMIN}))
    entrar(c)
    r = c.post("/api/logout", json={}, headers=CSRF)
    assert r.status_code == 204 and "max-age=0" in r.headers["set-cookie"].lower()
    assert c.get("/api/sesion").json()["usuario"] is None


def test_logout_sin_csrf_es_403():
    assert cliente(Falso()).post("/api/logout").status_code == 403


def test_el_log_de_login_no_contiene_la_clave(caplog):
    c = cliente(Falso({"jramos": OK_ADMIN}))
    with caplog.at_level(logging.DEBUG):
        entrar(c)
        entrar(c, "otro", CLAVE)
    assert caplog.records and CLAVE not in caplog.text and "jramos" in caplog.text


def test_la_clave_no_aparece_en_ninguna_respuesta():
    c = cliente(Falso({"jramos": OK_ADMIN}))
    for r in (entrar(c), entrar(c, "otro", CLAVE), c.get("/api/sesion")):
        assert CLAVE not in r.text and CLAVE not in str(r.headers)
