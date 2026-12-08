#!/usr/bin/env python3
"""Genera docs/API.md desde el esquema OpenAPI de la app (asi el contrato nunca se desactualiza)."""
import os
import pathlib

os.environ.setdefault("MODO_DEMO", "true")
os.environ.setdefault("STATIC_DIR", "/nonexistent")
os.environ.setdefault("LOG_LEVEL", "ERROR")
from app.main import create_app  # noqa: E402


def generar() -> str:
    spec = create_app().openapi()
    L = ["# Contrato de la API", "", "> Generado con `python tools/gen_api_doc.py`. Documentacion interactiva en `/docs`.", "",
         "Todos los endpoints son **GET** y de solo lectura, salvo los **POST** de `/api/gestion/*` (excepciones, solo Admin). Los que llevan `fecha` aceptan `YYYY-MM-DD` (sin ella, el ultimo snapshot). Fecha sin snapshot: **404**; "
         "mal escrita: **422**; fallo de SQL Server: **503** (mensaje sin datos sensibles).", "", "| Endpoint | Para que sirve | Parametros |", "|---|---|---|"]
    for path, ops in spec["paths"].items():
        for metodo, op in ops.items():
            params = ", ".join("`" + p["name"] + "`" + ("*" if p.get("required") else "") for p in op.get("parameters", [])) or "—"
            verbo = "" if metodo == "get" else metodo.upper() + " "
            L.append(f"| `{verbo}{path}` | {op.get('summary', '')} | {params} |")
    L += ["", "`*` = obligatorio.", ""]
    return "\n".join(L)


if __name__ == "__main__":
    out = pathlib.Path(__file__).resolve().parent.parent / "docs" / "API.md"
    out.write_text(generar(), encoding="utf-8", newline="\n")
    print("OK", out)
