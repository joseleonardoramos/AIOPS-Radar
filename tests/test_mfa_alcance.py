"""Alcance del indicador MFA (CLAUDE §9.3.1): solo cuentan usuarios activos en AD y dentro de su OU."""
import cruce_usuarios_ad as cu
import mfa_main as mm

EC = "CN=Ana,OU=ElCatador,DC=elcatador,DC=local"
SERVERS = "CN=Srv,OU=Servers,DC=elcatador,DC=local"


def fila(upn, habilitado=True, tipo="Member", capaz=False, sin_datos=False, estado="enforced", tipo_buzon="user"):
    return {"upn": upn, "correo": upn, "habilitado": habilitado, "tipo_usuario": tipo,
            "mfa_capaz": capaz, "sin_datos_registro": sin_datos, "estado_mfa": estado, "tipo_buzon": tipo_buzon}


def ad(upn, dn, uac="66048"):
    return cu.normalizar({"LOGON_NAME": upn, "EMAIL_ADDRESS": upn, "DISTINGUISHED_NAME": dn,
                          "DOMAIN_NAME": "x", "USER_ACCOUNT_CONTROL": uac})


def test_aplicar_alcance_cuenta_activos_en_ou_y_solo_nube_y_marca_cada_fila():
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
    assert m == {"en_alcance": 3, "en_ad": 2, "cumplen": 2, "sin_datos_registro": 1, "sin_estado": 0,
                 "solo_nube": 1, "fuera_de_ou": 1, "deshabilitados_ad": 1,
                 "buzones_no_personales": 0, "sin_tipo_buzon": 0}
    assert [f["alcance_ad"] for f in filas] == ["en_alcance", "en_alcance", "solo_nube",
                                                "ad_fuera_de_ou", "ad_deshabilitado"]


def test_solo_nube_y_fuera_de_ou_cuentan_solo_miembros_habilitados():
    filas = [
        fila("nube@otro.com"),                                   # miembro activo solo en la nube: cuenta
        fila("invitado@otro.com", tipo="Guest"),                 # invitado: no es para revisar
        fila("apagada@otro.com", habilitado=False),              # deshabilitada en Entra: no es para revisar
        fila("srv@elcatador.com"),                               # miembro activo fuera de OU
        fila("srv2@elcatador.com", habilitado=False),            # deshabilitada fuera de OU
    ]
    ad_users = [ad("srv@elcatador.com", SERVERS), ad("srv2@elcatador.com", SERVERS)]
    m = mm.aplicar_alcance(filas, ad_users)
    assert (m["solo_nube"], m["fuera_de_ou"]) == (1, 1)
    assert [f["alcance_ad"] for f in filas][:3] == ["solo_nube"] * 3     # la marca por fila no cambia


def test_invitado_no_cuenta_aunque_este_en_ad():
    filas = [fila("g@elcatador.com", tipo="Guest", capaz=True)]
    m = mm.aplicar_alcance(filas, [ad("g@elcatador.com", EC)])
    assert m["en_alcance"] == 0 and m["cumplen"] == 0


def test_cumple_exige_metodo_fuerte_y_mfa_por_usuario_enabled_o_enforced():
    estados = ["enabled", "enforced", "disabled", "desconocido"]
    filas = [fila(f"u{i}@elcatador.com", capaz=True, estado=e) for i, e in enumerate(estados)]
    filas.append(fila("sin@elcatador.com", capaz=False, estado="enabled"))     # Enabled sin registro: no cumple
    m = mm.aplicar_alcance(filas, [ad(f["upn"], EC) for f in filas])
    assert m["en_alcance"] == 5
    assert m["cumplen"] == 2
    assert m["sin_estado"] == 1


def _m(**kw):
    base = {"usuarios": 10, "en_alcance": 10, "en_ad": 10, "registros": 10, "sin_datos_registro": 0, "sin_estado": 0}
    return {**base, **kw}


def test_guardia_bloquea_si_no_se_pudo_leer_el_estado_mfa_por_usuario():
    assert mm.guardia(_m(), None, 30, 20) is None
    motivo = mm.guardia(_m(sin_estado=3), None, 30, 20)
    assert motivo and "Policy.Read.All" in motivo


def test_guardia_bloquea_si_el_cruce_con_ad_cae_aunque_el_total_no_baje():
    """Un AD incompleto deja a los sincronizados como solo nube: siguen contando, pero no se publica."""
    assert mm.guardia(_m(), 10, 30, 20) is None
    motivo = mm.guardia(_m(en_ad=2), 10, 30, 20)
    assert motivo and "AD" in motivo


def test_quitar_comillas_a_las_variables_de_mfa(monkeypatch):
    monkeypatch.setenv("ADM_DOMINIOS_USUARIOS", '"elcatador.local,bona.com.do"')
    assert mm._env("ADM_DOMINIOS_USUARIOS") == "elcatador.local,bona.com.do"
