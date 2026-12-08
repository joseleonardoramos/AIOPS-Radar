#!/usr/bin/env python3
"""Mide la API: latencia por endpoint (p50/p95), tamaño de respuesta y rendimiento con usuarios simultaneos.
  python tools/benchmark.py --url http://localhost:8081 [--n 30] [--usuarios 20] [--json salida.json]"""
import argparse
import base64
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request

PUERTO = os.environ.get("PUERTO", "8081")   # sin --url: PUERTO del entorno o 8081 (make pasa --url con el del .env)

PANORAMA = ["/api/salud", "/api/fechas?limite=400", "/api/overview", "/api/tendencia-rango?granularidad=dia"]
ENDPOINTS = ["/api/salud", "/api/overview", "/api/kpi", "/api/cola?limite=5000", "/api/equipos?filtro=sin_epdr", "/api/diferencias", "/api/higiene",
             "/api/tendencia-rango?granularidad=semana", "/api/reincidentes"]


def fetch(base, path, auth=None, gzip=True, etag=None):
    req = urllib.request.Request(base + path)
    if gzip:
        req.add_header("Accept-Encoding", "gzip")
    if auth:
        req.add_header("Authorization", "Basic " + base64.b64encode(auth.encode()).decode())
    if etag:
        req.add_header("If-None-Match", etag)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
            return (time.perf_counter() - t0) * 1000, len(body), r.status, r.headers.get("ETag")
    except urllib.error.HTTPError as e:
        return (time.perf_counter() - t0) * 1000, 0, e.code, e.headers.get("ETag")


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=f"http://localhost:{PUERTO}")
    ap.add_argument("--auth")
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--usuarios", type=int, default=20)
    ap.add_argument("--json")
    a = ap.parse_args()
    base, res = a.url.rstrip("/"), {"endpoints": {}}
    print(f"{'endpoint':46} {'p50 ms':>8} {'p95 ms':>8} {'KB':>8} {'304 ms':>8}")
    for path in ENDPOINTS:
        fetch(base, path, a.auth)
        t, size, etag = [], 0, None
        for _ in range(a.n):
            ms, size, _, etag = fetch(base, path, a.auth)
            t.append(ms)
        t304 = [fetch(base, path, a.auth, etag=etag)[0] for _ in range(a.n)] if etag else []
        res["endpoints"][path] = {"p50": pct(t, 50), "p95": pct(t, 95), "kb": size / 1024, "p50_304": pct(t304, 50) if t304 else None}
        print(f"{path:46} {pct(t, 50):8.1f} {pct(t, 95):8.1f} {size / 1024:8.1f} {pct(t304, 50) if t304 else float('nan'):8.1f}")
    lat, errs, lock = [], [0], threading.Lock()

    def usuario():
        for p in PANORAMA:
            try:
                ms, _, st, _ = fetch(base, p, a.auth)
                with lock:
                    lat.append(ms)
                    errs[0] += st >= 400
            except Exception:  # noqa: BLE001
                with lock:
                    errs[0] += 1
    t0 = time.perf_counter()
    ths = [threading.Thread(target=usuario) for _ in range(a.usuarios)]
    [t.start() for t in ths]
    [t.join() for t in ths]
    dur = time.perf_counter() - t0
    res["carga"] = {"usuarios": a.usuarios, "peticiones": len(lat), "segundos": dur, "errores": errs[0], "p50": pct(lat, 50), "p95": pct(lat, 95)}
    print(f"\n{a.usuarios} usuarios abriendo el panorama a la vez: {len(lat)} peticiones en {dur:.2f}s p50={res['carga']['p50']:.0f} ms p95={res['carga']['p95']:.0f} ms errores={errs[0]}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1, ensure_ascii=False)
    return 1 if errs[0] else 0


if __name__ == "__main__":
    sys.exit(main())
