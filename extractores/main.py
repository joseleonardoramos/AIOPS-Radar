#!/usr/bin/env python3
"""
Orquestador de conciliacion AD + Patch Manager Plus + WatchGuard EPDR.

USO
---
  # Validar una fuente (imprime conteos y 3 registros de muestra)
  python extractores/main.py --solo ad
  python extractores/main.py --solo pmp
  python extractores/main.py --solo epdr

  # Listar las OUs disponibles (util para configurar OU_INCLUIDAS)
  python extractores/main.py --listar-ous

  # Diagnostico completo a CSV, sin base de datos
  python extractores/main.py --modo diagnostico --salida ./salida

  # Corrida completa: extrae, concilia y carga a SQL Server
  python extractores/main.py --modo completo

  # Para n8n: JSON puro por stdout, logs a stderr
  python extractores/main.py --modo json --silencioso

  # Publicar aunque la guardia lo rechace (solo si sabes que el resultado es correcto)
  python extractores/main.py --modo completo --forzar

CODIGOS DE SALIDA
-----------------
  0  todo bien
  1  una fuente fallo (--solo) o error de uso
  3  la GUARDIA rechazo la carga: una fuente fallo o cayo de golpe. La base NO se modifico.
  4  fallo la carga a SQL Server (se hizo rollback: el snapshot anterior sigue intacto)
"""
import argparse
import csv
import json
import logging
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
from fuente_admanager import ExtractorADManager
from fuente_patchmanager import ExtractorPatchManager
from fuente_epdr import ExtractorEPDR
from conciliar import conciliar, resumir
from estado import escribir_estado
from guardia import deduplicar, evaluar_carga, prioridad_ad, prioridad_pmp
from http_util import ocultar_secretos

log = logging.getLogger("main")


def configurar_logging(silencioso: bool):
    logging.basicConfig(
        level=logging.ERROR if silencioso else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stderr,          # stdout queda limpio para el JSON
    )


def extraer(nombre, constructor):
    try:
        datos = constructor().extraer()
        vacios = sum(1 for d in datos if not d.get("host"))
        log.info("%s: %s registros (%s sin hostname utilizable)",
                 nombre, len(datos), vacios)
        return datos, None
    except Exception as error:               # noqa: BLE001
        mensaje = ocultar_secretos(error)   # la URL del error puede traer una clave
        log.error("%s: fallo la extraccion -> %s", nombre, mensaje)
        return [], f"{type(error).__name__}: {mensaje}"


def publicar(filas, cfg, errores, forzar):
    """
    Pasa por la guardia y, si procede, carga a SQL Server.
    Devuelve (detalle_de_la_carga, codigo_de_salida).
    """
    from cargar_sql import cargar, conteos_snapshot_previo
    previo = None
    if filas:
        try:
            previo = conteos_snapshot_previo(cfg["sql"], filas[0]["snapshot_date"])
        except Exception as error:           # noqa: BLE001 - sin snapshot previo solo se omite la comparacion
            log.warning("No se pudo leer el snapshot previo (%s): se omite la comparacion de caida",
                        ocultar_secretos(error))
    veredicto = evaluar_carga(errores, filas, previo, cfg["umbrales"].umbral_caida_pct)
    carga = {"guardia": veredicto.como_dict()}
    if not veredicto.ok:
        for motivo in veredicto.motivos:
            log.error("GUARDIA: %s", motivo)
        if not forzar:
            log.error("Carga ABORTADA: la base de datos no se modifico. "
                      "Si el resultado es correcto, repite con --forzar.")
            carga["estado"] = "ABORTADA"
            return carga, 3
        log.warning("--forzar: se publica a pesar de la guardia")
    try:
        carga["filas"] = cargar(filas, cfg["sql"])
    except Exception as error:               # noqa: BLE001
        log.error("Fallo la carga a SQL Server (rollback hecho): %s", ocultar_secretos(error))
        carga["estado"] = "ERROR"
        carga["error"] = f"{type(error).__name__}: {ocultar_secretos(error)}"[:500]
        return carga, 4
    carga["estado"] = "CARGADA"
    carga["forzada"] = not veredicto.ok
    return carga, 0


def registrar_corrida(salida, inicio, resumen, carga, codigo):
    """Deja el resultado en ./salida/ultima_corrida.json (lo lee el dashboard y el programador)."""
    fin = datetime.now().astimezone()
    estado = {"CARGADA": "OK_FORZADA" if carga.get("forzada") else "OK"}.get(carga["estado"], carga["estado"])
    if estado.startswith("OK"):
        mensaje = f"{carga.get('filas', 0)} equipos cargados al {resumen.get('snapshot_date')}"
        if estado == "OK_FORZADA":
            mensaje += " (carga forzada: " + "; ".join(carga["guardia"]["motivos"]) + ")"
    elif estado == "ABORTADA":
        mensaje = "Carga abortada por la guardia: " + "; ".join(carga["guardia"]["motivos"])
    else:
        mensaje = "Fallo la carga a SQL Server: " + str(carga.get("error", ""))
    datos = {
        "estado": estado, "codigo_salida": codigo, "mensaje": mensaje,
        "inicio": inicio.isoformat(timespec="seconds"), "fin": fin.isoformat(timespec="seconds"),
        "duracion_s": round((fin - inicio).total_seconds(), 1),
        "snapshot_date": resumen.get("snapshot_date"),
        "filas_cargadas": carga.get("filas", 0),
        "conteos_crudos": resumen.get("conteos_crudos"),
        "errores_extraccion": resumen.get("errores_extraccion") or {},
        "motivos": carga["guardia"]["motivos"],
        "cobertura_completa_pct": resumen.get("cobertura_completa_pct"),
        "criticos": resumen.get("criticos"),
    }
    try:
        escribir_estado(salida, datos)
    except OSError as error:                 # no tener donde escribir no debe tumbar la carga
        log.warning("No se pudo escribir el estado de la corrida: %s", error)
    return datos


def guardar_csv(filas, ruta):
    if not filas:
        return
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    campos = sorted({k for f in filas for k in f})
    with open(ruta, "w", newline="", encoding="utf-8-sig") as archivo:
        w = csv.DictWriter(archivo, fieldnames=campos, extrasaction="ignore")
        w.writeheader()
        for f in filas:
            w.writerow({k: (json.dumps(v, ensure_ascii=False)
                            if isinstance(v, (list, dict)) else v)
                        for k, v in f.items()})
    log.info("CSV escrito: %s (%s filas)", ruta, len(filas))


def listar_ous(equipos_ad, equipos_epdr):
    """Inventario de OUs con su conteo. Sirve para configurar OU_INCLUIDAS."""
    conteo = {}
    for e in equipos_ad:
        ou = e.get("ou") or "(sin OU)"
        conteo.setdefault(ou, {"ad": 0, "epdr": 0})
        conteo[ou]["ad"] += 1
    for e in equipos_epdr:
        ou = e.get("ou_epdr") or "(sin OU)"
        conteo.setdefault(ou, {"ad": 0, "epdr": 0})
        conteo[ou]["epdr"] += 1

    raices = {}
    for ou, c in conteo.items():
        raiz = ou.split("/")[0]
        raices[raiz] = raices.get(raiz, 0) + c["ad"]

    return {
        "ou_raiz": dict(sorted(raices.items(), key=lambda x: -x[1])),
        "ou_completas": dict(sorted(conteo.items())),
    }


def main():
    ap = argparse.ArgumentParser(description="Conciliacion AD / Patch Manager / EPDR")
    ap.add_argument("--modo", choices=["diagnostico", "completo", "json"],
                    default="diagnostico")
    ap.add_argument("--solo", choices=["ad", "pmp", "epdr"], default=None,
                    help="Valida una sola fuente")
    ap.add_argument("--listar-ous", action="store_true",
                    help="Muestra las OUs disponibles con su conteo")
    ap.add_argument("--salida", default="./salida", help="Carpeta de CSV")
    ap.add_argument("--silencioso", action="store_true",
                    help="Sin logs en stdout: para n8n")
    ap.add_argument("--forzar", action="store_true",
                    help="Publica aunque la guardia lo rechace (fuente caida o caida brusca de equipos)")
    args = ap.parse_args()

    inicio = datetime.now().astimezone()
    configurar_logging(args.silencioso)
    cfg = config.cargar()
    errores = {}
    eq_ad, eq_pmp, eq_epdr = [], [], []

    necesita_todas = not args.solo
    if args.solo in (None, "ad"):
        eq_ad, errores["ad"] = extraer(
            "ADManager", lambda: ExtractorADManager(cfg["admanager"]))
    if (args.solo in (None, "pmp")) and not args.listar_ous:
        eq_pmp, errores["pmp"] = extraer(
            "PatchManager", lambda: ExtractorPatchManager(cfg["patchmanager"]))
    if args.solo in (None, "epdr"):
        eq_epdr, errores["epdr"] = extraer(
            "EPDR", lambda: ExtractorEPDR(cfg["epdr"]))

    errores = {k: v for k, v in errores.items() if v}
    conteos = {"ad": len(eq_ad), "patch_manager": len(eq_pmp), "epdr": len(eq_epdr)}

    # Un hostname repetido ya no se resuelve por el orden en que responde la API.
    eq_ad, dup_ad = deduplicar(eq_ad, prioridad_ad, "ADManager")
    eq_pmp, dup_pmp = deduplicar(eq_pmp, prioridad_pmp, "PatchManager")

    # ---------- Inventario de OUs ----------
    if args.listar_ous:
        print(json.dumps(listar_ous(eq_ad, eq_epdr), indent=2, ensure_ascii=False))
        return 0

    # ---------- Validacion de una sola fuente ----------
    if args.solo:
        muestra = (eq_ad or eq_pmp or eq_epdr)[:3]
        print(json.dumps({"conteos": conteos, "errores": errores, "muestra": muestra},
                         indent=2, ensure_ascii=False, default=str))
        return 1 if errores else 0

    # ---------- Conciliacion ----------
    filas, descartados = conciliar(eq_ad, eq_pmp, eq_epdr, cfg["umbrales"])
    resumen = resumir(filas, descartados)
    resumen["conteos_crudos"] = conteos
    resumen["errores_extraccion"] = errores
    resumen["duplicados_descartados"] = {"ad": dup_ad, "patch_manager": dup_pmp}
    resumen["filtro_ou_incluidas"] = cfg["umbrales"].ou_incluidas or "(sin filtro)"
    resumen["filtro_ou_excluidas"] = cfg["umbrales"].ou_excluidas or "(ninguna)"

    # Despliegues que nunca se completaron
    resumen["pmp_registrados_sin_agente"] = sum(
        1 for e in eq_pmp if not e.get("agente_instalado"))

    # Tasa de coincidencia: si supera 95%, el hostname es llave suficiente
    h_ad = {e["host"] for e in eq_ad if e.get("host")}
    h_pmp = {e["host"] for e in eq_pmp if e.get("host")}
    h_epdr = {e["host"] for e in eq_epdr if e.get("host")}
    resumen["coincidencia_pmp_vs_ad_pct"] = (
        round(len(h_pmp & h_ad) / len(h_pmp) * 100, 2) if h_pmp else 0.0)
    resumen["coincidencia_epdr_vs_ad_pct"] = (
        round(len(h_epdr & h_ad) / len(h_epdr) * 100, 2) if h_epdr else 0.0)

    if args.modo == "json":
        print(json.dumps({"resumen": resumen, "equipos": filas},
                         ensure_ascii=False, default=str))
        return 0

    sello = datetime.now().strftime("%Y%m%d")
    guardar_csv(eq_ad, f"{args.salida}/crudo_ad_{sello}.csv")
    guardar_csv(eq_pmp, f"{args.salida}/crudo_patchmanager_{sello}.csv")
    guardar_csv(eq_epdr, f"{args.salida}/crudo_epdr_{sello}.csv")
    guardar_csv(filas, f"{args.salida}/conciliado_{sello}.csv")
    guardar_csv([f for f in filas if f["critico"]],
                f"{args.salida}/excepciones_{sello}.csv")

    codigo = 0
    if args.modo == "completo":
        carga, codigo = publicar(filas, cfg, errores, args.forzar)
        resumen["carga"] = {k: v for k, v in carga.items() if k != "guardia"}
        resumen["guardia"] = carga["guardia"]
        registrar_corrida(args.salida, inicio, resumen, carga, codigo)

    print(json.dumps(resumen, indent=2, ensure_ascii=False))
    return codigo


if __name__ == "__main__":
    sys.exit(main())
