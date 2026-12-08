"""Pipeline de parches (PARCHES_ESPECIFICACION §6 y casos 19-24). Sin red ni SQL Server: SQLite en memoria con el esquema de demo."""
import datetime as dt
import json
import sqlite3
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tests" / "fakes"))
sys.path.insert(0, str(RAIZ / "extractores"))
sys.path.insert(0, str(RAIZ))

import config  # noqa: E402
import fuente_parches as fp  # noqa: E402
import parches_main as pm  # noqa: E402
import parches_reglas as reglas  # noqa: E402
import parches_sql as ps  # noqa: E402
import programador as pg  # noqa: E402
from app.demo import seed  # noqa: E402
from patchmanager_parches import DESC_NET, HOY, TZ, cruda_parche  # noqa: E402

HOY_REAL = dt.datetime.now(reglas.TZ).date()   # main() decide "hoy" con el reloj: las pruebas que llaman a main lo usan


def cfg(**extra):
    base = {"PMP_BASE_URL": "https://pmp.test", "PMP_PATCH_AUTHTOKEN": "x", "PARCHES_SO_LEGACY": "Windows 7"}
    base.update(extra)
    return config.parches_desde_entorno(base)


class NoCerrar:
    """Envoltorio: main() cierra la conexion al final; la prueba necesita seguir leyendo la base."""

    def __init__(self, c):
        self.c = c

    def cursor(self):
        return self.c.cursor()

    def commit(self):
        self.c.commit()

    def rollback(self):
        self.c.rollback()

    def close(self):
        pass


@pytest.fixture
def db():
    conn = sqlite3.connect(":memory:")
    seed.crear_esquema(conn)
    return conn


def compliance(conn, fecha, filas):
    """filas: (host, tipo_equipo, en_ad, ad_vigente, ad_so) del snapshot de compliance de `fecha`."""
    for host, tipo, en_ad, vigente, so in filas:
        conn.execute("INSERT INTO inventario_conciliado (snapshot_date, host, estado, en_ad, ad_vigente, tipo_equipo, ad_so) "
                     "VALUES (?, ?, 'CUMPLE', ?, ?, ?, ?)", (fecha, host, int(en_ad), int(vigente), tipo, so))
    conn.commit()


def equipo(rid, host, parches, escaneo_dias=0, hoy=HOY):
    escaneo = dt.datetime.combine(hoy - dt.timedelta(days=escaneo_dias), dt.time(8), TZ)
    return {"resource_id": str(rid), "host": host, "ultimo_escaneo": escaneo, "escaneo_estado": 228, "salud_pmp": 1,
            "parches": [fp.normalizar_parche(p) for p in parches]}


def extraccion(equipos, total=None, descargados=None):
    return {"equipos": equipos, "total_declarado": len(equipos) if total is None else total,
            "descargados": len(equipos) if descargados is None else descargados, "omitidos": 0}


def cargar(conn, ext, fecha, hoy, retencion=90):
    f = pm.construir(ext, ps.compliance_del_dia(conn, fecha), hoy, cfg())
    return ps.cargar(conn, fecha, f["equipos"], f["pendientes"], retencion)


def correr(conn, tmp_path, monkeypatch, ext, *argv):
    monkeypatch.setenv("PARCHES_SALIDA", str(tmp_path))
    return pm.main(list(argv), extraer=lambda c: ext, conectar=lambda: NoCerrar(conn))


# ---------- caso 19 ----------
def test_caso_19_parches_sin_ad_quedan_en_detalle_y_fuera_del_indicador(db):
    fecha = HOY.isoformat()
    compliance(db, fecha, [("PCSINAD", "Laptop", False, False, "Windows 10")])
    ext = extraccion([equipo(9, "PCSINAD", [cruda_parche("1", dias=25)])])
    cargar(db, ext, fecha, HOY)
    assert db.execute("SELECT COUNT(*) FROM parches_equipo").fetchone()[0] == 1
    assert db.execute("SELECT en_indicador FROM vw_parches_detalle").fetchone()[0] == 0


# ---------- caso 20 ----------
def test_caso_20_kpi_oficial_y_con_net_difieren_solo_por_net(db):
    fecha = HOY.isoformat()
    compliance(db, fecha, [("PCNET", "Laptop", True, True, "Windows 11"),
                           ("PCLIMPIO", "Laptop", True, True, "Windows 11")])
    ext = extraccion([
        equipo(1, "PCNET", [cruda_parche("2", dias=90, descripcion=DESC_NET)]),       # solo .NET de 90 dias
        equipo(2, "PCLIMPIO", [cruda_parche("3", estado="Installed")]),                # sin pendientes
    ])
    cargar(db, ext, fecha, HOY)
    oficial, con_net = db.execute("SELECT compliance_pct, compliance_pct_con_net FROM vw_parches_kpi "
                                  "WHERE tipo_equipo = 'Laptop'").fetchone()
    assert (oficial, con_net) == (100.0, 50.0)


# ---------- caso 21 ----------
def test_caso_21_descarga_incompleta_no_publica(db, tmp_path, monkeypatch):
    compliance(db, HOY_REAL.isoformat(), [("PC1", "Laptop", True, True, "Windows 10")])
    ext = extraccion([equipo(1, "PC1", [cruda_parche("1", dias=5)], hoy=HOY_REAL)], total=277, descargados=1)
    assert correr(db, tmp_path, monkeypatch, ext) == pm.GUARDIA
    assert db.execute("SELECT COUNT(*) FROM parches_equipo").fetchone()[0] == 0
    estado = json.loads((tmp_path / "ultima_corrida_parches.json").read_text(encoding="utf-8"))
    assert estado["estado"] == "ABORTADO" and any("1 de 277" in m for m in estado["motivos"])


# ---------- caso 22 ----------
def test_caso_22_falla_la_carga_y_la_base_queda_como_estaba(db):
    fecha = HOY.isoformat()
    compliance(db, fecha, [("PC1", "Laptop", True, True, "Windows 10")])
    ext = extraccion([equipo(1, "PC1", [cruda_parche("1", dias=5)])])
    cargar(db, ext, fecha, HOY)                                                        # snapshot bueno
    antes = db.execute("SELECT host, estado_parches FROM parches_equipo ORDER BY host").fetchall()
    compliance_antes = db.execute("SELECT COUNT(*) FROM inventario_conciliado").fetchone()[0]
    f = pm.construir(ext, ps.compliance_del_dia(db, fecha), HOY, cfg())
    with pytest.raises(sqlite3.IntegrityError):                                        # el pendiente repetido rompe la clave
        ps.cargar(db, fecha, f["equipos"], f["pendientes"] * 2, 90)
    assert db.execute("SELECT host, estado_parches FROM parches_equipo ORDER BY host").fetchall() == antes
    assert db.execute("SELECT COUNT(*) FROM inventario_conciliado").fetchone()[0] == compliance_antes


def test_caso_22_en_main_la_falla_de_carga_devuelve_4(db, tmp_path, monkeypatch):
    compliance(db, HOY_REAL.isoformat(), [("PC1", "Laptop", True, True, "Windows 10")])
    ext = extraccion([equipo(1, "PC1", [cruda_parche("1", dias=5)], hoy=HOY_REAL)])

    def cargar_falla(*a, **k):
        raise sqlite3.OperationalError("caida simulada")
    monkeypatch.setattr(ps, "cargar", cargar_falla)
    assert correr(db, tmp_path, monkeypatch, ext) == pm.CARGA


# ---------- caso 23 ----------
def test_caso_23_sin_snapshot_de_compliance_devuelve_5(db, tmp_path, monkeypatch):
    ext = extraccion([equipo(1, "PC1", [cruda_parche("1", dias=5)], hoy=HOY_REAL)])
    assert correr(db, tmp_path, monkeypatch, ext) == pm.SIN_COMPLIANCE
    assert db.execute("SELECT COUNT(*) FROM parches_equipo").fetchone()[0] == 0


def test_sin_escritura_en_salida_la_falla_de_extraccion_devuelve_su_codigo(tmp_path, monkeypatch):
    """Regresion (servidor Linux): token vacio y salida/ sin permiso. El error de escritura no debe reventar main()."""
    bloqueada = tmp_path / "salida"
    bloqueada.write_text("archivo, no carpeta")      # mkdir falla con OSError
    monkeypatch.setenv("PARCHES_SALIDA", str(bloqueada))
    monkeypatch.setenv("PMP_BASE_URL", "https://pmp.test")
    monkeypatch.setenv("PMP_PATCH_AUTHTOKEN", "")

    def sin_token(_cfg):
        raise RuntimeError("PMP_PATCH_AUTHTOKEN vacia")
    assert pm.main([], extraer=sin_token) == pm.EXTRACCION


def test_entero_con_texto_se_rechaza_nombrando_columna_y_host(db):
    """Regresion (servidor): un texto en una columna INT hacia fallar la carga con 22018 sin decir cual."""
    compliance(db, HOY.isoformat(), [("PC1", "Laptop", True, True, "Windows 10")])
    ext = extraccion([equipo(1, "PC1", [cruda_parche("1", dias=5)])])
    f = pm.construir(ext, ps.compliance_del_dia(db, HOY.isoformat()), HOY, cfg())
    f["equipos"][0]["escaneo_estado"] = ""
    with pytest.raises(ValueError, match="escaneo_estado.*PC1"):
        ps.cargar(db, HOY.isoformat(), f["equipos"], f["pendientes"], 90)


def test_estado_de_escaneo_sin_valor_es_nulo_no_texto():
    """Regresion (servidor): Patch Manager manda '--' en scan_status; debe llegar como None, no como texto."""
    assert fp._entero("--") is None and fp._entero("") is None
    assert fp._entero(" 228 ") == 228


# ---------- caso 24 ----------
def test_caso_24_retencion_borra_pendientes_viejos_y_no_toca_parches_equipo(db):
    viejo, hoy = "2026-08-01", HOY.isoformat()
    compliance(db, viejo, [("PC1", "Laptop", True, True, "Windows 10")])
    compliance(db, hoy, [("PC1", "Laptop", True, True, "Windows 10")])
    cargar(db, extraccion([equipo(1, "PC1", [cruda_parche("1", dias=5)])]), viejo, dt.date.fromisoformat(viejo))
    cargar(db, extraccion([equipo(1, "PC1", [cruda_parche("1", dias=5)])]), hoy, HOY, retencion=90)
    assert db.execute("SELECT COUNT(*) FROM parches_pendientes WHERE snapshot_date = ?", (viejo,)).fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM parches_equipo WHERE snapshot_date = ?", (viejo,)).fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM parches_pendientes WHERE snapshot_date = ?", (hoy,)).fetchone()[0] == 1


def test_dos_registros_con_el_mismo_host_no_rompen_la_carga_y_gana_el_escaneo_mas_reciente(db):
    fecha = HOY.isoformat()
    compliance(db, fecha, [("PCDUP", "Laptop", True, True, "Windows 10")])
    viejo = equipo(10, "PCDUP", [cruda_parche("1", dias=5)], escaneo_dias=3)
    nuevo = equipo(11, "PCDUP", [cruda_parche("2", dias=5)], escaneo_dias=0)
    cargar(db, extraccion([viejo, nuevo]), fecha, HOY)
    assert db.execute("SELECT resource_id FROM parches_equipo").fetchall() == [("11",)]
    assert db.execute("SELECT COUNT(*) FROM parches_pendientes").fetchone()[0] == 1


# ---------- guardia ----------
def _actual(con, des):
    return {"con_datos": con, "desconocidos": des, "desconocidos_con_agente": des}


def test_guardia_caida_mayor_al_umbral_bloquea():
    ext = {"descargados": 100, "total_declarado": 100}
    motivos = pm.guardia(ext, _actual(60, 0), _actual(100, 0), cfg(), 30)
    assert any("cayeron" in m for m in motivos)


def test_guardia_caida_pequena_pasa():
    ext = {"descargados": 100, "total_declarado": 100}
    assert pm.guardia(ext, _actual(95, 0), _actual(100, 0), cfg(), 30) == []


def test_guardia_desconocido_que_sube_bloquea_si_el_dia_anterior_no_lo_superaba():
    ext = {"descargados": 100, "total_declarado": 100}
    motivos = pm.guardia(ext, _actual(50, 50), _actual(90, 10), cfg(), 30)
    assert any("DESCONOCIDO" in m for m in motivos)


def test_guardia_sin_total_declarado_bloquea():
    motivos = pm.guardia({"descargados": 5, "total_declarado": None}, _actual(5, 0), None, cfg(), 30)
    assert any("no informo el total" in m for m in motivos)


def _sin_agente_y_viejo(db, fecha):
    """Forma del primer dia real (2026-12-08): vigentes sin agente de Patch Manager y un agente con escaneo viejo."""
    filas = [(f"PCOK{i}", "Laptop", True, True, "Windows 11") for i in range(8)]
    filas += [(f"PCNUEVO{i}", "Laptop", True, True, "Windows 11") for i in range(4)] + [("PCVIEJO", "Laptop", True, True, "Windows 11")]
    compliance(db, fecha, filas)
    eqs = [equipo(i, f"PCOK{i}", [cruda_parche("1", dias=5)]) for i in range(8)]
    eqs.append(equipo(99, "PCVIEJO", [cruda_parche("1", dias=5)], escaneo_dias=40))
    return pm.construir(extraccion(eqs), ps.compliance_del_dia(db, fecha), HOY, cfg())


def test_guardia_no_cuenta_desconocidos_sin_agente(db):
    """P2-10: 4 vigentes sin agente + 1 agente viejo = 5 de 13 DESCONOCIDO (38%). Los sin agente son despliegue pendiente
    (compliance ya los marca), no un fallo de extraccion: la guardia mide 1 de 9 con agente (11%) y publica."""
    m = pm.metricas(_sin_agente_y_viejo(db, HOY.isoformat())["equipos"])
    assert m["desconocidos"] == 5 and m["desconocidos_con_agente"] == 1
    assert pm.guardia({"descargados": 9, "total_declarado": 9}, m, None, cfg(), 30) == []


def test_guardia_bloquea_si_los_agentes_dejan_de_dar_datos():
    motivos = pm.guardia({"descargados": 100, "total_declarado": 100},
                         {"con_datos": 70, "desconocidos": 40, "desconocidos_con_agente": 30}, None, cfg(), 30)
    assert any("con agente" in m for m in motivos)


def test_metricas_previas_traen_desconocidos_con_agente(db):
    fecha = HOY.isoformat()
    f = _sin_agente_y_viejo(db, fecha)
    ps.cargar(db, fecha, f["equipos"], f["pendientes"], 90)
    previo = ps.metricas_previas(db, (HOY + dt.timedelta(days=1)).isoformat())
    assert previo == {"con_datos": 8, "desconocidos": 5, "desconocidos_con_agente": 1}


def test_carga_correcta_devuelve_0_y_deja_estado(db, tmp_path, monkeypatch):
    compliance(db, HOY_REAL.isoformat(), [("PC1", "Laptop", True, True, "Windows 10")])
    ext = extraccion([equipo(1, "PC1", [cruda_parche("1", dias=5)], hoy=HOY_REAL)])
    assert correr(db, tmp_path, monkeypatch, ext) == pm.OK
    estado = json.loads((tmp_path / "ultima_corrida_parches.json").read_text(encoding="utf-8"))
    assert estado["estado"] == "OK" and estado["metricas"]["equipos_cargados"] == 1


# ---------- programador: un fallo de parches no cambia la conciliacion ----------
def _reloj():
    return dt.datetime(2026, 12, 3, 2, 0, tzinfo=TZ)


def test_fallo_de_parches_no_cambia_el_codigo_de_la_conciliacion_ni_impide_mfa():
    mfa = []
    cfg_p = pg.ConfigProgramador(parches=True, mfa=True, reintentos=0)
    codigo = pg.ciclo(cfg_p, ejecutar=lambda c: (0, []), dormir=lambda s: None, reloj=_reloj,
                      ejecutar_mfa_fn=lambda c: (mfa.append(1) or (0, [])),
                      ejecutar_parches_fn=lambda c: (4, ["boom"]))
    assert codigo == 0 and mfa == [1]


def test_excepcion_en_parches_no_escapa_del_programador():
    cfg_p = pg.ConfigProgramador(parches=True, mfa=False, reintentos=0)

    def explota(c):
        raise RuntimeError("sin red")
    codigo = pg.ciclo(cfg_p, ejecutar=lambda c: (3, []), dormir=lambda s: None, reloj=_reloj, ejecutar_parches_fn=explota)
    assert codigo == 3


def test_parches_se_activan_con_el_token_en_modo_auto():
    assert pg.ConfigProgramador.desde_entorno({"PMP_PATCH_AUTHTOKEN": "x"}).parches is True
    assert pg.ConfigProgramador.desde_entorno({}).parches is False
    assert pg.ConfigProgramador.desde_entorno({"PMP_PATCH_AUTHTOKEN": "x", "PROGRAMADOR_PARCHES": "false"}).parches is False


# ---------- caso 15 ----------
def test_caso_15_vigente_en_ad_sin_agente_es_desconocido_y_resta(db):
    fecha = HOY.isoformat()
    compliance(db, fecha, [("PCSINAGENTE", "Laptop", True, True, "Windows 11"), ("PCOK", "Laptop", True, True, "Windows 11")])
    cargar(db, extraccion([equipo(1, "PCOK", [cruda_parche("1", dias=5)])]), fecha, HOY)
    assert dict(db.execute("SELECT host, estado_parches FROM vw_parches_detalle").fetchall()) == {
        "PCOK": "AL_DIA", "PCSINAGENTE": "DESCONOCIDO"}
    assert db.execute("SELECT en_indicador, cumplen, compliance_pct FROM vw_parches_kpi WHERE tipo_equipo = 'Laptop'").fetchone() \
        == (2, 1, 50.0)
