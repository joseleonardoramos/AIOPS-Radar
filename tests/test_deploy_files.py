"""Los archivos de despliegue son coherentes entre si y con el codigo (no se pudo construir la imagen aqui: esto es lo que SI se puede verificar)."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from app.config import load_settings
from helpers import RAIZ


def compose():
    return yaml.safe_load((RAIZ / "docker-compose.yml").read_text(encoding="utf-8"))


def env_ejemplo():
    out = {}
    for linea in (RAIZ / ".env.ejemplo").read_text(encoding="utf-8").splitlines():
        if linea.strip() and not linea.startswith("#") and "=" in linea:
            k, v = linea.split("=", 1)
            out[k.strip()] = v.strip().strip("'\"")
    return out


def test_dockerfile_tiene_los_tres_stages_y_el_dashboard_es_el_ultimo():
    d = (RAIZ / "Dockerfile").read_text(encoding="utf-8")
    assert re.findall(r"^FROM .* AS (\w+)", d, re.M) == ["base", "pipeline", "dashboard"]
    instr = {l.split()[0].upper() for l in d.splitlines() if l and not l.startswith((" ", "\t", "#"))}
    assert instr <= {"FROM", "ARG", "ENV", "RUN", "WORKDIR", "COPY", "USER", "EXPOSE", "HEALTHCHECK", "CMD", "ENTRYPOINT"}
    assert d.count("USER appuser") == 2 and "HEALTHCHECK" in d and "msodbcsql17" in d and "ACCEPT_EULA=Y" in d and ":latest" not in d


def test_el_contenedor_del_pipeline_mantiene_el_contrato_original():
    """`docker compose run --rm conciliacion --solo ad` y `docker run ... --modo json --silencioso` (n8n) siguen funcionando."""
    d = (RAIZ / "Dockerfile").read_text(encoding="utf-8")
    assert 'ENTRYPOINT ["python", "extractores/main.py"]' in d
    ayuda = subprocess.run([sys.executable, str(RAIZ / "extractores" / "main.py"), "--help"], capture_output=True, text=True, cwd=str(RAIZ)).stdout
    for flag in ("--modo", "--solo", "--listar-ous", "--silencioso", "--salida", "--forzar"):
        assert flag in ayuda


def test_la_imagen_de_produccion_no_lleva_demo_y_la_del_pipeline_no_lleva_el_dashboard():
    d = (RAIZ / "Dockerfile").read_text(encoding="utf-8")
    pipeline = d.split("AS pipeline")[1].split("AS dashboard")[0]
    assert "COPY app/" not in pipeline and "COPY extractores/" in pipeline
    assert 'rm -rf app/demo extractores' in d.split("AS dashboard")[1]


def test_compose_servicios_y_endurecimiento():
    c = compose()["services"]
    assert set(c) == {"conciliacion", "programador", "dashboard"}
    assert c["conciliacion"]["profiles"] == ["job"] and c["conciliacion"]["restart"] == "no" and c["conciliacion"]["build"]["target"] == "pipeline"
    assert c["programador"]["entrypoint"][-1] == "extractores/programador.py" and c["programador"]["restart"] == "unless-stopped"
    assert c["dashboard"]["build"]["target"] == "dashboard" and c["dashboard"]["image"] == "aiops-radar-dashboard:2.0"
    for s in ("programador", "dashboard"):
        assert c[s]["read_only"] is True and c[s]["cap_drop"] == ["ALL"] and "no-new-privileges:true" in c[s]["security_opt"]
    assert "./salida:/app/salida:ro" in c["dashboard"]["volumes"] and "./salida:/app/salida" in c["conciliacion"]["volumes"]


def test_el_dashboard_no_recibe_ningun_secreto_de_las_fuentes():
    d = compose()["services"]["dashboard"]
    assert "env_file" not in d
    claves = set(d["environment"])
    assert not {k for k in claves if k.startswith(("ADM_", "PMP_", "EPDR_"))}
    assert d["environment"]["SQL_USUARIO"].startswith("${DASH_SQL_USUARIO") and d["environment"]["SQL_CLAVE"].startswith("${DASH_SQL_CLAVE")


def test_el_pipeline_y_el_programador_usan_la_misma_imagen():
    c = compose()["services"]
    assert c["conciliacion"]["image"] == c["programador"]["image"] == "aiops-radar-pipeline:2.0"


def test_todas_las_variables_del_compose_estan_en_el_env_ejemplo():
    texto = (RAIZ / "docker-compose.yml").read_text(encoding="utf-8")
    usadas = set(re.findall(r"\$\{(\w+)[:}-]", texto))
    faltan = usadas - set(env_ejemplo())
    assert not faltan, faltan


def test_env_ejemplo_satisface_la_configuracion_del_pipeline_y_del_dashboard(monkeypatch):
    import config
    valores = {k: (v or "valor-de-prueba") for k, v in env_ejemplo().items()}
    for k, v in valores.items():
        monkeypatch.setenv(k, v)
    cfg = config.cargar()                                                         # lanza RuntimeError si falta una variable obligatoria
    assert cfg["umbrales"].umbral_caida_pct == 30.0 and cfg["umbrales"].ou_incluidas == ["DESKTOP COMPUTERS", "SERVERS", "LAPTOP COMPUTERS"]
    assert cfg["admanager"].base_url.startswith("https://") and valores["SQL_USUARIO"] == "svc_aiops_carga"
    s = load_settings({"SQL_USUARIO": valores["DASH_SQL_USUARIO"], "META_COMPLIANCE": valores["META_COMPLIANCE"], "AUTH_BASIC_USER": ""})
    assert s.sql_usuario == "svc_aiops_lectura" and s.meta_compliance == 98.0


def test_el_pipeline_y_el_dashboard_usan_usuarios_sql_distintos():
    e = env_ejemplo()
    assert e["SQL_USUARIO"] == "svc_aiops_carga" and e["DASH_SQL_USUARIO"] == "svc_aiops_lectura"


def test_n8n_solo_trae_el_reporte_y_es_json_valido():
    """P1-6: la programacion vive en el contenedor programador; n8n no ejecuta el pipeline (CLAUDE.md §4, principio 2)."""
    assert sorted(f.name for f in (RAIZ / "n8n").glob("*.json")) == ["workflow_3_reporte.json"]
    d = json.loads((RAIZ / "n8n" / "workflow_3_reporte.json").read_text(encoding="utf-8"))
    assert d["nodes"] and d["connections"]
    assert not [n["name"] for n in d["nodes"] if n["type"].endswith(("executeCommand", "ssh"))]   # no ejecuta el pipeline


def test_el_reporte_de_n8n_usa_las_mismas_vistas_que_el_dashboard():
    """P0-5: correo = dashboard. Nada de vw_kpi_* de v1 ni de la tabla base (svc_aiops_lectura no la ve)."""
    from app.repo import CONTRATO
    wf = json.loads((RAIZ / "n8n" / "workflow_3_reporte.json").read_text(encoding="utf-8"))
    sql = " ".join(n["parameters"].get("query", "") for n in wf["nodes"])
    vistas = set(re.findall(r"dbo\.(vw_\w+)", sql))
    assert {"vw_compliance_kpi", "vw_compliance_por_tipo", "vw_estado_pipeline"} <= vistas
    assert "inventario_conciliado" not in sql and not vistas & {"vw_kpi_cobertura", "vw_kpi_por_tipo"}
    sql03 = (RAIZ / "sql" / "03_usuarios.sql").read_text(encoding="utf-8")
    for v in vistas:   # o esta en el contrato del dashboard, o svc_aiops_lectura tiene SELECT
        assert v in CONTRATO or f"dbo.{v}" in sql03, v
    cron = next(n for n in wf["nodes"] if n["type"].endswith("scheduleTrigger"))
    assert cron["parameters"]["rule"]["interval"][0]["expression"] == "30 6 * * 1-5"   # tras la corrida de las 06:00
    alerta = next(n for n in wf["nodes"] if n["name"] == "Preparar alerta")["parameters"]["jsCode"]
    assert "/var/log/aiops.log" not in alerta and "programador" in alerta


def test_requirements_cubren_lo_que_importa_el_codigo():
    pipe = (RAIZ / "requirements-pipeline.txt").read_text()
    dash = (RAIZ / "requirements-dashboard.txt").read_text()
    for paquete in ("requests", "pyodbc", "tzdata"):
        assert paquete in pipe
    for paquete in ("fastapi", "uvicorn", "pydantic", "pyodbc", "tzdata"):
        assert paquete in dash
    for archivo in (RAIZ / "extractores").glob("*.py"):
        for m in re.finditer(r"^(?:import|from)\s+([a-zA-Z_]\w*)", archivo.read_text(encoding="utf-8"), re.M):
            assert m.group(1) not in {"fastapi", "uvicorn", "pydantic"}, f"{archivo.name} importa {m.group(1)}: la imagen del pipeline no lo trae"


def test_el_paquete_no_incluye_secretos():
    assert not (RAIZ / ".env").exists()
    patron = re.compile(r"(?i)(password|pwd|clave|authtoken|api_key)[ \t]*=[ \t]*['\"]?[A-Za-z0-9!@#$%^&*_-]{12,}")
    for p in RAIZ.rglob("*"):
        if p.is_file() and p.suffix in {".py", ".yml", ".sql", ".md", ".js", ".html", ".ejemplo", ".sh", ".ps1", ".json"} and "tests" not in p.parts and ".orig" not in p.parts:
            for m in patron.finditer(p.read_text(encoding="utf-8", errors="ignore")):
                texto = m.group(0)
                assert any(x in texto for x in ("CAMBIAR", "SQL_CLAVE", "ClaveDePrueba")) or "PWD={" in texto, (p, texto)


def test_los_docs_originales_se_conservan():
    assert (RAIZ / "docs" / "README_ORIGINAL_pipeline.md").stat().st_size > 10000
    for f in ("00_crear_bd", "01_tabla", "02_vistas", "03_usuarios", "04_verificar", "05_compliance"):
        assert (RAIZ / "sql" / f"{f}.sql").exists()


def test_ningun_servicio_apunta_el_servidor_sql_a_localhost_por_defecto():
    """Un extra_hosts con valor por defecto 127.0.0.1 anularia la resolucion DNS real y el contenedor se conectaria a si mismo."""
    comp = yaml.safe_load((RAIZ / "docker-compose.yml").read_text(encoding="utf-8"))
    texto = (RAIZ / "docker-compose.yml").read_text(encoding="utf-8")
    assert "SQL_IP" not in texto
    # (127.0.0.1 si es valido como valor por defecto de FORWARDED_ALLOW_IPS; lo que no puede pasar es en extra_hosts)
    for nombre, svc in comp["services"].items():
        for h in svc.get("extra_hosts", []) or []:
            assert "127.0.0.1" not in h and "localhost" not in h, (nombre, h)
    for h in (comp.get("x-pipeline", {}).get("extra_hosts") or []):
        assert "127.0.0.1" not in h, h


def test_dashboard_y_pipeline_resuelven_sql_con_la_misma_ip():
    """P3-21: el pipeline fija las IP con extra_hosts; el dashboard dependia del DNS de Docker y docker-compose.hosts.yml
    tenia COMPLETA_LA_IP_AQUI. Ahora una sola fuente: el compose."""
    comp = yaml.safe_load((RAIZ / "docker-compose.yml").read_text(encoding="utf-8"))
    sql = [h for h in comp["x-pipeline"]["extra_hosts"] if h.startswith("catsrvdev01.")]
    dash = comp["services"]["dashboard"]["extra_hosts"]
    assert len(sql) == 1 and dash[0] == sql[0]
    assert all(h.startswith(("${LDAP_DC", "$${LDAP_DC")) for h in dash[1:]), dash   # fase L: el resto son los DC del login
    assert not (RAIZ / "docker-compose.hosts.yml").exists()


def test_el_dashboard_recibe_la_gestion_de_excepciones_apagada_por_defecto():
    env = compose()["services"]["dashboard"]["environment"]
    for k in ("GESTION_SQL_USUARIO", "GESTION_SQL_CLAVE", "GESTION_ADMINS"):
        assert env[k] == "${%s:-}" % k, k
    assert env["CONFIAR_CABECERAS_PROXY"] == "${CONFIAR_CABECERAS_PROXY:-false}"


@pytest.mark.parametrize("script", ["desplegar.sh", "desplegar.ps1"])
def test_desplegar_incluye_mfa_en_su_orden(script):
    """P2-11: orden de CLAUDE.md §10 P3-22: 10 antes de 05, 08 y 09 (sus vistas leen vw_excepcion)."""
    t = (RAIZ / "sql" / script).read_text(encoding="utf-8")
    pos = {f: t.find(f) for f in ("10_excepciones", "05_compliance", "06_estado_pipeline", "08_mfa", "09_parches")}
    assert -1 not in pos.values() and pos["10_excepciones"] < pos["05_compliance"] < pos["06_estado_pipeline"] < pos["08_mfa"] < pos["09_parches"]


def test_el_dashboard_recibe_meta_mfa_y_el_esquema():
    """P2-12: el dashboard no usa env_file; lo que no esta en environment no llega (mfa_routes lee META_MFA y SQL_SCHEMA)."""
    env = compose()["services"]["dashboard"]["environment"]
    assert env["META_MFA"].startswith("${META_MFA") and env["SQL_SCHEMA"].startswith("${SQL_SCHEMA")


def test_el_dashboard_recibe_version_ttl():
    """Con varios workers, VERSION_TTL marca cuanto tarda una excepcion nueva en verse en todos (docs/OPERACION.md)."""
    assert compose()["services"]["dashboard"]["environment"]["VERSION_TTL"] == "${VERSION_TTL:-30}"
    assert "VERSION_TTL=" in (RAIZ / ".env.ejemplo").read_text(encoding="utf-8")


def test_la_imagen_del_dashboard_importa_todos_sus_modulos(tmp_path):
    """Reproduce la imagen de produccion (sin app/demo ni extractores, salvo los archivos que el Dockerfile copia
    despues del rm) e importa cada modulo de app: un import de extractores rompe el arranque en el servidor."""
    import shutil
    etapa = (RAIZ / "Dockerfile").read_text(encoding="utf-8").split("AS dashboard")[1]
    shutil.copytree(RAIZ / "app", tmp_path / "app", ignore=shutil.ignore_patterns("demo", "__pycache__"))
    tras_rm = etapa.split("rm -rf app/demo extractores")[1]
    for origen in re.findall(r"^COPY (extractores/\S+) ", tras_rm, re.M):
        (tmp_path / origen).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(RAIZ / origen, tmp_path / origen)
    codigo = ("import importlib, pkgutil, app\n"
              "[importlib.import_module('app.' + m.name) for m in pkgutil.iter_modules(app.__path__) if m.name != 'demo']")
    r = subprocess.run([sys.executable, "-c", codigo], cwd=str(tmp_path), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-800:]


@pytest.mark.parametrize("script", sorted(p.name for p in (RAIZ / "tools").glob("*.py")))
def test_las_herramientas_compilan(script):
    """make verificar/bench/comparar no tienen pruebas propias: al menos que no fallen al arrancar (P2-11 rompio verificar_bd)."""
    compile((RAIZ / "tools" / script).read_text(encoding="utf-8"), script, "exec")


def test_make_y_tools_usan_el_puerto_del_env():
    """P3-19: el .env usa PUERTO=8083 y make verificar/bench apuntaban a 8081 fijo."""
    mk = (RAIZ / "Makefile").read_text(encoding="utf-8")
    assert re.search(r"^PUERTO \?= .*\.env", mk, re.M), "el Makefile debe leer PUERTO del .env"
    for receta in ("verificar", "bench", "comparar"):
        cuerpo = re.search(rf"^{receta}:.*\n\t(.*)", mk, re.M).group(1)
        assert "$(URL)" in cuerpo and "8081" not in cuerpo, receta
    for f in ("verificar_bd.py", "benchmark.py", "comparar_v1_v2.py"):
        assert 'os.environ.get("PUERTO", "8081")' in (RAIZ / "tools" / f).read_text(encoding="utf-8"), f


VISTAS_V1 = ("vw_fechas_disponibles", "vw_trayectoria_equipo", "vw_compliance_semanal", "vw_compliance_mensual", "vw_equipos_reincidentes")


def test_las_vistas_de_la_v1_se_retiran_al_desplegar():
    """P3-23: la v1 (8080) esta apagada; sus vistas no se crean y el despliegue las borra si quedan en AIOPS."""
    sql = "\n".join(f.read_text(encoding="utf-8") for f in sorted((RAIZ / "sql").glob("0*.sql")))
    for v in VISTAS_V1:
        assert re.search(rf"DROP VIEW IF EXISTS[^;]*dbo\.{v}\b", sql), v
        assert not re.search(rf"CREATE (OR ALTER )?VIEW dbo\.{v}\b", sql), v


def test_ninguna_vista_finge_un_orden_con_top_100_percent():
    """P3-23: SQL Server ignora el ORDER BY de una vista con TOP 100 PERCENT; el orden va en la consulta."""
    for f in (RAIZ / "sql").glob("*.sql"):
        assert "TOP 100 PERCENT" not in f.read_text(encoding="utf-8"), f.name


def test_la_plantilla_no_tiene_instrucciones_de_parche_y_mfa_tiene_su_pie():
    html = (RAIZ / "frontend" / "src" / "index.template.html").read_text(encoding="utf-8")
    assert "<!-- 1)" not in html and "<!-- 2)" not in html
    mfa = html.split('id="vista-mfa"', 1)[1].split("</section>", 1)[0]
    assert 'class="pie-vista"' in mfa and "vw_mfa_kpi" in mfa


def test_api_md_esta_al_dia_con_los_endpoints(monkeypatch):
    """P3-24: docs/API.md es GENERADO; si un endpoint cambia y nadie corre make api-doc, esta prueba lo avisa."""
    monkeypatch.syspath_prepend(str(RAIZ / "tools"))
    import gen_api_doc
    assert gen_api_doc.generar() == (RAIZ / "docs" / "API.md").read_text(encoding="utf-8"), "corre: make api-doc"


def test_los_secretos_pueden_venir_de_archivos_montados_en_solo_lectura():
    """P0-3: ./secretos se monta en /run/secrets (ro) en pipeline y dashboard, y el dashboard recibe los *_FILE
    (el pipeline los toma del .env con env_file). La carpeta nunca entra al repositorio ni a la imagen."""
    comp = compose()
    assert "./secretos:/run/secrets:ro" in comp["x-pipeline"]["volumes"]
    assert "./secretos:/run/secrets:ro" in comp["services"]["dashboard"]["volumes"]
    env = comp["services"]["dashboard"]["environment"]
    assert env["SQL_CLAVE_FILE"] == "${DASH_SQL_CLAVE_FILE:-}"
    for k in ("GESTION_SQL_CLAVE_FILE", "AUTH_BASIC_PASSWORD_FILE"):
        assert env[k] == "${%s:-}" % k, k
    for f in (".gitignore", ".dockerignore"):
        assert "secretos/" in (RAIZ / f).read_text(encoding="utf-8").splitlines(), f


def test_la_plantilla_trae_el_dialogo_de_login():
    html = (RAIZ / "frontend" / "src" / "index.template.html").read_text(encoding="utf-8")
    assert '<dialog id="dialogo-login" aria-labelledby="login-titulo"' in html
    assert re.search(r'<input[^>]*type="password"[^>]*autocomplete="current-password"', html) or re.search(r'<input[^>]*autocomplete="current-password"[^>]*type="password"', html)
    assert 'id="login-error"' in html and 'role="alert"' in html
    assert 'id="sesion-usuario"' in html and 'data-action="logout"' in html


LOGIN_VARS = {"LDAP_SERVIDORES": "", "LDAP_PUERTO": "636", "LDAP_CA_FILE": "", "LDAP_SUFIJO_UPN": "elcatador.local", "LDAP_BASE_DN": "DC=elcatador,DC=local",
              "LDAP_GRUPO_ADMIN_DN": "", "LDAP_GRUPO_VIEWER_DN": "", "SESION_SECRETO": "", "SESION_SECRETO_FILE": "", "SESION_HORAS": "8",
              "LOGIN_MAX_FALLOS": "5", "LOGIN_BLOQUEO_MIN": "15"}


def test_el_dashboard_recibe_las_variables_del_login():
    """Fase L: todas llegan al contenedor con su valor por defecto y estan documentadas en .env.ejemplo (vacio LDAP_SERVIDORES = login apagado)."""
    env = compose()["services"]["dashboard"]["environment"]
    ejemplo = (RAIZ / ".env.ejemplo").read_text(encoding="utf-8")
    for k, v in LOGIN_VARS.items():
        assert env[k] == "${%s:-%s}" % (k, v), k
        assert re.search(rf"^{k}=", ejemplo, re.M), k


def test_el_dashboard_monta_certs_en_solo_lectura_y_resuelve_el_dc():
    dash = compose()["services"]["dashboard"]
    assert "./certs:/certs:ro" in dash["volumes"]
    dc = [h for h in dash["extra_hosts"] if "LDAP_DC" in h]
    assert len(dc) == 2 and all("127.0.0.1" not in h and "localhost" not in h for h in dc)


def test_ldap3_esta_en_los_requisitos_del_dashboard():
    assert re.search(r"^ldap3>=", (RAIZ / "requirements-dashboard.txt").read_text(encoding="utf-8"), re.M)


@pytest.mark.parametrize("f", [".gitignore", ".dockerignore"])
def test_certs_no_entra_a_git_ni_a_la_imagen(f):
    assert "certs/" in (RAIZ / f).read_text(encoding="utf-8").splitlines(), f
