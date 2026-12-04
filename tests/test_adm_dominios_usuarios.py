"""ADM_DOMINIOS_USUARIOS se lee del entorno; si falta queda vacia y no cambia ADM_DOMINIOS (alcance de equipos)."""
import pytest

OBLIGATORIAS = ("ADM_BASE_URL", "ADM_AUTHTOKEN", "ADM_DOMINIOS", "PMP_BASE_URL", "EPDR_BASE_URL", "EPDR_API_KEY",
                "EPDR_ACCESS_ID", "EPDR_ACCESS_PASSWORD", "EPDR_ACCOUNT_ID")


@pytest.fixture
def entorno(monkeypatch):
    for v in OBLIGATORIAS:
        monkeypatch.setenv(v, "x")
    monkeypatch.setenv("ADM_DOMINIOS", "elcatador.local")
    return monkeypatch


def test_dominios_de_usuarios_se_leen_del_entorno(entorno):
    import config
    entorno.setenv("ADM_DOMINIOS_USUARIOS", "elcatador.local,bona.com.do")
    adm = config.cargar()["admanager"]
    assert adm.dominios_usuarios == "elcatador.local,bona.com.do"
    assert adm.dominios == "elcatador.local"   # el alcance de equipos no cambia


def test_sin_la_variable_queda_vacia(entorno):
    import config
    entorno.delenv("ADM_DOMINIOS_USUARIOS", raising=False)
    assert config.cargar()["admanager"].dominios_usuarios == ""
