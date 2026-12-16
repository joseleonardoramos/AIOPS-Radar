#!/usr/bin/env python3
"""
Postura de parches (docs/PARCHES_ESPECIFICACION.md §6): Patch Manager -> cruce con el snapshot de compliance
del dia -> reglas (parches_reglas.py) -> guardia -> carga (parches_sql.py).

  python parches_main.py            carga el snapshot de hoy
  python parches_main.py --forzar   publica aunque la guardia lo impida

Codigos de salida: 0 cargado · 1 extraccion · 3 guardia · 4 carga · 5 sin snapshot de compliance del dia.
Corre DESPUES de la conciliacion (lo llama programador.py). Nunca escribe compliance ni MFA.
Estado: PARCHES_SALIDA/ultima_corrida_parches.json (por defecto ./salida).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fuente_parches  # noqa: E402
import parches_reglas as reglas  # noqa: E402
import parches_sql  # noqa: E402
from config import parches_desde_entorno  # noqa: E402

log = logging.getLogger("parches")
OK, EXTRACCION, GUARDIA, CARGA, SIN_COMPLIANCE = 0, 1, 3, 4, 5
MINIMO_PARA_COMPARAR = 10   # con menos equipos un cambio pequeno es un porcentaje enorme (como guardia.py)


def _fecha_local(instante: dt.datetime) -> dt.date:
    return instante.astimezone(reglas.TZ).date()


_CVE = re.compile(r"CVE-\d{4}-\d{4,}", re.IGNORECASE)   # solo informativo (§2.5): viene de la descripcion


def _cve(texto: str) -> str | None:
    m = _CVE.search(texto or "")
    return m.group(0).upper() if m else None


def _fecha_ms(ms: int | None) -> dt.date | None:
    """Milisegundos de Patch Manager -> fecha local. None si no hay fecha."""
    return dt.datetime.fromtimestamp(ms / 1000, reglas.TZ).date() if ms else None


def _fila_pendiente(p: dict, hoy: dt.date) -> dict:
    publicado = _fecha_ms(p["publicado_ms"])
    return {
        "patch_id": p["patch_id"], "kb": p["kb"], "titulo": p["descripcion"], "fabricante": p["vendor"],
        "tipo_actualizacion": p["tipo_actualizacion"], "gravedad": p["gravedad"], "boletin": p["boletin"],
        "publicado": publicado, "dias_desde_publicacion": (hoy - publicado).days if publicado else None,
        "cuenta_indicador": reglas.cuenta_indicador(p), "cuenta_indicador_con_net": reglas.cuenta_indicador(p, True),
        "es_net": reglas.es_net(p), "es_acumulativo": "cumulative update" in p["descripcion"].lower(),
        "aprobado": None,                                  # dato de Patch Manager que no entra al estado (§3.1)
        "reinicio": p["reinicio"], "codigo_error": p["codigo_error"],
        "cve": _cve(p["descripcion"]),
    }


def _antiguedad_escaneo(eq: dict) -> dt.datetime:
    return eq["ultimo_escaneo"] or dt.datetime.min.replace(tzinfo=dt.timezone.utc)


def construir(extraccion: dict, compliance: dict, hoy: dt.date, cfg) -> dict:
    """Filas de parches_equipo y parches_pendientes. Funcion pura: sin red ni base.
    Dos registros con el mismo hostname: se usa el de escaneo mas reciente (clave primaria por host)."""
    equipos, pendientes = [], []
    validos = [e for e in extraccion["equipos"] if e["host"]]   # sin hostname no hay cruce con compliance
    sin_host = len(extraccion["equipos"]) - len(validos)
    elegidos = {}
    for eq in sorted(validos, key=_antiguedad_escaneo, reverse=True):
        elegidos.setdefault(eq["host"], eq)
    duplicados = len(validos) - len(elegidos)
    # Vigentes en AD con indicador y sin agente de parches: sin datos = DESCONOCIDO, restan (ESPECIFICACION §3.4, caso 15)
    sin_agente = {"resource_id": "", "host": None, "ultimo_escaneo": None, "escaneo_estado": None, "salud_pmp": None, "parches": []}
    pares = list(elegidos.items()) + [
        (h, sin_agente) for h, c in compliance.items()
        if h not in elegidos and c.get("ad_vigente") and reglas.tipo_indicador(c.get("tipo_equipo"))]
    for host, eq in pares:
        c = compliance.get(host, {})
        tipo = reglas.tipo_indicador(c.get("tipo_equipo"))
        motivo = reglas.motivo_legacy(c.get("ad_so"), host, cfg.so_legacy, cfg.equipos_legacy)
        es_legacy = motivo is not None
        parches = eq["parches"]
        oficial = reglas.pendientes_que_cuentan(parches)
        con_net = reglas.pendientes_que_cuentan(parches, incluir_net=True)
        missing = [p for p in parches if p["estado"] == "Missing"]
        dias = reglas.atraso_dias(oficial, hoy)
        dias_net = reglas.atraso_dias(con_net, hoy)
        escaneo = eq["ultimo_escaneo"]
        dias_sin = max(0, (hoy - _fecha_local(escaneo)).days) if escaneo else None
        con_datos = bool(parches)
        con_fecha = [p for p in oficial if p["publicado_ms"]]
        antiguo = min(con_fecha, key=lambda p: p["publicado_ms"]) if con_fecha else None
        instalados = [p["instalado_ms"] for p in parches if p["instalado_ms"]]
        pend_net = sum(1 for p in missing if reglas.es_net(p) and reglas.cuenta_indicador(p, incluir_net=True))
        pend_terceros = sum(1 for p in missing if not p["vendor"].startswith("Microsoft"))
        equipos.append({
            "snapshot_date": hoy, "host": host, "resource_id": eq["resource_id"], "tipo_equipo": c.get("tipo_equipo"),
            "en_ad": c.get("en_ad", False), "ad_vigente": c.get("ad_vigente", False), "es_legacy": es_legacy,
            "legacy_motivo": motivo, "sistema_operativo": c.get("ad_so"),
            "ultimo_escaneo": escaneo.astimezone(reglas.TZ).replace(tzinfo=None) if escaneo else None,
            "dias_sin_escaneo": dias_sin, "escaneo_estado": eq["escaneo_estado"], "salud_pmp": eq["salud_pmp"],
            "estado_parches": reglas.estado(tipo, dias, con_datos, dias_sin, es_legacy, cfg.escaneo_dias_max),
            "dias_atraso": dias,
            "estado_parches_con_net": reglas.estado(tipo, dias_net, con_datos, dias_sin, es_legacy, cfg.escaneo_dias_max),
            "dias_atraso_con_net": dias_net,
            "kb_pendiente_mas_antiguo": antiguo["kb"] if antiguo else None,
            "fecha_pendiente_mas_antiguo": _fecha_ms(antiguo["publicado_ms"]) if antiguo else None,
            "pend_cuentan": len(oficial), "pend_net": pend_net, "pend_terceros": pend_terceros,
            "pend_otros": len(missing) - len(oficial) - pend_net - pend_terceros,
            "pend_reinicio": sum(1 for p in missing if "required" in (p["reinicio"] or "").lower()),
            "errores_instalacion": len(reglas.errores_instalacion(parches)),
            "ultima_vez_parchado": (dt.datetime.fromtimestamp(max(instalados) / 1000, reglas.TZ).replace(tzinfo=None)
                                    if instalados else None),
        })
        vistos = set()
        for p in missing:                                  # un parche repetido en el mismo equipo rompe la clave primaria
            if p["patch_id"] not in vistos:
                vistos.add(p["patch_id"])
                pendientes.append({"snapshot_date": hoy, "host": host, "resource_id": eq["resource_id"],
                                   **_fila_pendiente(p, hoy)})
    return {"equipos": equipos, "pendientes": pendientes, "sin_host": sin_host, "duplicados": duplicados}


def metricas(equipos: list[dict]) -> dict:
    """Vigentes en AD, sin legacy: los que deciden el indicador (los demas quedan en el detalle)."""
    base = [e for e in equipos if e["ad_vigente"] and not e["es_legacy"]]
    con = sum(1 for e in base if e["estado_parches"] in ("AL_DIA", "ATRASADO", "MUY_ATRASADO"))
    des = [e for e in base if e["estado_parches"] == "DESCONOCIDO"]
    return {"con_datos": con, "desconocidos": len(des), "desconocidos_con_agente": sum(1 for e in des if e["resource_id"])}


def _pct_desconocido(m: dict) -> float | None:
    """Solo equipos con agente: los vigentes sin agente son despliegue pendiente (restan en el indicador, P-12),
    no un fallo de la extraccion, que es lo que vigila la guardia (P-22)."""
    base = m["con_datos"] + m["desconocidos_con_agente"]
    return 100.0 * m["desconocidos_con_agente"] / base if base else None


def guardia(extraccion: dict, actual: dict, previo: dict | None, cfg, umbral_caida_pct: float) -> list[str]:
    """Motivos para NO publicar. Lista vacia = publicable."""
    motivos = []
    descargados, total = extraccion["descargados"], extraccion.get("total_declarado")
    if descargados == 0:
        motivos.append("Patch Manager devolvio 0 equipos")
    elif total is None:
        motivos.append("Patch Manager no informo el total de equipos (totalRecords): no se puede verificar la descarga")
    elif descargados < total:
        motivos.append(f"Se descargaron {descargados} de {total} equipos")
    if actual["con_datos"] == 0 and actual["desconocidos"] == 0:
        motivos.append("Ningun equipo vigente en AD tiene datos de parches")
    if previo and previo["con_datos"] >= MINIMO_PARA_COMPARAR:
        if actual["con_datos"] < previo["con_datos"] * (1 - umbral_caida_pct / 100):
            motivos.append(f"Equipos con datos de parches cayeron de {previo['con_datos']} a {actual['con_datos']} "
                           f"(mas de {umbral_caida_pct:.0f}%)")
    pct = _pct_desconocido(actual)
    pct_previo = _pct_desconocido(previo) if previo else None
    if pct is not None and pct > cfg.max_desconocido_pct and (pct_previo is None or pct_previo <= cfg.max_desconocido_pct):
        motivos.append(f"{pct:.0f}% de los equipos vigentes con agente quedo DESCONOCIDO (limite {cfg.max_desconocido_pct:.0f}%)")
    return motivos


def main(argv=None, extraer=None, conectar=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--forzar", action="store_true", help="publica aunque la guardia lo impida")
    a = ap.parse_args(argv)
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    cfg = parches_desde_entorno()
    hoy = dt.datetime.now(reglas.TZ).date()
    salida = Path(os.environ.get("PARCHES_SALIDA", "salida"))
    umbral_caida = float(os.environ.get("UMBRAL_CAIDA_PCT", "30"))
    res = {"fecha": hoy.isoformat(), "estado": None, "codigo": None, "motivos": [], "metricas": {}}

    def terminar(codigo, estado, motivos=()):
        res.update(codigo=codigo, estado=estado, motivos=list(motivos))
        try:   # sin permiso en salida/ no debe ocultar el codigo de salida ni el motivo
            salida.mkdir(parents=True, exist_ok=True)
            (salida / "ultima_corrida_parches.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str),
                                                                encoding="utf-8")
        except OSError as e:
            log.error("No se pudo escribir ultima_corrida_parches.json en %s: %s (la carpeta debe ser del UID 10001)", salida, e)
        print(json.dumps(res, ensure_ascii=False, default=str))
        return codigo

    try:
        extraccion = (extraer or (lambda c: fuente_parches.ExtractorParches(c).extraer()))(cfg)
    except Exception as e:  # noqa: BLE001
        log.error("Extraccion de parches fallo: %s: %s", type(e).__name__, e)
        return terminar(EXTRACCION, "ERROR", [f"{type(e).__name__}: {str(e)[:300]}"])

    try:
        conn = (conectar or parches_sql.conectar)()
    except Exception as e:  # noqa: BLE001
        log.error("Sin conexion con SQL: %s: %s", type(e).__name__, e)
        return terminar(CARGA, "ERROR", [f"SQL: {type(e).__name__}: {str(e)[:300]}"])
    try:
        fecha = hoy.isoformat()
        compliance = parches_sql.compliance_del_dia(conn, fecha)
        if not compliance:
            log.error("No hay snapshot de compliance para %s: ejecuta la conciliacion primero", fecha)
            return terminar(SIN_COMPLIANCE, "ERROR", ["No hay snapshot de compliance del dia"])
        filas = construir(extraccion, compliance, hoy, cfg)
        if filas["duplicados"]:
            log.warning("%s registros de Patch Manager repiten hostname: se usa el de escaneo mas reciente",
                        filas["duplicados"])
        actual = metricas(filas["equipos"])
        res["metricas"] = {**actual, "equipos": len(filas["equipos"]), "pendientes": len(filas["pendientes"]),
                           "sin_host": filas["sin_host"], "duplicados": filas["duplicados"],
                           "descargados": extraccion["descargados"],
                           "total_declarado": extraccion.get("total_declarado"), "omitidos": extraccion["omitidos"]}
        motivos = guardia(extraccion, actual, parches_sql.metricas_previas(conn, fecha), cfg, umbral_caida)
        if motivos and not a.forzar:
            log.error("NO se publica: %s (usa --forzar si es correcto)", "; ".join(motivos))
            return terminar(GUARDIA, "ABORTADO", motivos)
        try:
            equipos, pend = parches_sql.cargar(conn, fecha, filas["equipos"], filas["pendientes"], cfg.retencion_dias)
        except Exception as e:  # noqa: BLE001
            log.exception("Carga de parches fallo; la base queda como estaba")
            return terminar(CARGA, "ERROR", [f"{type(e).__name__}: {str(e)[:300]}"])
        res["metricas"].update(equipos_cargados=equipos, pendientes_cargados=pend)
        log.info("Parches %s: %s equipos, %s pendientes", fecha, equipos, pend)
        return terminar(OK, "OK", motivos)
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
