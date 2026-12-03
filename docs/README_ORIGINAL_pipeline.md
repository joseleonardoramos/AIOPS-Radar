# Conciliación AD + Patch Manager Plus + WatchGuard EPDR

Pipeline de conciliación diaria que cruza las tres fuentes por hostname normalizado,
calcula la **cobertura real de controles** por equipo y publica el resultado en SQL Server
para Power BI, con alertas y remediación automática.

> **Validado contra producción El Catador (2026-09-16).** Todas las rutas, nombres de
> campo y formatos de fecha fueron verificados contra las APIs reales.

---

## Endpoints y autenticación verificados

| Fuente | Endpoint | Autenticación | Paginación |
|---|---|---|---|
| **ADManager Plus** | `GET /api/v2/computers` | Header `Authorization: <authtoken>` + `X-Module: External API` | `from` + `limit` (**máx. 100**) |
| **Patch Manager Plus** | `GET /api/1.4/som/computers` | Header `Authorization: <API Key>` | `page` + `pagelimit` (máx. 1000) |
| **WatchGuard EPDR** | `GET /rest/endpoint-security/management/api/v1/accounts/{id}/devices` | OAuth2 `/oauth/token` → Bearer + `WatchGuard-API-Key` | `top` + `skip` |

### Trampas confirmadas en producción

**ADManager: `limit` tiene tope 100.** Con más devuelve
`{"error":{"code":"00000107","detail":"limit is out of the valid range..."}}`.
Para 353 equipos son 4 llamadas.

**ADManager: las fechas traen corchetes y no son ISO válido.**

```
"LAST_LOGON_TIME": "2026-09-15T17:12:38[.273][-04:00]"
```

`datetime.fromisoformat()` lanza `ValueError`. Si no se limpian, `dias_sin_logon`
queda `NULL` en los 353 equipos y `FANTASMA_AD` **nunca se dispara** — el reporte se
ve perfecto ocultando el problema. También: el campo es `COMPUTER_STATUS` (no
`ACCOUNT_STATUS`) y `"0"` significa *nunca hizo logon*.

**Patch Manager: los nombres de campo difieren de la documentación genérica.**

| Documentado | Real en tu tenant |
|---|---|
| `last_contact_time` | `agent_last_contact_time` |
| `live_status` | `computer_live_status` |
| `name` | `resource_name` / `full_name` |
| `MessageResponse` | `message_response` (minúsculas) |

Con los nombres viejos, `AGENTE_MUDO` nunca se dispara.

**EPDR: `last_connection` es ISO 8601 con `Z`**, no epoch. Y **no existe
`serial_number`** en la respuesta.

**El filtro SCIM de ADManager no acepta valores con espacios.** Por eso el filtrado
por OU se hace del lado del cliente.

---

## Las dos reglas que hacen creíble el reporte

### `AGENTE_FALLIDO` — presencia ≠ cobertura

La API SoM lista equipos cuyo agente **nunca se instaló**:

```
installation_status: 21 = pendiente de instalar
                     22 = instalado   ← único que cuenta como cobertura
                     23 = desinstalado
                     24 = pendiente de desinstalar
                     29 = fallo de instalación
```

Si cruzas por simple presencia, un equipo con instalación fallida aparece "cubierto"
y el reporte miente.

### `AGENTE_MUDO` — instalado ≠ protegido

Caso real: `WORKSTATION05` reportó por última vez el 2026-02-03 (~224 días) con agente
1.24.02 mientras el resto va en 1.25.13. La consola lo muestra; el equipo no tiene
protección efectiva.

### Falsos positivos ya filtrados

- `AZUREADSSOACC` — cuenta de Azure AD Seamless SSO, nunca hace logon
- `CATSRVWEB01`, `CATSRVDMZ01`, `CATSRVDMZ02` — servidores DMZ que no autentican
- OU `Servers Deshabilitados` — papelera de AD

---

## Filtro de alcance por OU

```bash
OU_INCLUIDAS="Desktop Computers,Servers,Laptop Computers"
OU_EXCLUIDAS="Servers Deshabilitados"
```

**La coincidencia es exacta o seguida de `/`**, no un `startswith` simple. La
diferencia importa:

| OU | `startswith` | Coincidencia estricta |
|---|---|---|
| `Servers` | ✅ | ✅ |
| `Servers/Preproduccion` | ✅ | ✅ |
| `Servers/Test GPO` | ✅ | ✅ |
| `Servers Unix` | ⚠️ incluida | ❌ excluida |
| `Servers Deshabilitados` | ⚠️ **incluida** | ❌ excluida |

Con `startswith`, el prefijo `Servers` arrastraba tu papelera de AD al reporte.

**La lista blanca se evalúa antes que todo lo demás**, así que también filtra equipos
que solo existen en EPDR o Patch Manager (usando la OU que reporta EPDR desde
`active_directory_canonical_name`).

**Nota:** en tu AD la OU es `Laptop Computers` en **singular**. En plural el filtro
devuelve cero laptops.

Para ver qué OUs tienes disponibles:

```bash
./ejecutar.sh ous
```

Considera agregar `Domain Controllers`: son tus tres servidores más críticos y
quedarían fuera del reporte de cobertura.

---

## Estados de cobertura

| Estado | Condición | Acción |
|---|---|---|
| `COMPLETO` | En las 3, agente instalado y ambos comunicando | Ninguna |
| `SIN_EPDR` | AD + PMP operativo, falta EPDR | **Crítico** → ticket |
| `SIN_PARCHES` | AD + EPDR, sin registro en Patch Manager | **Crítico** → ticket |
| `SIN_AMBOS_AGENTES` | En AD, sin ningún agente | **Crítico** |
| `AGENTE_FALLIDO` | En SoM con `installation_status` ≠ 22 | **Crítico** → reintentar |
| `AGENTE_MUDO` | Instalado pero sin comunicar > 30 días | Revisar agente |
| `NO_GOBERNADO` | Con agentes, no existe en AD | Investigar |
| `FANTASMA_AD` | Solo en AD, deshabilitado o sin logon > 90 días | Limpieza de AD |

---

## Clasificación por convención de nombres

```
CATSRV*      → Servidor
LAPTOPCAT*   → Laptop
WORKSTATION* → Desktop
```

Variantes reales que maneja: `VWORKSTATIONTI2` (virtual), `iworkstation04` (macOS),
`WORKSTATIONM45` (sufijo M), `catsrvdev2b` (EPDR devuelve algunos en minúsculas).

Excepciones declaradas: `TESTAPP01` (servidor), `CATNASQNAP01` y `px6-300d-tijx58`
(almacenamiento), `AZUREADSSOACC` (cuenta de servicio).

**Parque actual:** 211 laptops · 81 desktops · 51 servidores · 10 sin clasificar = 353

---

# CÓMO CORRERLO

## Paso 0 — Credenciales

| Sistema | Dónde generarla | Permiso |
|---|---|---|
| ADManager | *Delegation → Configuration → Technician Authtokens* | Rol **All Computers Report** delegado **sobre el dominio** |
| Patch Manager | *Admin → API Key Management* | Solo lectura del módulo SoM |
| WatchGuard | *Administration → Managed Access* | Access ID read-only |
| SQL Server | `sql/03_usuarios.sql` | `svc_aiops_carga` |

> Si ADManager devuelve *"You are not authorized to perform this operation in the
> domain"*, el token es válido pero la delegación no cubre ese dominio.

## Paso 1 — Instalación y diagnóstico

```bash
cd conciliacion-ad-patchmanager-epdr
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.ejemplo .env
nano .env                      # completar credenciales

./ejecutar.sh prueba           # 45 pruebas, sin tocar APIs
./ejecutar.sh validar          # prueba las 3 fuentes por separado
./ejecutar.sh ous              # lista las OUs disponibles
./ejecutar.sh diagnostico      # CSV completo, sin base de datos
```

> **Los valores con espacios en el `.env` necesitan comillas.** Sin ellas,
> `source .env` falla con `command not found`. Ya vienen así en la plantilla.

**Los números que valen todo el ejercicio:**

- `conteos_crudos` — la diferencia entre fuentes es tu primer hallazgo.
  Referencia: AD **353**, Patch Manager **300**.
- `coincidencia_pmp_vs_ad_pct` / `coincidencia_epdr_vs_ad_pct` — si superan **95%**,
  el hostname es llave suficiente.
- `pmp_registrados_sin_agente` — despliegues que nunca se completaron.
- `descartados_por_filtro` — cuántos equipos quedaron fuera por OU.

## Paso 2 — Base de datos (CATSRVDEV01)

```bash
cd sql
./desplegar.sh                          # Linux/WSL
INCLUIR_USUARIOS=1 ./desplegar.sh       # + crear logins
```

```powershell
.\desplegar.ps1 -IncluirUsuarios        # Windows
```

Luego:

```bash
./ejecutar.sh completo
```

Carga **idempotente por día**: puedes correrla varias veces sin duplicar, pero nunca
borra snapshots anteriores. El histórico es lo que te permite decir *"subimos de 87%
a 94% en dos meses"*.

## Paso 3 — Docker

```bash
docker compose build
docker compose run --rm conciliacion --solo ad
docker compose run --rm conciliacion --modo completo
```

**Es un job, no un servicio.** No levanta tu n8n existente: son contenedores
independientes.

**El problema que vas a encontrar: DNS.** El contenedor usa el resolvedor de Docker
y no conoce `elcatador.local`. Completa las IPs en `extra_hosts` del
`docker-compose.yml`, o usa `--network host`.

---

# N8N — TRES WORKFLOWS

## `workflow_1_simple.json` — recomendado (6 nodos)

n8n **solo orquesta**; el contenedor Python hace el trabajo.

```
Schedule 02:00 → Execute Command (docker run) → Code → IF ¿críticos? → Teams + Jira
```

Las tres APIs paginan distinto y el token de WatchGuard dura 60 minutos: trivial en
código, frágil en nodos. Además la lógica queda versionada en Git.

Requiere que n8n pueda ejecutar `docker run` (montar `/var/run/docker.sock`).

## `workflow_2_nativo.json` — sin Docker (16 nodos)

n8n hace las tres llamadas HTTP y concilia en un nodo Code.

**Limitación:** el nodo de AD trae solo 100 equipos por el tope de `limit`. Para los
353 necesitas un `SplitInBatches` iterando `from=1,101,201,301`.

## `workflow_3_reporte.json` — reporte diario (11 nodos)

n8n **solo lee SQL y comunica**. Sin socket de Docker, sin privilegios extra.

```
cron 02:00 (host) → docker run → SQL Server
                                      ↓
              n8n 06:00 → lee SQL → Teams + Correo (solo si hay cambios)
```

Cron en el host:

```cron
0 2 * * * cd /opt/aiops && docker compose run --rm conciliacion --modo completo >> /var/log/aiops.log 2>&1
```

**Control de frescura:** si el snapshot en SQL no es de hoy, el workflow manda una
alerta de pipeline caído en vez de un reporte con datos viejos.

**Silencio cuando no hay novedades:** si el delta viene vacío, no envía nada. Un
reporte que llega siempre igual deja de leerse en dos semanas.

### Credenciales n8n

| Nodo | Credencial |
|---|---|
| `SQL - *` | Microsoft SQL → `catsrvdev01.elcatador.local` / `AIOPS` / `svc_aiops_lectura` |
| `Teams - *` | Microsoft Teams OAuth2 |
| `Correo - Reporte` | Microsoft Outlook OAuth2 |

Variables: `CORREO_DESTINATARIOS`, `JIRA_PROYECTO`, `JIRA_TIPO_INCIDENCIA`

---

# VISTAS PARA POWER BI

| Vista | Uso |
|---|---|
| `vw_cobertura_actual` | Tabla principal con acción por equipo |
| `vw_kpi_cobertura` | Un `%` por día → tendencia para dirección |
| `vw_kpi_por_tipo` | Cobertura por servidor/laptop/desktop |
| `vw_kpi_por_ou` | Cobertura por OU raíz |
| `vw_delta_diario` | Solo lo que cambió desde ayer |
| `vw_licencias_recuperables` | Licencias EPDR en equipos muertos |
| `vw_agentes_no_instalados` | Despliegues pendientes o fallidos |
| `vw_higiene_ad` | Objetos candidatos a limpieza |

---

# RECOMENDACIONES OPERATIVAS

**Horario 02:00.** Después del último contacto del día y antes del primer turno.

**Primera semana en modo observación.** Deja el ticket automático de Jira desactivado
hasta que confíes en los estados. Si `AGENTE_FALLIDO` dispara 80 tickets el primer día
por un falso positivo, quemas la credibilidad antes de empezar.

**No purgues el histórico.** ~350 filas/día = ~128k filas/año. Nada para SQL Server.

**Considera mover la base a CATSRVDB1A.** `CATSRVDEV01` está etiquetado como *"SRV
Desarrollo"*: si se reinstala, pierdes el histórico.

---

# LIMITACIONES CONOCIDAS

- **SoM no devuelve parches faltantes.** Vive en `api/1.4/patch/...`. El campo queda
  en `null` a propósito en vez de inventarse.
- **Los enums de WatchGuard no están interpretados.** `license_status`,
  `isolation_state`, `encryption` y `platform_id` se guardan crudos. Solo `type`
  está traducido porque el patrón es inequívoco.
- **La MAC no sirve como llave.** Hay adaptadores virtuales compartidos entre equipos
  distintos: `00:09:0F:FE:00:01` aparece en LAPTOPCAT15, LAPTOPCAT137 y LAPTOPCAT133.
- **El workflow nativo pagina una sola vez** en la rama de AD.

---

# ARCHIVOS

```
conciliacion-ad-patchmanager-epdr/
├── README.md
├── .env.ejemplo              Plantilla de credenciales (con comillas)
├── ejecutar.sh               validar | ous | diagnostico | completo | json | prueba
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── extractores/
│   ├── normalizar.py         Hostnames, fechas, OUs, clasificación
│   ├── config.py             Variables de entorno
│   ├── fuente_admanager.py   ADManager Plus API v2
│   ├── fuente_patchmanager.py Endpoint Central API 1.4 SoM
│   ├── fuente_epdr.py        WatchGuard EPDR v1 + deduplicación
│   ├── conciliar.py          Motor de conciliación y filtro de OU
│   ├── cargar_sql.py         Carga con snapshot histórico
│   ├── main.py               Orquestador CLI
│   └── prueba_conciliacion.py 45 pruebas sin tocar APIs
├── sql/
│   ├── 00_crear_bd.sql       Base de datos
│   ├── 01_tabla.sql          Tabla + 5 índices
│   ├── 02_vistas.sql         8 vistas
│   ├── 03_usuarios.sql       Logins con privilegio mínimo
│   ├── 04_verificar.sql      Diagnóstico
│   ├── desplegar.sh
│   └── desplegar.ps1
└── n8n/
    ├── workflow_1_simple.json    Recomendado (6 nodos)
    ├── workflow_2_nativo.json    Sin Docker (16 nodos)
    ├── workflow_3_reporte.json   Reporte diario (11 nodos)
    └── codigo_conciliar.js       Lógica idéntica al Python
```
