"""Alcance MFA por OU y cruce con Entra (CLAUDE §9.3.1): correo primero, UPN despues."""
import cruce_usuarios_ad as cu

EC = "CN=Ana,OU=Ventas,OU=ElCatador,DC=elcatador,DC=local"
BONA = "CN=Luis,OU=Bona SA,DC=bona,DC=com,DC=do"
OTRO = "CN=Srv,OU=Servers,DC=elcatador,DC=local"


def ad(upn, correo, dn, uac="66048"):
    return cu.normalizar({"LOGON_NAME": upn, "EMAIL_ADDRESS": correo, "DISTINGUISHED_NAME": dn,
                          "DOMAIN_NAME": "x", "USER_ACCOUNT_CONTROL": uac})


def test_tenant_por_ou_incluye_subou_y_no_distingue_mayusculas():
    assert cu.tenant_de(EC) == "El Catador"
    assert cu.tenant_de(BONA) == "Bona"
    assert cu.tenant_de(EC.upper()) == "El Catador"
    assert cu.tenant_de(OTRO) is None


def test_habilitado_usa_el_bit_de_cuenta_deshabilitada():
    assert cu.habilitado("514") is False      # ACCOUNTDISABLE
    assert cu.habilitado("66048") is True
    assert cu.habilitado(None) is True


def test_logon_name_con_guion_queda_sin_upn():
    assert cu.normalizar({"LOGON_NAME": "-", "DISTINGUISHED_NAME": EC})["upn"] == ""


def test_el_correo_gana_al_upn():
    ad_users = [ad("otro@elcatador.local", "ana@elcatador.com", EC),
                ad("ana@elcatador.com", "x@y.z", EC)]
    r = cu.cruzar([{"upn": "ana@elcatador.com", "correo": "ana@elcatador.com"}], ad_users)[0]
    assert r["criterio"] == "correo"
    assert r["categoria"] == "en_alcance" and r["tenant"] == "El Catador"


def test_sin_correo_cruza_por_upn_sin_distinguir_mayusculas():
    r = cu.cruzar([{"upn": "Ana@elcatador.com", "correo": ""}],
                  [ad("ana@elcatador.com", "", EC)])[0]
    assert r["criterio"] == "upn" and r["categoria"] == "en_alcance"


def test_clasificacion_de_cada_caso():
    ad_users = [
        ad("ana@elcatador.com", "ana@elcatador.com", EC),
        ad("luis@bona.com.do", "luis@bona.com.do", BONA, uac="514"),
        ad("srv@elcatador.local", "srv@elcatador.com", OTRO),
    ]
    entra = [
        {"upn": "ana@elcatador.com", "correo": "ana@elcatador.com"},
        {"upn": "luis@bona.com.do", "correo": "luis@bona.com.do"},
        {"upn": "srv@elcatador.com", "correo": "srv@elcatador.com"},
        {"upn": "nube@elcatador.com", "correo": "nube@elcatador.com"},
    ]
    cats = {r["upn"]: r["categoria"] for r in cu.cruzar(entra, ad_users)}
    assert cats == {"ana@elcatador.com": "en_alcance",
                    "luis@bona.com.do": "ad_deshabilitado",
                    "srv@elcatador.com": "ad_fuera_de_ou",
                    "nube@elcatador.com": "solo_nube"}


def test_leer_usuarios_recorre_todas_las_paginas():
    paginas = {
        1: {"data": [{"LOGON_NAME": "a@x"}, {"LOGON_NAME": "b@x"}], "meta": {"total_no_of_objects": 3}},
        3: {"data": [{"LOGON_NAME": "c@x"}], "meta": {"total_no_of_objects": 3}},
    }
    pedidos = []

    def pedir(desde):
        pedidos.append(desde)
        return paginas[desde]

    usuarios = cu.leer_usuarios("https://x", "t", "d", pedir=pedir)
    assert [u["upn"] for u in usuarios] == ["a@x", "b@x", "c@x"]
    assert pedidos == [1, 3]


def test_leer_usuarios_se_detiene_con_pagina_vacia():
    def pedir(desde):
        return {"data": [], "meta": {"total_no_of_objects": 5}}
    assert cu.leer_usuarios("https://x", "t", "d", pedir=pedir) == []
