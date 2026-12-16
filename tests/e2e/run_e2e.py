#!/usr/bin/env python3
"""
Prueba de punta a punta CON NAVEGADOR: de las APIs falsas hasta lo que se ve en pantalla.

  APIs falsas (ADManager / Patch Manager / EPDR)  ->  extractores/main.py  ->  SQL (SQLite via pyodbc de mentira)  ->  dashboard real (uvicorn)  ->  Chromium

  pip install playwright && playwright install chromium      (o CHROMIUM_PATH=/ruta/al/chrome)
  python tests/e2e/run_e2e.py
"""
import datetime as dt
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))

from fakes.fuentes import Fuentes  # noqa: E402
from helpers import correr_pipeline, crear_bd, hoy_local, mundo  # noqa: E402
from app.demo import parches  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

PORT = int(os.environ.get("E2E_PORT", "8791"))
BASE = f"http://127.0.0.1:{PORT}"
fails, errs = [], []


def check(nombre, cond, extra=""):
    print(("  OK  " if cond else "  FAIL"), nombre, extra)
    if not cond:
        fails.append(nombre)


def main():
    tmp = Path(tempfile.mkdtemp())
    db, salida = crear_bd(tmp / "aiops.sqlite", dias_previos=40), tmp / "salida"
    fuentes = Fuentes(*mundo.Mundo().crudo(0, dt.datetime.now(dt.timezone.utc))).iniciar()
    print("PIPELINE (corrida real contra las APIs falsas)")
    codigo, out, err = correr_pipeline(fuentes.env(), salida, "--modo", "completo", db=db)
    check("el pipeline termina con codigo 0 y carga 355 equipos", codigo == 0 and '"filas": 355' in out, err[-200:] if codigo else "")
    con = sqlite3.connect(db)                  # parches: el mismo mundo que la demo, sobre el inventario que acaba de cargar el pipeline
    parches.build(con, hoy_local(), dias=parches.DIAS_PARCHES)
    con.close()
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(RAIZ), str(RAIZ / "tests" / "shims")]),"FAKE_PYODBC_DB": str(db), "MODO_DEMO": "false", "SQL_CLAVE": "x", "STATIC_DIR": str(RAIZ / "static"),
           "LOG_LEVEL": "WARNING", "PIPELINE_SALIDA": str(salida), "VERSION_TTL": "0", "TZ": "America/Santo_Domingo"}
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app_factory", "--factory", "--port", str(PORT), "--log-level", "warning"], cwd=str(RAIZ), env=env)
    try:
        for _ in range(80):
            try:
                urllib.request.urlopen(BASE + "/healthz", timeout=1)
                break
            except Exception:
                time.sleep(0.25)
        launch = {"args": ["--no-sandbox"]}
        if os.environ.get("CHROMIUM_PATH"):
            launch["executable_path"] = os.environ["CHROMIUM_PATH"]
        with sync_playwright() as p:
            b = p.chromium.launch(**launch)
            pg = b.new_page(viewport={"width": 1440, "height": 900})
            pg.on("console", lambda m: errs.append(m.text) if m.type in ("error", "warning") else None)
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(BASE + "/")
            pg.wait_for_selector("#chip-epdr:not([hidden])", timeout=10000)
            pg.wait_for_timeout(600)
            print("PANTALLA (datos que llegaron desde el pipeline)")
            check("compliance 81,98 %", pg.inner_text("#kpi-compliance").replace(",", ".").startswith("81.98"), pg.inner_text("#kpi-compliance"))
            check("328 de 344 con EPDR (conteo real)", "328 de 344" in pg.inner_text("#kpi-proteccion-detalle"))
            check("semaforo verde y sin avisos", "ok" in pg.get_attribute("#punto-estado", "class") and pg.inner_text("#aviso-calidad").strip() == "" and pg.inner_text("#aviso-panorama").strip() == "")
            check("41 snapshots en el selector de fecha", "41 snapshots" in pg.inner_text("#info-historico"), pg.inner_text("#info-historico"))
            pg.click("#chip-epdr")
            pg.wait_for_selector(".modal .vt-row")
            check("modal 'sin EPDR': 16 equipos, todos con ✗", "16 de 16" in pg.inner_text(".modal .contador") and all("✗" in t for t in pg.locator(".modal .vt-row").all_inner_texts()))
            pg.keyboard.press("Escape")
            pg.select_option("#selector-fecha", index=20)
            pg.wait_for_selector("#aviso-fecha-pasada .aviso")
            pg.click("nav [data-vista=cola]")
            pg.wait_for_selector("#grid-cola .vt-row")
            n_cola = int(pg.inner_text("#grid-cola .contador").split(" de ")[0])
            pg.click("nav [data-vista=panorama]")
            incumplen = lambda: int(pg.inner_text("#kpi-incumplen").replace(".", ""))   # noqa: E731
            for _ in range(100):             # el Panorama termina de cargar cuando termina: se espera al numero (max 10 s), no 500 ms
                if incumplen() == n_cola:
                    break
                pg.wait_for_timeout(100)
            check("con fecha pasada la cola = equipos incumpliendo de ESE dia", n_cola == incumplen(), f"cola {n_cola}, panorama {incumplen()}")
            pg.click("[data-action=fecha-hoy]")
            pg.wait_for_timeout(500)
            pg.click("nav [data-vista=diferencias]")
            pg.wait_for_selector("#tabla-brechas table")
            check("'Con agente, sin AD' = 2 (equipos unicos)", "Con agente, sin AD\t2" in pg.inner_text("#tabla-brechas"))
            pg.click("nav [data-vista=higiene]")
            pg.wait_for_selector("#grid-higiene .vt-row")
            check("higiene: 9 objetos", pg.inner_text("#grid-higiene .contador").startswith("9 de 9"))

            print("CASO 27 (pestana Parches)")
            pg.click("nav [data-vista=parches]")
            pg.wait_for_selector("#parches-contenido section.tarjeta .kpi")
            pg.wait_for_selector("#parches-tend svg", timeout=8000)
            check("parches: una tarjeta por tipo con indicador y meta", pg.locator("#parches-contenido section.tarjeta").count() == 3 and
                  "Meta 95%" in pg.inner_text("#parches-contenido"), pg.inner_text("#parches-contenido")[:120])
            check("parches: legacy = 1", pg.inner_text("#parches-contenido [data-action=parches-legacy]").strip() == "1")
            pg.click("#parches-contenido section.tarjeta button.kpi[data-action=parches-drill]")
            pg.wait_for_selector(".modal .vt-row")
            check("parches: drill abre equipos con indicador", pg.locator(".modal .vt-row").count() > 0)
            pg.keyboard.press("Escape")
            pg.click("#parches-contenido [data-action=parches-legacy]")
            pg.wait_for_selector(".modal .vt-row")
            check("parches: lista legacy con 1 equipo", pg.locator(".modal .vt-row").count() == 1)
            pg.keyboard.press("Escape")

            print("PESTANA RIESGO")
            check("el punto de estado de la cabecera no hereda estilos de Riesgo",
                  pg.eval_on_selector("#punto-estado", "e => getComputedStyle(e).marginRight") == "0px")
            pg.click("nav [data-vista=riesgo]")
            pg.wait_for_selector(".riesgo-barras button")
            api = pg.request.get(BASE + "/api/riesgo").json()
            barras = pg.locator(".riesgo-barras button")
            check("riesgo: una barra por problema", barras.count() == len(api["problemas"]), f"{barras.count()}")
            check("riesgo: el total es la suma de los casos",
                  pg.text_content(".riesgo-dona .cifra").replace(".", "").replace(",", "") == str(sum(x["casos"] for x in api["problemas"])))
            check("riesgo: dona con un arco por gravedad",
                  pg.locator(".riesgo-dona circle").count() == len({x["gravedad"] for x in api["problemas"]}))
            barras.first.click()
            pg.wait_for_selector(".modal .vt-row")
            check("riesgo: la barra abre sus casos", str(api["problemas"][0]["casos"]) in pg.inner_text(".modal .contador"))
            pg.keyboard.press("Escape")
            check("riesgo: el menu va dentro de la cabecera", pg.locator("header.barra-superior nav [data-vista]").count() == 11)

            def cabecera():                      # [alto de la cabecera, el menu cabe sin desplazarse, borde derecho del boton de recargar]
                return pg.eval_on_selector("header.barra-superior", """h => { const n = h.querySelector('nav');
                    return [h.getBoundingClientRect().height, n.scrollWidth <= n.clientWidth + 1, document.querySelector('#btn-refrescar').getBoundingClientRect().right]; }""")
            pg.set_viewport_size({"width": 1920, "height": 900})
            pg.eval_on_selector("#sesion", "e => { e.hidden = false; e.querySelector('#sesion-usuario').textContent = 'jose.ramos@elcatador.local'; }")
            ancho = cabecera()
            check("riesgo: a 1920 el menu va en una sola fila con la sesion visible",
                  ancho[0] <= 72 and ancho[1] and ancho[2] <= 1920, str(ancho))
            pg.eval_on_selector("#sesion", "e => { e.hidden = true; }")
            pg.set_viewport_size({"width": 1440, "height": 900})
            check("riesgo: a 1440 el menu baja a su fila y no se corta", cabecera()[0] > 72 and cabecera()[1], str(cabecera()))

            def imprime():                       # lo que marcaria el navegador al imprimir
                pg.eval_on_selector("body", "b => window.dispatchEvent(new Event('beforeprint'))")
                marcado = pg.eval_on_selector("body", "b => b.classList.contains('imprime-riesgo')")
                pg.eval_on_selector("body", "b => window.dispatchEvent(new Event('afterprint'))")
                return marcado
            check("riesgo: imprimir desde Hoy no deja la hoja en blanco", imprime() is False)
            with pg.expect_download() as bajada:
                pg.click("[data-action=riesgo-csv]")
            check("riesgo: baja el CSV de problemas", bajada.value.suggested_filename.startswith("riesgo_"), bajada.value.suggested_filename)

            # seguimiento: el guardado real lo prueban los tests de API; aqui, que la pantalla pida lo que debe
            check("riesgo: sin Admin no hay boton Anotar", pg.locator("[data-action=riesgo-anotar]").count() == 0)
            enviados = []
            def guardar(route):
                enviados.append(route.request.post_data_json)
                route.fulfill(status=201, content_type="application/json", body='{"id": 1}')
            pg.route("**/api/riesgo/seguimiento", guardar)
            pg.evaluate("() => { App.Gestion.yo = { habilitada: true, admin: true }; App.Views.riesgo.activate(true); }")
            pg.wait_for_selector(".riesgo-barras [data-action=riesgo-anotar]")
            pg.locator(".riesgo-barras [data-action=riesgo-anotar]").first.click()
            pg.fill("#seguimiento-form [name=responsable]", "Carlos")
            pg.select_option("#seguimiento-form [name=estado]", "En curso")
            pg.click("#seguimiento-form [type=submit]")
            pg.wait_for_selector("#seguimiento-form", state="detached")
            check("riesgo: anotar un problema envia responsable y estado",
                  bool(enviados) and enviados[-1]["responsable"] == "Carlos" and enviados[-1]["estado"] == "En curso"
                  and enviados[-1]["caso"] == "" and "fecha" not in enviados[-1], str(enviados))
            pg.locator(".riesgo-barra-problema").first.click()
            pg.locator(".modal .vt-row [data-action=riesgo-anotar]").first.click()
            pg.wait_for_selector("#seguimiento-form")
            pg.click("#seguimiento-form [type=submit]")
            pg.wait_for_selector(".modal .vt-row")
            check("riesgo: anotar un caso envia su nombre y vuelve a la lista", len(enviados) == 2 and enviados[-1]["caso"] != "", str(enviados[-1:]))
            pg.keyboard.press("Escape")
            pg.unroute("**/api/riesgo/seguimiento")
            pg.evaluate("() => { App.Gestion.yo = { habilitada: false, admin: false }; App.Views.riesgo.activate(true); }")
            pg.wait_for_selector("[data-action=riesgo-anotar]", state="detached")

            pg.click("[data-action=riesgo-vista][data-v=trimestre]")
            check("riesgo: la vista Trimestre oculta la de Hoy", pg.is_hidden("#riesgo-panel") and pg.is_visible("#riesgo-resumen"))
            check("riesgo: imprimir desde Trimestre si marca el resumen", imprime() is True)
            pg.wait_for_selector("#riesgo-resumen .riesgo-avance")
            t = pg.request.get(BASE + "/api/riesgo/trimestre").json()
            comparables = [i for i in t["indicadores"] if i["desde"] < i["hasta"]]
            check("riesgo: flecha roja si bajo, verde si subio",
                  (pg.locator("#riesgo-resumen .riesgo-baja").count(), pg.locator("#riesgo-resumen .riesgo-sube").count()) ==
                  (sum(i["fin"] < i["inicio"] for i in comparables), sum(i["fin"] > i["inicio"] for i in comparables))
                  and any(i["fin"] != i["inicio"] for i in comparables))
            check("riesgo: el reporte ejecutivo no se ve en pantalla", pg.is_hidden("#riesgo-reporte"))
            pg.emulate_media(media="print")
            pg.eval_on_selector("body", "b => b.classList.add('imprime-riesgo')")
            hoja = pg.eval_on_selector("#riesgo-reporte", "e => [getComputedStyle(e).display, e.scrollHeight <= e.clientHeight + 1, e.innerText]")
            check("riesgo: al imprimir solo sale el reporte, en una hoja y sin desbordar",
                  hoja[0] == "block" and hoja[1] and pg.is_hidden("#riesgo-resumen") and pg.is_hidden("header.barra-superior"), str(hoja[:2]))
            check("riesgo: el reporte trae titular, indicadores, lo urgente y el movimiento",
                  all(x in hoja[2] for x in ("Reporte de riesgo", "Cumplimiento contra la meta", "Lo que pide acción primero", "Movimiento del trimestre", "Riesgos aceptados")))
            pdf = pg.pdf(prefer_css_page_size=True, print_background=True)
            check("riesgo: el PDF del reporte es de una sola hoja", len(re.findall(rb"/Type\s*/Page[^s]", pdf)) == 1)
            pg.eval_on_selector("body", "b => b.classList.remove('imprime-riesgo')")
            pg.emulate_media(media="screen")

            def empresa(valor, espera):          # la API guarda respuestas por URL: se espera al resultado en pantalla, no a la red
                pg.select_option("#riesgo-empresa", valor)
                pg.wait_for_selector(espera, state="attached")
            empresa("bona", "#riesgo-resumen .vacio")     # la demo no trae nada de Bona: es "sin datos", nunca "cero"
            check("riesgo: una empresa sin datos dice sin datos y no cero",
                  pg.inner_text("#riesgo-resumen").strip() == "Sin datos" and "Sin datos de Bona" in pg.eval_on_selector("#riesgo-reporte", "e => e.textContent"))
            empresa("", "#riesgo-resumen .riesgo-avance")
            pg.evaluate("window.App.Api.invalidate()")
            pg.route("**/api/riesgo/trimestre*", lambda r: r.fulfill(json=t))    # con datos, el reporte lleva el nombre de la empresa
            empresa("bona", "#riesgo-reporte:has-text('de Bona')")
            pg.unroute("**/api/riesgo/trimestre*")
            texto = pg.eval_on_selector("#riesgo-reporte", "e => e.textContent")
            check("riesgo: el reporte de Bona lleva su nombre", "Reporte de riesgo de Bona" in texto and "Bona · Infraestructura TI" in texto)
            pg.evaluate("window.App.Api.invalidate()")
            empresa("", "#riesgo-reporte:has-text('Cumplimiento')")
            pg.evaluate("window.App.Api.invalidate()")       # si falla la carga, el papel no puede llevar la empresa anterior
            pg.route("**/api/riesgo/trimestre*", lambda r: r.fulfill(body="no es json", content_type="application/json"))   # sin 500: ensuciaria la consola
            empresa("bona", "#riesgo-resumen .error-panel")
            texto = pg.eval_on_selector("#riesgo-reporte", "e => e.textContent")
            check("riesgo: si la carga falla no se imprime el reporte anterior", "Cumplimiento" not in texto and "el resumen no se cargó" in texto, texto[:120])
            pg.unroute("**/api/riesgo/trimestre*")
            empresa("", "#riesgo-reporte:has-text('Cumplimiento')")
            pg.evaluate("window.App.Api.invalidate()")
            pg.route("**/api/riesgo?empresa=bona", lambda r: r.fulfill(json=api))   # sin datos el CSV queda apagado: se finge con datos
            empresa("bona", "#riesgo-reporte:has-text('Sin datos de Bona')")
            pg.click("[data-action=riesgo-vista][data-v=hoy]")
            with pg.expect_download() as bajada:
                pg.click("[data-action=riesgo-csv]")
            check("riesgo: el CSV dice de que empresa es", bajada.value.suggested_filename.startswith("riesgo_bona_"), bajada.value.suggested_filename)
            pg.unroute("**/api/riesgo?empresa=bona")
            pg.click("[data-action=riesgo-vista][data-v=trimestre]")
            pg.evaluate("window.App.Api.invalidate()")
            empresa("", "#riesgo-reporte:has-text('Cumplimiento')")
            pg.click("[data-action=riesgo-vista][data-v=hoy]")

            def finge(cambios):                  # respuestas que el mundo falso no puede producir
                pg.route("**/api/riesgo", lambda r: r.fulfill(json={**api, **cambios}))
                pg.click("#btn-refrescar")
                pg.wait_for_timeout(800)
                pg.unroute("**/api/riesgo")

            finge({"serie": [{"fecha": "2026-01-01", "casos": 10}, {"fecha": "2026-01-02", "casos": 7}]})
            check("riesgo: una bajada avisa de que incluye los salidos del alcance",
                  "salieron del alcance" in pg.inner_text("#riesgo-panel"), pg.inner_text("#riesgo-panel")[:120])
            finge({"fuentes": {"equipos": None, "parches": None, "mfa": None}, "problemas": [], "serie": [], "equipos_distintos": 0})
            check("riesgo: sin ninguna fuente no muestra un 0",
                  pg.inner_text(".riesgo-total").strip() == "\u2014" and "Sin problemas" not in pg.inner_text("#riesgo-panel")
                  and "0 equipos" not in pg.inner_text("#riesgo-fuentes"), pg.inner_text("#riesgo-panel")[:120])
            pg.click("#btn-refrescar")
            pg.wait_for_selector(".riesgo-barras button")

            print("FALLO DEL PIPELINE (EPDR caido) -> la base NO cambia y la pantalla lo dice")
            fuentes.fallos["epdr"] = [503] * 40
            codigo, _, _ = correr_pipeline(fuentes.env(), salida, "--modo", "completo", db=db)
            check("la guardia aborta (codigo 3)", codigo == 3)
            pg.click("#btn-refrescar")
            pg.wait_for_selector("#aviso-panorama .aviso.alerta", timeout=8000)      # (la CSP estricta prohibe eval: nada de wait_for_function con texto)
            check("banner rojo con el motivo", "WatchGuard EPDR" in pg.inner_text("#aviso-panorama") and "alerta" in pg.get_attribute("#punto-estado", "class"), pg.inner_text("#aviso-panorama")[:120])
            pg.click("nav [data-vista=panorama]")
            pg.wait_for_timeout(400)
            check("los numeros siguen siendo los del snapshot bueno", pg.inner_text("#kpi-compliance").replace(",", ".").startswith("81.98"))
            pg.screenshot(path=str(tmp / "final.png"), full_page=True)
            b.close()
        bad = [e for e in errs if "favicon" not in e]
        check("sin errores ni avisos en la consola del navegador", not bad, "; ".join(bad)[:200])
    finally:
        srv.terminate()
        srv.wait(5)
        fuentes.detener()
    print("\nRESULTADO:", "TODO OK" if not fails else f"{len(fails)} FALLOS: {fails}", f"(captura: {tmp / 'final.png'})")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
