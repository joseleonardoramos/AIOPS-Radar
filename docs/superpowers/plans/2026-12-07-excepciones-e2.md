# Excepciones E2 · Gestión desde el tablero — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Objetivo:** que un Admin cree, extienda y revoque excepciones desde el dashboard, con identidad, auditoría y CSRF, sin abrir escritura a nadie más.

**Arquitectura:** un segundo pool SQL con `svc_aiops_gestion` (solo si `GESTION_SQL_USUARIO` está definido) y un router `/api/gestion/*` aparte, con el mismo patrón que `parches_routes.py` y `excepciones_routes.py`. La identidad sale de la cabecera `X-Auth-Request-Email` de oauth2-proxy solo si `CONFIAR_CABECERAS_PROXY=true` y se compara con `GESTION_ADMINS`. Cada escritura y su evento en `excepcion_evento` van en una transacción con el id de `OUTPUT INSERTED.id` (T-SQL) o `RETURNING id` (SQLite).

**Tecnología:** FastAPI, pyodbc (SQL Server) y sqlite3 (pruebas), JS sin framework en `frontend/src`.

**Diseño:** `docs/DISENO_EXCEPCIONES.md` §3, §5, §6 y §7. Decisiones del 2026-12-07: el proxy (oauth2-proxy con Entra ID) es una fase aparte de §9.1, así que E2 queda **apagada** hasta que existan `GESTION_SQL_USUARIO` y `CONFIAR_CABECERAS_PROXY=true`. El botón va en la pestaña Excepciones y en las listas de equipos y de usuarios MFA.

Rama: `fase-e2-excepciones`, sobre `fase-e1-excepciones`.

## Restricciones globales

- Sin `GESTION_SQL_USUARIO`, `POST /api/gestion/*` responde **404**; `GET /api/gestion/yo` responde siempre, con `habilitada: false`.
- Identidad solo de `X-Auth-Request-Email`, solo si `CONFIAR_CABECERAS_PROXY=true`; Admin = correo en minúsculas dentro de `GESTION_ADMINS` (lista separada por comas). Nunca del login Basic.
- CSRF: `Content-Type: application/json`, cabecera `X-AIOPS-Gestion: 1` y `Origin` presente e igual a `scheme://host` de la petición. Si falla: 403.
- Motivo de al menos 15 caracteres (alta, extensión y revocación). Caducidad: `30`, `90`, `fecha` (como mucho 365 días desde hoy, no anterior a hoy) o `permanente`.
- Matriz: EQUIPO afecta `compliance` o `parches`, sin tenant; USUARIO afecta `mfa`, con tenant. `cuenta_servicio` y `break_glass` solo USUARIO; `nombre_virtual_cluster` solo EQUIPO.
- Clave: EQUIPO con `extractores.normalizar.normalizar_host`; USUARIO con `strip().lower()`. El objeto debe existir en el último snapshot del indicador; si no, 422.
- Nunca `SCOPE_IDENTITY()` ni `@@IDENTITY`. Nunca `DELETE`. SQL siempre parametrizado.
- Variables nuevas en `.env.ejemplo`, en el compose del dashboard y cubiertas por `test_deploy_files.py`. `GESTION_SQL_CLAVE` admite `_FILE`.
- Frontend solo en `frontend/src`; paleta de `docs/UI_IDENTIDAD_VISUAL.md`; estado con símbolo y texto, nunca solo color.
- Fecha local = UTC − 4, como en `10_excepciones.sql`.

## Review Focus

1. **KPI desactualizado tras escribir:** el servicio cachea por la versión del pipeline. Tras crear una excepción, `/api/resumen` debe reflejarla sin esperar a la próxima carga → Tarea 2 (la huella de excepciones entra en `Version.tag`) y Tarea 6 (se fuerza `version(force=True)` tras escribir).
2. **Cabecera falsificada:** con `CONFIAR_CABECERAS_PROXY=false`, un `X-Auth-Request-Email` de un Admin no da acceso → Tarea 3.
3. **Clave escrita "a mano":** `catcldb01.elcatador.local` debe guardarse como `CATCLDB01`, y `Juan@ElCatador.com` como `juan@elcatador.com` → Tarea 5.
4. **Doble escritura:** revocar una revocada, extender una revocada o crear una segunda activa para el mismo objeto e indicador → 409, nunca 500 → Tarea 5 y Tarea 6.
5. **Fallo a mitad de transacción:** si el `INSERT` del evento falla, la excepción no queda creada → Tarea 4.

---

### Tarea 1: SQL — `ultimo_cambio`, la bitácora en SQLite y el usuario de gestión

**Archivos:**
- Modificar: `sql/10_excepciones.sql`, `sql/03_usuarios.sql`, `app/demo/views_sqlite.sql`, `app/repo.py` (`EXCEPCION_COLS`), `sql/07_verificar_contrato.sql`
- Prueba: `tests/test_excepciones.py`

**Interfaces:**
- Produce:
  - Columna `dbo.excepcion.modificado_en DATETIME2(0) NULL` y columna de vista `vw_excepcion.ultimo_cambio` = `COALESCE(modificado_en, revocado_en, creado_en)`, iguales en SQLite.
  - Tabla SQLite `excepcion_evento`, con las mismas columnas que la de T-SQL: `excepcion_id INTEGER NOT NULL REFERENCES excepcion(id)`, `accion` con CHECK `crear | extender | revocar` y `registrado_en` por defecto `datetime('now')`.

- [ ] **Paso 1: Pruebas que fallan**, en `tests/test_excepciones.py`:
  - `test_vw_excepcion_expone_ultimo_cambio`: con la fixture `db`, una excepción con `creado_en='2026-12-02 12:00:00'` da `ultimo_cambio == '2026-12-02 12:00:00'`. Tras actualizar `modificado_en`, `revocado_por` y `revocado_en` a `'2026-12-03 09:00:00'`, da `'2026-12-03 09:00:00'`.
  - `test_sqlite_tiene_la_bitacora`: insertar en `excepcion_evento` con `excepcion_id=NULL` lanza `sqlite3.IntegrityError`.
  - `test_10_agrega_modificado_en_de_forma_idempotente`: `SQL10` contiene `COL_LENGTH('dbo.excepcion', 'modificado_en') IS NULL` y `ALTER TABLE dbo.excepcion ADD modificado_en`.
  - `test_03_crea_svc_aiops_gestion_sin_permisos_propios`: `03_usuarios.sql` contiene `CREATE LOGIN svc_aiops_gestion` y `CREATE USER svc_aiops_gestion`, y no contiene `TO svc_aiops_gestion` (los permisos viven en `10`).
- [ ] **Paso 2:** `python -m pytest tests/test_excepciones.py -q` → las cuatro fallan.
- [ ] **Paso 3:** implementación.
  - En `10`: el `ALTER` idempotente y `ultimo_cambio` al final de `vw_excepcion`. El `UPDATE` de revocación de la cabecera también fija `modificado_en`.
  - En `03`: el login y el usuario con `@clave_gestion` (`N'CAMBIAR_Clave_Gestion_2026!'`), igual que los otros dos.
  - En SQLite: la columna, la vista y la bitácora.
  - `ultimo_cambio` al final de `EXCEPCION_COLS` y su par en `07`.
- [ ] **Paso 4:** `python -m pytest -q` → todo pasa, incluido `test_sql_contract.py`.
- [ ] **Paso 5:** commit `Excepciones E2: ultimo_cambio, bitacora SQLite y login svc_aiops_gestion`.

### Tarea 2: la versión de datos incluye las excepciones

**Archivos:**
- Modificar: `app/repo.py`, `app/service.py`
- Prueba: `tests/test_dashboard_infra.py`

**Interfaces:**
- Consume: `vw_excepcion.ultimo_cambio` (Tarea 1).
- Produce: `Repo.huella_excepciones() -> str | None` con el formato `f"{n}:{max(ultimo_cambio)}"`, que devuelve `None` si la consulta lanza `DbError`. `Version.excepciones: Optional[str] = None`, y `Version.tag` pasa a ser `f"{ultimo}:{filas}:{excepciones}"`.

- [ ] **Paso 1: Pruebas que fallan**
  - `test_la_version_cambia_al_crear_una_excepcion`: con un servicio sobre SQLite escribible, se toma `svc.version(force=True).tag`, se inserta una fila en `excepcion` y se espera un tag distinto con `version(force=True)`.
  - `test_sin_vw_excepcion_la_version_sigue_funcionando`: con un repo cuya consulta a `vw_excepcion` lanza `DbError`, `version().excepciones is None` y no se lanza nada.
- [ ] **Paso 2:** comprobar que fallan.
- [ ] **Paso 3:** implementar. En `service.version`, `Version(..., self.repo.huella_excepciones())`. El cambio de tag ya limpia la caché.
- [ ] **Paso 4:** `python -m pytest -q` → pasa.
- [ ] **Paso 5:** commit.

### Tarea 3: configuración, identidad y middleware

**Archivos:**
- Crear: `app/gestion.py`
- Modificar: `app/config.py`, `app/middleware.py`, `.env.ejemplo`, `docker-compose.yml`
- Prueba: `tests/test_gestion.py`, `tests/test_deploy_files.py`

**Interfaces:**
- Produce:
  - En `Settings`: `gestion_sql_usuario: str = ""`, `gestion_sql_clave: str = ""` (admite `GESTION_SQL_CLAVE_FILE`), `gestion_admins: tuple[str, ...] = ()` (en minúsculas y sin vacíos) y `confiar_cabeceras_proxy: bool = False`.
  - `app/gestion.py`: `actor(request, s: Settings) -> str | None`, `es_admin(actor: str | None, s: Settings) -> bool` y `verificar_csrf(request) -> None` (lanza `HTTPException(403)`).
  - El middleware guarda `request.state.rid`.
  - `SIN_ETAG_PREFIJOS` suma `"/api/excepciones"` y `"/api/gestion/"`.

- [ ] **Paso 1: Pruebas que fallan**, en `tests/test_gestion.py` (con `Request` de Starlette armado a mano):
  - `test_actor_solo_si_se_confia_en_el_proxy`: con `X-Auth-Request-Email: Admin@ElCatador.com` y `confiar_cabeceras_proxy=False`, el resultado es `None`; con `True`, es `"admin@elcatador.com"`.
  - `test_es_admin_por_lista`: con `gestion_admins=("admin@elcatador.com",)`, `es_admin("admin@elcatador.com")` es verdadero, y `es_admin("otro@elcatador.com")` y `es_admin(None)` son falsos.
  - `test_csrf`: pasa con JSON, `X-AIOPS-Gestion: 1` y `Origin: http://testserver`. Da 403 si falta la cabecera, si `Origin` es `https://malo.com`, si falta `Origin` o si el `Content-Type` es `text/plain`.
  - `test_load_settings_gestion`: `GESTION_ADMINS=" A@x.com, ,b@x.com"` da `("a@x.com", "b@x.com")`.
  - En `test_deploy_files.py`: el dashboard del compose recibe `GESTION_SQL_USUARIO`, `GESTION_SQL_CLAVE`, `GESTION_ADMINS` y `CONFIAR_CABECERAS_PROXY`, con valor vacío o `false` por defecto.
- [ ] **Paso 2:** comprobar que fallan.
- [ ] **Paso 3:** implementar. En `.env.ejemplo`, un bloque "Gestión de excepciones (fase E2, apagada por defecto)", con la advertencia de que el puerto del dashboard solo debe ser accesible desde el proxy cuando `CONFIAR_CABECERAS_PROXY=true`.
- [ ] **Paso 4:** `python -m pytest -q` → pasa.
- [ ] **Paso 5:** commit.

### Tarea 4: conexión de escritura y transacción

**Archivos:**
- Modificar: `app/db.py`
- Prueba: `tests/test_gestion.py`

**Interfaces:**
- Produce:
  - `Database.transaction()`: un contextmanager que entrega un cursor; hace `COMMIT` al salir bien y `ROLLBACK` ante una excepción. Con pyodbc pone `autocommit=False` durante el bloque y lo restaura. Si el error es de SQL, lanza `DbError` con el mensaje público.
  - `Database.dialecto: str` (`"mssql"` o `"sqlite"`).
  - `make_gestion_database(s: Settings) -> Database | None`: devuelve `None` si `gestion_sql_usuario` está vacío o en modo demo. Si no, un pool de 2 conexiones construido con `connection_string(dataclasses.replace(s, sql_usuario=s.gestion_sql_usuario, sql_clave=s.gestion_sql_clave))`.
  - `_public_message` reconoce `(2601)` y `(2627)` como `"Ya existe una excepcion activa para ese objeto e indicador"`, y `DbError` lleva el atributo `duplicado: bool` (falso por defecto).

- [ ] **Paso 1: Pruebas que fallan**
  - `test_transaction_hace_rollback_si_falla_el_segundo_insert`: sobre una `Database` con `dialecto="sqlite"` y un `Pool` de sqlite3 en memoria con el esquema del demo, se inserta una fila en `excepcion` y luego un evento con `excepcion_id=NULL`. Se espera `DbError` y 0 filas en `excepcion`.
  - `test_make_gestion_database_apagada_sin_usuario`: `make_gestion_database(Settings()) is None`.
  - `test_duplicado_se_reconoce`: `_public_message(Exception("... (2627) ..."))` devuelve el texto de arriba.
- [ ] **Paso 2:** comprobar que fallan.
- [ ] **Paso 3:** implementar.
- [ ] **Paso 4:** `python -m pytest -q` → pasa.
- [ ] **Paso 5:** commit.

### Tarea 5: reglas y escritura de excepciones

**Archivos:**
- Crear: `app/gestion_repo.py`
- Modificar: `app/gestion.py` (las reglas)
- Prueba: `tests/test_gestion.py`

**Interfaces:**
- Consume: `Database.transaction()` y `Database.dialecto` (Tarea 4); `INDICADORES` de `app/excepciones_routes.py`.
- Produce:
  - `app/gestion.py`:
    - `class Alta(BaseModel)`: `tipo_objeto: Literal["EQUIPO","USUARIO"]`, `clave: str` (1–256), `tenant: str | None` (≤ 40), `afecta: Literal["compliance","parches","mfa"]`, `clasificacion: Literal[…los 8 valores de 10_excepciones.sql…]`, `motivo: str` (15–500 tras `strip`), `caducidad: Literal["30","90","fecha","permanente"]` y `vigente_hasta: date | None = None`.
    - `class Extension(BaseModel)`: `caducidad: Literal["30","90","fecha"]`, `vigente_hasta` y `motivo`.
    - `class Revocacion(BaseModel)`: `motivo`.
    - `fecha_fin(caducidad: str, vigente_hasta: date | None, hoy: date) -> date | None` (`None` = permanente; 422 si la fecha no es válida).
    - `validar_alta(a: Alta, hoy: date) -> dict`: devuelve las columnas de `excepcion` listas para insertar (clave normalizada, `vigente_desde=hoy`, `vigente_hasta`, `permanente`) o lanza `HTTPException(422, detalle)`.
  - `app/gestion_repo.py`:
    - `existe_objeto(db, s: str, afecta: str, clave: str, tenant: str | None) -> bool`: busca en el último `snapshot_date` de la vista de detalle de `INDICADORES` (por tenant en MFA).
    - `crear(db, s: str, fila: dict, actor: str, rid: str) -> int`.
    - `extender(db, s: str, id: int, hasta: date, motivo: str, actor: str, rid: str) -> None`.
    - `revocar(db, s: str, id: int, motivo: str, actor: str, rid: str) -> None`.
    - Los tres escriben la excepción y su evento (`accion` = `crear`, `extender` o `revocar`; `antes` y `despues` en texto; `motivo`; `actor`; `request_id`) en una sola `db.transaction()`. `extender` y `revocar` fijan `modificado_en`. El id sale de `OUTPUT INSERTED.id` en mssql y de `RETURNING id` en sqlite. Lanzan `LookupError` si el id no existe y `ValueError("revocada")` si ya estaba revocada.
    - `sql_crear(dialecto: str) -> str` es pública, para poder probar el texto.

- [ ] **Paso 1: Pruebas que fallan**
  - `test_validar_alta_normaliza_la_clave`: `catcldb01.elcatador.local` da `CATCLDB01`; para USUARIO, ` Juan@ElCatador.com ` da `juan@elcatador.com`.
  - `test_validar_alta_rechaza_la_matriz`: devuelven 422 una EQUIPO con `afecta="mfa"`, una USUARIO sin tenant, una EQUIPO con `cuenta_servicio` y una USUARIO con `nombre_virtual_cluster`. Un motivo de 14 caracteres lo rechaza ya el modelo (`ValidationError`).
  - `test_fecha_fin`: con hoy = `2026-12-07`, `"30"` da `2027-01-06`, `"90"` da `2027-03-07` y `"permanente"` da `None`. Devuelven 422 `"fecha"` con `2027-12-08` (366 días), con `2026-12-06` y sin fecha.
  - `test_crear_escribe_excepcion_y_evento`: sobre SQLite escribible, `crear(...)` devuelve el id, hay 1 fila en `excepcion` con `creado_por=actor` y 1 evento `crear` con ese `excepcion_id` y su `request_id`.
  - `test_crear_duplicado_activo_da_duplicado`: un segundo `crear` igual lanza `DbError` con `duplicado=True` y sigue habiendo 1 fila y 1 evento.
  - `test_revocar_dos_veces_da_error_y_no_duplica_eventos`: la segunda llamada lanza `ValueError` y sigue habiendo un solo evento `revocar`.
  - `test_extender_guarda_el_valor_previo_en_antes`: el evento `extender` tiene en `antes` la fecha anterior y en `despues` la nueva.
  - `test_sql_mssql_usa_output_inserted`: `sql_crear("mssql")` contiene `OUTPUT INSERTED.id` y no contiene `SCOPE_IDENTITY` ni `@@IDENTITY`.
- [ ] **Paso 2:** comprobar que fallan.
- [ ] **Paso 3:** implementar. En SQL Server el duplicado activo lo detecta el índice único. En SQLite, `crear` lo comprueba antes con un `SELECT` dentro de la misma transacción y lanza `DbError` con `duplicado=True`, para que ambos caminos den 409.
- [ ] **Paso 4:** `python -m pytest -q` → pasa.
- [ ] **Paso 5:** commit.

### Tarea 6: endpoints `/api/gestion/*`

**Archivos:**
- Crear: `app/gestion_routes.py`
- Modificar: `app/main.py` (monta el router; crea `app.state.gestion_db = make_gestion_database(s)` y cierra su pool en el `lifespan`)
- Prueba: `tests/test_gestion_api.py`

**Interfaces:**
- Consume: Tareas 3, 4 y 5. Para las pruebas: `app.state.gestion_db`, `app.state.excepciones_db` (lectura, igual que en `test_excepciones_api.py`) y `app.state.settings`.
- Produce:
  - `GET /api/gestion/yo` → `{"habilitada": bool, "actor": str | null, "admin": bool}`.
  - `POST /api/gestion/excepciones` (`Alta`) → 201 `{"id": int}`.
  - `POST /api/gestion/excepciones/{id}/extender` (`Extension`) → 200 `{"id": int}`.
  - `POST /api/gestion/excepciones/{id}/revocar` (`Revocacion`) → 200 `{"id": int}`.
  - Orden de los controles en cada POST: 404 si la gestión está apagada → 403 CSRF → 401 sin actor → 403 si no es Admin → 422 por reglas o porque el objeto no existe en el último snapshot → 409 si hay duplicado o ya estaba revocada → 404 si el id no existe.
  - Tras escribir: `log.info("gestion %s id=%s actor=%s rid=%s", accion, id, actor, rid)` en el logger `compliance.access`, y `request.app.state.svc.version(force=True)` si existe `svc`.

- [ ] **Paso 1: Pruebas que fallan** (`TestClient` sobre SQLite escribible, cabeceras CSRF válidas y `X-Auth-Request-Email` de un Admin salvo que se indique otra cosa):
  - `test_yo_apagada`: devuelve `{"habilitada": False, "actor": None, "admin": False}` cuando `gestion_db` es `None`, y los tres POST dan 404.
  - `test_yo_admin`: `habilitada` y `admin` verdaderos.
  - `test_crear_ok_y_aparece_en_api_excepciones`: 201. Después, `GET /api/excepciones` lista la clave normalizada con el correo del Admin como `creado_por`.
  - `test_cabecera_falsa_sin_confiar_proxy`: 401 con `confiar_cabeceras_proxy=False`.
  - `test_no_admin`: 403.
  - `test_csrf_sin_cabecera`: 403, y no se crea ninguna fila.
  - `test_objeto_inexistente`: 422 con un `detail` que contiene `"no existe en el ultimo snapshot"`.
  - `test_duplicado_activo`: el segundo alta da 409.
  - `test_revocar_y_revocar_otra_vez`: 200 y después 409.
  - `test_extender_id_inexistente`: 404.
  - `test_resumen_refleja_la_excepcion`: con `create_app` y un `Compliance` sobre la misma SQLite escribible, `GET /api/resumen` después de crear la excepción de un equipo en alcance da una unidad menos en `equipos_en_alcance` (punto 1 de Review Focus).
- [ ] **Paso 2:** comprobar que fallan.
- [ ] **Paso 3:** implementar. La fecha de hoy sale de `svc.hoy()` si existe `svc`; si no, de `datetime.now(ZoneInfo(settings.tz)).date()`.
- [ ] **Paso 4:** `python -m pytest -q` y `PYTHONPATH=. python tools/gen_api_doc.py` → pasan y `docs/API.md` lista las 4 rutas.
- [ ] **Paso 5:** commit.

### Tarea 7: frontend — formulario y botones

**Archivos:**
- Crear: `frontend/src/js/08-gestion.js`
- Modificar: `frontend/src/js/00-core.js` (`Api.post`), `frontend/src/js/05-main.js` (carga `A.Gestion.cargar()` antes de la primera vista), `frontend/src/js/07-excepciones.js`, `frontend/src/js/02-data.js` (`COLS_EQUIPO`), `frontend/src/js/03-views.js` (la Cola), `frontend/src/js/04-mfa.js` (`COLS`), `frontend/src/js/06-parches.js` (`COLS`), `frontend/src/index.template.html`, `frontend/src/css/app.css`

**Interfaces:**
- `Api.post(path, body) -> Promise<any>`: `fetch` con `method: 'POST'`, `credentials: 'same-origin'`, cabeceras `Content-Type: application/json`, `Accept: application/json` y `X-AIOPS-Gestion: 1`. No usa caché, hace `Api.invalidate()` si sale bien y lanza `ApiError(detail, status)` si falla.
- `A.Gestion`:
  - `{ yo: {habilitada, actor, admin}, async cargar() }`. Si `cargar` falla, se queda en `admin: false`.
  - `columna({tipo, afecta, clave: r => string, tenant?: r => string}) -> object | null`: devuelve `null` si no es Admin. Si lo es, una columna "Acción" con el botón `Clasificar / excluir` (`data-action="gestion-nueva"`).
  - `abrirAlta(prefill)`, `abrirExtender(fila)` y `abrirRevocar(fila)` usan `Modal.open({title, render})`. El formulario:
    - lleva `<label>` en cada campo;
    - filtra las clasificaciones por tipo de objeto;
    - ofrece la caducidad como grupo de radios (30, 90, fecha o permanente), con `<input type=date>` solo para "fecha";
    - pide el motivo en un `textarea` con contador de 15 caracteres mínimo;
    - desactiva Guardar mientras envía;
    - muestra el error del servidor en `role="alert"`.
  - Tras guardar: `Modal.close()` y `A.Views[store.get().vista].activate(true)`.
- Pestaña Excepciones (solo si `admin`): botón "Nueva excepción" junto al filtro, y una columna "Acción" con Extender y Revocar en las filas `VIGENTE` o `POR_VENCER`.
- Listas con columna de acción (solo si `admin`), añadida al construir el grid o el modal con `cols.concat(A.Gestion.columna(...) || [])`:
  - `COLS_EQUIPO` y la Cola: `{tipo: 'EQUIPO', afecta: 'compliance', clave: r => r.host}`.
  - Parches: `{tipo: 'EQUIPO', afecta: 'parches', clave: r => r.host}`.
  - MFA: `{tipo: 'USUARIO', afecta: 'mfa', clave: r => r.upn, tenant: () => tenantDelDrill}`.

- [ ] **Paso 1:** `Api.post` y `08-gestion.js`. Después, `python frontend/build.py && python frontend/build.py --check` → OK.
- [ ] **Paso 2:** botones en la pestaña y en las listas. `python frontend/build.py --check` → OK.
- [ ] **Paso 3:** `python -m pytest -q` → pasa.
- [ ] **Paso 4: verificación visual** a 1440 px con el demo y `fetch` simulado para `/api/gestion/yo` (Admin) y los POST:
  - el formulario se abre ya relleno desde una lista de equipos y desde una de MFA;
  - las clasificaciones cambian según el tipo;
  - "fecha" muestra el selector de fecha;
  - un motivo corto no deja enviar;
  - un 409 se ve en el aviso;
  - sin Admin no aparece ningún botón.
- [ ] **Paso 5:** commit.

### Tarea 8: documentación y entrega

**Archivos:**
- Modificar: `docs/DISENO_EXCEPCIONES.md` (estado de E2 y enlace a este plan), `CLAUDE.md` §10.7, `docs/OPERACION.md` (cómo activar la gestión: login con `03`, ejecutar `10`, variables y requisito del proxy)

- [ ] **Paso 1:** documentar.
- [ ] **Paso 2:** `python -m pytest -q`, `python frontend/build.py --check` y `PYTHONPATH=. python tools/gen_api_doc.py` → todo pasa y `docs/API.md` está al día.
- [ ] **Paso 3:** commit. El push y el PR solo con aprobación del usuario.

## Qué no cubre este plan

- oauth2-proxy con Entra ID (fase de §9.1). Mientras no exista, la gestión está apagada y las altas siguen por SQL.
- Operators que proponen y `aprobado_por` / `aprobado_en`: después del login por grupos.
- Retirar `DESCRIPCION_EXCLUIDAS`: es un cambio aparte, según §8 del diseño.
