"""Cliente de Graph: un 200 con JSON ilegible se reintenta (2026-12-09 tumbo la carga MFA de un tenant en el $batch de mailboxSettings)."""
import pytest
import requests

import fuente_entra_mfa as fe


class Respuesta:
    status_code, headers = 200, {}

    def __init__(self, texto):
        self.texto = texto

    def json(self):
        r = requests.Response()
        r._content, r.status_code = self.texto.encode(), 200
        return r.json()


class Sesion:
    def __init__(self, *textos):
        self.textos, self.pedidas = list(textos), 0

    def request(self, *a, **kw):
        self.pedidas += 1
        return Respuesta(self.textos.pop(0))


def graph(sesion, monkeypatch, reintentos=3):
    monkeypatch.setattr(fe.time, "sleep", lambda s: None)
    g = fe.Graph("t", "c", "s", reintentos=reintentos, sesion=sesion)
    g._token, g._expira = "x", 10**12
    return g


def test_una_respuesta_ilegible_se_reintenta(monkeypatch):
    s = Sesion('{"a": ', '{"a": 1}')
    assert graph(s, monkeypatch).post_json("https://graph/v1.0/$batch", {}) == {"a": 1} and s.pedidas == 2


def test_si_siempre_es_ilegible_falla_con_error_sanitizado(monkeypatch):
    s = Sesion(*['{"mail": "persona@elcatador.com", '] * 3)
    with pytest.raises(fe.GraphError) as e:
        graph(s, monkeypatch).post_json("https://graph.microsoft.com/v1.0/$batch", {})
    assert s.pedidas == 3 and "/v1.0/$batch" in str(e.value) and "caracter" in str(e.value)
    assert "persona@" not in str(e.value) and e.value.__suppress_context__   # el cuerpo (datos de usuarios) no llega al log
