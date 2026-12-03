#!/usr/bin/env python3
"""
Snapshot diario de cumplimiento MFA por tenant (Entra ID -> SQL Server).

  python mfa_main.py                       carga todos los tenants de MFA_TENANTS
  python mfa_main.py --tenant bona         solo uno
  python mfa_main.py --modo diagnostico    extrae y escribe CSV en ./salida, NO toca la base
  python mfa_main.py --forzar              publica aunque la guardia lo impida

Codigos de salida: 0 todo cargado · 2 algun tenant fallo (los demas si se cargaron) · 3 ninguno cargado.
Cada tenant se carga en su propia transaccion: si Bona falla, El Catador se publica igual y Bona conserva su ultimo snapshot bueno.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mfa_sql  # noqa: E402
from fuente_entra_mfa import Graph, GraphError, consolidar  # noqa: E402

log = logging.getLogger("mfa")


def _env(nombre: str, obligatorio: bool = True, defecto: str = "") -> str:
    ruta = os.environ.get(f"{nombre}_FILE")
    if ruta:
        return Path(ruta).read_text(encoding="utf-8").strip()
    v = os.environ.get(nombre, defecto)
    if obligatorio and not v:
        raise SystemExit(f"Falta la variable {nombre} en el .env")
    return v


def tenants_configurados() -> list[dict]:
    claves = [t.strip().lower() for t in _env("MFA_TENANTS").split(",") if t.strip()]
    out = []
    for k in claves:
        p = f"MFA_{k.upper()}_"
        out.append({"clave": k, "nombre": _env(p + "NOMBRE", False, k.capitalize()),
                    "tenant_id": _env(p + "TENANT_ID"), "client_id": _env(p + "CLIENT_ID"),
                    "secret": _env(p + "CLIENT_SECRET")})
    return out


def guardia(m: dict, previo: int | None, umbral_pct: float, max_sin_registro_pct: float) -> str | None:
    """Devuelve el motivo para NO publicar, o None si se puede."""
    if m["usuarios"] == 0 or m["en_alcance"] == 0:
        return "Graph devolvio 0 usuarios en alcance"
    if m["registros"] == 0:
        return "El informe de registro de metodos vino vacio (todos saldrian sin MFA)"
    pct_sin = 100.0 * m["sin_datos_registro"] / m["en_alcance"]
    if pct_sin > max_sin_registro_pct:
        return f"{pct_sin:.0f}% de los usuarios en alcance no aparece en el informe de registro (limite {max_sin_registro_pct:.0f}%)"
    if previo and m["en_alcance"] < previo * (1 - umbral_pct / 100):
        return f"Usuarios en alcance cayeron de {previo} a {m['en_alcance']} (mas de {umbral_pct:.0f}%)"
    return None


def main(argv=None, conectar=None, graph_factory=Graph) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modo", choices=["completo", "diagnostico"], default="completo")
    ap.add_argument("--tenant")
    ap.add_argument("--forzar", action="store_true")
    a = ap.parse_args(argv)
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    fecha = mfa_sql.hoy(os.environ.get("TZ", "America/Santo_Domingo"))
    salida = Path(os.environ.get("MFA_SALIDA", "salida")); salida.mkdir(parents=True, exist_ok=True)
    umbral = float(os.environ.get("UMBRAL_CAIDA_PCT", "30"))
    max_sin = float(os.environ.get("MFA_MAX_SIN_REGISTRO_PCT", "20"))
    tenants = tenants_configurados()
    if a.tenant:
        tenants = [t for t in tenants if t["clave"] == a.tenant.lower()]
        if not tenants:
            raise SystemExit(f"--tenant {a.tenant} no esta en MFA_TENANTS")

    conn = None if a.modo == "diagnostico" else (conectar or mfa_sql.conectar)()
    resultado = {"fecha": fecha, "modo": a.modo, "tenants": {}}
    ok = 0
    for t in tenants:
        r = resultado["tenants"][t["clave"]] = {"nombre": t["nombre"]}
        try:
            g = graph_factory(t["tenant_id"], t["client_id"], t["secret"])
            filas, m = consolidar(g.usuarios(), g.registro_mfa())
            r.update(m)
            cumplen = sum(1 for f in filas if f["habilitado"] and f["tipo_usuario"] == "Member" and f["mfa_capaz"])
            r["cumplen"] = cumplen
            r["compliance_pct"] = round(100.0 * cumplen / m["en_alcance"], 2) if m["en_alcance"] else None
            with open(salida / f"mfa_{t['clave']}_{fecha.replace('-', '')}.csv", "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()) if filas else ["user_id"]); w.writeheader(); w.writerows(filas)
            if conn is None:
                r["estado"] = "DIAGNOSTICO"; ok += 1
                continue
            motivo = guardia(m, mfa_sql.ultimo_en_alcance(conn, t["clave"], fecha), umbral, max_sin)
            if motivo and not a.forzar:
                r.update(estado="ABORTADO", motivo=motivo)
                log.error("[%s] NO se publica: %s (usa --forzar si es correcto)", t["nombre"], motivo)
                continue
            r["filas_cargadas"] = mfa_sql.cargar(conn, t["clave"], t["nombre"], fecha, filas)
            r["estado"] = "OK"; ok += 1
            log.info("[%s] %s/%s usuarios en alcance con MFA (%s%%)", t["nombre"], cumplen, m["en_alcance"], r["compliance_pct"])
        except GraphError as e:
            r.update(estado="ERROR", motivo=str(e)); log.error("[%s] %s", t["nombre"], e)
        except Exception as e:  # noqa: BLE001
            r.update(estado="ERROR", motivo=f"{type(e).__name__}: {str(e)[:300]}"); log.exception("[%s] fallo", t["nombre"])
    if conn is not None:
        conn.close()
    (salida / "ultima_corrida_mfa.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(resultado, ensure_ascii=False))
    return 0 if ok == len(tenants) else (2 if ok else 3)


if __name__ == "__main__":
    sys.exit(main())
