"""Configuracion del dashboard. Todo viene de variables de entorno; X_FILE=/ruta lee el valor de un archivo (secretos)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping


def _get(env: Mapping[str, str], name: str, default: str = "") -> str:
    path = env.get(f"{name}_FILE")
    if path:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    value = env.get(name, default)
    # docker compose v1 conserva las comillas del .env como parte del valor
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    return value


def _bool(v: str) -> bool:
    return str(v).strip().lower() in {"1", "true", "yes", "si", "sí", "on"}


@dataclass(frozen=True)
class Settings:
    modo_demo: bool = False
    sql_servidor: str = "catsrvdev01.elcatador.local"
    sql_puerto: str = ""
    sql_base_datos: str = "AIOPS"
    sql_usuario: str = "svc_aiops_lectura"
    sql_clave: str = ""
    sql_driver: str = "ODBC Driver 17 for SQL Server"
    sql_encrypt: str = "no"
    sql_trust_cert: str = "yes"
    sql_schema: str = "dbo."
    pool_size: int = 8
    query_timeout: int = 30
    login_timeout: int = 10
    meta_compliance: float = 98.0
    frescura_dias_max: int = 1
    tz: str = "America/Santo_Domingo"
    version_ttl: float = 30.0
    cache_entries: int = 256
    static_dir: str = "static"
    pipeline_salida: str = "salida"     # carpeta donde el pipeline deja ultima_corrida.json
    auth_user: str = ""
    auth_password: str = ""
    hsts: bool = False
    log_level: str = "INFO"
    cola_limite_max: int = 20000
    # Gestion de excepciones (E2): apagada mientras gestion_sql_usuario este vacio
    gestion_sql_usuario: str = ""
    gestion_sql_clave: str = ""
    gestion_admins: tuple[str, ...] = ()
    confiar_cabeceras_proxy: bool = False

    @property
    def servidor_publico(self) -> str:
        return "demo" if self.modo_demo else self.sql_servidor


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    e = os.environ if env is None else env
    d = Settings()

    def num(name: str, default, cast=int):
        raw = _get(e, name, "")
        return cast(raw) if raw != "" else default

    return Settings(
        modo_demo=_bool(_get(e, "MODO_DEMO", "false")),
        sql_servidor=_get(e, "SQL_SERVIDOR", d.sql_servidor), sql_puerto=_get(e, "SQL_PUERTO", ""),
        sql_base_datos=_get(e, "SQL_BASE_DATOS", d.sql_base_datos), sql_usuario=_get(e, "SQL_USUARIO", d.sql_usuario),
        sql_clave=_get(e, "SQL_CLAVE", ""), sql_driver=_get(e, "SQL_DRIVER", d.sql_driver),
        sql_encrypt=_get(e, "SQL_ENCRYPT", d.sql_encrypt), sql_trust_cert=_get(e, "SQL_TRUST_CERT", d.sql_trust_cert),
        sql_schema=_get(e, "SQL_SCHEMA", d.sql_schema),
        pool_size=num("POOL_SIZE", d.pool_size), query_timeout=num("QUERY_TIMEOUT", d.query_timeout),
        login_timeout=num("LOGIN_TIMEOUT", d.login_timeout),
        meta_compliance=num("META_COMPLIANCE", d.meta_compliance, float),
        frescura_dias_max=num("FRESCURA_DIAS_MAX", d.frescura_dias_max),
        tz=_get(e, "TZ", d.tz), version_ttl=num("VERSION_TTL", d.version_ttl, float),
        cache_entries=num("CACHE_ENTRIES", d.cache_entries),
        static_dir=_get(e, "STATIC_DIR", d.static_dir), pipeline_salida=_get(e, "PIPELINE_SALIDA", d.pipeline_salida),
        auth_user=_get(e, "AUTH_BASIC_USER", ""), auth_password=_get(e, "AUTH_BASIC_PASSWORD", ""),
        hsts=_bool(_get(e, "HSTS", "false")), log_level=_get(e, "LOG_LEVEL", d.log_level).upper(),
        cola_limite_max=num("COLA_LIMITE_MAX", d.cola_limite_max),
        gestion_sql_usuario=_get(e, "GESTION_SQL_USUARIO", ""), gestion_sql_clave=_get(e, "GESTION_SQL_CLAVE", ""),
        gestion_admins=tuple(a.strip().lower() for a in _get(e, "GESTION_ADMINS", "").split(",") if a.strip()),
        confiar_cabeceras_proxy=_bool(_get(e, "CONFIAR_CABECERAS_PROXY", "false")),
    )
