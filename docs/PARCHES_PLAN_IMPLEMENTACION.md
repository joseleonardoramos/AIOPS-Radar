# AIOPS-Radar — Plan de implementación del módulo de parches

> Requisito: **Fase R (renombrado) terminada y aprobada.**
> Lee `CLAUDE.md`, `docs/PARCHES_ESPECIFICACION.md` y `docs/DECISIONES_PARCHES.md`.
> Una fase por vez. Al cerrar cada una: `make test`, resultado, y esperar confirmación del usuario.

## Fase 0 — Reconocimiento (sin cambios)
1. `git status`, `make test`, `docker compose ps`.
2. Leer: `conciliar.py`, `mfa_main.py`, `mfa_sql.py`, `programador.py`, `guardia.py`,
   `http_util.py`, `app/repo.py`, `service.py`, `routes.py`, `mfa_routes.py`, `frontend/build.py`,
   `frontend/src/js/04-mfa.js`, `sql/08_mfa.sql`, `tests/fakes/fuentes.py`, `tests/shims/pyodbc.py`,
   `tests/test_sql_contract.py`.
3. Explicar cómo MFA se engancha al programador y carga a SQL: parches sigue ese patrón.
4. Preguntar si `PMP_PATCH_AUTHTOKEN` tiene valor (nunca leerlo).
5. Entregar resumen, archivos a crear/modificar y contradicciones con los documentos.

**Preguntas obligatorias:** metas de parcheo (95% endpoints / 98% servidores propuestas), SO legacy
iniciales, frecuencia (cada corrida del programador o una vez al día).

## Fase 1 — Reglas puras y simulador
`extractores/parches_reglas.py`, `tests/fakes/patchmanager_parches.py`, `tests/test_parches_reglas.py`.
Casos 1–18. Hecho: todos pasan.

## Fase 2 — Extractor
`extractores/fuente_parches.py`, `extractores/config.py` (variables `PARCHES_*`; limpiar comillas en
booleanos y enteros), `.env.ejemplo`, `tests/test_parches_extractor.py`.
Paginación, normalización, cruce por `resource_id`, omitir con aviso si falta la clave.

## Fase 3 — SQL y contrato
`sql/09_parches.sql`, `07_verificar_contrato.sql`, `desplegar.sh/.ps1`, `app/repo.py`,
`app/demo/views_sqlite.sql`, `tests/test_sql_contract.py`.
Antes de fijar `VARCHAR`, pedir al usuario los largos máximos reales con un `jq` sobre
`/tmp/pmp-diag-*` (solo números, no datos).

## Fase 4 — Orquestación, guardia y carga
`extractores/parches_main.py`, `extractores/parches_sql.py`, `extractores/programador.py`,
`tests/test_parches_pipeline.py`. Casos 19–24 y prueba explícita de que un fallo de parches no
altera compliance ni MFA.

## Fase 5 — API
Rutas `/api/parches/*` siguiendo `mfa_routes.py`; `service.py`, `repo.py`, `schemas.py`,
`app/main.py`; variables al servicio dashboard del compose; `tests/test_parches_api.py`,
`tests/test_deploy_files.py`; `make api-doc`. Caso 26.

## Fase 6 — Demo
Mundo determinista de parches en `app/demo/` que pase por las reglas reales. `make demo` coherente.

## Fase 7 — Frontend
`frontend/src/js/06-parches.js`, plantilla y CSS, `tests/e2e/run_e2e.py` (caso 27).
`make frontend`, `build.py --check`, `make test`, `make e2e` sin errores de JS.

## Fase 8 — Herramientas, documentación y validación real
`tools/verificar_bd.py`, `docs/DECISIONES_PARCHES.md`, `ARQUITECTURA`, `DESPLIEGUE`, `OPERACION`,
`CLAUDE.md`. Comandos para el usuario: `09_parches.sql` en `catsrvdev01`, `docker compose build && up -d`,
corrida manual, distribución real de endpoints y servidores antes de comunicar el indicador.

## Reglas permanentes
No leer `.env` ni `salida/`; no relajar contenedores; no editar `static/` ni `docs/API.md`;
toda decisión nueva en `docs/DECISIONES_PARCHES.md`; en cada entrega, qué se verificó y qué no.
