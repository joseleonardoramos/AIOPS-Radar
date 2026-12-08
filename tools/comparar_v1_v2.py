#!/usr/bin/env python3
"""Compara, numero por numero, el dashboard v1 con el nuevo sobre la MISMA base de datos.

  python tools/comparar_v1_v2.py --v1 http://localhost:8080 --v2 http://localhost:8081
Diferencias esperadas (no son errores): el nuevo oculta de "por tipo / por OU" las filas con 0 equipos en alcance y trae campos extra.
Codigo de salida: 0 sin diferencias reales · 1 hay diferencias.
"""
import argparse
import base64
import json
import os
import sys
import urllib.request

PUERTO = os.environ.get("PUERTO", "8081")   # sin --url: PUERTO del entorno o 8081 (make pasa --url con el del .env)


def get(base, path, auth=None):
    req = urllib.request.Request(base.rstrip("/") + path)
    if auth:
        req.add_header("Authorization", "Basic " + base64.b64encode(auth.encode()).decode())
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def num(x):
    return None if x is None else round(float(x), 2)


def corte(campo):
    return lambda d: {r[campo]: tuple(num(r.get(f)) for f in ("en_alcance", "cumplen", "incumplen", "compliance_pct")) for r in d if (r.get("en_alcance") or 0) > 0}


COMPARACIONES = [
    ("KPI", "/api/kpi", lambda d: {k: num(d.get(k)) for k in ("equipos_en_alcance", "cumplen", "incumplen", "compliance_pct", "proteccion_pct", "parches_pct",
                                                              "no_gobernados", "fuera_de_alcance", "total_inventario", "meta_pct", "brecha_a_meta")}),
    ("Por tipo", "/api/por-tipo", corte("tipo_equipo")), ("Por OU", "/api/por-ou", corte("ou_raiz")),
    ("Motivos", "/api/motivos", lambda d: {r["motivo_incumplimiento"]: (num(r["severidad"]), num(r["equipos"])) for r in d}),
    ("Antiguedad", "/api/antiguedad", lambda d: {r["rango_antiguedad"]: r["equipos"] for r in d}),
    ("Cola (equipo -> prioridad, dias, motivo)", "/api/cola?limite=5000", lambda d: {r["host"]: (r.get("prioridad"), r.get("dias_incumpliendo"), r.get("motivo_incumplimiento")) for r in d}),
    ("Diferencias (resumen)", "/api/diferencias", lambda d: {k: d["resumen"].get(k) for k in ("total_hosts_unicos", "en_ad", "en_patch_manager", "en_epdr", "en_las_tres",
                                                                                                "ad_sin_patch", "ad_sin_epdr", "patch_sin_ad", "epdr_sin_ad", "patch_sin_agente_real")}),
    ("Combinaciones de presencia", "/api/diferencias", lambda d: {c["combinacion"]: c["equipos"] for c in d["combinaciones"]}),
    ("No gobernados", "/api/no-gobernados", lambda d: sorted(r["host"] for r in d)),
    ("Higiene (equipos)", "/api/higiene?limite=2000", lambda d: sorted(r["host"] for r in d)),
]


def diff(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return [f"{k}: v1={a.get(k)!r}  v2={b.get(k)!r}" for k in sorted(set(a) | set(b), key=str) if a.get(k) != b.get(k)]
    if a != b:
        sa, sb = set(map(str, a)), set(map(str, b))
        return [f"solo en v1: {sorted(sa - sb)[:10]}", f"solo en v2: {sorted(sb - sa)[:10]}"]
    return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--v1", default="http://localhost:8080")
    ap.add_argument("--v2", default=f"http://localhost:{PUERTO}")
    ap.add_argument("--auth1")
    ap.add_argument("--auth2")
    a = ap.parse_args()
    malos = 0
    for nombre, ruta, reducir in COMPARACIONES:
        try:
            r1, r2 = reducir(get(a.v1, ruta, a.auth1)), reducir(get(a.v2, ruta, a.auth2))
        except Exception as e:  # noqa: BLE001
            print(f"  ?  {nombre}: no respondio ({e})")
            malos += 1
            continue
        d = diff(r1, r2)
        print(f"  {'≠' if d else '='}  {nombre}")
        for line in d[:12]:
            print("       ", line)
        malos += bool(d)
    print("\nRESULTADO:", "v1 y v2 coinciden en todo" if not malos else f"{malos} diferencias para revisar")
    return 1 if malos else 0


if __name__ == "__main__":
    sys.exit(main())
