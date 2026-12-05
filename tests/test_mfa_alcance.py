"""Alcance del indicador MFA (CLAUDE §9.3.1): solo cuentan usuarios activos en AD y dentro de su OU."""
import cruce_usuarios_ad as cu
import mfa_main as mm

EC = "CN=Ana,OU=ElCatador,DC=elcatador,DC=local"
SERVERS = "CN=Srv,OU=Servers,DC=elcatador,DC=local"


def fila(upn, habilitado=True, tipo="Member", capaz=False, sin_datos=False):
    return {"upn": upn, "correo": upn, "habilitado": habilitado, "tipo_usuario": tipo,
            "mfa_capaz": capaz, "sin_datos_registro": sin_datos}


def ad(upn, dn, uac="66048"):
    return cu.normalizar({"LOGON_NAME": upn, "EMAIL_ADDRESS": upn, "DISTINGUISHED_NAME": dn,
                          "DOMAIN_NAME": "x", "USER_ACCOUNT_CONTROL": uac})


def test_aplicar_alcance_cuenta_solo_activos_en_ou_y_marca_cada_fila():
    filas = [
        fila("a@elcatador.com", capaz=True),              # en alcance, cumple
        fila("b@elcatador.com", sin_datos=True),          # en alcance, sin datos de registro
        fila("nube@otro.com", capaz=True),                # solo en la nube
        fila("srv@elcatador.com", capaz=True),            # fuera de OU
        fila("off@elcatador.com", capaz=True),            # deshabilitada en AD
    ]
    ad_users = [
        ad("a@elcatador.com", EC),
        ad("b@elcatador.com", EC),
        ad("srv@elcatador.com", SERVERS),
        ad("off@elcatador.com", EC, uac="514"),
    ]
    m = mm.aplicar_alcance(filas, ad_users)
    assert m == {"en_alcance": 2, "cumplen": 1, "sin_datos_registro": 1,
                 "solo_nube": 1, "fuera_de_ou": 1, "deshabilitados_ad": 1}
    assert [f["alcance_ad"] for f in filas] == ["en_alcance", "en_alcance", "solo_nube",
                                                "ad_fuera_de_ou", "ad_deshabilitado"]


def test_invitado_no_cuenta_aunque_este_en_ad():
    filas = [fila("g@elcatador.com", tipo="Guest", capaz=True)]
    m = mm.aplicar_alcance(filas, [ad("g@elcatador.com", EC)])
    assert m["en_alcance"] == 0 and m["cumplen"] == 0


def test_quitar_comillas_a_las_variables_de_mfa(monkeypatch):
    monkeypatch.setenv("ADM_DOMINIOS_USUARIOS", '"elcatador.local,bona.com.do"')
    assert mm._env("ADM_DOMINIOS_USUARIOS") == "elcatador.local,bona.com.do"
