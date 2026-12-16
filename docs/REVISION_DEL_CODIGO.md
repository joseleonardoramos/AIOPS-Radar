# Revision del pipeline (extractores/) — que encontre, que cambie y que NO cambie

Lei los 9 modulos de `extractores/`, las 6 sentencias SQL (00–05), el README y el docker-compose. Cada hallazgo se **reprodujo** con el codigo original
antes de tocarlo y tiene una prueba de regresion. Las 45 comprobaciones originales (`prueba_conciliacion.py`) siguen pasando **sin modificarlas**.

## Defectos encontrados (todos corregidos)

| # | Defecto (codigo original) | Efecto real | Correccion | Prueba |
|---|---|---|---|---|
| 1 | `main.py --modo completo` cargaba a SQL **aunque una fuente hubiera fallado** (el error solo quedaba en el resumen) | Un WatchGuard caido a las 02:00 = todos los equipos `SIN_EPDR`, el snapshot bueno del dia se **borra** (`DELETE` + `INSERT`) y el workflow abre decenas de tickets falsos | **Guardia de carga** (`guardia.py`): no publica si una fuente fallo, si no hay filas o si una fuente cae mas de `UMBRAL_CAIDA_PCT` (30 %) contra el ultimo snapshot. Codigo de salida 3, la base no se toca. `--forzar` la omite | `test_epdr_caido_aborta…`, `test_caida_brusca…`, `test_guardia_*` |
| 2 | `cargar_sql._valor` recortaba todo a 255 caracteres, pero `host` es `VARCHAR(64)`, `ad_so` 128, `ad_object_guid` 64… | Un hostname largo o una descripcion rara hace que SQL Server rechace **toda** la carga ("String or binary data would be truncated") | Recorte **por columna** (`LONGITUDES`) y aviso en el log. Una prueba exige que la tabla coincida con `01_tabla.sql` | `test_nombres_demasiado_largos…`, `test_los_anchos_de_recorte_son_los_de_01_tabla` |
| 3 | `snapshot_date` = fecha **UTC** | Una corrida manual despues de las 8 pm en Santo Domingo se guardaba con la fecha de **mañana** | Fecha en hora local (`TZ` / `zona_horaria`); `conciliar(..., fecha=None)` acepta una fecha explicita | `test_snapshot_usa_la_fecha_local_no_la_utc` |
| 4 | Un hostname repetido (reimagen, dos dominios en `ADM_DOMINIOS`, objeto viejo) se resolvia por **orden de respuesta de la API**: el ultimo ganaba | El mismo equipo salia `COMPLETO` o `AGENTE_FALLIDO` segun el orden (demostrado) | `deduplicar()`: gana el agente instalado / el objeto habilitado con contacto mas reciente; el conteo queda en `duplicados_descartados` | `test_pmp_duplicado…`, `test_el_orden_de_la_api_ya_no_cambia_el_estado…` |
| 5 | El login clasico de Patch Manager manda la clave en la **URL**; los mensajes de error de `requests` incluyen la URL | La clave (base64) terminaba en el log y en el resumen | `ocultar_secretos()` en errores, estado y logs | `test_ocultar_secretos` |

## Mejoras de robustez (sin cambiar resultados)

* **Reintentos con espera creciente** ante 429/5xx y cortes de red (`http_util.py`; `HTTP_REINTENTOS`, `HTTP_BACKOFF`). Agotados, el error llega a `main.py` como antes.
* **Estado de la corrida** en `salida/ultima_corrida.json` (+ historial `corridas.jsonl`): lo lee el dashboard para decir *por que* los datos estan viejos.
* **Programador** (`programador.py`): reemplaza el cron del host. Reintenta, corta una corrida colgada, deja el motivo del fallo y un latido para el healthcheck.
* `pyodbc.connect(..., timeout=30)`.
* **Opcion nueva `DESCRIPCION_EXCLUIDAS`** (ver observacion 4). Apagada por defecto; prueba: `tests/test_descripcion_excluidas.py`.
* **Codigos de salida documentados**: 0 ok · 1 fuente fallo (`--solo`) · 3 guardia · 4 fallo la carga (rollback).

## Lo que NO cambie (a proposito)

`normalizar.py`, `fuente_*.py` (salvo la sesion HTTP), `conciliar.py` (salvo la fecha), las reglas de estado, las vistas de 02, los tres workflows. El contrato con n8n
(`--modo json --silencioso`, JSON puro por stdout) esta cubierto por una prueba. El unico cambio en `workflow_1_simple.json` es el tag de la imagen (`:1.0` → `:2.0`).

## Observaciones que conviene revisar con datos reales (no las toque)

1. **Lista blanca de OU y `NO_GOBERNADO`.** Un equipo que solo existe en Patch Manager, o en EPDR **sin** `active_directory_canonical_name`, no tiene OU conocida y la lista blanca
   lo descarta como `fuera_de_ou` *antes* de poder clasificarlo como `NO_GOBERNADO`. En la prueba son 2 de 12 descartados. Comparalo con `conteos_crudos` en el resumen de la primera corrida real.
2. **`EXCLUIR_DESHABILITADOS=true` y `vw_higiene_ad`.** Con `true` los objetos deshabilitados nunca llegan a la tabla, asi que la rama «Deshabilitado: candidato a eliminar» de `vw_higiene_ad`
   no puede dispararse. Con `false` entrarian a la higiene **sin afectar el KPI** (el alcance exige `ad_vigente = 1`). Es una decision tuya; no la probe contra tu AD.
3. **Dos dominios en `ADM_DOMINIOS`** (`elcatador.local,bona.com.do`): si un nombre existe en ambos, ahora gana el habilitado con logon mas reciente. Revisa `duplicados_descartados.ad`.
4. **Objetos virtuales de cluster en el KPI.** En un fragmento de tu `conciliado_20260916.csv` (lo vi en un resultado de busqueda; **no abri los CSV completos**) aparecen
   `CATCLDB01`, `CATCLDEV` y `CATLISTDEV` como `SIN_AMBOS_AGENTES` (criticos). Sus descripciones dicen «Failover cluster virtual network name account»: son nombres de red
   virtuales de un cluster, no equipos, y **no pueden tener agente**; hoy suman como incumplimiento. Se agrego la opcion **`DESCRIPCION_EXCLUIDAS`** (vacia por defecto, asi que
   tus cifras de referencia no cambian). Para probarla: `DESCRIPCION_EXCLUIDAS="Failover cluster"` y compara `descartados_por_filtro.por_descripcion` con tu AD antes de dejarla fija.
5. `CATSRVDEV01` esta etiquetado «SRV Desarrollo» (lo dice tu README): si se reinstala, se pierde el historico. Respaldar `AIOPS` es mas barato que reconstruirlo.

## Archivos que no pude leer o que no venian adjuntos

| Archivo | Estado en este paquete |
|---|---|
| `Dockerfile`, `ejecutar.sh`, `requirements.txt`, `desplegar.sh`, `desplegar.ps1`, `.env.ejemplo` | **Reconstruidos** (mismos subcomandos y nombres de variables, derivados de `config.py`/README). Si los tuyos tienen algo especial, conservalo |
| `n8n/workflow_2_nativo.json`, `n8n/codigo_conciliar.js` | No los vi. **Conserva los tuyos** (workflow 2 no depende de este cambio) |
| `n8n/workflow_1_simple.json`, `workflow_3_reporte.json` | Incluidos tal cual (workflow 1: solo el tag de la imagen) |
| `.env` (con credenciales) y los CSV de `salida/` | **No los abri.** El `.env` esta en tu OneDrive compartido: si otras personas tienen acceso a esa carpeta, cambia esas claves |

> 2026-12-16: `DESCRIPCION_EXCLUIDAS` se retiró. Los objetos que no son equipos se excluyen con una excepción gestionada.
