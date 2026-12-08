#!/usr/bin/env python3
"""Verifica que la base cumple el contrato del dashboard y que las cifras cuadran. NO modifica nada.

  python tools/verificar_bd.py --url http://localhost:8081      contra un dashboard en marcha
  python -m tools.verificar_bd --directo                         directo contra SQL (usa las variables SQL_* del entorno)
  docker exec aiops-radar-dashboard python -m tools.verificar_bd --directo
Codigo de salida: 0 todo bien · 1 hay algo que corregir · 2 no se pudo verificar.
"""
import argparse
import base64
import json
import os
import sys
import urllib.request

PUERTO = os.environ.get("PUERTO", "8081")   # sin --url: PUERTO del entorno o 8081 (make pasa --url con el del .env)


def _get(url, auth):
    req = urllib.request.Request(url)
    if auth:
        req.add_header("Authorization", "Basic " + base64.b64encode(auth.encode()).decode())
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def _directo():
    from app.config import load_settings
    from app.db import make_database
    from app.repo import Repo
    from app.service import Compliance
    s = load_settings()
    svc = Compliance(Repo(make_database(s), "" if s.modo_demo else s.sql_schema), s)
    return svc.salud(), svc.diagnostico()


def imprimir(salud, d):
    p = salud.get("pipeline") or {}
    print(f"Servidor: {salud.get('servidor_sql')} | ultimo snapshot: {salud.get('ultimo_snapshot')} | dias de historico: {salud.get('dias_historico')} | "
          f"frescura: {'OK' if salud.get('fresco') else 'DESACTUALIZADO'} | ultima corrida del pipeline: {p.get('estado', 'sin datos')}")
    print("\nVistas que la app necesita")
    for v in d["vistas"]:
        print(f"  {'✓' if v['ok'] else '✗'} {v['vista']}" + ("" if v["ok"] else f"   faltan: {', '.join(v['faltan'])}"))
    m = d.get("mfa")
    if m:
        print("\nVistas MFA (sql/08_mfa.sql)" + ("" if m["desplegado"] else ": no desplegadas"))
        for v in m["vistas"] if m["desplegado"] else []:
            print(f"  {'✓' if v['ok'] else '✗'} {v['vista']}" + ("" if v["ok"] else f"   faltan: {', '.join(v['faltan'])}"))
    if d.get("consistencia"):
        c = d["consistencia"]
        print(f"\nConsistencia al {c['fecha']}: {sum(x['ok'] for x in c['checks'])}/{len(c['checks'])} comprobaciones")
        for x in c["checks"]:
            if not x["ok"]:
                print(f"  ✗ {x['nombre']}: esperado {x['esperado']}, obtenido {x['obtenido']}")
    if d.get("antiguedad"):
        a = d["antiguedad"]
        print(f"\nAntiguedad (app vs vw_compliance_antiguedad): {'✓ identica' if a['ok'] else '✗ difiere'} ({a['equipos_app']} vs {a['equipos_vista']} equipos)")
        if not a["ok"]:
            print("  equipos distintos:", ", ".join(a["diferencias"]))
    print("\nRESULTADO:", "TODO OK" if d["ok"] else "HAY QUE CORREGIR LO MARCADO CON ✗")
    return 0 if d["ok"] else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default=f"http://localhost:{PUERTO}")
    ap.add_argument("--auth", help="usuario:clave si el dashboard tiene AUTH_BASIC")
    ap.add_argument("--directo", action="store_true")
    a = ap.parse_args()
    try:
        if a.directo:
            return imprimir(*_directo())
        base = a.url.rstrip("/")
        return imprimir(_get(base + "/api/salud", a.auth), _get(base + "/api/diagnostico", a.auth))
    except Exception as exc:  # noqa: BLE001
        print("No se pudo completar la verificacion:", exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
