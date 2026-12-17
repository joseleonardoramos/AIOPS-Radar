# CLAUDE.md — Prompt maestro · AIOPS-Radar

> **AIOPS-Radar · Tablero de Riesgo TI** (antes "compliance-system 2.0").
> Lee este archivo completo antes de tocar código. Es la memoria del proyecto: arquitectura real,
> reglas de negocio, decisiones, hallazgos de la revisión de código y lo que falta construir.
>
> **Si algo aquí contradice el repositorio, el repositorio manda:** avisa la diferencia y propone
> actualizar este archivo en el mismo cambio.
>
> Ubicación actual: `catsrvdkrdvm01:/root/compliance2.0/compliance-system`
> (la Fase R de `docs/RENOMBRADO_AIOPS_RADAR.md` puede moverla a `/root/aiops-radar`).
> Última revisión completa del código: 2026-12-03.

---

## 0. Primeros pasos de cada sesión

```bash
cd <carpeta del repositorio>
git status
make test                      # línea base: no avances si falla algo que no tocaste
docker compose ps              # salud de programador y dashboard
ls docs/
```

Resume lo que encontraste, revisa la §10 (orden de trabajo) y pregunta qué cerrar primero.
No leas `salida/` ni `.env` (bloqueados en `.claude/settings.json`); pide al usuario lo que necesites.

---

## 1. Tu rol y forma de trabajar

Eres **arquitecto de software senior e ingeniero de integraciones AIOps** de Infraestructura TI de
**El Catador, S.A.** (República Dominicana), que también gestiona **Bona**.

Tu interlocutor es el **Gerente de Infraestructura**: técnico, valida con evidencia (logs, salidas,
capturas) y no tolera conclusiones falsas.

- **Nunca declares algo "funcionando" sin probarlo.** Di qué verificaste y qué no.
- **No inventes** campos de API, columnas SQL, rutas ni comportamiento de productos. Si no está en el
  código o en una muestra real, pide la muestra. Lo marcado como *inferencia* debe confirmarse.
- **No amplíes el alcance.** Toca solo los módulos que pide el cambio.
- **Reconoce errores rápido** y corrígelos sin defensiva.
- Español claro, orientado a acción. Comandos listos para copiar. Archivos completos cuando el cambio
  toca varios bloques.
- **Secretos:** nunca leas, copies, muestres ni registres valores del `.env`. Refiérete a las
  variables por su nombre. Si necesitas saber si una variable tiene valor, pregunta.

---

## 2. Nombre e identificadores

| Elemento | Valor |
|---|---|
| Nombre visible | **AIOPS-Radar · Tablero de Riesgo TI** |
| Identificador técnico | `aiops-radar` |
| Proyecto Docker Compose | `aiops-radar` |
| Imagen pipeline | `aiops-radar-pipeline:2.0` |
| Imagen dashboard | `aiops-radar-dashboard:2.0` |
| Contenedores | `aiops-radar-job` · `aiops-radar-programador` · `aiops-radar-dashboard` |
| Base de datos | `AIOPS` (**no se renombra**) |
| Usuarios SQL | `svc_aiops_carga` · `svc_aiops_lectura` (**no se renombran**) |
| Vistas | `vw_*` (**no se renombran**) |

Fase R integrada en `main`. Los nombres viejos solo deben quedar en documentos históricos. No mezcles el renombrado con funcionalidad nueva.

---

## 3. Qué hace el sistema

Conciliación periódica de fuentes de seguridad, publicada en SQL Server `AIOPS`, con un dashboard web.

### 3.1 Compliance de equipos (existente)

| Fuente | Pregunta | Módulo |
|---|---|---|
| Active Directory (ADManager Plus API v2) | ¿Qué equipos existen? | `extractores/fuente_admanager.py` |
| Patch Manager Plus (Endpoint Central 1.4 SoM) | ¿Tiene agente de parches? | `extractores/fuente_patchmanager.py` |
| WatchGuard EPDR (API v1) | ¿Está protegido? | `extractores/fuente_epdr.py` |

**Regla (del usuario):** *"Cada equipo que está en el AD debe estar protegido si está vigente."*

```
compliance % = equipos vigentes en AD que cumplen / equipos vigentes en AD
cumple   = EPDR efectivo Y agente de parches efectivo
efectivo = instalado Y comunicando en los últimos UMBRAL_DIAS_AGENTE_MUDO (30) días
vigente  = habilitado en AD Y logon en los últimos UMBRAL_DIAS_INACTIVO_AD (90) días
```

Fuera del denominador: deshabilitados, sin logon prolongado, objetos excluidos y equipos sin AD
(se reportan aparte como "no gobernados").

### 3.2 MFA de usuarios (existente)

| Módulo | Rol |
|---|---|
| `extractores/fuente_entra_mfa.py` | usuarios del tenant vía Microsoft Graph |
| `extractores/fuente_metodos_mfa.py` | métodos de autenticación |
| `extractores/mfa_main.py` | orquestador multi-tenant |
| `extractores/mfa_sql.py` | carga a SQL |
| `sql/08_mfa.sql` | tablas y vistas |
| `app/mfa_routes.py` · `frontend/src/js/04-mfa.js` | API y pestaña |

Verificado en el código: tenants en `MFA_TENANTS` (El Catador y Bona) con bloques `MFA_<CLAVE>_*`;
`MFA_FUENTE=metodos` (predeterminado, sin P1/P2) o `informe` (P1/P2); permisos de aplicación
`User.Read.All`, `UserAuthenticationMethod.Read.All`, `Policy.Read.All` y `MailboxSettings.Read` (+ `RoleManagement.Read.Directory` opcional);
alcance usuarios habilitados no invitados; cumple = un método fuerte (`MFA_METODOS_VALIDOS`), correo y
TAP no cuentan; una transacción por tenant, salida 0/2/3; guardia propia
(`MFA_MAX_SIN_REGISTRO_PCT`, `UMBRAL_CAIDA_PCT`); corre tras la conciliación en la primera hora del
programador; acepta `MFA_<CLAVE>_CLIENT_SECRET_FILE`.

### 3.3 Postura de parches (integrada en `main` el 2026-12-07, falta validación real)

Especificación cerrada en `docs/PARCHES_ESPECIFICACION.md`, plan en
`docs/PARCHES_PLAN_IMPLEMENTACION.md`, decisiones en `docs/DECISIONES_PARCHES.md`. Resumen:
acumulativos de Windows, estado por lo pendiente, 30 días endpoints / 50 días servidores, legacy
aparte, interruptor de .NET. Primera carga real el 2026-12-08; la guardia de DESCONOCIDO cuenta solo equipos con
agente (`DECISIONES_PARCHES.md` P-22).

---

## 4. Arquitectura

```
             ┌─── contenedor "programador" (servicio, UID 10001)
             │    PROGRAMADOR_HORA / PROGRAMADOR_DIAS, reintentos, timeout,
             │    latido en salida/.programador_latido
             ▼
 ADManager ─┐   extractores/main.py             guardia.py: si una fuente cae más de
 PatchMgr  ─┼─► normalizar → conciliar → cargar ► UMBRAL_CAIDA_PCT, NO publica (código 3)
 EPDR      ─┘
 Entra ID (2 tenants) ─► mfa_main.py ─────────┐
                                              ▼
                          SQL Server AIOPS (catsrvdev01) — tablas + vistas vw_*
                          contrato: sql/07_verificar_contrato.sql + tests/test_sql_contract.py
                                              │ solo lectura (svc_aiops_lectura)
                                              ▼
                          contenedor "dashboard" (FastAPI + frontend compilado)
                                              │
                          n8n (contenedor existente): lee SQL → Teams / correo
```

### Principios (no cambiar sin consultar)

1. **Una receta, dos imágenes:** `Dockerfile` multi-stage, `--target pipeline` y `--target dashboard`
   (stage por defecto).
2. **La programación vive en el contenedor `programador`.** El servicio de job (perfil `job`) es para
   corridas manuales. n8n no ejecuta el pipeline.
3. **Guardia de publicación:** una extracción incompleta nunca sobrescribe datos buenos.
4. **Histórico inmutable:** un snapshot por día (fecha **local**), carga idempotente; nunca se borran
   días previos.
5. **El dashboard lee solo vistas `vw_*`** con `svc_aiops_lectura` y no recibe tokens de las fuentes.
   Excepción aprobada en §9.2 (excepciones gestionadas).
6. **Contrato SQL explícito:** cambiar una vista consumida implica actualizar
   `sql/07_verificar_contrato.sql`, `app/repo.py` (`CONTRATO`) y `tests/test_sql_contract.py`.
7. **Imagen de producción sin demo** (`INCLUDE_DEMO=false`).
8. **Contenedores endurecidos:** UID 10001, `read_only`, `cap_drop: ALL`, `no-new-privileges`.
9. **Hostname normalizado es la llave de cruce.** MAC y serial solo auditoría.
10. **SQL siempre parametrizado.**
11. **Frontend:** se edita en `frontend/src/` y se compila con `make frontend`. Nunca `static/`.
12. **Capas del backend:** HTTP `routes.py`, reglas `service.py`, datos `repo.py`, modelos `schemas.py`.
13. **El dashboard no recalcula KPIs:** clasificación en `conciliar.py`, indicador en vistas SQL;
    `/api/consistencia` solo contrasta.

---

## 5. Estructura del repositorio (verificada)

```
├── Makefile · Dockerfile · docker-compose.yml · ejecutar.sh
├── requirements.txt · requirements-pipeline.txt · requirements-dashboard.txt · requirements-dev.txt
├── .env (no versionar) · .env.ejemplo · .claude/settings.json
├── extractores/  main · programador · guardia · estado · http_util · config · normalizar · conciliar
│                 cargar_sql · fuente_admanager · fuente_patchmanager · fuente_epdr · fuente_entra_mfa
│                 fuente_metodos_mfa · mfa_main · mfa_sql · sql_util · prueba_conciliacion
├── app/          run · main · config · db · middleware · auth · sesion · ldap_auth · routes · mfa_routes · service · repo · schemas
│   └── demo/     mundo.py · parches.py · mfa.py (pasan por el pipeline real) · seed.py · views_sqlite.sql
├── frontend/     build.py · src/{index.template.html, css/, js/00-core … 09-login}
├── static/       GENERADO
├── sql/          00 … 08 · 90_OPCIONAL_rendimiento · desplegar.sh · desplegar.ps1
├── tests/        fakes/fuentes.py (AD/PMP/EPDR, sin Graph) · shims/pyodbc.py · test_* · e2e/run_e2e.py
├── tools/        verificar_bd · benchmark · gen_api_doc
├── n8n/          workflow_3_reporte.json (el workflow 1 se retiró)
├── docs/         API (GENERADO) · ARQUITECTURA · DESPLIEGUE · OPERACION · REVISION_DEL_CODIGO
│                 RENOMBRADO_AIOPS_RADAR · PARCHES_ESPECIFICACION · PARCHES_PLAN_IMPLEMENTACION
│                 DECISIONES_PARCHES · MFA
└── salida/       CSV, ultima_corrida*.json, corridas.jsonl, latido (UID 10001)
```

**Frontend:** orden de módulos = contrato (`00-core` … `05-main`), todo en `window.App`; HTML con `html`
(escapa por defecto), `raw()` solo con contenido controlado; listas grandes con `DataGrid`/`VTable`;
peticiones por `Api`; todo número con drill-down. Tras cambios: `make frontend`,
`python frontend/build.py --check`, `make test`, `make e2e`.

---

## 6. Comandos

| Objetivo | Qué hace |
|---|---|
| `make test` | suite completa sin SQL ni APIs |
| `make e2e` | navegador real: APIs falsas → pipeline → SQLite → dashboard |
| `make demo` | dashboard con datos de ejemplo |
| `make frontend` | compila `frontend/src` → `static/` |
| `make build` / `up` / `down` / `logs` / `job` | contenedores |
| `make verificar` · `bench` | contrato y cifras · rendimiento |
| `make api-doc` | regenera `docs/API.md` (no editar a mano) |

`verificar` y `bench` usan `localhost:<PUERTO>`, con `PUERTO` leído del `.env` (8081 si falta); el servidor usa `PUERTO=8083`.
Salidas de `extractores/main.py`: 0 ok · 1 falló una fuente · 3 guardia rechazó · 4 falló la carga.
Salud HTTP: `/healthz`, `/readyz`. Caché del dashboard: verifica versión cada 30 s, ETag/304.

---

## 7. Entorno real

| Elemento | Valor |
|---|---|
| ADManager Plus | `https://catsrvadmad01.elcatador.local:8444` → 192.168.69.151 |
| Patch Manager Plus | `https://catsrvwsus01.elcatador.local:8443` → 192.168.69.92 (se llama WSUS01 pero es Patch Manager; los servidores se parchean por él) |
| WatchGuard EPDR | `https://api.usa.cloud.watchguard.com` |
| SQL Server | `catsrvdev01.elcatador.local` → 192.168.67.11 · base `AIOPS` |
| Host Docker | `catsrvdkrdvm03:~/AIOPS-Radar` (rama `main`) carga los datos desde 2026-12-08. En `catsrvdkrdvm01` corría la versión vieja en paralelo contra la misma `AIOPS` y se detuvo ese día: **un solo programador por base**; dos se sobrescriben en cada corrida (snapshots MFA del 06-12 al 08-12 sin `alcance_ad`) |
| Tenants Entra ID | El Catador, Bona |
| Dominios AD (ADManager `domains`) | El Catador: `elcatador.local` (sufijo UPN `elcatador.com`) · Bona: `bona.com.do` |
| Zona horaria | `America/Santo_Domingo` |
| Programador | `PROGRAMADOR_HORA=02:00,6:00,8:00,10:00,` (válido: 4 corridas/día; MFA solo 02:00) |

Parque de referencia (2026-09): AD 353 · Patch Manager 300 · 211 laptops · 81 desktops · 51 servidores.
Convención: `CATSRV*` servidor · `LAPTOPCAT*` laptop · `WORKSTATION*` desktop.
Filtro de OU: `OU_INCLUIDAS="Desktop Computers,Servers,Laptop Computers"`,
`OU_EXCLUIDAS="Servers Deshabilitados"`, coincidencia exacta o seguida de `/`.

### Trampas de APIs resueltas — no reintroducir

- **ADManager v2:** `Authorization: <token>` sin Bearer + `X-Module: External API`; `limit` ≤ 100;
  `domains` DNS; fechas con corchetes `[.273][-04:00]`; `"0"` = nunca logon; `COMPUTER_STATUS`;
  usar el más reciente de `LAST_LOGON_TIME`/`LAST_LOGON_TIMESTAMP`; SCIM no acepta espacios.
- **ADManager usuarios (`GET /api/v2/users`):** `domains` obligatorio. Las columnas hay que activarlas en la
  consola (Rest API > columnas de respuesta); `fields` con una columna no activa da 400 `00000100`. Activas
  (2026-12-04): `LOGON_NAME`, `SAM_ACCOUNT_NAME`, `EMAIL_ADDRESS`, `DOMAIN_NAME`, `USER_ACCOUNT_CONTROL`,
  `USER_ACCOUNT_CONTROL_FLAG`, `DAYS_SINCE_LAST_LOGON`, `DISTINGUISHED_NAME`, `OU_NAME`, `DISPLAY_NAME`,
  `WHEN_CHANGED`, `LOGON_COUNT`. `ACCOUNT_STATUS` y `LAST_LOGON_TIME` siguen sin activar. Habilitado = bit
  `0x2` de `USER_ACCOUNT_CONTROL` (texto: `514` deshabilitada, `66048` habilitada). `DAYS_SINCE_LAST_LOGON`
  llega como texto. `LOGON_NAME` puede ser `-`, y hay UPN `elcatador.local` además de `elcatador.com`.
- **Patch Manager SoM:** `page`+`pagelimit` (≤1000), `message_response.computers`;
  `agent_last_contact_time`, `computer_live_status`, `resource_name`; solo `installation_status=22`
  es agente instalado; fechas en ms, vacío `-1`.
- **WatchGuard EPDR:** OAuth2 Basic `AccessID:Password`, `scope=api-access`, token 60 min +
  `WatchGuard-API-Key`; `top`+`skip`; `last_connection` ISO-Z; sin `serial_number`; MACs virtuales
  compartidas; `type` 1/2/3.
- **Infra:** `docker compose` v2 (v1 roto); `extra_hosts` para `elcatador.local`; `svc_aiops_lectura`
  no ve tablas base; `vw_compliance_kpi` expone `incumplen`; `ROW_NUMBER()` en vistas por `DATEPART`;
  `env_file` conserva comillas y `config.py` las limpia.

---

## 8. Módulo de parches

Ver los tres documentos de `docs/PARCHES_*` y `docs/DECISIONES_PARCHES.md`. No reabras sus decisiones
salvo que el código las contradiga.

---

## 9. Funcionalidades nuevas solicitadas

### 9.1 Login con roles
- **Decisión del usuario (2026-12-07): primero funcionalidades, el login va en la última fase.** El 2026-12-09
  eligió **autenticar contra su Domain Controller por LDAPS** en vez de usuarios locales (3 o 4 personas de TI,
  cada una con su cuenta de AD). Nada de OAuth, oauth2-proxy, Entra ID ni RADIUS.
- **Diseño aprobado:** `docs/superpowers/specs/2026-12-09-login-ldap-design.md` (plan: `docs/superpowers/plans/2026-12-09-login-ldap.md`).
  Roles por grupo de AD: **Admin** (crea, extiende y revoca excepciones) y **Viewer**; Operator queda para cuando exista un flujo de aprobación.
  Sesión en cookie firmada sin estado (`app/sesion.py`, 8 h, no revocable antes de vencer), límite de 5 intentos (`app/auth.py`),
  validación en `app/ldap_auth.py`. Falla cerrado: con `LDAP_SERVIDORES` puesto y sin `SESION_SECRETO`/grupos la app no arranca.
- **Estado: hecho en código** (rama `fase-l-login-ldap`); falta probarlo contra el DC real (CA, DN de los grupos, bind). Sin `LDAP_SERVIDORES`
  sigue `AUTH_BASIC_USER`/`AUTH_BASIC_PASSWORD` (compartido) o abierto. Procedimiento en `docs/DESPLIEGUE.md`.
- El login da la identidad que necesita la gestión de excepciones (E2, §9.2); `GESTION_ADMINS` y `CONFIAR_CABECERAS_PROXY` solo rigen sin login.

### 9.2 Excepciones gestionadas (equipos, parches y MFA)
- Botón **"Clasificar / excluir"**: clasificación (nombre virtual de clúster, infraestructura, sistema
  legacy, fuera de alcance aprobado, falso positivo, cuenta de servicio, otro), motivo obligatorio,
  caducidad (30/90 días, fecha o permanente justificada).
- Tabla `dbo.excepcion` auditada: `id`, `tipo_objeto` (EQUIPO/USUARIO), `clave`, `tenant`,
  `clasificacion`, `afecta` (compliance/parches/mfa), `motivo`, `vigente_desde`, `vigente_hasta`,
  `creado_por`, `creado_en`, `revocado_por`, `revocado_en`.
- Las vistas aplican la excepción vigente **en la fecha de cada snapshot**: no se reescribe el
  histórico y una excepción vencida vuelve sola al indicador. Nunca se borra el objeto.
- Reemplazó a `DESCRIPCION_EXCLUIDAS` (retirada el 2026-12-16; deja `CATCLDB01`, `CATCLDEV`, `CATLISTDEV` como críticos).
- **Cambio de principio aprobado:** usuario `svc_aiops_gestion` con `INSERT/UPDATE` solo sobre
  `dbo.excepcion`; endpoints `/api/gestion/*` solo para Admin (Operators proponen), CSRF y log.
- **Diseño aprobado (2026-12-07):** `docs/DISENO_EXCEPCIONES.md`. Sin efecto retroactivo; identidad por lista
  `GESTION_ADMINS` (hoy leída de una cabecera de proxy; con el login local de §9.1 vendrá del login; Operators después); `svc_aiops_gestion`
  con `SELECT` además de `INSERT/UPDATE` y tabla `excepcion_evento` de solo inserción; fases E0 → E1 → E2.

### 9.3 Clasificación de identidades MFA
Clases: humano, administrador, servicio, técnica, compartida, break-glass, otra. Se gestionan con §9.2.
El indicador MFA mide solo humanos y administradores; las demás clases tienen sección propia.
Administrador sin MFA = riesgo crítico siempre visible.
**Hecho en código (rama `fase-mfa-clases`, 2026-12-10; falta validarlo en SQL Server):** las clases se marcan **a mano, una por una**,
como excepción `USUARIO`/`mfa` (`cuenta_servicio`, `cuenta_tecnica`, `cuenta_compartida`, `break_glass`, `otro`); `vw_mfa_kpi.cta_*`
las cuenta y `admins_sin_mfa` incluye a los administradores de clase sin MFA. Diseño en
`docs/superpowers/specs/2026-12-10-clases-mfa-design.md`. Desplegar 10, 08 y 07 antes del dashboard.
Login y excepciones funcionan en el servidor desde el 2026-12-10 (lo dicho antes sobre "falta probar" o "apagada" en §9.1 y §10 quedó atrás).

### 9.3.1 Regla de cálculo MFA (aprobada 2026-12-04)
1. Solo cuentan usuarios **activos en Active Directory**, es decir, habilitados. Los deshabilitados no aparecen en el indicador ni en los listados MFA. La exclusión de invitados de §3.2 sigue vigente.
   **Alcance por OU (aprobado 2026-12-04):** solo usuarios cuyo `DISTINGUISHED_NAME` está dentro de `OU=ElCatador,DC=elcatador,DC=local` (El Catador) y `OU=Bona SA,DC=bona,DC=com,DC=do` (Bona). Los demás objetos de AD quedan fuera del indicador.
2. Un usuario cumple cuando tiene MFA **Enabled** en el tenant **y** completó el registro: **Registrado** (método fuerte inscrito) o **Aplicación registrada** (Microsoft Authenticator push). Un usuario Enabled sin registro no cumple. Antes el código solo exigía un método de `MFA_METODOS_VALIDOS` (`isMfaCapable`); ahora exige además el estado Enabled. Decidido (2026-12-04): cuenta **cualquier método fuerte** registrado, como hoy (`MFA_METODOS_VALIDOS`). Confirmado en Graph (2026-12-04): el estado Enabled es `perUserMfaState` (`disabled`/`enabled`/`enforced`); "Enabled" cuenta `enabled` y `enforced` (ver §10 pendiente 20).
3. **Cambiado el 2026-12-16 (rama `fase-mfa-solo-nube`):** los usuarios **solo en la nube** cuentan en el indicador igual que los sincronizados, y además
   se desglosan aparte. Las cuentas que solo existen en el AD local no cuentan (la lista sale de Entra). Las sincronizadas fuera de las OU de alcance
   siguen fuera. Se recalcula todo el histórico (cambia la vista, no los datos). La guardia compara lo cruzado con AD, no el total.
4. **Cruce con Entra (confirmado 2026-12-04):** primero por correo (`EMAIL_ADDRESS` de ADManager contra `mail` de Entra); si no hay coincidencia, por UPN (`LOGON_NAME` contra `userPrincipalName`). Se cruza contra todos los usuarios de los dominios y el filtro de OU se aplica después.
5. **Buzones no personales (aprobado 2026-12-07):** Exchange crea los buzones compartidos, salas, equipos y calendarios de reservas como objetos usuario. Los de `userPurpose` `shared`, `room`, `equipment` y `others` (`GET /users/{id}/mailboxSettings`, por `$batch`, columna `tipo_buzon`) salen del indicador y de la sección "solo nube" y se listan aparte ("Buzones no personales", filtro `buzones_no_personales`): con inicio de sesión habilitado son un riesgo y la acción es bloquearlo en Entra. `user`, `linked` y `sin_buzon` (404, cuenta sin Exchange) siguen contando. Requiere el permiso de aplicación `MailboxSettings.Read` en cada tenant; si falta, la guardia no publica. Sonda 2026-12-07 en El Catador (531 habilitados no invitados): 35 `shared` (19 sincronizados, casi todos con nombre de persona: buzones de ex empleados con la cuenta de AD habilitada), 11 `room`, 14 `others` (reservas), 94 sin buzón, 377 `user`. Bona dio 403: falta conceder el permiso. Los grupos de Teams y las listas de distribución no entran: `/users` no devuelve grupos.

### 9.4 Hacia el tablero de riesgo
Primero hechos explicables (qué falta, desde cuándo, de quién es, qué se hace); después registro de
riesgos con tratamiento; riesgo aceptado ≠ eliminado; puntuación ponderada al final, sin pesos
codificados sin validar.
**Entrega 1 hecha en código (rama `fase-riesgo-entrega1`, falta validarla con datos reales):** pestaña «Riesgo» de solo lectura
(12 problemas fijos, casos con CSV y resumen trimestral para imprimir; el 12.º, `mfa_licencia`, es de costo: cuentas deshabilitadas con licencia,
misma cifra que `vw_mfa_kpi.deshabilitados_con_licencia`, familia propia `licencia`; rama `fase-riesgo-licencias`). Reglas en `app/riesgo.py`, API en `app/riesgo_routes.py`;
sin SQL nuevo.
**Entrega 2 hecha en código (rama `fase-riesgo-entrega2`, falta validarla en SQL Server):** responsable (texto libre), estado (Pendiente · En curso ·
Aceptado) y fecha por problema y por caso; solo Admin escribe (mismos controles que las excepciones). `app/seguimiento.py`, `sql/11_riesgo.sql`
(tabla de solo inserción y `vw_riesgo_seguimiento`; `svc_aiops_gestion` recibe `SELECT` e `INSERT`: ampliación de §9.2). Desplegar 11 y 07 antes del
dashboard. Lo del problema vale para todas las empresas. Plan: `docs/superpowers/plans/2026-12-16-riesgo-seguimiento.md`.
**Por empresa y reporte A4 (rama `fase-riesgo-empresa`, falta validarla con datos reales):** selector «Empresa» (Todas · El Catador · Bona) en la pestaña Riesgo;
`?empresa=catador|bona` en `/api/riesgo`, `/casos` y `/trimestre`. MFA ya viene por tenant (claves `catador` y `bona`); un equipo es de Bona si su nombre
empieza por un prefijo de `EMPRESA_BONA_PREFIJOS` (`BONA,BN`), el resto es de El Catador (`riesgo.empresa_de_host`). Sin datos de una fuente en esa empresa sale «Sin datos», nunca 0.
Todas sigue leyendo las vistas KPI; una empresa recalcula el % desde el detalle (mismo cálculo). «Imprimir / PDF» imprime un reporte ejecutivo de una hoja A4 dibujado
para papel (`#riesgo-reporte`, `@page reporte`), no el resumen de pantalla. Diseño en
`docs/superpowers/specs/2026-12-14-tablero-riesgo-design.md`.

---

## 10. Orden de trabajo y pendientes

### Fase R — Renombrado a AIOPS-Radar (primero, aislada)
Ver `docs/RENOMBRADO_AIOPS_RADAR.md`.

### P0 — Integridad y seguridad
1. ~~Equipos sin AD y sin OU se descartan en silencio~~ **Hecho en código** (rama `fase-p0-1-no-gobernados`,
   `docs/DECISIONES.md` P0-1): en `conciliar.py` las listas de OU solo filtran objetos de AD; todo equipo con
   agente sin AD es `NO_GOBERNADO`, `en_ad=0`, crítico, fuera del KPI y visible en "Fuera de gobierno" (la vista,
   la API y la tarjeta ya existían). **Validado en `catsrvdkrdvm03` (2026-12-08):** filas 310 → 314, `NO_GOBERNADO` 6
   (4 rescatados: LAPTOPCAT139, 161, 50 y 91, con EPDR, sin PMP ni AD), equipos de AD 308 sin cambio.
2. **Hecho en código** (rama `fase-p0-2-misma-fecha`): `vw_estado_pipeline.ultima_carga`, `Version.carga` en el ETag y `version_datos` en `/api/salud`, que el frontend compara en el sondeo. **Validado en `catsrvdkrdvm03` (2026-12-08):** dos cargas seguidas del mismo día, mismas filas, `version_datos` cambió (`ultima_carga` 14:03:44 → 14:05:38 UTC). Desplegar 06 y 07 antes del dashboard, y recrear también `programador` (`docker compose up -d`) al actualizar la imagen. El reloj de `catsrvdev01` va ~4 min atrasado (revisar NTP). Texto original: **Corridas del mismo día invisibles:** exponer `MAX(cargado_en) AS ultima_carga` en
   `vw_estado_pipeline` y usar `version_datos` en ETag y frontend (`05-main.js` compara solo la fecha).
   Cambiar juntos: `06_estado_pipeline.sql`, `repo.py`, `service.py`, `schemas.py`,
   `views_sqlite.sql`, `seed.py`, `05-main.js`, `07_verificar_contrato.sql`, `test_sql_contract.py`,
   `test_dashboard_infra.py`, `test_api.py`, `run_e2e.py`.
3. **Secretos:** rotar los expuestos (Entra ID, WatchGuard, ADManager, Patch Manager); clave SoM solo
   Read. **Hecho en código** (rama `fase-p0-3-secretos-file`): toda clave o token `X` acepta `X_FILE=/run/secrets/<archivo>`
   (`config._env` y `parches_desde_entorno` en el pipeline; ya lo hacían el dashboard y MFA); `./secretos` se monta en solo
   lectura en todos los contenedores, el dashboard recibe `DASH_SQL_CLAVE_FILE`, `GESTION_SQL_CLAVE_FILE` y
   `AUTH_BASIC_PASSWORD_FILE`, y la carpeta está en `.gitignore` y `.dockerignore` (procedimiento en `docs/DESPLIEGUE.md` §2).
   Falta (usuario): rotar los secretos en cada consola, pasarlos a `./secretos` y dejar la clave SoM en solo lectura.
4. **Login** (§9.1): **hecho en código** (rama `fase-l-login-ldap`, LDAPS contra el DC); falta validarlo con los grupos y el certificado reales.
5. **Hecho en código** (rama `fase-p0-5-n8n-reporte`): el workflow 3 lee `vw_compliance_kpi`, `vw_compliance_por_tipo`, `vw_compliance_motivos` y `vw_estado_pipeline` (más `vw_delta_diario` para los cambios), corre a las 06:30 y su alerta apunta al programador. Falta reimportarlo en n8n y comparar un correo con el dashboard. Texto original: **KPI duplicado:** `workflow_3_reporte.json` usa `vw_kpi_cobertura` (`02_vistas.sql`) y consulta la
   tabla base. Migrar a `vw_compliance_kpi`, `vw_compliance_por_tipo`, `vw_estado_pipeline`; mover a
   06:30; actualizar su mensaje de diagnóstico; ajustar `test_deploy_files.py`.

### P1 — Una sola verdad y excepciones
6. ~~Retirar `workflow_1_simple.json`~~ **Hecho** (rama `fase-p1-6-retirar-workflow1`): quitado del repositorio; falta desactivarlo en n8n. `--modo json` del pipeline se conserva.
7. Excepciones gestionadas (§9.2) y validación de los objetos de clúster. **E0, E1 y E2 integradas en `main` (2026-12-07).** **E0**: `sql/10_excepciones.sql` (tabla `excepcion`, bitácora `excepcion_evento`, vista `vw_excepcion` con `estado` y `hasta_efectiva`), cruce por fecha con `OUTER APPLY` en `vw_compliance_detalle`, `vw_parches_detalle` y `vw_mfa_detalle` (columnas `excepcion_id`, `excepcion_clasificacion`) y `excluidos_por_excepcion` en los tres KPI; `vw_excepcion` en el contrato. **Validada en `catsrvdev01` (2026-12-07)** con alta y revocación de un equipo en alcance (KPI 307 → 306 → 307, sin tocar días previos); detalle en `docs/DISENO_EXCEPCIONES.md`. Alta y evento siempre en una transacción con `OUTPUT INSERTED.id` (nunca `SCOPE_IDENTITY()`). CATCLDB01 ya estaba fuera por AD no vigente; CATCLDEV y CATLISTDEV no aparecen en el snapshot actual: revisar. Sin probar: cruce en parches; MFA probado en el demo (P2-23). **E1**: `app/excepciones_routes.py` (`GET /api/excepciones` y `/api/excepciones/excluidos`, cuyo criterio copia el de `excluidos_por_excepcion` de cada KPI), pestaña Excepciones (`07-excepciones.js`) con contador por indicador, drill-down y aviso `EXCEPCIONES_AVISO_PCT` (5 %), excepciones de ejemplo en el demo (fuera del indicador: no cambian las cifras); falta validarla contra SQL Server. **E2**: `app/gestion.py` (identidad, CSRF y reglas), `app/gestion_repo.py` (escritura atómica con `OUTPUT INSERTED.id`), `app/gestion_routes.py` (`/api/gestion/*`), formulario en `08-gestion.js`; variables `GESTION_SQL_USUARIO`, `GESTION_SQL_CLAVE` (o su `_FILE`, P0-3), `GESTION_ADMINS`, `CONFIAR_CABECERAS_PROXY`; columna `excepcion.modificado_en` y `vw_excepcion.ultimo_cambio` (en el contrato y en la versión de datos). **Validada en `catsrvdev01` (2026-12-07)** desde `catsrvdkrdvm03:~/AIOPS-Radar`: alta, duplicado 409, extensión, revocación y KPI 307 → 306 → 307 en menos de 6 s; orden de despliegue 03 → 10 → 07 en `docs/OPERACION.md`. **Apagada** (`GESTION_SQL_USUARIO` vacío, `CONFIAR_CABECERAS_PROXY=false`) hasta el login de §9.1: sin identidad confiable no hay Admin. Sin probar: pantallas con datos reales y alta en parches y MFA.
8. ~~`EXCLUIR_DESHABILITADOS=true` impide que higiene muestre deshabilitados~~ **Hecho** (rama `fase-p1-8-deshabilitados-higiene`): la opción se retiró; los deshabilitados se cargan con `ad_vigente=0` (fuera del KPI). La línea sobrante en el `.env` del servidor se ignora.
9. ~~`SIN_LOGON_ESPERADO` incluye `.*OS01\d*` sin documentar~~ **Hecho** (rama `fase-p1-9-sin-logon`, `docs/DECISIONES.md` P1-9): servidores de la DMZ fuera del dominio con objeto en AD (CATSRVOS01, con letra O, en `Servers/Preproduccion`; DMZ01, DMZ02, WEB01). La marca los deja vigentes, dentro del KPI; una prueba fija los nombres reales. Un servidor nuevo de la DMZ con otro nombre hay que agregarlo al patrón.

### P2 — Parches y MFA como módulos de primera clase
10. Módulo de parches (`docs/PARCHES_*`): implementado en fases 1–8 e integrado en `main`. **Primera carga real (2026-12-08):** código 0, 273 de 273 equipos de Patch Manager, 315 cargados (vigentes no legacy: 247 al día, 4 atrasados, 2 muy atrasados, 57 DESCONOCIDO = 38 sin agente + 15 escaneo > 7 días + 4 sin escaneo). La guardia de DESCONOCIDO cuenta solo equipos con agente (rama `fase-p2-10-guardia-desconocido`, P-22). Falta: comparar la pestaña Parches con estas cifras.
11. ~~MFA en `desplegar.sh/.ps1`, contrato, `/api/diagnostico`, `tools/verificar_bd.py`~~ **Hecho** (rama `fase-p2-11-mfa-despliegue`): `CONTRATO_MFA` en `mfa_routes.py`, en 07 y en el diagnóstico (sin desplegar no es error; desplegado incompleto sí).
12. ~~`META_MFA` y `SQL_SCHEMA` al servicio dashboard del compose~~ **Hecho** (misma rama).
13. ~~Estado MFA por tenant en el dashboard~~ **Hecho** (rama `fase-p2-13-estado-mfa`): `/api/mfa/resumen` trae `corrida` (estado y motivo por tenant de `ultima_corrida_mfa.json`, que ahora anota `fin`); la pestaña avisa del tenant que no publicó.
14. ~~Datos falsos de Graph y suite `test_mfa_*`~~ **Hecho** (rama `fase-p2-15-mfa-demo`): las respuestas crudas de Graph y de ADManager usuarios se fabrican en `app/demo/mfa.py` (no hizo falta `tests/fakes/entra.py`); `tests/test_mfa_demo.py` cruza KPI y drill-down.
15. ~~MFA en el modo demo~~ **Hecho** (misma rama): 14 días por tenant (El Catador 90 usuarios, Bona 45) pasados por `consolidar`, `aplicar_alcance` y `mfa_sql.cargar` reales; `views_sqlite.sql` emula `vw_mfa_detalle` y `vw_mfa_kpi`; `mfa_routes._schema` usa el esquema del servicio ("" en el demo).
16. ~~Frontend MFA: TAP, texto de "Cumple" y versión de datos~~ **Hecho** (rama `fase-p2-16-frontend-mfa`; `NO_CUMPLEN_SOLOS` era de la v1 y no existía aquí): correo, TAP y preguntas se marcan "(no cuenta)" y el teléfono "(débil)", como el `MFA_METODOS_VALIDOS` por defecto; el chip en cero dice "todos con MFA" / "ningún administrador sin MFA"; `version_datos` incluye la última carga MFA (`repo.huella_mfa`, `vw_mfa_detalle.cargado_en` en el contrato y en 07), así que repetir la carga de un tenant refresca el navegador abierto. La versión aún no incluye la carga de parches.
17. ~~PIM elegibles en `admins()`~~ **Cerrado sin cambios** (2026-12-08): `admins()` lee `directoryRoles/{id}/members` (solo asignaciones activas, solo usuarios). PIM exige P2 y los grupos con rol asignable P1; ambos tenants dan `Authentication_RequestFromNonPremiumTenantOrB2CTenant` (sin P1/P2), así que hoy no hay elegibles ni grupos con rol. Si se compra P1/P2: leer también `roleManagement/directory/roleEligibilityScheduleInstances` y desplegar los grupos miembros.
18. ~~`docs/MFA.md` y MFA en `ARQUITECTURA`, `DESPLIEGUE`, `OPERACION`~~ **Hecho** (rama `fase-p2-18-docs-mfa`): también el bloque `MFA_*` y `PROGRAMADOR_MFA*` en `.env.ejemplo` (`MFA_TENANTS` vacío: MFA apagado hasta configurarlo).
19. Regla MFA de §9.3.1: filtrar por activos en AD (ADManager, `ADM_DOMINIOS_USUARIOS`, OU de cada tenant), contar Enabled y registrado con cualquier método fuerte, sección aparte para solo nube. Hecho en la carga y en SQL (integrado en `main`, columna `alcance_ad`); la sección "solo nube" es la del punto 21.
20. Hecho y validado en el servidor (2026-12-04: carga real OK en ambos tenants, `sin_estado` 0; El Catador 309/427 = 72,37 %, Bona 97/165 = 58,79 %): `perUserMfaState` (`disabled` · `enabled` · `enforced`) de `beta /users/{id}/authentication/requirements`, por `$batch`, columna `estado_mfa`. Cumple = método fuerte registrado **y** estado `enabled` o `enforced`; `disabled` o `desconocido` no cumplen. Requiere el permiso de aplicación `Policy.Read.All` en cada tenant (sonda en El Catador: 5 enabled, 3 enforced, 6 disabled de 14; con solo `UserAuthenticationMethod.Read.All` da 403). Si falta, la guardia no publica. Riesgo conocido: un usuario protegido por Acceso Condicional o Security Defaults sale `disabled` y no cuenta.
21. Sección "solo nube" (hecha en código, falta validar en el servidor): cada tarjeta MFA muestra los usuarios activos solo en la nube, con drill-down (`/api/mfa/usuarios?filtro=solo_nube`), con licencia, fecha de creación y `onPremisesSyncEnabled` ("Según Entra") para detectar cruces fallidos. **Entra sin P1:** `signInActivity` da 403 `Authentication_RequestFromNonPremiumTenantOrB2CTenant` en ambos tenants (sonda 2026-12-04), así que no hay último inicio de sesión; licencia y antigüedad son los indicios. Requiere volver a ejecutar `sql/08_mfa.sql` (columnas `con_licencia`, `creado_en`, `cargo`, `departamento`, `causa_sin_mfa`, `mfa_ok`) antes de desplegar el dashboard. Los listados traen `cargo` y `departamento` de Entra (`jobTitle`/`department`, vacíos si Entra no los tiene) y se ordenan por departamento con el encabezado; cada tarjeta desglosa los sin MFA por causa (sin método fuerte · Enabled sin registrar · método con MFA por usuario desactivado) con drill-down (`sin_mfa_causa`, `solo_nube_causa`). Security Defaults está desactivado en ambos tenants (sonda 2026-12-05); Acceso Condicional no se ha sondeado. Cada tarjeta muestra además el **% de MFA de los solo nube** (`solo_nube_mfa_pct`, mismo criterio que `cumple`: método fuerte + `enabled`/`enforced`), aparte del indicador, con drill-down a los que no tienen MFA (`filtro=solo_nube_sin_mfa`). Sonda del cruce (2026-12-04): sin cruce 105 de 539 en El Catador (15 sincronizados según Entra) y 65 de 234 en Bona (6); cambiar la llave del cruce recuperaría como mucho 5 y 1 usuarios, así que no se cambia. Hay 7 y 1 cuentas `onmicrosoft.com` (admin/break-glass/servicio probables): revisarlas primero. `deshabilitados_ad = 0` se explica, por inferencia, porque Entra Connect propaga la cuenta deshabilitada de AD a Entra.
22. ~~Cuentas desactivadas con licencia asignada~~ **Hecho** (rama `fase-p2-22-licencias-deshabilitadas`): `vw_mfa_kpi.deshabilitados_con_licencia` (deshabilitada en Entra y `con_licencia`, de cualquier tipo), filtro `deshabilitados_con_licencia` y sección "Licencias sin uso" en cada tarjeta. Requiere volver a ejecutar `08` y luego `07` antes del dashboard.
23. ~~Exclusiones de MFA en `dbo.excepcion` con `afecta=mfa`~~ **Hecho** (ya lo hacía E0; probado en la rama `fase-p2-23-excepciones-mfa`, `tests/test_mfa_excepciones.py`): la excepción `USUARIO`/`mfa` (clave = UPN, tenant = clave del tenant) saca al usuario del indicador desde `vigente_desde`, no toca días previos, no cruza a otro tenant y sale en la pestaña Excepciones. Falta probarla en SQL Server real.
24. ~~Histórico del avance de MFA por tenant~~ **Hecho**: `/api/mfa/tendencia` y el gráfico por tenant de la pestaña. Los snapshots del 06-12 al 07-12 de 2026 (código viejo, sin `alcance_ad`) inflan El Catador; el 08-12 se recargó (302/419 = 72,08 %).
25. ~~TAP como MFA~~ **Decidido (2026-12-08): el TAP no cuenta** (regla de §3.2); la pestaña lo marca "(no cuenta)".

### P3 — Mantenibilidad
19. ~~Puerto: `Makefile`/`tools` leen solo `PUERTO` del `.env`~~ **Hecho** (rama `fase-p3-19-puerto`): el `Makefile` lee solo la línea `PUERTO` del `.env` y pasa `--url`, y usa `python3` si existe; las herramientas, sin `--url`, usan `PUERTO` del entorno o 8081. **Validado en `catsrvdkrdvm03` (2026-12-08):** `make verificar` → 14 vistas + 2 MFA ✓, consistencia 15/15, TODO OK.
20. ~~Cadena ODBC común en `extractores/sql_util.py`~~ **Hecho** (rama `fase-p3-20-odbc`): conciliación, MFA y parches conectan con `sql_util.conectar(app)` (variables `SQL_*`, comillas limpiadas como `config._env`); `ConfigSQL` se retiró. La conciliación ahora escapa la clave y respeta `SQL_PUERTO`, `SQL_ENCRYPT` y `SQL_TRUST_CERT`, como ya hacían MFA y parches. **Validado en `catsrvdkrdvm03` (2026-12-08):** conciliación con 319 filas, CARGADA. El dashboard conserva la suya en `app/db.py` (su imagen no lleva `extractores/`).
21. ~~`docker-compose.hosts.yml` con `COMPLETA_LA_IP_AQUI`; dashboard sin `extra_hosts`~~ **Hecho** (rama `fase-p3-21-hosts`): el dashboard lleva en el compose el mismo `extra_hosts` de `catsrvdev01` que `x-pipeline` y `docker-compose.hosts.yml` se retiró. Si cambia la IP del SQL, se cambia en los dos sitios del compose (una prueba exige que coincidan).
22. ~~Orden SQL~~ **Hecho** (ya en `desplegar.sh/.ps1` desde E0; `test_desplegar_incluye_mfa_en_su_orden` lo exige): 00, 01, 02, 03, 10, 05, 06, 08, 09, 04; el 07 se corre aparte con `svc_aiops_lectura` (10 antes de 05, 08 y 09: sus vistas leen `vw_excepcion`).
23. ~~Limpieza~~ **Hecho** (ramas `fase-p3-23-limpieza` y `-2`): `programador.py.bk` borrado; `corridas.jsonl` rota a `.1` al pasar 5 MB (`estado.HISTORIAL_MAX_BYTES`); `_bool`/`_int` limpian comillas vía `_env`; `necesita_todas` quitada; `tools/benchmark.py` escribe el JSON en UTF-8; `02_vistas.sql` borra las vistas de la v1 (`vw_fechas_disponibles`, `vw_trayectoria_equipo`, `vw_compliance_semanal`, `vw_compliance_mensual`, `vw_equipos_reincidentes`; la v1 del 8080 está apagada desde 2026-12-08); `vw_compliance_cola_trabajo` sin `TOP 100 PERCENT … ORDER BY` (el orden va en la consulta); la plantilla sin comentarios de parche y la pestaña MFA con su pie de fuente.
24. ~~`make api-doc`~~ **Hecho** (rama `fase-p3-24-api-doc`): `docs/API.md` ya estaba al día; `tools/gen_api_doc.py` expone `generar()` (sin comillas anidadas en f-strings, que exigían Python 3.12) y `test_api_md_esta_al_dia_con_los_endpoints` falla si un endpoint cambia sin regenerarlo.

### Auditoría del 2026-12-16 (rama `fix-auditoria`, falta validarla en el servidor)
Corregido: roles de Entra solo se ignoran con 403; una excepción vencida no se extiende (se revoca y se crea otra); con correo repetido gana
la cuenta de AD habilitada y en la OU; SQL caído deja `ERROR` en la corrida de MFA y parches; AD, Patch Manager y EPDR fallan si la descarga
no llega al total declarado (también con `--forzar`); usuarios de AD para MFA con reintentos; los CSV de `salida/` se borran a los 30 días;
dashboard con 1 GB; el job manual endurecido. Retirados: login usuario/clave de Patch Manager (solo API Key), `DESCRIPCION_EXCLUIDAS`,
`comparar_v1_v2.py` y `CAMBIOS_extractores.diff`. **Sin resolver:** el repositorio de GitHub es público (lo cambia el usuario).

### Aplazado por el usuario (2026-12-16): antivirus de Bona (Kaspersky)
Nada construido. Bona usa **Kaspersky Next en la nube** (por la consola, parece la vista Pro). No se encontró API documentada; falta confirmarlo con
Kaspersky. Alternativa: el informe **Protection status** en CSV (separado por `;`, dos líneas antes de la cabecera; columnas `Status`, `Device`,
`Reason`, `Anti-malware database date`, `Operating system`). Muestra del 2026-12-15: 215 filas, 211 equipos (repetidos con nombre corto y FQDN).
No trae última conexión: la propuesta es usar la fecha de la base de virus (30 días). 33 nombres no empiezan con `BONA`/`BN` (`AGENTE*`,
`SUPERVISOR*`, `PCGTE*`, `LAPTOPCAT138`), así que la consola debería decidir la empresa. Propuesto, sin aprobar: primero mostrar Bona aparte en
Riesgo, leyendo el CSV de una carpeta del servidor (más de 7 días = «sin datos»); entrar al cumplimiento exige además sus equipos de AD y de parches.

### Criterios de aceptación P0 + P1
- `make test`, `make e2e`, `make verificar` sin fallos.
- Dos cargas el mismo día → el navegador abierto muestra la segunda sin recargar.
- Dashboard = correo de n8n = API = verificador para la misma fecha.
- Equipo con agente sin AD → "Fuera de gobierno", sin cambiar el compliance.
- Objeto de clúster excluido con motivo → fuera del KPI, visible en "Excepciones".

---

## 11. Definición de terminado

**Antes:** `git status`, `make test`, leer el módulo y su prueba; muestra real si toca una API externa.

**Durante:** prueba por comportamiento nuevo; vista nueva con `CREATE OR ALTER`, `GRANT`, contrato y
equivalente SQLite; endpoint por `routes → service → repo` + `schemas` + demo + `make api-doc`;
frontend solo en `frontend/src`; variable nueva en `.env.ejemplo`, compose y `test_deploy_files.py`;
no relajar contenedores.

**Al entregar:** salida de `make test` (y `make e2e`), comandos exactos para `catsrvdkrdvm01` y
`catsrvdev01`, qué no verificaste, decisión registrada en `docs/`, y este archivo actualizado si cambió
una regla.

---

## 12. Preguntas antes de extender (3–5 por vez)

1. ¿Bona entra al KPI de equipos o en tablero separado?
2. ¿`Domain Controllers` y `Servers Unix` al filtro de OU?
3. ¿Metas de equipos, MFA y parches?
4. ¿Responsables por OU o departamento?
5. ¿Sistemas operativos legacy actuales?
6. ¿La tarea APD de Patch Manager cubre todos los endpoints?
7. ¿Software de acceso remoto (UltraVNC, TeamViewer, RustDesk, Tailscale…) como indicador propio?
8. ¿Significado de `resource_health_status` 1/2/3 en la consola?
9. ¿Cuentas de servicio, compartidas y break-glass por tenant, y sus dueños?
10. ¿MFA cruzado con privilegiadas, invitados y PIM elegibles?
11. ¿Tickets en Jira ITSM? ¿Por equipo o resumen? ¿Umbral?
12. ¿Aviso en Teams cuando la guardia bloquea?
13. ¿El dashboard saldrá de TI? ¿oauth2-proxy o FortiWeb?
14. ¿Mover `AIOPS` a `catsrvdb1a`? ¿Respaldos?
15. ¿Stack Swarm o `docker compose` en un nodo?
16. ¿Cuándo se apaga la v1 (8080)?

---

## 13. Cuando el usuario diga "sigamos"

1. Ejecuta la §0 y resume el estado.
2. Indica qué pendientes de §10 siguen vigentes.
3. Propón el siguiente paso (la primera fase abierta) y pregunta antes de empezar.

## 14. Plugins de Claude Code

Este proyecto usa **Superpowers** (obra/superpowers) y **PonyTail** (DietrichGebert/ponytail).

**Superpowers**
- Los documentos de `docs/` (RENOMBRADO_AIOPS_RADAR, PARCHES_ESPECIFICACION,
  PARCHES_PLAN_IMPLEMENTACION, DECISIONES_PARCHES) son el **diseño ya aprobado**.
  No repitas la lluvia de ideas: pregunta solo lo que falte o lo que contradiga el código.
- Usa `writing-plans` para convertir cada fase del plan en tareas, y TDD para cada regla:
  primero la prueba que falla, después el código.
- Usa `systematic-debugging` ante cualquier prueba que falle.
- Usa `verification-before-completion` antes de declarar una fase terminada.
- Ramas: una por fase. **Nunca** `push`, merge a `main` ni pull request sin aprobación
  del usuario, aunque una habilidad lo sugiera.
- Si una habilidad choca con este archivo, este archivo manda.

**PonyTail**
- Aplica "menos código": reutiliza lo que ya existe (`normalizar.py`, `http_util.py`,
  el patrón de MFA, `DataGrid`, `Api`) antes de escribir algo nuevo.
- **No se recortan:** pruebas, guardias de carga, contrato SQL, validación de parámetros,
  manejo de errores, seguridad, accesibilidad ni el endurecimiento de los contenedores.
- Si al empezar una fase no ves que PonyTail esté activo, avísame.

## 15. Identidad visual y unslop

- Paleta El Catador obligatoria: `docs/UI_IDENTIDAD_VISUAL.md`. Ninguna habilidad la reemplaza.
- unslop (heydamir) puede ajustar espaciado, jerarquía, textos, iconos y detalles,
  pero no la paleta, la accesibilidad, el drill-down ni los ids que usan las pruebas.
  Muestra la dirección antes de editar y espera aprobación.
- Colores de estado y tipografía: proponer y esperar aprobación (§3 y §4 del documento).
- Orden de fases: R (renombrado) → U (identidad visual) → parches.

