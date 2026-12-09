# Login del dashboard con LDAPS contra el Domain Controller · Diseño

> Fase **L** (última). Cumple CLAUDE.md §9.1 y da la identidad que necesita la gestión de excepciones (E2, §9.2).
> Estado: **pendiente de aprobación**. Nada se construye hasta que se apruebe.

## 1. Intención

Hoy todos entran con un usuario y una contraseña compartidos (`AUTH_BASIC_*`), que no identifican a nadie, y la gestión de
excepciones (E2) está apagada porque no hay identidad confiable. Con 3 o 4 personas de TI, cada una entrará con su usuario y
contraseña de Windows. AD valida la contraseña y los **grupos de AD** dan el rol. Cada excepción queda con quién la hizo.

## 2. Objetivos, no objetivos, antiobjetivos

**Objetivos**
- Entrar con usuario de AD (`jramos`, o con su UPN si lo escribe completo) y contraseña, sin guardar contraseñas en el dashboard.
- Dos roles por grupo de AD: **Viewer** (solo mira) y **Admin** (además crea, extiende y revoca excepciones).
- `creado_por` y los registros de log llevan el usuario real.
- Si no hay LDAP configurado, el comportamiento es el de hoy (Basic o abierto): el despliegue no rompe nada.

**No objetivos** (decisiones del usuario o aplazadas)
- Entra ID, oauth2-proxy, RADIUS y MFA de inicio de sesión (el usuario tiene RADIUS "por si acaso"; no se usa).
- Rol **Operator** (propone, otro aprueba): necesita un flujo de aprobación que no existe; con 3 o 4 usuarios de TI no hace falta. Se añade después sin cambiar el login.
- Pantalla de administración de usuarios: los usuarios y roles se manejan en AD.
- Usuario local de emergencia si el DC cae.

**Antiobjetivos** (aunque "funcione", sería un fracaso)
- Guardar, registrar o devolver una contraseña en cualquier sitio.
- Enviar la contraseña por LDAP plano (389) o sin verificar el certificado.
- Un login que permita bloquear cuentas reales del dominio probando contraseñas contra el dashboard.
- Quedar **abierto** si LDAP está mal configurado: debe fallar cerrado.

## 3. Restricciones

- El dashboard sigue leyendo solo `vw_*`; este cambio no toca SQL ni vistas ni el contrato.
- Una dependencia nueva: `ldap3` (Python puro) en `requirements-dashboard.txt`. Sin otras.
- Contenedor endurecido sin cambios (`read_only`, UID 10001, `cap_drop: ALL`).
- Los secretos nuevos aceptan `*_FILE` (P0-3).
- El login no puede romper `/healthz` ni el demo/e2e (que corren sin LDAP).
- Frontend solo en `frontend/src/`; paleta y accesibilidad de `docs/UI_IDENTIDAD_VISUAL.md`.

## 4. Enfoques considerados

| Opción | Qué es | Resultado |
|---|---|---|
| **A. LDAPS contra el DC, roles por grupo de AD** | Ver §5 | **Elegida por el usuario** |
| B. Archivo de usuarios con contraseñas cifradas, administrado por script | Sin AD; el dashboard solo lee el archivo | Descartada: contraseñas nuevas que mantener |
| C. Tabla de usuarios en SQL con pantallas de administración | El dashboard escribe sus propios usuarios | Descartada: mucho código y superficie para 3 o 4 personas |
| D. oauth2-proxy + Entra ID | Login externo | Descartada por el usuario (§9.1) |

El usuario confirmó que LDAPS (636) responde en su DC y que otros equipos ya autentican así.

## 5. Diseño

### 5.1 Modos de autenticación (en este orden)
1. `LDAP_SERVIDORES` con valor → **modo login** (este diseño). Ignora `AUTH_BASIC_*` y las cabeceras de proxy.
2. Si no, `AUTH_BASIC_USER` con valor → Basic compartido, como hoy.
3. Si no, abierto, como hoy (demo, e2e).

**Falla cerrado:** con `LDAP_SERVIDORES` puesto, si falta `SESION_SECRETO`, `LDAP_BASE_DN` o algún grupo, la aplicación **no arranca**.

### 5.2 Variables nuevas (todas en `.env.ejemplo`, el compose y `test_deploy_files.py`)
| Variable | Qué es | Por defecto |
|---|---|---|
| `LDAP_SERVIDORES` | DCs separados por coma; se prueban en orden | vacío (login apagado) |
| `LDAP_PUERTO` | Puerto LDAPS | `636` |
| `LDAP_CA_FILE` | Certificado de la CA interna (dentro del contenedor, p. ej. `/certs/ca.pem`) | vacío = CAs del sistema |
| `LDAP_SUFIJO_UPN` | Sufijo para armar `usuario@sufijo`. Es el nombre DNS del dominio: AD lo acepta para cualquier cuenta, aunque su UPN sea `@elcatador.com` o `@elcatador.local` (ambos existen) | `elcatador.local` |
| `LDAP_BASE_DN` | Dónde buscar al usuario | `DC=elcatador,DC=local` |
| `LDAP_GRUPO_ADMIN_DN` / `LDAP_GRUPO_VIEWER_DN` | DN completos de los grupos (p. ej. `CN=AIOPS-Admins,OU=...`) | obligatorios en modo login |
| `SESION_SECRETO` (o `_FILE`) | Clave para firmar la cookie, 32 bytes o más | obligatoria en modo login |
| `SESION_HORAS` | Duración de la sesión | `8` |
| `LOGIN_MAX_FALLOS` / `LOGIN_BLOQUEO_MIN` | Intentos fallidos y bloqueo | `5` / `15` |

### 5.3 Flujo de entrada
`POST /api/login` con `{usuario, clave}`:
1. Rechazar si el usuario no cumple `^[A-Za-z0-9._@-]{1,64}$` o si la **clave viene vacía** (un bind LDAP con clave vacía es anónimo y "funciona": trampa clásica).
2. Límite de intentos por usuario y por IP **antes** de hablar con AD (§5.5).
3. Bind a LDAPS como `usuario@LDAP_SUFIJO_UPN` (si ya trae `@`, tal cual), verificando el certificado del servidor. Prueba los DC en orden.
4. Con esa misma conexión, comprueba pertenencia a los dos grupos con la regla de cadena `1.2.840.113556.1.4.1941` (incluye grupos anidados). Filtros con `escape_filter_chars`.
5. Rol: **admin** si está en el grupo Admin; **viewer** si está en el de Viewer; si no está en ninguno, **403 "sin permiso"** aunque la clave sea correcta.
6. Cookie de sesión y `200 {usuario, rol}`.

Errores de clave, cuenta deshabilitada, expirada o bloqueada en AD dan **el mismo** mensaje genérico ("Usuario o contraseña incorrectos"): no se revela cuál. DC inalcanzable: 503 "Servicio de acceso no disponible".

### 5.4 Sesión
- Cookie `aiops_sesion` = `base64(json{u, rol, exp})` + HMAC-SHA256 con `SESION_SECRETO`. `HttpOnly`, `SameSite=Strict`, `Path=/`, `Secure` cuando el dashboard va por HTTPS (mismo criterio que `HSTS`).
- Sin estado en el servidor: no hay tabla ni archivo de sesiones; vale con varios workers y tras reiniciar.
- `POST /api/logout` borra la cookie. `GET /api/sesion` dice `{login_habilitado, usuario, rol}`.
- **Límite conocido:** la sesión no se puede revocar en el servidor y el rol se fija al entrar. Si alguien sale del grupo, pierde el acceso **al terminar su sesión** (hasta `SESION_HORAS`), no al instante. Quien necesite cortar antes cambia `SESION_SECRETO` y reinicia (cierra todas las sesiones).
- `POST /api/login` y `/api/logout` exigen las mismas tres comprobaciones CSRF de `gestion.verificar_csrf` (JSON, cabecera `X-AIOPS-Gestion: 1`, `Origin` del mismo host).

### 5.5 Intentos fallidos
Contadores en memoria por usuario (minúsculas) y por IP; `LOGIN_MAX_FALLOS` fallos seguidos bloquean 15 minutos y responden `429` sin consultar AD, así el dashboard no puede provocar el bloqueo de cuentas del dominio. **Límite:** el contador es por worker, así que con 2 workers el tope real es hasta el doble; aceptable porque la política de AD sigue siendo la última barrera. Cada intento (ok o fallo) se registra con usuario e IP, **nunca** con la clave.

### 5.6 Integración con lo que existe
- **Middleware (`app/middleware.py`):** en modo login, `/api/*`, `/docs`, `/redoc` y `/openapi.json` exigen sesión válida (`401` JSON, sin `WWW-Authenticate`, para no abrir el cuadro del navegador); `/healthz`, `/readyz`, `/api/login`, `/api/sesion` y los estáticos (HTML, JS, CSS; no contienen datos) son públicos. `request.state.user` y `request.state.rol` salen de la cookie; las cabeceras de proxy se **ignoran** en modo login (evita suplantación).
- **Gestión (`app/gestion.py`):** `actor()` devuelve el usuario de la sesión en modo login; `es_admin()` es `rol == "admin"`. Fuera del modo login, todo igual que hoy (`GESTION_ADMINS`, `CONFIAR_CABECERAS_PROXY`). `/api/gestion/yo` añade `usuario` y `rol`.
- **Auditoría:** `creado_por`, `revocado_por` y los eventos guardan el nombre de AD en minúsculas (`jramos`), no el correo.
- **Frontend (`frontend/src/js`):** la capa `Api` ante un `401` muestra un formulario de usuario y clave (accesible, sobre la paleta actual); al entrar recarga la vista. Cabecera con usuario, rol y «Cerrar sesión». Un Viewer no ve los botones de gestión (ya dependen de `/api/gestion/yo`).
- **Contenedor y compose:** `extra_hosts` con la IP de cada DC; `./certs:/certs:ro` en el dashboard (ya existe como opción comentada en el pipeline); variables nuevas.
- **Tests:** la lógica LDAP se prueba con el modo simulado de `ldap3` (`MOCK_SYNC`), sin servidor real; el middleware, la sesión (firma, expiración, manipulación), los límites y el CSRF con el cliente de pruebas de FastAPI.

## 6. Qué decide quien construye
Nombre de la cookie, formato interno del token, mensajes exactos, tamaño de los contadores, estructura del formulario, orden de los archivos nuevos (`app/auth.py` es lo previsto).

## 7. Preparación del usuario (fuera del código)
1. Crear en AD los grupos `AIOPS-Admins` y `AIOPS-Viewers` y meter a las 3 o 4 personas. Pasar los DN completos.
2. Dar los nombres/IP de los DC y el certificado de la CA interna en formato PEM, para `./certs/ca.pem`.
3. Generar `SESION_SECRETO` y guardarlo en `./secretos/` (P0-3).

## 8. Despliegue y riesgo
- Se activa solo al poner `LDAP_SERVIDORES` en el `.env`; hasta entonces nada cambia. Para volver atrás: vaciarla y `docker compose up -d`.
- Antes de activar la gestión de excepciones (`GESTION_SQL_USUARIO`) hay que verificar el login con un Viewer y un Admin reales.
- Riesgo principal: un error de certificado o de grupos impide entrar a todos. Mitigación: probar primero con la variable en una corrida manual del contenedor antes de recrear el servicio del dashboard.
