"""Pruebas unitarias del pipeline (extractores/). Incluye las 45 comprobaciones originales y una prueba de regresion por cada
defecto encontrado en la revision del codigo."""
import datetime as dt
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import conciliar
import estado
import guardia
import http_util
import programador
from config import ConfigUmbrales
from helpers import RAIZ

EXT = RAIZ / "extractores"


# ------------------------------------------------------------------ la suite original, sin tocar
def test_las_45_comprobaciones_originales_siguen_pasando():
    p = subprocess.run([sys.executable, str(EXT / "prueba_conciliacion.py")], capture_output=True, text=True, cwd=str(EXT), timeout=60)
    assert p.returncode == 0 and "TODAS LAS PRUEBAS PASARON" in p.stdout, p.stdout[-800:]
    assert p.stdout.count("[OK ]") >= 45 and "[X  ]" not in p.stdout


# ------------------------------------------------------------------ guardia de carga
def fila(host, ad=True, pmp=True, epdr=True):
    return {"host": host, "en_ad": ad, "en_pmp": pmp, "en_epdr": epdr, "snapshot_date": "2026-10-22"}


def filas(n, **kw):
    return [fila(f"H{i}", **kw) for i in range(n)]


PREVIO = {"snapshot_date": "2026-10-21", "filas": 355, "en_ad": 353, "en_pmp": 304, "en_epdr": 336}


def test_guardia_aprueba_una_corrida_normal_y_la_primera_corrida():
    assert guardia.evaluar_carga({}, filas(350), PREVIO).ok
    assert guardia.evaluar_carga({}, filas(10), None).ok                      # primera vez: no hay con que comparar


def test_guardia_rechaza_fuente_caida_aunque_haya_filas():
    v = guardia.evaluar_carga({"epdr": "ConnectionError: timeout"}, filas(355, epdr=False), PREVIO)
    assert not v.ok and any("WatchGuard EPDR" in m and "timeout" in m for m in v.motivos)


def test_guardia_rechaza_caida_brusca_de_una_fuente_sin_error():
    """EPDR 'responde' pero con 40 equipos: sin error HTTP, igual desastroso."""
    f = filas(300, epdr=False) + filas(40, epdr=True)
    v = guardia.evaluar_carga({}, f, PREVIO, umbral_caida_pct=30)
    assert not v.ok and any("equipos en EPDR" in m and "88.1%" in m for m in v.motivos)


def test_guardia_respeta_el_umbral_y_no_se_asusta_con_numeros_chicos():
    f = filas(355, epdr=False)[:100] + filas(255, epdr=True)                  # 255 de 336 = -24,1 %: dentro del 30 %
    assert guardia.evaluar_carga({}, f, PREVIO, 30).ok
    assert not guardia.evaluar_carga({}, f, PREVIO, 20).ok
    assert guardia.evaluar_carga({}, filas(3, epdr=False), {"filas": 5, "en_epdr": 5, "en_ad": 5, "en_pmp": 5}).ok   # <10 equipos: no se compara


def test_guardia_rechaza_conciliacion_vacia():
    assert not guardia.evaluar_carga({}, [], PREVIO).ok


# ------------------------------------------------------------------ duplicados deterministas (defecto 4)
def ad(host, hab, dias):
    return {"host": host, "habilitado": hab, "dias_sin_logon": dias}


def pm(host, inst, dias):
    return {"host": host, "agente_instalado": inst, "dias_sin_contacto": dias}


@pytest.mark.parametrize("orden", [0, 1])
def test_pmp_duplicado_gana_el_agente_instalado_sin_importar_el_orden(orden):
    bueno, viejo = pm("LAPTOPCAT1", True, 1), pm("LAPTOPCAT1", False, 400)
    lista, desc = guardia.deduplicar([bueno, viejo][::1 if orden == 0 else -1], guardia.prioridad_pmp)
    assert desc == 1 and len(lista) == 1 and lista[0]["agente_instalado"] is True


@pytest.mark.parametrize("orden", [0, 1])
def test_ad_duplicado_gana_el_habilitado_con_logon_mas_reciente(orden):
    a, b, c = ad("PC1", False, 900), ad("PC1", True, 40), ad("PC1", True, 2)
    lista, _ = guardia.deduplicar([a, b, c][::1 if orden == 0 else -1], guardia.prioridad_ad)
    assert lista == [c]


def test_deduplicar_conserva_orden_y_registros_sin_host():
    lista, desc = guardia.deduplicar([ad("B", True, 1), {"host": ""}, ad("A", True, 1), ad("B", True, 5)], guardia.prioridad_ad)
    assert [e["host"] for e in lista] == ["B", "A", ""] and desc == 1


def test_el_orden_de_la_api_ya_no_cambia_el_estado_del_equipo():
    """Antes: [instalado, desinstalado-viejo] -> AGENTE_FALLIDO y al reves -> COMPLETO (mismo equipo)."""
    u = ConfigUmbrales(90, 30, False, [], [])
    a = {"host": "LAPTOPCAT1", "habilitado": True, "dias_sin_logon": 1, "nunca_logon": False, "sin_logon_esperado": False, "ou": "Laptop Computers/X",
         "tipo_equipo": "Laptop", "distinguished_name": ""}
    e = {"host": "LAPTOPCAT1", "dias_sin_ver": 1, "tipo_equipo": "Laptop", "ou_epdr": "Laptop Computers/X"}
    estados = set()
    for orden in ([pm("LAPTOPCAT1", True, 1), pm("LAPTOPCAT1", False, 400)], [pm("LAPTOPCAT1", False, 400), pm("LAPTOPCAT1", True, 1)]):
        for p in orden:
            p["tipo_equipo"] = "Laptop"
        lista, _ = guardia.deduplicar(orden, guardia.prioridad_pmp)
        estados.add(conciliar.conciliar([a], lista, [e], u, fecha="2026-10-22")[0][0]["estado"])
    assert estados == {"COMPLETO"}


# ------------------------------------------------------------------ equipos sin AD (CLAUDE.md §10 P0-1)
@pytest.mark.parametrize("ou_epdr", ["", "Computers/Sin OU", "Servers Deshabilitados/X"])
def test_equipo_con_agente_sin_ad_es_no_gobernado_aunque_su_ou_no_pase_los_filtros(ou_epdr):
    """Las listas de OU solo filtran objetos de AD: un agente sin AD nunca se descarta en silencio."""
    u = ConfigUmbrales(90, 30, False, ["SERVERS DESHABILITADOS"], ["DESKTOP COMPUTERS", "SERVERS", "LAPTOP COMPUTERS"])
    e = {"host": "PCDESCONOCIDO", "dias_sin_ver": 1, "tipo_equipo": "Laptop", "ou_epdr": ou_epdr}
    filas, desc = conciliar.conciliar([], [], [e], u, fecha="2026-12-07")
    assert [(f["host"], f["estado"], f["en_ad"], f["critico"]) for f in filas] == [("PCDESCONOCIDO", "NO_GOBERNADO", False, True)]
    assert desc["fuera_de_ou"] == desc["ou_excluida"] == 0


def test_los_filtros_de_ou_siguen_aplicando_a_los_equipos_de_ad():
    u = ConfigUmbrales(90, 30, False, ["SERVERS DESHABILITADOS"], ["DESKTOP COMPUTERS", "SERVERS", "LAPTOP COMPUTERS"])
    base = {"habilitado": True, "dias_sin_logon": 1, "nunca_logon": False, "sin_logon_esperado": False, "tipo_equipo": "Servidor", "distinguished_name": ""}
    fuera, excluido = dict(base, host="PCCOMPUTERS", ou="Computers"), dict(base, host="CATSRVOLD", ou="Servers/Servers Deshabilitados")
    filas, desc = conciliar.conciliar([fuera, excluido], [], [], u, fecha="2026-12-07")
    assert filas == [] and (desc["fuera_de_ou"], desc["ou_excluida"]) == (1, 1)


# ------------------------------------------------------------------ deshabilitados en AD (CLAUDE.md §10 P1-8)
def test_equipo_deshabilitado_en_ad_no_se_descarta_queda_fuera_del_kpi():
    """Antes EXCLUIR_DESHABILITADOS=true lo tiraba entero: con agente activo desaparecia y la higiene no lo veia."""
    u = ConfigUmbrales(90, 30, False, [], ["LAPTOP COMPUTERS"])
    a = {"host": "LAPTOPCAT7", "habilitado": False, "dias_sin_logon": 200, "nunca_logon": False, "sin_logon_esperado": False,
         "ou": "Laptop Computers", "tipo_equipo": "Laptop", "distinguished_name": ""}
    e = {"host": "LAPTOPCAT7", "dias_sin_ver": 1, "tipo_equipo": "Laptop", "ou_epdr": "Laptop Computers"}
    filas, desc = conciliar.conciliar([a], [], [e], u, fecha="2026-12-08")
    assert [(f["host"], f["en_ad"], f["ad_vigente"]) for f in filas] == [("LAPTOPCAT7", True, False)]   # fuera del denominador
    assert "deshabilitado" not in desc


# ------------------------------------------------------------------ secretos (defecto 5)
@pytest.mark.parametrize("texto,no_debe", [
    ("Max retries exceeded with url: /api/1.4/desktop/authentication?username=u&password=c2VjcmV0bw%3D%3D (Caused by ...)", "c2VjcmV0bw"),
    ("401 {'headers': {'Authorization': 'Bearer abcdef1234567890XYZ'}}", "abcdef1234567890XYZ"),
    ("Authorization: Basic QUNDRVNTLUlEOkFDQ0VTUy1QVw==", "QUNDRVNTLUlEOkFDQ0VTUy1QVw"),
    ("GET /x?authtoken=TOK-AD-123&from=1", "TOK-AD-123"), ("api_key=KEY-789 access_token=eyJhbGciOi", "eyJhbGciOi"),
])
def test_ocultar_secretos(texto, no_debe):
    salida = http_util.ocultar_secretos(texto)
    assert no_debe not in salida and "***" in salida


def test_ocultar_secretos_no_destruye_mensajes_normales():
    t = "ADManager: 353 registros (0 sin hostname utilizable) -> HTTPError 503 Service Unavailable"
    assert http_util.ocultar_secretos(t) == t


# ------------------------------------------------------------------ fecha local (defecto 3)
def test_snapshot_usa_la_fecha_local_no_la_utc(monkeypatch):
    """A las 21:30 en Santo Domingo ya es 'manana' en UTC: antes el snapshot se guardaba con fecha del dia siguiente."""
    class Falso(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 10, 23, 1, 30, tzinfo=dt.timezone.utc).astimezone(tz)
    monkeypatch.setattr(conciliar, "datetime", Falso)
    u = ConfigUmbrales(90, 30, False, [], [])
    assert conciliar.fecha_snapshot(u) == "2026-10-22"
    assert Falso.now(dt.timezone.utc).date().isoformat() == "2026-10-23"          # lo que daba el codigo original


def test_fecha_snapshot_zona_invalida_cae_a_utc():
    assert conciliar.fecha_snapshot(ConfigUmbrales(90, 30, False, [], [], zona_horaria="No/Existe"))


# ------------------------------------------------------------------ reintentos HTTP
def test_reintenta_ante_503_y_se_recupera():
    from fakes.fuentes import Fuentes
    f = Fuentes([{"COMPUTER_NAME": "X"}], [], []).iniciar()
    try:
        f.fallos["adm"] = [503, 429]
        s = http_util.sesion_con_reintentos(reintentos=3, backoff=0)
        r = s.get(f.base + "/adm/api/v2/computers", params={"limit": 10}, headers={"Authorization": "TOK-AD-123", "X-Module": "External API"})
        assert r.status_code == 200 and len(f.llamadas_a("adm")) == 3
    finally:
        f.detener()


def test_agotados_los_reintentos_devuelve_el_error_para_que_lo_vea_main():
    from fakes.fuentes import Fuentes
    import requests
    f = Fuentes([], [], []).iniciar()
    try:
        f.fallos["adm"] = [503] * 10
        s = http_util.sesion_con_reintentos(reintentos=2, backoff=0)
        r = s.get(f.base + "/adm/api/v2/computers")
        assert r.status_code == 503 and len(f.llamadas_a("adm")) == 3
        with pytest.raises(requests.HTTPError):
            r.raise_for_status()
    finally:
        f.detener()


# ------------------------------------------------------------------ estado de la corrida
def test_estado_se_escribe_atomico_y_acumula_historial(tmp_path):
    estado.escribir_estado(str(tmp_path), {"estado": "OK", "n": 1})
    estado.escribir_estado(str(tmp_path), {"estado": "ABORTADA", "n": 2})
    assert estado.leer_estado(str(tmp_path))["n"] == 2
    lineas = (tmp_path / estado.NOMBRE_HISTORIAL).read_text().splitlines()
    assert [json.loads(l)["estado"] for l in lineas] == ["OK", "ABORTADA"]
    assert not list(tmp_path.glob(".ultima_*"))                                     # sin temporales huerfanos
    assert estado.leer_estado(str(tmp_path / "no-existe")) is None


# ------------------------------------------------------------------ programador
TZ = programador.ZoneInfo("America/Santo_Domingo")


def t(*a):
    return dt.datetime(*a, tzinfo=TZ)


def test_proxima_ejecucion():
    assert programador.proxima_ejecucion(t(2026, 10, 22, 14, 0)) == t(2026, 10, 23, 2, 0)
    assert programador.proxima_ejecucion(t(2026, 10, 22, 1, 0)) == t(2026, 10, 22, 2, 0)
    assert programador.proxima_ejecucion(t(2026, 10, 23, 2, 0)) == t(2026, 10, 24, 2, 0)          # justo a la hora: manana
    assert programador.proxima_ejecucion(t(2026, 10, 23, 10, 0), "06:30", (1, 2, 3, 4, 5)) == t(2026, 10, 26, 6, 30)   # viernes -> lunes


def test_configuracion_del_programador_valida(monkeypatch):
    c = programador.ConfigProgramador.desde_entorno({"PROGRAMADOR_HORA": "03:15", "PROGRAMADOR_DIAS": "1,3,5", "PROGRAMADOR_REINTENTOS": "4", "PROGRAMADOR_AL_INICIAR": "true"})
    assert (c.hora, c.dias, c.reintentos, c.al_iniciar) == ("03:15", (1, 3, 5), 4, True)
    for malo in ({"PROGRAMADOR_HORA": "25:00"}, {"PROGRAMADOR_HORA": "dos"}, {"PROGRAMADOR_DIAS": "0"}, {"PROGRAMADOR_DIAS": "8"}):
        with pytest.raises(ValueError):
            programador.ConfigProgramador.desde_entorno(malo)


def cfg_prog(tmp_path, **kw):
    return programador.ConfigProgramador(salida=str(tmp_path), reintentos=kw.pop("reintentos", 2), espera_min=15, **kw)


def test_ciclo_exito_a_la_primera(tmp_path):
    llamadas = []
    assert programador.ciclo(cfg_prog(tmp_path), ejecutar=lambda c: (llamadas.append(1), (0, []))[1], dormir=lambda s: None) == 0 and len(llamadas) == 1


def test_ciclo_reintenta_y_se_recupera(tmp_path):
    resultados, esperas = [(3, ["guardia"]), (4, ["sql"]), (0, [])], []
    codigo = programador.ciclo(cfg_prog(tmp_path), ejecutar=lambda c: resultados.pop(0), dormir=esperas.append)
    assert codigo == 0 and not resultados and sum(esperas) == 2 * 15 * 60                  # dos esperas de 15 minutos


def test_ciclo_agota_reintentos_y_deja_el_motivo_para_el_dashboard(tmp_path):
    """main.py murio antes de escribir su estado (p. ej. falta una variable): el programador deja constancia, sin secretos."""
    cola = ["Traceback...", "RuntimeError: Falta la variable de entorno: ADM_AUTHTOKEN", "url=/x?password=SuperSecreta123"]
    codigo = programador.ciclo(cfg_prog(tmp_path, reintentos=1), ejecutar=lambda c: (1, cola), dormir=lambda s: None)
    e = estado.leer_estado(str(tmp_path))
    assert codigo == 1 and e["estado"] == "ERROR" and "ADM_AUTHTOKEN" in e["mensaje"] and "SuperSecreta123" not in json.dumps(e)


def test_ciclo_no_pisa_el_estado_que_ya_escribio_main(tmp_path):
    ahora = dt.datetime.now().astimezone()

    def ejecutar(c):
        estado.escribir_estado(str(tmp_path), {"estado": "ABORTADA", "mensaje": "motivo real de la guardia", "fin": (ahora + dt.timedelta(seconds=1)).isoformat(timespec="seconds")})
        return 3, ["x"]
    programador.ciclo(cfg_prog(tmp_path, reintentos=0), ejecutar=ejecutar, dormir=lambda s: None)
    assert estado.leer_estado(str(tmp_path))["mensaje"] == "motivo real de la guardia"


def test_una_excepcion_del_ejecutor_no_mata_al_programador(tmp_path):
    def boom(c):
        raise OSError("no se pudo lanzar el proceso")
    assert programador.ciclo(cfg_prog(tmp_path, reintentos=0), ejecutar=boom, dormir=lambda s: None) == 1
    assert "no se pudo lanzar" in estado.leer_estado(str(tmp_path))["mensaje"]


def test_bucle_espera_hasta_la_hora_corre_y_late(tmp_path):
    reloj_actual = [t(2026, 10, 22, 23, 50)]
    dormidos, corridas = [], []

    def dormir(s):
        dormidos.append(s)
        reloj_actual[0] += dt.timedelta(seconds=s)
    programador.bucle(cfg_prog(tmp_path), ejecutar=lambda c: (corridas.append(reloj_actual[0]), (0, []))[1], dormir=dormir, reloj=lambda: reloj_actual[0], max_corridas=1)
    assert len(corridas) == 1 and corridas[0] >= t(2026, 10, 23, 2, 0)                   # corrio a las 02:00, no antes
    assert max(dormidos) <= 60 and (tmp_path / programador.LATIDO).exists()              # nunca duerme >60 s: el latido sigue vivo


def test_ejecutar_pipeline_real_corta_una_corrida_colgada(tmp_path, monkeypatch):
    """Con un main.py que no termina, el timeout lo mata y devuelve un codigo distinto de 0."""
    falso = tmp_path / "main.py"
    falso.write_text("import time\ntime.sleep(600)\n")                       # no escribe NADA: el caso real de una conexion colgada
    monkeypatch.setattr(programador, "AQUI", str(tmp_path))
    cfg = cfg_prog(tmp_path, timeout_min=0.02)
    inicio = time.time()
    codigo, cola = programador.ejecutar_pipeline(cfg)
    assert codigo == 124 and time.time() - inicio < 30 and any("cortada" in l for l in cola)


def test_el_historial_de_corridas_rota_al_pasar_el_limite(tmp_path, monkeypatch):
    """P3-23: corridas.jsonl crecia sin limite (4 corridas/dia). Al pasar el tope se mueve a .1 y empieza otro."""
    monkeypatch.setattr(estado, "HISTORIAL_MAX_BYTES", 200)
    for n in range(10):
        estado.escribir_estado(str(tmp_path), {"estado": "OK", "n": n, "relleno": "x" * 40})
    actual = (tmp_path / estado.NOMBRE_HISTORIAL).read_text(encoding="utf-8").splitlines()
    viejo = (tmp_path / (estado.NOMBRE_HISTORIAL + ".1")).read_text(encoding="utf-8").splitlines()
    assert json.loads(actual[-1])["n"] == 9 and len(actual) < 10 and viejo
    assert not (tmp_path / (estado.NOMBRE_HISTORIAL + ".2")).exists()


def test_bool_e_int_limpian_comillas_como_env(monkeypatch):
    """P3-23: env_file conserva las comillas; _env las limpiaba pero _bool e _int no ("true" entre comillas daba False)."""
    import config
    monkeypatch.setenv("X_BOOL", '"true"')
    monkeypatch.setenv("X_INT", "'45'")
    assert config._bool("X_BOOL") is True and config._int("X_INT", 7) == 45
    monkeypatch.setenv("X_INT", "no")
    assert config._int("X_INT", 7) == 7


@pytest.mark.parametrize("host,esperado", [
    ("AZUREADSSOACC", True), ("CATSRVDMZ01", True), ("CATSRVDMZ02", True), ("CATSRVWEB01", True), ("CATSRVOS01", True),
    ("CATSRVPS01", False), ("CATSRVCDDPS01", False), ("CATSRVWMS01", False), ("CATSRVWSUS01", False), ("LAPTOPCAT50", False),
])
def test_sin_logon_esperado_cubre_la_dmz_y_nada_mas(host, esperado):
    """P1-9 (snapshot real 2026-12-08): servidores de la DMZ fuera del dominio, con objeto en AD que no hace logon.
    La marca los deja vigentes (cuentan en el KPI y deben cumplir); no los saca del indicador."""
    from fuente_admanager import SIN_LOGON_ESPERADO
    assert bool(SIN_LOGON_ESPERADO.match(host)) is esperado


def test_env_lee_el_secreto_de_su_archivo(monkeypatch, tmp_path):
    """P0-3: X_FILE=/run/secrets/x gana a X; el salto de linea final del archivo no es parte de la clave."""
    import config
    (tmp_path / "token").write_text("del-archivo\n", encoding="utf-8")
    monkeypatch.setenv("ADM_AUTHTOKEN", "del-env")
    monkeypatch.setenv("ADM_AUTHTOKEN_FILE", str(tmp_path / "token"))
    assert config._env("ADM_AUTHTOKEN") == "del-archivo"
    monkeypatch.setenv("ADM_AUTHTOKEN_FILE", "")          # el compose pasa "${X_FILE:-}": vacio = usar X
    assert config._env("ADM_AUTHTOKEN") == "del-env"


def test_el_token_de_parches_acepta_archivo(tmp_path):
    import config
    (tmp_path / "pmp").write_text("token-parches\n", encoding="utf-8")
    cfg = config.parches_desde_entorno({"PMP_BASE_URL": "https://pmp.test", "PMP_PATCH_AUTHTOKEN_FILE": str(tmp_path / "pmp")})
    assert cfg.token == "token-parches"
