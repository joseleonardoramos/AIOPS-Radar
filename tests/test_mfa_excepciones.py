"""P2-23 (CLAUDE §9.2 y §10): una excepcion de USUARIO con afecta=mfa saca a la persona del indicador MFA desde su fecha,
sin reescribir snapshots previos, y la pestana Excepciones la cuenta. Recorre el demo completo (pipeline MFA real + vistas)."""
import datetime as dt

from fastapi.testclient import TestClient

from app.main import create_app


def _alta(factory, tenant: str, upn: str, desde: str, clase: str = "cuenta_servicio") -> None:
    factory.master.execute(
        "INSERT INTO excepcion (tipo_objeto, clave, tenant, afecta, clasificacion, motivo, vigente_desde, permanente, creado_por) "
        "VALUES ('USUARIO', ?, ?, 'mfa', ?, 'Cuenta de servicio del ERP, sin inicio interactivo', ?, 1, 'a@b.c')",
        (upn, tenant, clase, desde))
    factory.master.commit()


def test_excepcion_mfa_saca_al_usuario_solo_desde_su_fecha():
    from conftest import make_stack
    cfg, factory, _, svc = make_stack()
    c = TestClient(create_app(cfg, svc))
    hoy, ayer = factory.hoy.isoformat(), (factory.hoy - dt.timedelta(days=1)).isoformat()
    kpi = lambda f: next(t for t in c.get("/api/mfa/resumen", params={"fecha": f}).json()["tenants"] if t["tenant"] == "bona")  # noqa: E731
    antes_hoy, antes_ayer = kpi(hoy), kpi(ayer)
    upn = c.get("/api/mfa/usuarios", params={"tenant": "bona", "filtro": "sin_mfa"}).json()[0]["upn"]

    _alta(factory, "bona", upn, hoy)
    svc.version(force=True)

    despues = kpi(hoy)
    assert (despues["en_alcance"], despues["sin_mfa"]) == (antes_hoy["en_alcance"] - 1, antes_hoy["sin_mfa"] - 1)
    assert kpi(ayer) == antes_ayer                                           # sin efecto retroactivo
    assert upn not in [u["upn"] for u in c.get("/api/mfa/usuarios", params={"tenant": "bona", "filtro": "sin_mfa"}).json()]

    exc = c.get("/api/excepciones").json()
    mfa = [i for i in exc["indicadores"] if i["afecta"] == "mfa"]
    assert sum(i["excluidos"] for i in mfa) == 1
    drill = c.get("/api/excepciones/excluidos", params={"afecta": "mfa"}).json()
    assert [(f["clave"], f["clasificacion"]) for f in drill["filas"]] == [(upn, "cuenta_servicio")]


def test_excepcion_mfa_de_otro_tenant_no_cruza():
    from conftest import make_stack
    cfg, factory, _, svc = make_stack()
    c = TestClient(create_app(cfg, svc))
    antes = c.get("/api/mfa/resumen").json()["tenants"]
    upn = c.get("/api/mfa/usuarios", params={"tenant": "bona", "filtro": "sin_mfa"}).json()[0]["upn"]
    _alta(factory, "catador", upn, factory.hoy.isoformat())                  # mismo UPN, tenant equivocado
    svc.version(force=True)
    assert c.get("/api/mfa/resumen").json()["tenants"] == antes


# ------------------------------------------------------------------ clases de identidad (CLAUDE 9.3)
CLASES_CTA = ("cta_servicio", "cta_tecnica", "cta_compartida", "cta_break_glass", "cta_otra", "cta_admins_sin_mfa")


def _stack():
    from conftest import make_stack
    cfg, factory, _, svc = make_stack()
    return TestClient(create_app(cfg, svc)), factory, svc


def _kpi(c, tenant="bona", fecha=None):
    r = c.get("/api/mfa/resumen", params={"fecha": fecha} if fecha else {}).json()
    return next(t for t in r["tenants"] if t["tenant"] == tenant)


def _usuarios(c, filtro, tenant="bona", **kw):
    return c.get("/api/mfa/usuarios", params={"tenant": tenant, "filtro": filtro, **kw}).json()


def _un_admin(c, filtro):
    """(tenant, upn) del primer administrador que aparezca en ese filtro del demo."""
    return next((t, u["upn"]) for t in ("bona", "catador") for u in _usuarios(c, filtro, t) if u["es_admin"])


def test_la_clase_se_cuenta_se_lista_y_revocar_la_devuelve():
    c, factory, svc = _stack()
    antes = _kpi(c)
    assert all(antes[k] == 0 for k in CLASES_CTA)
    upn = _usuarios(c, "sin_mfa")[0]["upn"]
    ayer = (factory.hoy - dt.timedelta(days=1)).isoformat()

    _alta(factory, "bona", upn, factory.hoy.isoformat())
    svc.version(force=True)
    k = _kpi(c)
    assert [k[x] for x in CLASES_CTA[:5]] == [1, 0, 0, 0, 0]
    lista = _usuarios(c, "clase", valor="cuenta_servicio")
    assert [(u["upn"], u["excepcion_clasificacion"]) for u in lista] == [(upn, "cuenta_servicio")]
    assert _kpi(c, fecha=ayer)["cta_servicio"] == 0

    factory.master.execute("UPDATE excepcion SET revocado_por = 'x', revocado_en = ?",
                           (f"{factory.hoy.isoformat()} 12:00:00",))
    factory.master.commit()
    svc.version(force=True)
    k = _kpi(c)
    assert (k["cta_servicio"], k["en_alcance"]) == (0, antes["en_alcance"])


def test_una_exclusion_que_no_es_clase_no_sale_en_la_seccion():
    c, factory, svc = _stack()
    antes = _kpi(c)
    _alta(factory, "bona", _usuarios(c, "sin_mfa")[0]["upn"], factory.hoy.isoformat(), "falso_positivo")
    svc.version(force=True)
    k = _kpi(c)
    assert k["en_alcance"] == antes["en_alcance"] - 1
    assert all(k[x] == 0 for x in CLASES_CTA)


def test_admin_de_clase_sin_mfa_sigue_visible():
    c, factory, svc = _stack()
    tenant, upn = _un_admin(c, "admins_sin_mfa")
    antes = _kpi(c, tenant)
    _alta(factory, tenant, upn, factory.hoy.isoformat(), "break_glass")
    svc.version(force=True)
    k = _kpi(c, tenant)
    assert k["en_alcance"] == antes["en_alcance"] - 1
    assert (k["admins_sin_mfa"], k["cta_admins_sin_mfa"]) == (antes["admins_sin_mfa"], 1)
    assert upn in [u["upn"] for u in _usuarios(c, "admins_sin_mfa", tenant)]
    assert [u["upn"] for u in _usuarios(c, "clase_admins_sin_mfa", tenant)] == [upn]


def test_admin_de_clase_con_mfa_no_suma():
    c, factory, svc = _stack()
    tenant, upn = _un_admin(c, "cumplen")
    antes = _kpi(c, tenant)
    _alta(factory, tenant, upn, factory.hoy.isoformat(), "cuenta_tecnica")
    svc.version(force=True)
    k = _kpi(c, tenant)
    assert (k["admins_sin_mfa"], k["cta_admins_sin_mfa"], k["cta_tecnica"]) == (antes["admins_sin_mfa"], 0, 1)


def test_el_drill_de_clase_exige_una_clase_valida():
    c, _, _ = _stack()
    for valor in ({}, {"valor": "falso_positivo"}):
        r = c.get("/api/mfa/usuarios", params={"tenant": "bona", "filtro": "clase", **valor})
        assert r.status_code == 422, r.json()


def test_la_pantalla_compilada_trae_la_seccion_y_las_clases_nuevas():
    from pathlib import Path
    js = "".join(p.read_text(encoding="utf-8") for p in (Path(__file__).parents[1] / "static" / "assets").glob("*.js"))
    for texto in ("cuenta_tecnica", "cuenta_compartida", "Cuentas no personales", "clase_admins_sin_mfa"):
        assert texto in js, texto

    # el formulario solo ofrece las clases a usuarios (y les propone Permanente): misma lista que el servidor
    from app.gestion import SOLO_USUARIO
    lista = js.split("SOLO_USUARIO = [", 1)[1].split("]", 1)[0]
    assert {c.strip().strip("'") for c in lista.split(",")} == SOLO_USUARIO


def test_una_cuenta_solo_nube_clasificada_sale_de_las_listas_de_solo_nube():
    c, factory, svc = _stack()
    tenant, upn = next((t, u["upn"]) for t in ("bona", "catador") for u in _usuarios(c, "solo_nube_sin_mfa", t))
    _alta(factory, tenant, upn, factory.hoy.isoformat(), "break_glass")
    svc.version(force=True)
    k = _kpi(c, tenant)
    assert (len(_usuarios(c, "solo_nube", tenant)), len(_usuarios(c, "solo_nube_sin_mfa", tenant))) \
        == (k["solo_nube"], k["solo_nube_sin_mfa"])
    assert upn not in [u["upn"] for u in _usuarios(c, "solo_nube", tenant)]
    assert upn in [u["upn"] for u in _usuarios(c, "clase", tenant, valor="break_glass")]


def test_un_administrador_solo_en_la_nube_sin_mfa_sale_en_la_alerta():
    c, factory, svc = _stack()
    tenant, upn = next((t, u["upn"]) for t in ("bona", "catador") for u in _usuarios(c, "solo_nube_sin_mfa", t) if not u["es_admin"])
    antes = _kpi(c, tenant)
    factory.master.execute("UPDATE mfa_usuarios SET es_admin = 1 WHERE tenant = ? AND upn = ?", (tenant, upn))
    factory.master.commit()
    svc.version(force=True)
    k = _kpi(c, tenant)
    assert (k["admins_sin_mfa"], k["en_alcance"]) == (antes["admins_sin_mfa"] + 1, antes["en_alcance"])
    lista = _usuarios(c, "admins_sin_mfa", tenant)
    assert upn in [u["upn"] for u in lista] and len(lista) == k["admins_sin_mfa"]
