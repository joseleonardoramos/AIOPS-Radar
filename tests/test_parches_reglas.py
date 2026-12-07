"""Reglas puras de parches (PARCHES_ESPECIFICACION §3, casos 1-18 de §9). Sin red ni base de datos."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests" / "fakes"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "extractores"))

import parches_reglas as pr  # noqa: E402
from patchmanager_parches import (  # noqa: E402
    DESC_CU_ENDPOINT, DESC_CU_SERVIDOR, DESC_NET, DESC_PREVIEW, HOY, parche,
)


def atraso_de(parches, incluir_net=False):
    return pr.atraso_dias(pr.pendientes_que_cuentan(parches, incluir_net), HOY)


def estado_endpoint(parches, incluir_net=False):
    return pr.estado("endpoint", atraso_de(parches, incluir_net), True, 0, False)


def estado_servidor(parches, incluir_net=False):
    return pr.estado("servidor", atraso_de(parches, incluir_net), True, 0, False)


# 1-3: endpoints
def test_01_endpoint_25_dias_al_dia():
    assert estado_endpoint([parche(25, DESC_CU_ENDPOINT)]) == "AL_DIA"


def test_02_endpoint_31_dias_atrasado():
    assert estado_endpoint([parche(31, DESC_CU_ENDPOINT)]) == "ATRASADO"


def test_03_endpoint_61_dias_muy_atrasado():
    assert estado_endpoint([parche(61, DESC_CU_ENDPOINT)]) == "MUY_ATRASADO"


# 4-6: servidores
def test_04_servidor_45_dias_al_dia():
    assert estado_servidor([parche(45, DESC_CU_SERVIDOR)]) == "AL_DIA"


def test_05_servidor_51_dias_atrasado():
    assert estado_servidor([parche(51, DESC_CU_SERVIDOR)]) == "ATRASADO"


def test_06_servidor_91_dias_muy_atrasado():
    assert estado_servidor([parche(91, DESC_CU_SERVIDOR)]) == "MUY_ATRASADO"


# 7-8: Unrated cuenta como cualquier otro
def test_07_unrated_19_dias_sin_incumplimiento():
    assert estado_endpoint([parche(19, gravedad="Unrated")]) == "AL_DIA"


def test_08_unrated_40_dias_en_endpoint_atrasado():
    assert estado_endpoint([parche(40, gravedad="Unrated")]) == "ATRASADO"


# 9: .NET solo cuenta en la variante con .NET
def test_09_solo_net_90_dias_al_dia_sin_net_y_muy_atrasado_con_net():
    p = [parche(90, DESC_NET)]
    assert estado_endpoint(p) == "AL_DIA"
    assert estado_endpoint(p, incluir_net=True) == "MUY_ATRASADO"


# 10: terceros y Moderate no cuentan
def test_10_solo_terceros_y_moderate_viejos_al_dia():
    p = [parche(200, "Adobe Acrobat security update", vendor="Adobe"),
         parche(200, DESC_CU_ENDPOINT, gravedad="Moderate")]
    assert estado_endpoint(p) == "AL_DIA"


# 11: Preview no cuenta
def test_11_preview_viejo_no_cuenta():
    assert estado_endpoint([parche(100, DESC_PREVIEW)]) == "AL_DIA"


# 12: la aprobación no interviene en el estado (el parche normalizado no la lleva)
def test_12_pendiente_en_servidor_cuenta_aunque_no_este_aprobado():
    assert estado_servidor([parche(60, DESC_CU_SERVIDOR)]) == "ATRASADO"


# 13-14: códigos de instalación
def test_13_codigo_menos_uno_no_es_error():
    assert pr.errores_instalacion([parche(0, codigo_error="-1")]) == []


def test_14_codigo_14015_es_error():
    assert pr.errores_instalacion([parche(0, codigo_error="14015")]) == ["14015"]


# 15: vigente en AD sin datos resta en el indicador
def test_15_vigente_sin_datos_es_desconocido_y_resta():
    assert pr.estado("endpoint", 0, False, None, False) == "DESCONOCIDO"
    filas = [{"ad_vigente": True, "estado": "DESCONOCIDO"}, {"ad_vigente": True, "estado": "AL_DIA"}]
    assert pr.porcentaje_al_dia(filas) == 50.0


# 16: escaneo viejo
def test_16_ultimo_escaneo_hace_8_dias_es_desconocido():
    assert pr.estado("endpoint", 0, True, 8, False) == "DESCONOCIDO"


def test_16b_escaneo_de_7_dias_no_es_desconocido():
    assert pr.estado("endpoint", 0, True, 7, False) == "AL_DIA"


# 17-18: legacy por SO y por lista
def test_17_legacy_por_so_fuera_del_indicador():
    motivo = pr.motivo_legacy("Windows Server 2012 R2 Standard", "TESTAPP01", textos_so=("Windows Server 2012",))
    assert motivo == "so:Windows Server 2012"
    assert pr.estado("servidor", 999, True, 0, True) == "LEGACY"
    filas = [{"ad_vigente": True, "estado": "LEGACY"}, {"ad_vigente": True, "estado": "AL_DIA"}]
    assert pr.porcentaje_al_dia(filas) == 100.0


def test_18_legacy_por_lista_de_equipos():
    assert pr.motivo_legacy("Windows 10 Pro", "vworkstation2", hosts=("VWORKSTATION2",)) == "manual:lista"


# Comportamientos de apoyo
def test_legacy_por_texto_tambien_atrapa_version_mas_nueva():
    # Coincidencia por texto (decisión de Fase 0): "Windows 8" también atrapa "Windows 8.1". Documentado, no corregido.
    assert pr.motivo_legacy("Windows 8.1 Pro", "PC01", textos_so=("Windows 8",)) == "so:Windows 8"


def test_sin_legacy_devuelve_none():
    assert pr.motivo_legacy("Windows 11 Pro", "LAPTOPCAT26", textos_so=("Windows 7",), hosts=()) is None


@pytest.mark.parametrize("tipo_equipo, esperado", [
    ("Laptop", "endpoint"), ("Desktop", "endpoint"), ("Servidor", "servidor"),
    ("Almacenamiento", None), ("Cuenta de servicio", None), ("Sin clasificar", None),
])
def test_tipo_indicador(tipo_equipo, esperado):
    assert pr.tipo_indicador(tipo_equipo) == esperado


def test_tipo_fuera_de_indicador_no_tiene_estado():
    assert pr.estado(None, 0, True, 0, False) is None


def test_preview_y_net_no_se_cuentan_en_pendientes_de_la_variante_oficial():
    p = [parche(10, DESC_NET), parche(10, DESC_PREVIEW)]
    assert pr.pendientes_que_cuentan(p) == []
    assert len(pr.pendientes_que_cuentan(p, incluir_net=True)) == 1


def test_parche_instalado_no_cuenta_como_pendiente():
    assert atraso_de([parche(90, DESC_CU_ENDPOINT, estado="Installed")]) == 0


def test_porcentaje_sin_vigentes_es_none():
    assert pr.porcentaje_al_dia([{"ad_vigente": False, "estado": "AL_DIA"}]) is None
