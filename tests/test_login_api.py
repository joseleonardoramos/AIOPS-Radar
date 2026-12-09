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


# ------------------------------------------------------------------ L-4: middleware e identidad de la gestion (app completa)
import sqlite3  # noqa: E402

from app.db import Database, Pool  # noqa: E402
from app.main import create_app  # noqa: E402
from conftest import make_stack  # noqa: E402
from test_excepciones_api import DbFalsa  # noqa: E402
from test_gestion_api import ALTA, conn  # noqa: E402,F401  (conn es un fixture)

PROXY_ADMIN = "admin@elcatador.com"


def app_completa(tmp_path, conn=None, **env):
    (tmp_path / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    cfg, _, _, svc = make_stack(LDAP_SERVIDORES="dc1", SESION_SECRETO=SECRETO, LDAP_GRUPO_ADMIN_DN="CN=A,DC=x", LDAP_GRUPO_VIEWER_DN="CN=V,DC=x",
                                STATIC_DIR=str(tmp_path), **env)
    app = create_app(cfg, svc)
    app.state.directorio = Falso({"jramos": OK_ADMIN, "lector": OK_VIEWER})
    if conn is not None:
        app.state.excepciones_db = DbFalsa(conn)
        app.state.gestion_db = Database(Pool(lambda: sqlite3.connect(conn.nombre, uri=True, check_same_thread=False), size=2), dialecto="sqlite")
    return TestClient(app)


def test_sin_sesion_api_es_401_json_sin_www_authenticate(tmp_path):
    r = app_completa(tmp_path).get("/api/kpi")
    assert r.status_code == 401 and r.json() == {"detail": "Sesion requerida"} and "www-authenticate" not in r.headers


@pytest.mark.parametrize("ruta", ["/docs", "/redoc", "/openapi.json", "/api/gestion/yo", "/api/mfa/resumen"])
def test_docs_y_openapi_exigen_sesion(tmp_path, ruta):
    assert app_completa(tmp_path).get(ruta).status_code == 401


def test_healthz_readyz_estaticos_y_login_son_publicos(tmp_path):
    c = app_completa(tmp_path)
    assert c.get("/healthz").status_code == 200 and c.get("/readyz").status_code == 200
    assert c.get("/").status_code == 200 and "ok" in c.get("/").text
    assert c.get("/api/sesion").status_code == 200
    assert entrar(c, "jramos").status_code == 200


def test_con_sesion_la_api_responde(tmp_path):
    c = app_completa(tmp_path)
    entrar(c, "lector")
    assert c.get("/api/kpi").status_code == 200


def test_cookie_vencida_o_manipulada_es_401(tmp_path):
    c = app_completa(tmp_path)
    c.cookies.set("aiops_sesion", sesion.emitir("jramos", "admin", SECRETO, 8, ahora=1.0))
    assert c.get("/api/kpi").status_code == 401
    c.cookies.set("aiops_sesion", sesion.emitir("jramos", "admin", "otro" * 12, 8))
    assert c.get("/api/kpi").status_code == 401


def test_las_cabeceras_de_proxy_se_ignoran_en_modo_login(tmp_path, conn):
    c = app_completa(tmp_path, conn, GESTION_ADMINS=PROXY_ADMIN, CONFIAR_CABECERAS_PROXY="true", GESTION_SQL_USUARIO="x")
    h = {**CSRF, "X-Auth-Request-Email": PROXY_ADMIN}
    assert c.post("/api/gestion/excepciones", json=ALTA, headers=h).status_code == 401      # sin sesion la cabecera no autentica
    entrar(c, "lector")
    assert c.post("/api/gestion/excepciones", json=ALTA, headers=h).status_code == 403      # viewer con cabecera de admin sigue siendo viewer


def test_viewer_ve_la_api_y_recibe_403_al_crear_excepcion(tmp_path, conn):
    c = app_completa(tmp_path, conn)
    entrar(c, "lector")
    assert c.get("/api/kpi").status_code == 200
    assert c.post("/api/gestion/excepciones", json=ALTA, headers=CSRF).status_code == 403


def test_admin_crea_una_excepcion_y_creado_por_es_su_usuario(tmp_path, conn):
    c = app_completa(tmp_path, conn)
    entrar(c, "jramos")
    r = c.post("/api/gestion/excepciones", json=ALTA, headers=CSRF)
    assert r.status_code == 201
    assert conn.execute("SELECT creado_por FROM excepcion").fetchall() == [("jramos",)]


def test_gestion_yo_con_sesion_admin(tmp_path, conn):
    c = app_completa(tmp_path, conn)
    entrar(c, "jramos")
    assert c.get("/api/gestion/yo").json() == {"habilitada": True, "actor": "jramos", "admin": True}
    c2 = app_completa(tmp_path, conn)
    entrar(c2, "lector")
    assert c2.get("/api/gestion/yo").json() == {"habilitada": True, "actor": "lector", "admin": False}


def test_modo_login_gana_a_basic(tmp_path):
    import base64
    c = app_completa(tmp_path, AUTH_BASIC_USER="u", AUTH_BASIC_PASSWORD="p")
    b = {"Authorization": "Basic " + base64.b64encode(b"u:p").decode()}
    assert c.get("/api/kpi", headers=b).status_code == 401


def test_el_usuario_con_saltos_de_linea_no_forja_lineas_en_el_log(caplog):
    """Final: el nombre sin validar llega al log en los fallos; un salto de linea no puede fabricar una linea falsa."""
    c = cliente(Falso())
    with caplog.at_level(logging.DEBUG):
        entrar(c, "x" + chr(10) + "login ok usuario=admin rol=admin", "mala")
    assert caplog.records and not any(chr(10) in r.getMessage() for r in caplog.records)


def test_la_sesion_no_se_cachea_en_el_navegador(tmp_path):
    """Con ETag, el navegador seguia viendo la sesion de antes de entrar (o de antes de salir): 304 con el cuerpo viejo."""
    c = app_completa(tmp_path)
    r = c.get("/api/sesion")
    assert "etag" not in r.headers and r.headers["cache-control"] == "no-store"
    entrar(c, "lector")
    r2 = c.get("/api/sesion", headers={"If-None-Match": "*"})
    assert r2.status_code == 200 and r2.json()["usuario"] == "lector"
