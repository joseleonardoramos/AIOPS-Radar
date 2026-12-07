#!/usr/bin/env python3
"""Empaqueta el frontend en ../static/ (index.html + assets/app.<hash>.css|js). `--check` falla si static/ no corresponde al fuente."""
import hashlib
import pathlib
import shutil
import subprocess
import sys

root = pathlib.Path(__file__).resolve().parent
out, src = root.parent / "static", root / "src"


def build() -> dict:
    js = "\n".join(f.read_text(encoding="utf-8") for f in sorted((src / "js").glob("*.js")))
    assert "</script" not in js.lower(), "el JS no puede contener </script>"
    css = (src / "css" / "app.css").read_text(encoding="utf-8")
    h_js, h_css = hashlib.sha256(js.encode()).hexdigest()[:10], hashlib.sha256(css.encode()).hexdigest()[:10]
    html = (src / "index.template.html").read_text(encoding="utf-8").replace("{{CSS_HREF}}", f"/assets/app.{h_css}.css").replace("{{JS_SRC}}", f"/assets/app.{h_js}.js")
    return {f"assets/app.{h_css}.css": css, f"assets/app.{h_js}.js": js, "index.html": html}


def fuentes() -> dict:
    """Tipografia IBM Plex autoalojada (la CSP no permite CDN): se copia tal cual a static/assets/fonts/."""
    return {f"assets/fonts/{f.name}": f.read_bytes() for f in sorted((src / "fonts").glob("*.woff2"))}


def main() -> int:
    files, bins = build(), fuentes()
    if "--check" in sys.argv:
        ok = out.is_dir() and {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()} == set(files) | set(bins) \
            and all((out / k).read_text(encoding="utf-8") == v for k, v in files.items()) and all((out / k).read_bytes() == v for k, v in bins.items())
        print("static/ esta al dia" if ok else "static/ NO corresponde al codigo fuente: ejecuta  python frontend/build.py")
        return 0 if ok else 1
    shutil.rmtree(out, ignore_errors=True)
    (out / "assets" / "fonts").mkdir(parents=True, exist_ok=True)   # en Windows un servidor abierto puede impedir borrar las fuentes
    for name, content in files.items():
        (out / name).write_text(content, encoding="utf-8", newline="\n")
    for name, content in bins.items():
        (out / name).write_bytes(content)
    try:
        subprocess.run(["node", "--check", str(out / next(k for k in files if k.endswith(".js")))], check=True, capture_output=True)
        print("node --check OK")
    except FileNotFoundError:
        pass
    print("OK ->", out, list(files), f"{sum(len(v) for v in files.values()) // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
