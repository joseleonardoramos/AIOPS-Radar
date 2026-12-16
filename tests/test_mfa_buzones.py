"""Buzones no personales fuera del indicador MFA (CLAUDE §9.3.1 punto 5, aprobado 2026-12-07).

Exchange crea los buzones compartidos, salas, equipos y calendarios de reservas como objetos usuario.
No son personas: salen del indicador y de la seccion "solo nube" y se listan aparte para bloquear su inicio de sesion.
"""
from pathlib import Path

import fuente_metodos_mfa as fm
import mfa_main as mm
import mfa_sql
from fuente_entra_mfa import GraphError, consolidar
from test_mfa_alcance import EC, ad, fila
from test_mfa_solo_nube import FECHA, DbFalsa, cliente, detalle


class GraphFalso:
    base, reintentos = "https://graph", 1

    def __init__(self, tipos=None, error=None):
        self.tipos, self.error, self.pedidos = tipos or {}, error, []

    def post_json(self, url, cuerpo):
        self.pedidos.append((url, cuerpo))
        if self.error:
            raise self.error
        salida = []
        for r in cuerpo["requests"]:
            tipo = self.tipos.get(r["url"].split("/")[2])
            salida.append({"id": r["id"], "status": 200 if tipo else 404, "body": {"userPurpose": tipo} if tipo else {}})
        return {"responses": salida}


def usuarios():
    return [{"id": "u1", "accountEnabled": True, "userType": "Member"},
            {"id": "sala", "accountEnabled": True, "userType": "Member"},
            {"id": "nobuzon", "accountEnabled": True, "userType": "Member"},
            {"id": "inv", "accountEnabled": True, "userType": "Guest"},
            {"id": "off", "accountEnabled": False, "userType": "Member"}]


# ---------------------------------------------------------------- lectura en Graph
def test_tipo_de_buzon_se_lee_de_mailboxsettings_solo_de_habilitados_no_invitados():
    g = GraphFalso({"u1": "user", "sala": "Room"})
    assert fm.tipos_buzon(g, usuarios()) == {"u1": "user", "sala": "room", "nobuzon": "sin_buzon"}
    url, cuerpo = g.pedidos[0]
    assert url == "https://graph/v1.0/$batch"
    assert [r["url"] for r in cuerpo["requests"]] == [
        "/users/u1/mailboxSettings", "/users/sala/mailboxSettings", "/users/nobuzon/mailboxSettings"]


def test_sin_permiso_mailboxsettings_devuelve_none_para_que_la_guardia_lo_detecte():
    assert fm.tipos_buzon(GraphFalso(error=GraphError("Graph HTTP 403")), usuarios()) is None


def test_consolidar_guarda_el_tipo_de_buzon_y_marca_desconocido_si_falta():
    us = [{"id": "a", "userPrincipalName": "a@x", "accountEnabled": True},
          {"id": "b", "userPrincipalName": "b@x", "accountEnabled": True}]
    filas, _ = consolidar(us, [{"id": "a", "userPurpose": "Shared"}, {"id": "b"}])
    assert [f["tipo_buzon"] for f in filas] == ["shared", "desconocido"]


# ---------------------------------------------------------------- regla
def test_buzones_no_personales_salen_del_indicador_y_de_solo_nube_y_se_cuentan_aparte():
    filas = [fila("ana@elcatador.com", capaz=True),                     # persona en alcance
             fila("exempleado@elcatador.com", tipo_buzon="shared"),     # compartido sincronizado en la OU
             fila("sinbuzon@elcatador.com", tipo_buzon="sin_buzon"),    # persona sin licencia: sigue contando
             fila("sala@nube.com", tipo_buzon="room"),                  # sala solo nube
             fila("reservas@nube.com", tipo_buzon="others"),            # calendario de reservas
             fila("persona@nube.com"),                                  # persona solo nube: se revisa
             fila("cerrado@elcatador.com", habilitado=False, tipo_buzon="shared")]   # inicio bloqueado: no se lista
    m = mm.aplicar_alcance(filas, [ad("ana@elcatador.com", EC), ad("exempleado@elcatador.com", EC),
                                   ad("sinbuzon@elcatador.com", EC), ad("cerrado@elcatador.com", EC)])
    assert (m["en_alcance"], m["cumplen"]) == (3, 1)
    assert m["solo_nube"] == 1
    assert m["buzones_no_personales"] == 3
    assert m["sin_tipo_buzon"] == 0


def test_buzon_vinculado_es_una_persona_y_sigue_contando():
    m = mm.aplicar_alcance([fila("v@elcatador.com", tipo_buzon="linked")], [ad("v@elcatador.com", EC)])
    assert m["en_alcance"] == 1 and m["buzones_no_personales"] == 0


def test_guardia_bloquea_si_no_se_pudo_leer_el_tipo_de_buzon():
    base = {"usuarios": 10, "en_alcance": 10, "en_ad": 10, "registros": 10, "sin_datos_registro": 0, "sin_estado": 0}
    assert mm.guardia({**base, "sin_tipo_buzon": 0}, None, 30, 20) is None
    motivo = mm.guardia({**base, "sin_tipo_buzon": 10}, None, 30, 20)
    assert motivo and "MailboxSettings.Read" in motivo


# ---------------------------------------------------------------- carga y SQL
def test_la_carga_guarda_el_tipo_de_buzon():
    assert "tipo_buzon" in mfa_sql.COLS and mfa_sql.ANCHO.get("tipo_buzon") == 20


def test_caida_brusca_compara_con_el_mismo_criterio_de_alcance():
    class Cur:
        def __init__(self):
            self.sqls, self.n = [], 0

        def execute(self, sql, p=()):
            self.sqls.append(sql)

        def fetchone(self):
            self.n += 1
            return (FECHA,) if self.n == 1 else (5,)

    class Conn:
        cur = Cur()

        def cursor(self):
            return self.cur

    assert mfa_sql.ultimo_en_ad(Conn(), "catador", "2026-12-08") == 5
    assert "tipo_buzon" in Conn.cur.sqls[-1]


def test_vistas_excluyen_los_buzones_no_personales():
    sql = (Path(__file__).resolve().parent.parent / "sql" / "08_mfa.sql").read_text(encoding="utf-8")
    assert "ADD tipo_buzon VARCHAR(20) NULL" in sql
    assert "AS buzon_no_personal" in sql and "AS solo_nube_revisar" in sql and "AS buzones_no_personales" in sql


# ---------------------------------------------------------------- API
def test_filtro_buzones_no_personales_y_solo_nube_sin_ellos():
    det = [detalle("persona@x"),
           detalle("sala@x", tipo_buzon="room", buzon_no_personal=1, solo_nube_revisar=0),
           detalle("compartido@x", alcance_ad="en_alcance", tipo_buzon="shared", buzon_no_personal=1, solo_nube_revisar=0),
           detalle("apagado@x", habilitado=0, tipo_buzon="shared", buzon_no_personal=1, solo_nube_revisar=0)]
    c = cliente(DbFalsa([], det))
    r = c.get("/api/mfa/usuarios", params={"tenant": "catador", "filtro": "buzones_no_personales"})
    assert r.status_code == 200
    assert sorted(u["upn"] for u in r.json()) == ["compartido@x", "sala@x"]
    assert {u["upn"]: u["tipo_buzon"] for u in r.json()}["sala@x"] == "room"
    nube = c.get("/api/mfa/usuarios", params={"tenant": "catador", "filtro": "solo_nube"}).json()
    assert [u["upn"] for u in nube] == ["persona@x"]


def test_resumen_trae_el_conteo_de_buzones_no_personales():
    from app import mfa_routes
    assert "buzones_no_personales" in mfa_routes.KPI_COLS and "buzones_no_personales" in mfa_routes.INT_K
