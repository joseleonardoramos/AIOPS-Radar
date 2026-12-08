# AIOPS-Radar — Especificación del módulo de postura de parches

> Estado: **aprobada por el usuario (2026-12-03)**, pendiente de implementar (después de la Fase R).
> Fuente de verdad de las reglas. Si el código y este documento difieren, gana este documento hasta
> que el usuario apruebe un cambio; registrar la diferencia en `docs/DECISIONES_PARCHES.md`.

## 1. Objetivo

Medir si cada equipo tiene al día los **acumulativos de Windows**, no solo si tiene el agente.
Produce dos indicadores separados (endpoints y servidores), lo que le falta a cada equipo, una sección
aparte para sistemas legacy y un interruptor para ver el efecto de incluir .NET.

Fuera de alcance: WatchGuard Vulnerability Assessment, CVSS, puntuación de riesgo, tickets.

## 2. Fuentes (verificadas contra producción)

### 2.1 Credencial
- `PMP_PATCH_AUTHTOKEN`: API Key nueva, solo lectura, módulo de parches. Header `Authorization: <clave>`.
- `PMP_AUTHTOKEN` (SoM) no tiene acceso a parches (errores `1010`/`IAM0002`). No reutilizar.
- Si `PMP_PATCH_AUTHTOKEN` está vacía, el módulo se omite con aviso; la conciliación sigue.

### 2.2 Endpoints

| Endpoint | Resultado | Uso |
|---|---|---|
| `GET /dcapi/threats/systemreport/patches?page=1&pageLimit=300` | 277 equipos en una página | **Principal** |
| `GET /api/1.4/patch/scandetails?page=1&pagelimit=1000` | 281 equipos | Nombre y frescura del escaneo |
| `GET /api/1.4/patch/systemreport?resid=<n>` | `total: 0` con `resid` real | **No usar** |

Paginación: `systemreport/patches` → `metadata.totalPages`, `metadata.totalRecords` (texto),
`metadata.links.next`. `scandetails` → `message_response.total`, `message_response.limit`.
Recorrer todas las páginas aunque hoy sea una.

### 2.3 Forma de `systemreport/patches`

```json
{ "metadata": {"pageLimit": 300, "totalRecords": "277", "totalPages": 1, "page": 1,
               "links": {"next": null, "prev": null}},
  "response_code": 200, "message_type": "systemreport",
  "message_response": { "systemreport": [
    { "resource_id": "907",
      "patches": [
        { "patch_id": "45977",
          "patchname": "Windows10.0-KB5131085-x64-2019.msu",
          "patch_description": "2026-11 Cumulative Update for Windows Server 2019 for x64-based Systems (KB5131085)",
          "severity": "Critical", "update_type": "Security Updates", "bulletinid": "MS26-NOV3",
          "vendor_name": "Microsoft", "platform_name": "Windows",
          "patch_released_time": "1794333639000", "patch_status": "Missing",
          "installed_time": "--", "patch_approval_status": "unapproved",
          "reboot_required": "required", "install_error_code": "--", "deployment_remarks": "--" } ] } ] } }
```

Cada equipo trae solo `resource_id` y `patches`; el nombre sale de `scandetails`.

### 2.4 Campos usados de `scandetails`
`resource_id`, `resource_name`, `last_scan_time`, `last_successful_scan` (ms), `scan_status`
(228 = completado), `patch_status_label`, `patch_scan_error_code`, `resource_health_status`
(1/2/3, guardar crudo, no usar para el estado).

### 2.5 Rarezas confirmadas

| Rareza | Tratamiento |
|---|---|
| Vacíos como `"--"` | `None` (reusar `normalizar.limpio`) |
| Números como texto | Convertir explícitamente |
| `installed_time` ms o `"--"` | `None` si `"--"` |
| `install_error_code` `"--"` y `-1` | **No son error** (`-1` viene con "The operation completed successfully") |
| Errores reales observados | `92, 14015, 328, 341, 340, 73, 743` (todo distinto de `--`, `-1`, `0`) |
| El acumulativo instalado deja de listarse cuando sale uno nuevo | Estado calculado **solo con lo pendiente** |
| `patch_approval_status` no refleja el despliegue (instalados `unapproved`) | **No usar para el estado**, en ningún tipo |
| CVE solo en `patch_description` (~2.7%), sin CVSS | Regex, solo informativo |
| El acumulativo del mes llega `Unrated` | Cuenta igual (§3.1) |
| 4 equipos en `scandetails` sin escaneo ni lista | `DESCONOCIDO` |

### 2.6 Volumen (2026-12-03)
277 equipos con lista · 7,367 parches · 4,380 pendientes · endpoints con datos 244 de ≈292 en AD ·
servidores con datos 33.

## 3. Reglas de negocio

### 3.1 Parches que cuentan
1. `vendor_name` empieza con `Microsoft`.
2. `patch_description` contiene `Cumulative Update` (sin distinguir mayúsculas).
3. `patch_description` **no** contiene `Preview`.
4. `severity` en `PARCHES_GRAVEDADES` = `Critical,Important,Unrated`.
5. No es .NET (`.NET` en la descripción), salvo en la variante "con .NET" (§3.5).

**Unrated** cuenta como cualquier otro: **solo genera incumplimiento cuando supera el umbral** del
tipo de equipo.
**No cuentan nunca** (visibles, sin incumplimiento): terceros, Office, SSU, .NET (variante oficial),
opcionales, Feature Packs, Service Packs, Definition Updates, Moderate y Low.
**Aprobación:** no se considera en ningún tipo de equipo.

### 3.2 Atraso
`atraso_dias` = días entre hoy (fecha local) y `patch_released_time` del acumulativo **pendiente**
que cuenta más antiguo. Sin pendientes que cuentan → 0. No se compara contra lo instalado.

### 3.3 Estados

| Estado | Endpoint | Servidor | ¿Cumple? |
|---|---|---|---|
| `LEGACY` | marcado legacy (§3.4) | igual | Fuera del indicador |
| `DESCONOCIDO` | sin datos en Patch Manager, sin escaneo o > `PARCHES_ESCANEO_DIAS_MAX` (7) | igual | **No** |
| `AL_DIA` | atraso ≤ 30 | ≤ 50 | **Sí** |
| `ATRASADO` | 31–60 | 51–90 | No |
| `MUY_ATRASADO` | > 60 | > 90 | No |

Orden: `LEGACY` → `DESCONOCIDO` → por atraso. Tipo de equipo: `tipo_equipo` de la conciliación
(`Laptop`/`Desktop` = endpoint, `Servidor` = servidor). `Almacenamiento`, `Cuenta de servicio` y
`Sin clasificar` no entran a los indicadores; aparecen en el detalle.

### 3.4 Sistemas legacy
Equipos que no pueden recibir el acumulativo actual. Salen del indicador y se muestran en
**"Sistemas legacy — riesgo aceptado"**.

1. **Automático por SO:** `PARCHES_SO_LEGACY`, textos buscados en el SO (AD o `scandetails`).
   Ej.: `"Windows Server 2012,Windows 10 Version 1909"`.
2. **Manual por equipo:** excepción gestionada (`CLAUDE.md` §9.2), clasificación `SISTEMA_LEGACY`,
   `afecta=parches`, motivo y caducidad. Mientras no exista, lista temporal `PARCHES_EQUIPOS_LEGACY`
   (hostnames) documentada como provisional.

Un legacy **nunca se muestra verde**; su sección muestra atraso real, pendientes y `legacy_motivo`
(`so:<texto>` o `manual:<motivo>`). El KPI muestra "N sistemas legacy fuera del indicador".
Una excepción vencida devuelve el equipo al indicador.
Ejemplos: `TESTAPP01` (Windows Server 2012 R2), `VWORKSTATIONTI2` (Windows 10 1909).

### 3.5 Interruptor de .NET
- El pipeline calcula **ambas variantes** cada corrida: `estado_parches`/`dias_atraso` (sin .NET) y
  `estado_parches_con_net`/`dias_atraso_con_net`.
- `PARCHES_INCLUIR_NET=false` decide la **oficial** (KPI, n8n, consistencia, tendencia).
- En la pestaña, interruptor **"Incluir .NET"**: cambia la vista, **no escribe en la base**, y avisa
  cuando la vista no coincide con la oficial.

### 3.6 Indicadores
```
% parcheo endpoints  = endpoints vigentes en AD en AL_DIA  / endpoints vigentes en AD (sin LEGACY)
% parcheo servidores = servidores vigentes en AD en AL_DIA / servidores vigentes en AD (sin LEGACY)
```
- Vigente en AD = mismo criterio de compliance, con las mismas exclusiones.
- Vigentes sin datos de Patch Manager → `DESCONOCIDO`, **restan**.
- Con datos de parches pero sin AD → detalle, fuera del indicador.
- Metas por defecto: `META_PARCHES_ENDPOINTS=95`, `META_PARCHES_SERVIDORES=98` (confirmar).

### 3.7 Detalle (no decide el estado)
Última vez parchado (máximo `installed_time` de cualquier fabricante, puede ser vacío), KB y fecha del
pendiente más antiguo que cuenta, pendientes por grupo (cuentan, .NET, terceros, otros), reinicio
requerido, errores de instalación, último escaneo, `resource_health_status` crudo.

## 4. Configuración (`.env` y `.env.ejemplo`)

```
PMP_PATCH_AUTHTOKEN=
PARCHES_ENDPOINT_DIAS=30
PARCHES_ENDPOINT_DIAS_MAX=60
PARCHES_SERVIDOR_DIAS=50
PARCHES_SERVIDOR_DIAS_MAX=90
PARCHES_ESCANEO_DIAS_MAX=7
PARCHES_GRAVEDADES="Critical,Important,Unrated"
PARCHES_INCLUIR_NET=false
PARCHES_SO_LEGACY=
PARCHES_EQUIPOS_LEGACY=
PARCHES_RETENCION_DIAS=90
PARCHES_PAGE_LIMIT=300
PARCHES_MAX_DESCONOCIDO_PCT=20
META_PARCHES_ENDPOINTS=95
META_PARCHES_SERVIDORES=98
```
Las que usa el dashboard se agregan al servicio `dashboard` del compose (no usa `env_file`).

## 5. Modelo de datos (`sql/09_parches.sql`)

### 5.1 `dbo.parches_equipo` (una fila por equipo y snapshot)
`snapshot_date`, `host`, `resource_id`, `tipo_equipo`, `en_ad`, `ad_vigente`, `es_legacy`,
`legacy_motivo`, `sistema_operativo`, `ultimo_escaneo`, `dias_sin_escaneo`, `escaneo_estado`,
`salud_pmp`, `estado_parches`, `dias_atraso`, `estado_parches_con_net`, `dias_atraso_con_net`,
`kb_pendiente_mas_antiguo`, `fecha_pendiente_mas_antiguo`, `pend_cuentan`, `pend_net`,
`pend_terceros`, `pend_otros`, `pend_reinicio`, `errores_instalacion`, `ultima_vez_parchado`,
`cargado_en` (`DEFAULT SYSUTCDATETIME()`).
Única: (`snapshot_date`, `host`). Índices: (`snapshot_date`, `estado_parches`),
(`snapshot_date`, `tipo_equipo`), (`host`, `snapshot_date`). No se purga.

### 5.2 `dbo.parches_pendientes` (solo `Missing`)
`snapshot_date`, `host`, `resource_id`, `patch_id`, `kb` (regex `KB\d{6,7}`), `titulo`,
`fabricante`, `tipo_actualizacion`, `gravedad`, `boletin`, `publicado`, `dias_desde_publicacion`,
`cuenta_indicador`, `cuenta_indicador_con_net`, `es_net`, `es_acumulativo`, `aprobado` (dato),
`reinicio`, `codigo_error`, `cve`.
Índices: (`snapshot_date`, `host`), (`snapshot_date`, `kb`). Retención `PARCHES_RETENCION_DIAS`.
Medir largos reales antes de fijar `VARCHAR` (el shim de pruebas valida límites).

### 5.3 Vistas (`GRANT SELECT … TO svc_aiops_lectura`)
`vw_parches_kpi` (por fecha y tipo, ambas variantes), `vw_parches_detalle`, `vw_parches_pendientes`,
`vw_parches_legacy`, `vw_parches_por_kb`. Exponer la última carga de parches para la caché.

### 5.4 Contrato y despliegue
Agregar vistas a `07_verificar_contrato.sql`, `app/repo.py` (`CONTRATO`), `test_sql_contract.py` y
`app/demo/views_sqlite.sql`. `desplegar.sh/.ps1`: `09_parches.sql` después de `08` y antes de `07`.

## 6. Pipeline

| Archivo | Rol |
|---|---|
| `extractores/fuente_parches.py` | Descarga y normaliza (usa `http_util`) |
| `extractores/parches_reglas.py` | Funciones puras: `cuenta_indicador`, `es_net`, `atraso`, `estado`, `es_legacy` |
| `extractores/parches_main.py` | Extraer → cruzar con el snapshot de compliance → calcular → guardia → cargar |
| `extractores/parches_sql.py` | Carga transaccional y retención (reusar cadena ODBC de `mfa_sql.py`) |

- Corre después de la conciliación, en cada hora del programador (o `PROGRAMADOR_PARCHES_HORA`).
- Transacción propia: si falla, compliance y MFA no se tocan.
- Requiere el snapshot de compliance del día (tipo, `en_ad`, `ad_vigente`, SO).
- Estado en `salida/ultima_corrida_parches.json` y `corridas.jsonl`.
- Salidas: 0 ok · 1 extracción · 3 guardia · 4 carga · 5 sin snapshot de compliance del día.

**Guardia:** no publicar si lo descargado < `totalRecords`; si los equipos con datos caen más de
`UMBRAL_CAIDA_PCT`; o si `DESCONOCIDO` **entre los equipos con agente** supera `PARCHES_MAX_DESCONOCIDO_PCT` cuando el día anterior no
(los vigentes sin agente siguen DESCONOCIDO en el indicador pero no cuentan para la guardia: `DECISIONES_PARCHES.md` P-22).

## 7. API (solo lectura)

| Ruta | Devuelve |
|---|---|
| `GET /api/parches/resumen?fecha=&net=` | KPI por tipo, conteos por estado, legacy, variantes |
| `GET /api/parches/equipos?fecha=&net=&estado=&tipo=` | Detalle por equipo (drill-down) |
| `GET /api/parches/equipo/{host}?fecha=` | Pendientes y trayectoria de atraso |
| `GET /api/parches/por-kb?fecha=&net=` | KB que más equipos afectan |
| `GET /api/parches/legacy?fecha=` | Sistemas legacy |
| `GET /api/parches/tendencia?desde=&net=` | Serie por día y tipo |

`net` = `oficial` (por defecto) · `sin` · `con`; respuesta con `variante_oficial` y
`variante_mostrada`. Errores 404/422/503 como el resto. Si faltan las vistas: 503 claro y el resto
del dashboard funciona. Comprobaciones en `/api/diagnostico` y `/api/consistencia`. `make api-doc`.

## 8. Frontend (`frontend/src/`)

Pestaña **"Parches"** (`js/06-parches.js` o siguiente número libre):
- Tarjetas: % endpoints y % servidores al día, meta, variación, "faltan N equipos".
- Interruptor "Incluir .NET" con aviso cuando difiere de la oficial.
- Distribución por estado y tipo, clicable.
- Tabla `DataGrid`: equipo, usuario asignado, tipo, estado, atraso, KB más antiguo, última vez
  parchado, último escaneo, pendientes que cuentan, terceros.
- Detalle del equipo: pendientes (marca "cuenta"), línea de tiempo del atraso.
- "KB que más afectan".
- Sección **"Sistemas legacy — riesgo aceptado"**, separada, nunca verde.
- Título y textos con la marca **AIOPS-Radar**.

## 9. Pruebas

Simulador `tests/fakes/patchmanager_parches.py` con la forma de §2.3, fallos 503/429, `"--"`,
números en texto, acumulativo instalado ausente, `Unrated`, .NET, terceros, `-1` y errores reales,
equipo sin escaneo, varias páginas.

| # | Caso | Esperado |
|---|---|---|
| 1–3 | Endpoint con acumulativo pendiente de 25 / 31 / 61 días | AL_DIA / ATRASADO / MUY_ATRASADO |
| 4–6 | Servidor con pendiente de 45 / 51 / 91 días | AL_DIA / ATRASADO / MUY_ATRASADO |
| 7 | `Unrated` de 19 días | Sin incumplimiento |
| 8 | `Unrated` de 40 días en endpoint | ATRASADO |
| 9 | Solo .NET de 90 días | AL_DIA sin .NET; MUY_ATRASADO con .NET |
| 10 | Solo terceros y Moderate viejos | AL_DIA |
| 11 | `Preview` viejo | No cuenta |
| 12 | Pendiente `unapproved` en servidor | Cuenta igual |
| 13–14 | `install_error_code` -1 / 14015 | No suma / suma |
| 15 | Vigente en AD sin datos en Patch Manager | DESCONOCIDO, resta |
| 16 | Último escaneo hace 8 días | DESCONOCIDO |
| 17–18 | Legacy por SO / por lista | LEGACY, fuera del indicador, visible |
| 19 | Con parches sin AD | Detalle, fuera del indicador |
| 20 | `PARCHES_INCLUIR_NET=true` | KPI oficial con .NET |
| 21 | Descargado < `totalRecords` | Guardia rechaza, base intacta |
| 22 | Falla la carga | Rollback, compliance intacto |
| 23 | Sin snapshot de compliance del día | Código 5 |
| 24 | Retención | Pendientes viejos borrados, `parches_equipo` intacto |
| 25 | Contrato | T-SQL analizable, columnas = carga, vistas = `CONTRATO` |
| 26 | API | Rutas, filtros, 404/422/503 |
| 27 | E2E | Pestaña, interruptor, drill-down, legacy |

## 10. Criterios de aceptación
- `make test`, `make e2e` sin fallos; `make verificar` incluye parches.
- Con los datos del 2026-12-03, servidores = 32 al día y 1 muy atrasado (antes de legacy).
- Mostrar la distribución real de endpoints al usuario **antes** de publicar el indicador.
- El interruptor .NET no escribe en la base; un legacy nunca es verde ni entra al denominador.
- Si el módulo falla, compliance y MFA siguen funcionando.
