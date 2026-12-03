"""DESCRIPCION_EXCLUIDAS: los objetos virtuales de cluster no son equipos y no pueden tener agente (observado en el conciliado real)."""
import conciliar
from config import ConfigUmbrales


def umbrales(**kw):
    base = dict(dias_inactivo_ad=90, dias_agente_mudo=30, excluir_servidores=False, excluir_deshabilitados=True,
                ou_excluidas=[], ou_incluidas=["SERVERS"])
    base.update(kw)
    return ConfigUmbrales(**base)


def ad(nombre, desc):
    return {"host": nombre, "habilitado": True, "dias_sin_logon": 0, "nunca_logon": False, "sin_logon_esperado": False,
            "ou": "Servers", "distinguished_name": f"CN={nombre},OU=Servers,DC=elcatador,DC=local", "descripcion": desc,
            "tipo_equipo": "Sin clasificar"}


AD = [ad("CATCLDB01", "Failover Cluster - Objeto Cluster de Windows. Objeto virtual a nivel de dominio"),
      ad("CATCLDEV", "Failover cluster virtual network name account"),
      ad("CATSRVWEB09", "Servidor web")]


def estados(u):
    filas, desc = conciliar.conciliar(AD, [], [], u)
    return {f["host"]: f["estado"] for f in filas}, desc


def test_por_defecto_no_cambia_nada_los_clusters_siguen_apareciendo():
    est, desc = estados(umbrales())
    assert est == {"CATCLDB01": "SIN_AMBOS_AGENTES", "CATCLDEV": "SIN_AMBOS_AGENTES", "CATSRVWEB09": "SIN_AMBOS_AGENTES"}
    assert "por_descripcion" not in desc


def test_con_la_opcion_activa_los_objetos_de_cluster_salen_del_reporte_y_se_cuentan():
    est, desc = estados(umbrales(descripcion_excluidas=["Failover cluster"]))
    assert est == {"CATSRVWEB09": "SIN_AMBOS_AGENTES"} and desc["por_descripcion"] == 2


def test_la_opcion_se_lee_del_entorno(monkeypatch):
    import config
    monkeypatch.setenv("DESCRIPCION_EXCLUIDAS", "Failover cluster, objeto virtual")
    for v in ("ADM_BASE_URL", "ADM_AUTHTOKEN", "ADM_DOMINIOS", "PMP_BASE_URL", "EPDR_BASE_URL", "EPDR_API_KEY",
              "EPDR_ACCESS_ID", "EPDR_ACCESS_PASSWORD", "EPDR_ACCOUNT_ID"):
        monkeypatch.setenv(v, "x")
    assert config.cargar()["umbrales"].descripcion_excluidas == ["FAILOVER CLUSTER", "OBJETO VIRTUAL"]
