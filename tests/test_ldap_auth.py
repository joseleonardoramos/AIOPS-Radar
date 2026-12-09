"""Login L-2: Directorio.autenticar contra una fabrica de conexiones falsa (sin servidor LDAP)."""
import dataclasses

import pytest

from app.config import Settings
from app.ldap_auth import Directorio, ErrorCredenciales, ErrorRed

ADMIN_DN, VIEWER_DN = "CN=AIOPS-Admins,OU=G,DC=elcatador,DC=local", "CN=AIOPS-Viewers,OU=G,DC=elcatador,DC=local"
USER_DN = "CN=Ramos\\, Jose (TI),OU=U,DC=elcatador,DC=local"
CADENA = "1.2.840.113556.1.4.1941"


def settings(**kw):
    return dataclasses.replace(Settings(), ldap_servidores=("dc1",), ldap_grupo_admin_dn=ADMIN_DN, ldap_grupo_viewer_dn=VIEWER_DN, **kw)


class Entrada:
    def __init__(self, dn):
        self.entry_dn = dn


class Conn:
    def __init__(self, log, miembro_de, user_dn):
        self.log, self.miembro_de, self.user_dn, self.entries = log, miembro_de, user_dn, []

    def search(self, base, filtro, attributes=None):
        self.log.append(("search", base, filtro))
        self.entries = []
        if "userPrincipalName" in filtro or "sAMAccountName" in filtro:
            self.entries = [Entrada(self.user_dn)] if self.user_dn else []
        elif CADENA in filtro and base in self.miembro_de and "\\5c" in filtro and "\\28" in filtro:
            self.entries = [Entrada(base)]
        return bool(self.entries)

    def unbind(self):
        self.log.append(("unbind",))


class Fabrica:
    """servidores: nombre -> excepcion a lanzar, o None si responde."""

    def __init__(self, miembro_de=(), user_dn=USER_DN, servidores=None):
        self.log, self.miembro_de, self.user_dn, self.servidores = [], set(miembro_de), user_dn, servidores or {}

    def __call__(self, servidor, usuario_bind, clave):
        self.log.append(("bind", servidor, usuario_bind, clave))
        if self.servidores.get(servidor):
            raise self.servidores[servidor]
        return Conn(self.log, self.miembro_de, self.user_dn)

    def llamadas(self, tipo):
        return [x for x in self.log if x[0] == tipo]


def dir_(fabrica, **kw):
    return Directorio(settings(**kw), fabrica)


@pytest.mark.parametrize("clave", ["", "   ", "\t"])
def test_clave_vacia_no_llama_al_dc(clave):
    f = Fabrica(miembro_de={ADMIN_DN})
    r = dir_(f).autenticar("jramos", clave)
    assert (r.ok, r.motivo) == (False, "entrada_invalida") and f.log == []


@pytest.mark.parametrize("usuario", ["a)(uid=*", "*", "a\\b", "x" * 65, "", "a b", "a)(|(cn=*"])
def test_usuario_con_caracteres_de_filtro_se_rechaza_como_entrada_invalida(usuario):
    f = Fabrica(miembro_de={ADMIN_DN})
    r = dir_(f).autenticar(usuario, "clave-buena")
    assert (r.ok, r.motivo) == (False, "entrada_invalida") and f.log == []


def test_usuario_simple_arma_upn_con_el_sufijo():
    f = Fabrica(miembro_de={VIEWER_DN})
    dir_(f).autenticar("jramos", "k")
    assert f.llamadas("bind")[0][2] == "jramos@elcatador.local"


def test_usuario_con_arroba_se_usa_tal_cual():
    f = Fabrica(miembro_de={VIEWER_DN})
    dir_(f).autenticar("jramos@elcatador.com", "k")
    assert f.llamadas("bind")[0][2] == "jramos@elcatador.com"


def test_admin_si_esta_en_el_grupo_admin():
    r = dir_(Fabrica(miembro_de={ADMIN_DN})).autenticar("jramos", "k")
    assert (r.ok, r.rol, r.motivo) == (True, "admin", "")


def test_viewer_si_solo_esta_en_el_grupo_viewer():
    r = dir_(Fabrica(miembro_de={VIEWER_DN})).autenticar("jramos", "k")
    assert (r.ok, r.rol) == (True, "viewer")


def test_admin_gana_si_esta_en_ambos():
    assert dir_(Fabrica(miembro_de={ADMIN_DN, VIEWER_DN})).autenticar("jramos", "k").rol == "admin"


def test_sin_grupo_es_sin_permiso():
    r = dir_(Fabrica(miembro_de=())).autenticar("jramos", "k")
    assert (r.ok, r.motivo) == (False, "sin_permiso")


def test_usuario_que_no_se_encuentra_en_la_base_es_sin_permiso():
    r = dir_(Fabrica(miembro_de={ADMIN_DN}, user_dn=None)).autenticar("jramos", "k")
    assert (r.ok, r.motivo) == (False, "sin_permiso")


def test_el_filtro_de_grupo_usa_la_regla_de_cadena_y_escapa():
    f = Fabrica(miembro_de={ADMIN_DN})
    dir_(f).autenticar("jramos", "k")
    grupo = [x for x in f.llamadas("search") if CADENA in x[2]][0]
    assert grupo[1] == ADMIN_DN and "\\5c" in grupo[2] and "\\28TI\\29" in grupo[2] and USER_DN not in grupo[2]


def test_el_upn_se_escapa_en_el_filtro_de_usuario():
    f = Fabrica(miembro_de={ADMIN_DN})
    dir_(f).autenticar("a.b-c@x.com", "k")
    busqueda = [x for x in f.llamadas("search") if "userPrincipalName" in x[2]][0]
    assert busqueda[1] == "DC=elcatador,DC=local" and "userPrincipalName=a.b-c@x.com" in busqueda[2]


def test_clave_mala_es_credenciales():
    r = dir_(Fabrica(servidores={"dc1": ErrorCredenciales()})).autenticar("jramos", "mala")
    assert (r.ok, r.motivo) == (False, "credenciales")


def test_dc_caido_pasa_al_siguiente_y_si_todos_fallan_es_no_disponible():
    f = Fabrica(miembro_de={ADMIN_DN}, servidores={"dc1": ErrorRed()})
    r = Directorio(dataclasses.replace(settings(), ldap_servidores=("dc1", "dc2")), f).autenticar("jramos", "k")
    assert r.ok and [x[1] for x in f.llamadas("bind")] == ["dc1", "dc2"]
    f = Fabrica(servidores={"dc1": ErrorRed(), "dc2": ErrorRed()})
    r = Directorio(dataclasses.replace(settings(), ldap_servidores=("dc1", "dc2")), f).autenticar("jramos", "k")
    assert (r.ok, r.motivo) == (False, "no_disponible")


def test_clave_mala_en_el_primer_dc_no_prueba_el_segundo():
    f = Fabrica(servidores={"dc1": ErrorCredenciales()})
    Directorio(dataclasses.replace(settings(), ldap_servidores=("dc1", "dc2")), f).autenticar("jramos", "mala")
    assert [x[1] for x in f.llamadas("bind")] == ["dc1"]


def test_el_usuario_devuelto_va_en_minusculas_sin_sufijo():
    r = dir_(Fabrica(miembro_de={VIEWER_DN})).autenticar("JRamos@elcatador.local", "k")
    assert r.usuario == "jramos"


def test_se_cierra_la_conexion():
    f = Fabrica(miembro_de={VIEWER_DN})
    dir_(f).autenticar("jramos", "k")
    assert f.llamadas("unbind")


def test_usuario_simple_se_busca_por_sam_account_name_y_no_por_upn():
    """Final: la cuenta puede tener UPN @elcatador.com y entrar como jramos@elcatador.local; buscarla por ese UPN no la encontraria."""
    f = Fabrica(miembro_de={ADMIN_DN})
    r = dir_(f).autenticar("jramos", "k")
    busqueda = [x for x in f.llamadas("search") if "objectClass=user" in x[2]][0]
    assert r.ok and "sAMAccountName=jramos" in busqueda[2] and "userPrincipalName" not in busqueda[2]


def test_sam_account_name_se_escapa_en_el_filtro():
    f = Fabrica(miembro_de={ADMIN_DN})
    dir_(f).autenticar("a.b-c", "k")
    assert "sAMAccountName=a.b-c)" in [x for x in f.llamadas("search") if "objectClass=user" in x[2]][0][2]


def test_la_fabrica_real_verifica_cadena_y_nombre_del_certificado(monkeypatch, tmp_path):
    """Final: ldap3 solo compara el nombre del certificado si se le pasa valid_names."""
    import ssl

    import ldap3

    from app.ldap_auth import _fabrica_ldap3
    visto = {}

    class Falsa:
        def __init__(self, srv, **kw):
            visto["tls"], visto["kw"] = srv.tls, kw

    monkeypatch.setattr(ldap3, "Connection", Falsa)
    ca = tmp_path / "ca.pem"
    ca.write_text("x")
    _fabrica_ldap3(settings(ldap_ca_file=str(ca)))("dc1.elcatador.local", "u@x", "k")
    assert visto["tls"].validate == ssl.CERT_REQUIRED and visto["tls"].valid_names == ["dc1.elcatador.local"]
    assert visto["tls"].ca_certs_file == str(ca)


def test_ca_inexistente_es_servicio_no_disponible_y_no_un_500():
    from app.ldap_auth import _fabrica_ldap3
    with pytest.raises(ErrorRed):
        _fabrica_ldap3(settings(ldap_ca_file="/no/existe/ca.pem"))("dc1", "u@x", "k")


@pytest.mark.parametrize("error,esperado", [
    ("LDAPBindError", ErrorCredenciales), ("LDAPInvalidCredentialsResult", ErrorCredenciales),
    ("LDAPSocketOpenError", ErrorRed), ("LDAPSSLConfigurationError", ErrorRed), ("OSError", ErrorRed)])
def test_la_fabrica_real_traduce_los_errores_de_ldap3(monkeypatch, error, esperado):
    """Final: clave mala = credenciales; DC o TLS caido = red. Un nombre de excepcion inexistente rompia el primer login real."""
    import builtins

    import ldap3
    import ldap3.core.exceptions as ex

    from app.ldap_auth import _fabrica_ldap3
    clase = getattr(ex, error, None) or getattr(builtins, error)

    class Falsa:
        def __init__(self, *a, **kw):
            raise clase("x")

    monkeypatch.setattr(ldap3, "Connection", Falsa)
    with pytest.raises(esperado):
        _fabrica_ldap3(settings())("dc1", "u@x", "k")
