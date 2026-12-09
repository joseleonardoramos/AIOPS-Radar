# Login LDAPS con roles por grupo de AD · Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** El dashboard autentica a cada persona de TI contra el Domain Controller por LDAPS, da el rol (Admin/Viewer) por grupo de AD y usa ese usuario como identidad de la gestión de excepciones.

**Architecture:** Un módulo `app/ldap_auth.py` valida usuario, clave y grupos (con una fábrica de conexiones inyectable para probarlo sin servidor). Un módulo `app/sesion.py` firma y verifica la cookie (HMAC, sin estado en el servidor). El middleware existente cambia de Basic a sesión cuando `LDAP_SERVIDORES` tiene valor; `gestion.actor/es_admin` leen la sesión. El frontend muestra un formulario ante un `401`.

**Tech Stack:** FastAPI, `ldap3` (única dependencia nueva), HMAC de la biblioteca estándar, JS sin dependencias, pytest.

**Spec:** `docs/superpowers/specs/2026-12-09-login-ldap-design.md` (aprobado el 2026-12-09). Léelo entero antes de empezar.

## Global Constraints

- Rama `fase-l-login-ldap`; **nunca** `push`, merge a `main` ni PR sin aprobación del usuario (CLAUDE.md §14).
- Commits con `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- TDD: cada comportamiento nuevo con su prueba vista fallar antes del código. Suite completa (`python -m pytest -q`, ~2 min; correr con `timeout` alto) verde al terminar cada tarea.
- Una dependencia nueva: `ldap3`. Importarla **solo dentro** de la fábrica de conexión real, para que las pruebas no la necesiten.
- Sin `LDAP_SERVIDORES`, todo se comporta como hoy (Basic o abierto): `tests/test_dashboard_infra.py` línea ~160 debe seguir pasando sin cambios.
- Falla cerrado: con `LDAP_SERVIDORES` puesto, falta de `SESION_SECRETO` (≥32 caracteres), `LDAP_BASE_DN`, `LDAP_GRUPO_ADMIN_DN` o `LDAP_GRUPO_VIEWER_DN` → `load_settings` lanza `ValueError` y la app no arranca.
- Nunca registrar, devolver ni guardar la clave. El log de intentos lleva usuario e IP.
- Archivos con finales de línea mixtos: editar con reemplazo de bytes que respete `\r\n` (ver historial de P3). No cambiar finales de línea de archivos existentes.
- Frontend solo en `frontend/src/`, luego `make frontend` y `python frontend/build.py --check`. Paleta y accesibilidad de `docs/UI_IDENTIDAD_VISUAL.md`; no tocar ids que usan las pruebas.
- Variable nueva ⇒ `.env.ejemplo`, `docker-compose.yml` y `tests/test_deploy_files.py` (CLAUDE.md §11). Endpoint nuevo ⇒ `make api-doc` (la prueba `test_api_md_esta_al_dia_con_los_endpoints` lo exige).
- Cookie: `aiops_sesion`, `HttpOnly`, `SameSite=Strict`, `Path=/`, `Secure` cuando `Settings.hsts` es true.

## Review Focus

Entradas o condiciones que el spec implica y que ninguna prueba "feliz" cubre; cada una tiene su prueba en la tarea indicada.

1. **Clave vacía** (bind anónimo de LDAP "exitoso"): debe rechazarse sin llamar al DC. → Task 2.
2. **Inyección en el filtro LDAP** (`*)(uid=*`, paréntesis, `\`): el usuario se valida por regex y se escapa en los filtros. → Task 2.
3. **Cookie manipulada, vencida o firmada con otro secreto**: `401`, nunca un rol escalado. → Task 1.
4. **Cuenta correcta pero sin grupo**: `403`, no `200`. DC caído ≠ clave mala (`503` vs `401`). → Task 2 y 3.
5. **Modo login ignora cabeceras de proxy** (`X-Auth-Request-Email`) y `/docs`, `/openapi.json` exigen sesión; `/healthz` y estáticos siguen públicos. → Task 4.

## File Structure

| Archivo | Responsabilidad |
|---|---|
| `app/sesion.py` (nuevo) | Firmar y verificar el token de sesión |
| `app/ldap_auth.py` (nuevo) | `Directorio`: validar usuario/clave/grupos contra el DC |
| `app/auth.py` (nuevo) | `LimitadorIntentos` y el router `/api/login`, `/api/logout`, `/api/sesion` |
| `app/config.py` | Campos y validación de las variables nuevas |
| `app/main.py` | Crear `Directorio` y `LimitadorIntentos` en `app.state`; incluir el router |
| `app/middleware.py` | Modo login: sesión en vez de Basic |
| `app/gestion.py`, `app/gestion_routes.py` | `actor`, `es_admin`, `/api/gestion/yo` leen la sesión |
| `frontend/src/js/00-core.js`, `05-main.js`, `index.template.html` (+ CSS existente) | Formulario de login, usuario y «Cerrar sesión» |
| `requirements-dashboard.txt`, `docker-compose.yml`, `.env.ejemplo`, docs | Despliegue |
| `tests/test_sesion.py`, `test_ldap_auth.py`, `test_login_api.py` (nuevos) | Pruebas |

---

### Task 1: Configuración y sesión firmada

**Files:**
- Modify: `app/config.py` (clase `Settings`, `load_settings`)
- Create: `app/sesion.py`
- Test: `tests/test_sesion.py`

**Interfaces:**
- Produces, en `Settings` (todas con `_get`, que ya acepta `*_FILE`): `ldap_servidores: tuple[str, ...] = ()`, `ldap_puerto: int = 636`, `ldap_ca_file: str = ""`, `ldap_sufijo_upn: str = "elcatador.local"`, `ldap_base_dn: str = "DC=elcatador,DC=local"`, `ldap_grupo_admin_dn: str = ""`, `ldap_grupo_viewer_dn: str = ""`, `sesion_secreto: str = ""`, `sesion_horas: int = 8`, `login_max_fallos: int = 5`, `login_bloqueo_min: int = 15`, y la propiedad `modo_login -> bool` (`bool(ldap_servidores)`).
- Produces, en `app/sesion.py`: `emitir(usuario: str, rol: str, secreto: str, horas: int, ahora: float | None = None) -> str` y `leer(token: str, secreto: str, ahora: float | None = None) -> tuple[str, str] | None` (`(usuario, rol)` o `None` si la firma, el formato, el rol (`admin`/`viewer`) o la expiración no valen).

- [ ] **Step 1: Escribir las pruebas que fallan** en `tests/test_sesion.py`: `test_emitir_y_leer_devuelven_usuario_y_rol`; `test_token_vencido_se_rechaza` (`ahora` posterior a `exp`); `test_token_con_otro_secreto_se_rechaza`; `test_token_manipulado_no_escala_el_rol` (cambiar `viewer` por `admin` en el cuerpo base64 sin recalcular la firma ⇒ `None`); `test_basura_y_vacio_dan_none` (`""`, `"x"`, `"a.b"`, base64 inválido); `test_rol_desconocido_se_rechaza`; `test_load_settings_modo_login_falla_cerrado` (parametrizada: con `LDAP_SERVIDORES=dc1` y faltando cada una de `SESION_SECRETO`, `LDAP_GRUPO_ADMIN_DN`, `LDAP_GRUPO_VIEWER_DN` ⇒ `ValueError`; secreto de menos de 32 caracteres ⇒ `ValueError`); `test_load_settings_sin_ldap_no_exige_nada` (entorno vacío ⇒ `modo_login` falso); `test_load_settings_lee_los_valores_y_el_secreto_de_archivo` (con `SESION_SECRETO_FILE` apuntando a un archivo temporal).
- [ ] **Step 2: Verificar que fallan.** Run: `python -m pytest -q tests/test_sesion.py`. Expected: FAIL (módulo y campos no existen).
- [ ] **Step 3: Implementar** los campos y la validación en `app/config.py` y `app/sesion.py`. Token = `base64url(json{"u","r","e"})` + `.` + `base64url(HMAC-SHA256)`; comparar con `hmac.compare_digest`. `ldap_servidores` se parte por comas, sin espacios ni vacíos; `ldap_puerto`/`sesion_horas`/`login_*` usan el helper `num` existente.
- [ ] **Step 4: Verificar.** Run: `python -m pytest -q tests/test_sesion.py` y luego la suite completa. Expected: todo PASS.
- [ ] **Step 5: Commit.** `git add app/config.py app/sesion.py tests/test_sesion.py` · `git commit -m "L-1: configuración del login y sesión firmada"`.

---

### Task 2: Directorio LDAP

**Files:**
- Create: `app/ldap_auth.py`
- Test: `tests/test_ldap_auth.py`

**Interfaces:**
- Consumes: `Settings` de Task 1.
- Produces: `class ResultadoLogin` (dataclass: `ok: bool`, `usuario: str = ""`, `rol: str = ""`, `motivo: str = ""`) con `motivo` ∈ `{"", "credenciales", "sin_permiso", "no_disponible", "entrada_invalida"}`; `class Directorio` con `__init__(self, s: Settings, fabrica=None)` y `autenticar(self, usuario: str, clave: str) -> ResultadoLogin`. `fabrica(servidor: str, usuario_bind: str, clave: str) -> conexion` devuelve un objeto con `.search(base, filtro, attributes=...) -> bool`, `.entries` (cada una con `.entry_dn`) y `.unbind()`, y lanza `ErrorCredenciales` si el bind falla por clave o cuenta, o `ErrorRed` si el DC no responde. `ErrorCredenciales` y `ErrorRed` se definen en el módulo. La fábrica por defecto (`_fabrica_ldap3`) es la única que importa `ldap3`: `Server(host, port, use_ssl=True, tls=Tls(validate=CERT_REQUIRED, ca_certs_file=ca or None), get_info=NONE)`, `Connection(..., auto_bind=True, receive_timeout=10)`; traduce `LDAPBindError`/`LDAPInvalidCredentialsError` a `ErrorCredenciales` y los demás `LDAPException`/`OSError` a `ErrorRed`.

- [ ] **Step 1: Escribir las pruebas que fallan** con una fábrica falsa que registra llamadas y filtros: `test_clave_vacia_no_llama_al_dc` (Review Focus 1: ni espacios); `test_usuario_con_caracteres_de_filtro_se_rechaza_como_entrada_invalida` (`"a)(uid=*"`, `"*"`, `"a\\b"`, 65 caracteres; la fábrica no se llama); `test_usuario_simple_arma_upn_con_el_sufijo` (bind como `jramos@elcatador.local`) y `test_usuario_con_arroba_se_usa_tal_cual`; `test_admin_si_esta_en_el_grupo_admin`; `test_viewer_si_solo_esta_en_el_grupo_viewer`; `test_admin_gana_si_esta_en_ambos`; `test_sin_grupo_es_sin_permiso` (clave correcta, ningún grupo; Review Focus 4); `test_el_filtro_de_grupo_usa_la_regla_de_cadena_y_escapa` (el filtro contiene `1.2.840.113556.1.4.1941` y el DN del usuario escapado; el DN del grupo va como base de búsqueda); `test_clave_mala_es_credenciales`; `test_dc_caido_pasa_al_siguiente_y_si_todos_fallan_es_no_disponible` (dos servidores; el primero `ErrorRed`, el segundo responde ⇒ ok; los dos caen ⇒ `no_disponible`); `test_clave_mala_en_el_primer_dc_no_prueba_el_segundo` (`ErrorCredenciales` corta, para no contar fallos de más en AD); `test_el_usuario_devuelto_va_en_minusculas_sin_sufijo` (`JRamos@elcatador.local` ⇒ `jramos`).
- [ ] **Step 2: Verificar que fallan.** Run: `python -m pytest -q tests/test_ldap_auth.py`. Expected: FAIL.
- [ ] **Step 3: Implementar** `Directorio.autenticar`. Regex de entrada `^[A-Za-z0-9._@-]{1,64}$`; clave vacía o solo espacios ⇒ `entrada_invalida` sin tocar la red. Membresía por grupo: con la conexión ya autenticada, `search(base=<DN del grupo>, filtro="(&(objectClass=group)(member:1.2.840.113556.1.4.1941:=<DN del usuario escapado>))", attributes=["cn"])`; el DN del usuario sale de un `search` previo en `ldap_base_dn` con `(&(objectClass=user)(userPrincipalName=<bind escapado>))`. Usar `ldap3.utils.conv.escape_filter_chars` importado dentro de la función real; si no hay `ldap3` instalado, definir un `_escapar` local equivalente (`\`, `*`, `(`, `)`, NUL) para que las pruebas no lo necesiten.
- [ ] **Step 4: Verificar.** Run: `python -m pytest -q tests/test_ldap_auth.py` y la suite completa. Expected: PASS.
- [ ] **Step 5: Commit.** `git commit -m "L-2: directorio LDAPS con roles por grupo"` (con `app/ldap_auth.py` y su prueba).

---

### Task 3: Límite de intentos y endpoints de sesión

**Files:**
- Create: `app/auth.py`
- Modify: `app/main.py` (crear `app.state.directorio` solo si `s.modo_login`, `app.state.limitador`, e `include_router(auth_router)`), `docs/API.md` (regenerar con `make api-doc`)
- Test: `tests/test_login_api.py`

**Interfaces:**
- Consumes: `Directorio`/`ResultadoLogin` (Task 2), `sesion.emitir/leer` (Task 1), `gestion.verificar_csrf` (existente).
- Produces: `class LimitadorIntentos` con `__init__(self, max_fallos: int, bloqueo_min: int, reloj=time.monotonic)`, `bloqueado(self, *claves: str) -> bool`, `fallo(self, *claves: str) -> None`, `exito(self, *claves: str) -> None`; `router` con `POST /api/login` (cuerpo `{usuario, clave}` ⇒ `200 {usuario, rol}` + cookie), `POST /api/logout` (borra la cookie, `204`), `GET /api/sesion` (`{login_habilitado: bool, usuario: str | None, rol: str | None}`); `def usuario_de_sesion(request) -> tuple[str, str] | None` (lee y verifica la cookie con los datos de `request.app.state.settings`).
- Respuestas: entrada inválida o `credenciales` ⇒ `401 "Usuario o contraseña incorrectos"` (mismo texto para ambas); `sin_permiso` ⇒ `403`; `no_disponible` ⇒ `503`; bloqueo ⇒ `429`, **sin** llamar al directorio; CSRF fallido ⇒ `403`. Con el modo login apagado, `POST /api/login` ⇒ `404` y `GET /api/sesion` ⇒ `{login_habilitado: false, usuario: null, rol: null}`.

- [ ] **Step 1: Escribir las pruebas que fallan** con `TestClient` y un `Directorio` falso (objeto con `autenticar`) en `app.state`: `test_login_correcto_pone_cookie_httponly_samesite_strict_y_devuelve_rol`; `test_cookie_secure_solo_con_hsts`; `test_login_sin_csrf_es_403_y_no_consulta_el_directorio` (sin cabecera, sin JSON, `Origin` ajeno); `test_credenciales_malas_y_entrada_invalida_dan_el_mismo_401_y_texto`; `test_sin_permiso_es_403`; `test_directorio_caido_es_503`; `test_cinco_fallos_bloquean_con_429_sin_llamar_al_directorio`; `test_el_bloqueo_por_usuario_no_depende_de_mayusculas`; `test_el_bloqueo_por_ip_cubre_usuarios_distintos`; `test_el_exito_limpia_los_fallos`; `test_el_limitador_libera_tras_el_bloqueo` (reloj inyectado); `test_login_apagado_es_404_y_sesion_dice_false`; `test_sesion_devuelve_usuario_y_rol_con_cookie_valida`; `test_logout_borra_la_cookie`; `test_el_log_de_login_no_contiene_la_clave` (usar `caplog`); `test_la_clave_no_aparece_en_ninguna_respuesta`.
- [ ] **Step 2: Verificar que fallan.** Run: `python -m pytest -q tests/test_login_api.py`. Expected: FAIL.
- [ ] **Step 3: Implementar** `app/auth.py` y el cableado en `app/main.py`; IP del cliente de `request.client.host` (no de cabeceras: no hay proxy de confianza). Contadores en `dict` con expiración; limpiar entradas vencidas en cada consulta.
- [ ] **Step 4: Regenerar y verificar.** Run: `make api-doc` (o `PYTHONPATH=. python tools/gen_api_doc.py`), luego `python -m pytest -q tests/test_login_api.py` y la suite completa. Expected: PASS, incluida `test_api_md_esta_al_dia_con_los_endpoints`.
- [ ] **Step 5: Commit.** `git commit -m "L-3: endpoints de sesión y límite de intentos"`.

---

### Task 4: Middleware en modo login e identidad de la gestión

**Files:**
- Modify: `app/middleware.py` (función `install`, `_usuario`), `app/gestion.py` (`actor`, `es_admin`), `app/gestion_routes.py` (`yo`)
- Test: `tests/test_login_api.py` (ampliar)

**Interfaces:**
- Consumes: `usuario_de_sesion` (Task 3).
- Produces: en modo login, `request.state.user`/`request.state.rol` salen de la cookie; `gestion.actor(request, s)` devuelve `request.state.user` si `s.modo_login` (si no, la lógica actual) y `gestion.es_admin(correo, s, rol=None)` pasa a aceptar el rol: en modo login es `rol == "admin"`. `/api/gestion/yo` añade `usuario` y `rol`.

- [ ] **Step 1: Escribir las pruebas que fallan** (cliente con el app completo, modo login, directorio falso): `test_sin_sesion_api_es_401_json_sin_www_authenticate`; `test_docs_y_openapi_exigen_sesion` (Review Focus 5); `test_healthz_readyz_estaticos_y_login_son_publicos`; `test_las_cabeceras_de_proxy_se_ignoran_en_modo_login` (con sesión viewer y `X-Auth-Request-Email: <admin de GESTION_ADMINS>` el POST de gestión sigue en 403; sin sesión esa cabecera no autentica); `test_cookie_vencida_o_manipulada_es_401`; `test_viewer_ve_la_api_y_recibe_403_al_crear_excepcion`; `test_admin_crea_una_excepcion_y_creado_por_es_su_usuario` (leer `creado_por` en la SQLite de la prueba; reutilizar `conn` y `ALTA` de `tests/test_gestion_api.py`); `test_gestion_yo_devuelve_usuario_y_rol`; `test_modo_basic_y_abierto_no_cambian` (con `AUTH_BASIC_USER` y sin `LDAP_SERVIDORES`, mismo comportamiento que `test_dashboard_infra.py`); `test_modo_login_gana_a_basic` (con ambos puestos, el Basic no abre).
- [ ] **Step 2: Verificar que fallan.** Run: `python -m pytest -q tests/test_login_api.py`. Expected: FAIL en las nuevas.
- [ ] **Step 3: Implementar.** En `install`: si `settings.modo_login`, ramificar antes del Basic; rutas públicas = `{"/healthz","/readyz","/api/login","/api/sesion"}` y todo lo que **no** empiece por `/api/`, `/docs`, `/redoc` o `/openapi.json`; el resto exige sesión y responde `401` JSON `{"detail": "Sesion requerida"}`. En modo login `_usuario` no lee cabeceras de proxy.
- [ ] **Step 4: Verificar.** Run: `python -m pytest -q tests/test_login_api.py tests/test_dashboard_infra.py tests/test_gestion_api.py` y la suite completa. Expected: PASS.
- [ ] **Step 5: Commit.** `git commit -m "L-4: el middleware y la gestión usan la sesión en modo login"`.

---

### Task 5: Frontend: formulario de entrada y sesión visible

**Files:**
- Modify: `frontend/src/js/00-core.js` (`Api`), `frontend/src/js/05-main.js` (`init`), `frontend/src/js/08-gestion.js` (si usa el `yo`), `frontend/src/index.template.html` y el CSS existente de `frontend/src/css/` (estilos del diálogo, con las variables de la paleta); `static/` se regenera.
- Test: `tests/test_deploy_files.py` (la plantilla trae el diálogo con sus ids) y verificación en navegador.

**Interfaces:**
- Consumes: `GET /api/sesion`, `POST /api/login`, `POST /api/logout` (Task 3).
- Produces: un `<dialog id="dialogo-login">` con `usuario`, `clave`, mensaje de error en un `role="alert"` y botón; `Api` emite el evento `App.onSesionVencida` ante un `401` en `GET` (si `login_habilitado`) para mostrarlo; en el encabezado, `#sesion-usuario` con «usuario · rol» y un botón «Cerrar sesión». Un Viewer no ve los botones de gestión (ya dependen de `/api/gestion/yo`; comprobar que `habilitada && admin` los controla).

- [ ] **Step 1: Escribir la prueba que falla** en `tests/test_deploy_files.py`: `test_la_plantilla_trae_el_dialogo_de_login` (ids `dialogo-login`, `sesion-usuario`; el campo de clave es `type="password"` con `autocomplete="current-password"`; el diálogo tiene `aria-labelledby`).
- [ ] **Step 2: Verificar que falla.** Run: `python -m pytest -q tests/test_deploy_files.py -k login`. Expected: FAIL.
- [ ] **Step 3: Implementar.** En `init`, primero `GET /api/sesion`: si `login_habilitado` y no hay usuario, mostrar el diálogo (sin cargar datos); al entrar, continuar el `init`. `POST` del login con el mismo patrón que `Api.post` (JSON + `X-AIOPS-Gestion: 1`). El texto de error sale de la respuesta; la clave nunca se guarda ni se pone en la URL. Foco al primer campo y `Escape` no cierra el diálogo mientras no haya sesión.
- [ ] **Step 4: Compilar y verificar.** Run: `make frontend` (o `python frontend/build.py`), `python frontend/build.py --check`, `python -m pytest -q` completa. Expected: PASS.
- [ ] **Step 5: Verificar en navegador** (Browser pane, sin tocar datos reales): arrancar la app con un script temporal en el scratchpad que cree `create_app` con `Settings(modo_demo=True, ...)` y un `Directorio` falso que acepte `admin/admin-demo` (admin) y `lector/lector-demo` (viewer). Comprobar: sin sesión aparece el diálogo; clave mala muestra el error; admin ve «Clasificar / excluir»; viewer no; «Cerrar sesión» vuelve al diálogo; con teclado se llega a todo. Reportar qué se comprobó y qué no.
- [ ] **Step 6: Commit.** `git add frontend/src static tests/test_deploy_files.py` · `git commit -m "L-5: formulario de login y sesión visible"`.

---

### Task 6: Despliegue, documentos y CLAUDE.md

**Files:**
- Modify: `requirements-dashboard.txt` (`ldap3>=2.9,<3`), `docker-compose.yml`, `.env.ejemplo`, `docs/DESPLIEGUE.md`, `docs/OPERACION.md`, `docs/ARQUITECTURA.md`, `docs/DECISIONES.md`, `CLAUDE.md`, `docs/DISENO_EXCEPCIONES.md` (§6, una línea que apunta al login)
- Test: `tests/test_deploy_files.py`

**Interfaces:**
- Produces, en el servicio `dashboard`: `environment` con `LDAP_SERVIDORES`, `LDAP_PUERTO`, `LDAP_CA_FILE`, `LDAP_SUFIJO_UPN`, `LDAP_BASE_DN`, `LDAP_GRUPO_ADMIN_DN`, `LDAP_GRUPO_VIEWER_DN`, `SESION_SECRETO_FILE`, `SESION_HORAS`, `LOGIN_MAX_FALLOS`, `LOGIN_BLOQUEO_MIN` (todas `"${X:-}"` con el defecto del spec donde exista, y `SESION_SECRETO` también); volumen `./certs:/certs:ro`; `extra_hosts` con `"${LDAP_DC_NOMBRE:-dc.invalid}:${LDAP_DC_IP:-192.0.2.1}"` (rango de documentación: inofensivo si no se configura; el usuario pone nombre e IP reales en el `.env`, sin editar el compose).

- [ ] **Step 1: Escribir las pruebas que fallan** en `tests/test_deploy_files.py`: `test_el_dashboard_recibe_las_variables_del_login` (todas, con sus valores por defecto y presentes en `.env.ejemplo`), `test_el_dashboard_monta_certs_en_solo_lectura_y_resuelve_el_dc` (volumen `./certs:/certs:ro`; `extra_hosts` sin `127.0.0.1` ni `localhost`, conservando `test_ningun_servicio_apunta_el_servidor_sql_a_localhost_por_defecto`), `test_ldap3_esta_en_los_requisitos_del_dashboard`, `test_certs_no_entra_a_git_ni_a_la_imagen` (`certs/` en `.gitignore` y `.dockerignore`).
- [ ] **Step 2: Verificar que fallan.** Run: `python -m pytest -q tests/test_deploy_files.py`. Expected: FAIL en las nuevas.
- [ ] **Step 3: Implementar** compose, `.env.ejemplo` (bloque «Login con LDAPS» con las variables y una línea sobre que vacío = login apagado), requisitos e ignorados.
- [ ] **Step 4: Documentar.** `docs/DESPLIEGUE.md`: sección «Login con LDAPS» con la preparación del spec §7 (grupos, DC, CA, secreto), el orden (probar una corrida manual del contenedor antes de recrear el servicio), cómo volver atrás y cómo cerrar todas las sesiones. `docs/OPERACION.md`: tabla de síntomas (503 = DC o certificado, 403 = sin grupo, 429 = bloqueo, cómo ver los intentos en el log). `docs/ARQUITECTURA.md`: el login en el diagrama. `docs/DECISIONES.md`: fila `L-1` (LDAPS por grupo de AD, sin Operator por ahora, sesión sin estado con su límite de revocación). `CLAUDE.md`: §9.1 y P0-4 reflejan el diseño aprobado y su estado; §5 menciona `app/sesion.py`, `app/ldap_auth.py`, `app/auth.py`; `GESTION_ADMINS` queda documentada como solo para el modo sin login.
- [ ] **Step 5: Verificar.** Run: `python -m pytest -q` completa y `python frontend/build.py --check`. Expected: PASS.
- [ ] **Step 6: Commit.** `git commit -m "L-6: despliegue y documentos del login"`.

---

## Cierre

Al terminar las seis tareas: suite completa verde, resumen de **qué no se verificó** (en especial: contra el DC real, el certificado de la CA, los grupos de AD, y el navegador contra datos reales), comandos exactos para `catsrvdkrdvm03`, y preguntar al usuario antes de cualquier merge o push. La activación en producción la hace el usuario con sus grupos, el DC y la CA (spec §7); la gestión de excepciones (`GESTION_SQL_USUARIO`) se enciende solo después de probar el login con un Viewer y un Admin reales.
