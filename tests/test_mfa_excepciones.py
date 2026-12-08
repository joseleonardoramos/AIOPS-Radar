"""P2-23 (CLAUDE §9.2 y §10): una excepcion de USUARIO con afecta=mfa saca a la persona del indicador MFA desde su fecha,
sin reescribir snapshots previos, y la pestana Excepciones la cuenta. Recorre el demo completo (pipeline MFA real + vistas)."""
import datetime as dt

from fastapi.testclient import TestClient

from app.main import create_app


def _alta(factory, tenant: str, upn: str, desde: str) -> None:
    factory.master.execute(
        "INSERT INTO excepcion (tipo_objeto, clave, tenant, afecta, clasificacion, motivo, vigente_desde, permanente, creado_por) "
        "VALUES ('USUARIO', ?, ?, 'mfa', 'cuenta_servicio', 'Cuenta de servicio del ERP, sin inicio interactivo', ?, 1, 'a@b.c')",
        (upn, tenant, desde))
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
