"""Estado MFA por usuario (perUserMfaState, CLAUDE §9.3.1 punto 2 y §10 pendiente 20)."""
import fuente_metodos_mfa as fm
from fuente_entra_mfa import GraphError, consolidar


class GraphFalso:
    base, reintentos = "https://graph", 1

    def __init__(self, respuestas=None, error=None):
        self.respuestas, self.error, self.pedidos = respuestas or {}, error, []

    def post_json(self, url, cuerpo):
        self.pedidos.append((url, cuerpo))
        if self.error:
            raise self.error
        salida = []
        for r in cuerpo["requests"]:
            uid = r["url"].split("/")[2]
            estado = self.respuestas.get(uid)
            salida.append({"id": r["id"], "status": 200 if estado else 404,
                           "body": {"perUserMfaState": estado} if estado else {}})
        return {"responses": salida}


def usuarios():
    return [{"id": "u1", "accountEnabled": True, "userType": "Member"},
            {"id": "u2", "accountEnabled": True, "userType": "Member"},
            {"id": "inv", "accountEnabled": True, "userType": "Guest"},
            {"id": "off", "accountEnabled": False, "userType": "Member"}]


def test_estados_se_leen_en_beta_solo_de_habilitados_no_invitados_y_en_minusculas():
    g = GraphFalso({"u1": "enforced", "u2": "Disabled"})
    assert fm.estados_mfa(g, usuarios()) == {"u1": "enforced", "u2": "disabled"}
    url, cuerpo = g.pedidos[0]
    assert url == "https://graph/beta/$batch"
    assert [r["url"] for r in cuerpo["requests"]] == [
        "/users/u1/authentication/requirements", "/users/u2/authentication/requirements"]


def test_sin_permiso_no_rompe_la_carga_y_no_devuelve_estados():
    g = GraphFalso(error=GraphError("Graph HTTP 403"))
    assert fm.estados_mfa(g, usuarios()) == {}


def test_usuario_que_no_se_pudo_leer_no_aparece():
    g = GraphFalso({"u1": "enabled"})            # u2 devuelve 404
    assert fm.estados_mfa(g, usuarios()) == {"u1": "enabled"}


def test_consolidar_guarda_el_estado_y_marca_desconocido_si_falta():
    us = [{"id": "u1", "userPrincipalName": "a@x", "accountEnabled": True},
          {"id": "u2", "userPrincipalName": "b@x", "accountEnabled": True}]
    filas, _ = consolidar(us, [{"id": "u1", "perUserMfaState": "Enforced"}, {"id": "u2"}])
    assert [f["estado_mfa"] for f in filas] == ["enforced", "desconocido"]
