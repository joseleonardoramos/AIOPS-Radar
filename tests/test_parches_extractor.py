"""Extractor de parches y configuración PARCHES_* (PARCHES_ESPECIFICACION §2 y §4). Sin red."""
import logging
import sys
from pathlib import Path

import pytest
import requests

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tests" / "fakes"))
sys.path.insert(0, str(RAIZ / "extractores"))

import config  # noqa: E402
import fuente_parches as fp  # noqa: E402
from patchmanager_parches import (  # noqa: E402
    DESC_CU_ENDPOINT, DESC_NET, SesionFalsa, cruda_escaneo, cruda_parche,
    cuerpo_scandetails, cuerpo_systemreport, publicado_ms,
)

BASE = "https://pmp.test:8443"
SR, SD = fp.RUTA_PARCHES, fp.RUTA_ESCANEO


def cfg_prueba(token="API-KEY-DE-PRUEBA"):
    return config.parches_desde_entorno({"PMP_BASE_URL": BASE, "PMP_PATCH_AUTHTOKEN": token})


def extractor(paginas, estados=None, cfg=None):
    sesion = SesionFalsa(paginas, estados)
    return fp.ExtractorParches(cfg or cfg_prueba(), sesion=sesion), sesion


# ---------- extracción ----------
def test_pagina_systemreport_recorre_todas_las_paginas():
    paginas = {
        (SR, 1): cuerpo_systemreport([("907", [cruda_parche("1")])], 2, pagina=1, total_paginas=2),
        (SR, 2): cuerpo_systemreport([("908", [cruda_parche("2")])], 2, pagina=2, total_paginas=2),
        (SD, 1): cuerpo_scandetails([], 0, 1000),
    }
    ext, sesion = extractor(paginas)
    salida = ext.extraer()
    assert [e["resource_id"] for e in salida["equipos"]] == ["907", "908"]
    assert [p for (r, p, _) in sesion.llamadas if r == SR] == [1, 2]


def test_normaliza_campos_crudos():
    cruda = cruda_parche("45977", dias=25, descripcion=DESC_CU_ENDPOINT, severidad="Critical",
                         vendor="Microsoft", estado="Missing", error="--")
    paginas = {(SR, 1): cuerpo_systemreport([("907", [cruda])], 1), (SD, 1): cuerpo_scandetails([], 0, 1000)}
    ext, _ = extractor(paginas)
    p = ext.extraer()["equipos"][0]["parches"][0]
    assert p["vendor"] == "Microsoft"
    assert p["descripcion"] == DESC_CU_ENDPOINT
    assert p["gravedad"] == "Critical"
    assert p["estado"] == "Missing"
    assert p["publicado_ms"] == publicado_ms(25)
    assert p["kb"] == "KB5131001"
    assert p["codigo_error"] is None          # "--" es vacío


def test_codigo_de_error_numerico_se_guarda_como_texto():
    cuerpo = cuerpo_systemreport([("907", [cruda_parche("1", error=-1), cruda_parche("2", error="14015")])], 1)
    paginas = {(SR, 1): cuerpo, (SD, 1): cuerpo_scandetails([], 0, 1000)}
    ext, _ = extractor(paginas)
    codigos = [p["codigo_error"] for p in ext.extraer()["equipos"][0]["parches"]]
    assert codigos == ["-1", "14015"]


def test_cruce_por_resource_id_toma_host_de_scandetails():
    paginas = {
        (SR, 1): cuerpo_systemreport([("907", [cruda_parche("1")])], 1),
        (SD, 1): cuerpo_scandetails([cruda_escaneo(907, "catsrvdev2b.elcatador.local", dias_escaneo=1)], 1, 1000),
    }
    ext, _ = extractor(paginas)
    equipo = ext.extraer()["equipos"][0]
    assert equipo["host"] == "CATSRVDEV2B"
    assert equipo["ultimo_escaneo"] is not None
    assert equipo["escaneo_estado"] == 228


def test_parche_sin_clave_obligatoria_se_omite_con_aviso(caplog):
    sin_id = cruda_parche("1")
    del sin_id["patch_id"]
    paginas = {(SR, 1): cuerpo_systemreport([("907", [sin_id, cruda_parche("2")])], 1),
               (SD, 1): cuerpo_scandetails([], 0, 1000)}
    ext, _ = extractor(paginas)
    with caplog.at_level(logging.WARNING, logger="parches"):
        salida = ext.extraer()
    assert len(salida["equipos"][0]["parches"]) == 1
    assert salida["omitidos"] == 1
    assert any("patch_id" in r.getMessage() for r in caplog.records)


def test_totales_para_la_guardia():
    paginas = {(SR, 1): cuerpo_systemreport([("907", []), ("908", [])], 277), (SD, 1): cuerpo_scandetails([], 0, 1000)}
    ext, _ = extractor(paginas)
    salida = ext.extraer()
    assert salida["total_declarado"] == 277
    assert salida["descargados"] == 2


def test_equipo_solo_en_scandetails_sin_parches_y_solo_en_lista_sin_host():
    paginas = {
        (SR, 1): cuerpo_systemreport([("907", [cruda_parche("1")])], 1),
        (SD, 1): cuerpo_scandetails([cruda_escaneo(555, "WORKSTATION05")], 1, 1000),
    }
    ext, _ = extractor(paginas)
    por_id = {e["resource_id"]: e for e in ext.extraer()["equipos"]}
    assert por_id["555"]["parches"] == []
    assert por_id["555"]["host"] == "WORKSTATION05"
    assert por_id["907"]["host"] is None


def test_scandetails_se_pagina_con_pagelimit_1000():
    paginas = {
        (SR, 1): cuerpo_systemreport([], 0),
        (SD, 1): cuerpo_scandetails([cruda_escaneo(1, "A1")], 2, 1),
        (SD, 2): cuerpo_scandetails([cruda_escaneo(2, "A2")], 2, 1),
    }
    ext, sesion = extractor(paginas)
    salida = ext.extraer()
    assert {e["host"] for e in salida["equipos"]} == {"A1", "A2"}
    params_escaneo = [pr for (r, _, pr) in sesion.llamadas if r == SD]
    assert all(p["pagelimit"] == 1000 for p in params_escaneo)


def test_error_http_se_propaga_para_que_el_orquestador_decida():
    paginas = {(SR, 1): cuerpo_systemreport([], 0)}
    ext, _ = extractor(paginas, estados={(SR, 1): 503})
    with pytest.raises(requests.HTTPError):
        ext.extraer()


def test_sin_token_no_se_inicia_el_extractor():
    with pytest.raises(fp.SinCredencialParches):
        fp.ExtractorParches(cfg_prueba(token=""), sesion=SesionFalsa({}))


def test_token_se_envia_como_header_authorization():
    paginas = {(SR, 1): cuerpo_systemreport([], 0), (SD, 1): cuerpo_scandetails([], 0, 1000)}
    ext, sesion = extractor(paginas)
    ext.extraer()
    assert sesion.headers["Authorization"] == "API-KEY-DE-PRUEBA"


def test_parche_net_llega_normalizado_para_las_reglas():
    cuerpo = cuerpo_systemreport([("907", [cruda_parche("1", descripcion=DESC_NET)])], 1)
    paginas = {(SR, 1): cuerpo, (SD, 1): cuerpo_scandetails([], 0, 1000)}
    ext, _ = extractor(paginas)
    assert ext.extraer()["equipos"][0]["parches"][0]["descripcion"] == DESC_NET


# ---------- configuración ----------
def test_booleanos_con_comillas_se_limpian():
    assert config.parches_desde_entorno({"PARCHES_INCLUIR_NET": '"false"'}).incluir_net is False
    assert config.parches_desde_entorno({"PARCHES_INCLUIR_NET": "'true'"}).incluir_net is True


def test_listas_con_comillas_se_separan():
    cfg = config.parches_desde_entorno({"PARCHES_SO_LEGACY": '"Windows Server 2012 R2,Windows 7,Windows 8"'})
    assert cfg.so_legacy == ["Windows Server 2012 R2", "Windows 7", "Windows 8"]


def test_entero_con_comillas_y_valor_invalido_usa_defecto():
    assert config.parches_desde_entorno({"PARCHES_PAGE_LIMIT": '"300"'}).page_limit == 300
    assert config.parches_desde_entorno({"PARCHES_PAGE_LIMIT": "abc"}).page_limit == 300


def test_valores_por_defecto_de_la_especificacion():
    cfg = config.parches_desde_entorno({})
    assert cfg.gravedades == ["Critical", "Important", "Unrated"]
    assert cfg.incluir_net is False
    assert cfg.escaneo_dias_max == 7
    assert cfg.so_legacy == []
    assert cfg.equipos_legacy == []
