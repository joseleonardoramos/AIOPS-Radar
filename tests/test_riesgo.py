"""Reglas puras del tablero de riesgo (docs/superpowers/specs/2026-12-14-tablero-riesgo-design.md §3)."""
import pytest

from app import riesgo


def equipo(**kw):
    return {"en_ad": 1, "en_alcance": 1, "protegido_epdr": 1, "tipo_equipo": "Laptop", "excepcion_clasificacion": None, **kw}


def parche(**kw):
    return {"en_indicador": 1, "resource_id": "77", "tipo_equipo": "Laptop", **kw}


def usuario(**kw):
    return {"habilitado": 1, "tipo_usuario": "Member", "es_admin": 0, "en_alcance": 1, "cumple": 0, "mfa_ok": 0,
            "alcance_ad": "en_alcance", "buzon_no_personal": 0, "con_licencia": 0, "excepcion_clasificacion": None, **kw}


@pytest.mark.parametrize("fila,problema", [
    (equipo(protegido_epdr=0, tipo_equipo="Servidor"), "epdr_servidor"),
    (equipo(protegido_epdr=0), "epdr_equipo"),
    (equipo(en_ad=0, en_alcance=0), "fuera_gobierno"),
    (equipo(en_ad=0, en_alcance=0, excepcion_clasificacion="otro"), None),
    (equipo(), None),
    (equipo(en_alcance=0, protegido_epdr=0), None),
])
def test_equipo_cae_en_su_problema(fila, problema):
    assert riesgo.problema_equipo(fila) == problema


@pytest.mark.parametrize("fila,estado,problema", [
    (parche(tipo_equipo="Servidor"), "MUY_ATRASADO", "parches_muy_servidor"),
    (parche(), "MUY_ATRASADO", "parches_muy_equipo"),
    (parche(resource_id=""), "DESCONOCIDO", "parches_sin_agente"),
    (parche(), "DESCONOCIDO", "parches_sin_escaneo"),
    (parche(), "ATRASADO", "parches_atrasado"),
    (parche(), "AL_DIA", None),
    (parche(en_indicador=0), "MUY_ATRASADO", None),
])
def test_parches_cae_en_su_problema(fila, estado, problema):
    assert riesgo.problema_parches(fila, estado) == problema


NUBE = {"alcance_ad": "solo_nube"}          # cuentan en el indicador como las demas


@pytest.mark.parametrize("fila,problema", [
    (usuario(es_admin=1), "mfa_admin"),
    (usuario(es_admin=1, **NUBE), "mfa_admin"),
    (usuario(es_admin=1, en_alcance=0, excepcion_clasificacion="break_glass"), "mfa_admin"),
    (usuario(), "mfa_usuario"),
    (usuario(**NUBE), "mfa_usuario"),
    (usuario(en_alcance=0, buzon_no_personal=1), "mfa_buzon"),
    (usuario(cumple=1, mfa_ok=1), None),
    (usuario(en_alcance=0, excepcion_clasificacion="cuenta_servicio"), None),
    (usuario(en_alcance=0, habilitado=0, buzon_no_personal=1), None),
    (usuario(es_admin=1, mfa_ok=1, cumple=1, **NUBE), None),
    (usuario(en_alcance=0, habilitado=0, con_licencia=1), "mfa_licencia"),     # licencia pagada sin uso
    (usuario(en_alcance=0, habilitado=0), None),
    (usuario(cumple=1, mfa_ok=1, con_licencia=1), None),                       # habilitada con licencia: normal
])
def test_usuario_cae_en_su_problema(fila, problema):
    assert riesgo.problema_mfa(fila) == problema


def test_admin_que_es_buzon_sigue_a_la_pestana_mfa():
    """vw_mfa_kpi.admins_sin_mfa no cuenta buzones: sale una vez, como buzon."""
    assert riesgo.problema_mfa(usuario(es_admin=1, buzon_no_personal=1, en_alcance=0, **NUBE)) == "mfa_buzon"


def test_cada_problema_del_catalogo_tiene_gravedad_y_accion():
    assert len(riesgo.PROBLEMAS) == 12
    assert {p.gravedad for p in riesgo.PROBLEMAS.values()} == {"Crítico", "Alto", "Medio"}
    assert all(p.titulo and p.accion and p.familia in ("epdr", "gobierno", "parches", "mfa", "licencia")
               for p in riesgo.PROBLEMAS.values())


def test_desde_es_el_inicio_de_la_racha():
    fechas = ["01", "02", "03", "04"]
    assert riesgo.desde(fechas, {"01", "03", "04"}) == "03"
    assert riesgo.desde(fechas, set(fechas)) == "01"
    assert riesgo.desde(fechas, {"01"}) is None


def test_comparar_separa_resuelto_de_salido():
    a, b, c, d = (("parches", None, x) for x in "ABCD")
    resueltos, salidos, nuevos = riesgo.comparar(inicio={a, b, c}, fin={c, d}, alcance_fin={a, c, d})
    assert (resueltos, salidos, nuevos) == ({a}, {b}, {d})


def test_trimestre():
    assert riesgo.trimestre("2026-12-14") == "2026-T4"
    assert riesgo.trimestre("2027-01-01") == "2027-T1"
    assert riesgo.limites("2027-T1") == ("2027-01-01", "2027-03-31")
    assert riesgo.limites("2026-T4") == ("2026-10-01", "2026-12-31")


def test_la_empresa_de_un_equipo_sale_del_prefijo_de_su_nombre():
    de = lambda h, p=("BONA", "BN"): riesgo.empresa_de_host(h, p)   # noqa: E731
    assert [de(h) for h in ("BONALAPTOP01", "bonasrv002", "BNPC02", "bn-pc3")] == ["bona"] * 4
    assert [de(h) for h in ("CATSRVAPP01", "LAPTOPCAT12", "WORKSTATION05", "ABONA1", "")] == ["catador"] * 5
    assert de("BNPC02", ("BONA",)) == "catador"        # el prefijo es configurable, no esta fijo en el codigo
