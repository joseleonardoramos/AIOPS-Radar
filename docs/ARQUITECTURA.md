# Arquitectura

```mermaid
flowchart LR
  AD[ADManager Plus<br/>API v2] --> X
  PMP[Patch Manager Plus<br/>API 1.4 SoM] --> X
  EP[WatchGuard EPDR<br/>API v1] --> X
  subgraph PIPE[Contenedor aiops-radar-job · extractores/]
    X[fuente_*.py<br/>reintentos · paginacion] --> D[deduplicar<br/>por hostname] --> C[conciliar.py<br/>estados y cobertura] --> G{guardia}
    G -- ok --> L[cargar_sql.py<br/>DELETE+INSERT en 1 transaccion]
    G -- falla --> A[aborta: la BD no se toca]
  end
  SCH[programador.py<br/>02:00] --> PIPE
  L -->|svc_aiops_carga| T[(AIOPS.inventario_conciliado)]
  T --> V[vw_* · 02 / 05 / 06]
  V -->|svc_aiops_lectura| API[Contenedor dashboard<br/>FastAPI · solo lectura]
  V -->|svc_aiops_lectura| N8[n8n 06:30 · Power BI]
  PIPE -. salida/ultima_corrida.json .-> API
  API --> UI[Navegador<br/>7 vistas · todo clicable]
```

## Quien puede hacer que

| Principal | Contenedor | Permisos | Ve las credenciales de las fuentes |
|---|---|---|---|
| `svc_aiops_carga` | pipeline / programador | `SELECT, INSERT, DELETE` sobre `inventario_conciliado` | si (son suyas) |
| `svc_aiops_lectura` | dashboard, n8n, Power BI | `SELECT` solo sobre vistas | **no** |
| administrador | tu estacion, una vez | `sql/desplegar.sh` | — |

El dashboard no recibe `ADM_*`, `PMP_*` ni `EPDR_*` (una prueba lo exige), corre como usuario sin privilegios, con el sistema de archivos de solo lectura, y solo consulta **vistas** con parametros `?`.

## Flujo de un dia

1. 02:00 `programador` lanza `main.py --modo completo` en un proceso aparte (si no termina en 60 min, lo mata).
2. Extrae las tres fuentes (AD: lotes de 100; SoM: 1000; EPDR: 1000 con token de 60 min), con reintentos.
3. Deduplica, concilia y **la guardia decide**. Si no pasa: codigo 3, la base queda intacta y el motivo queda en `ultima_corrida.json`. El programador reintenta (2 veces, 15 min).
4. Si pasa: una transaccion `DELETE` del dia + `INSERT` (idempotente; nunca borra otros dias). Error → rollback, codigo 4.
5. El dashboard consulta `vw_estado_pipeline` cada 30 s; si cambio el snapshot descarta su cache. El navegador revalida con ETag y recibe `304` si no hay nada nuevo.
6. 06:30 n8n (workflow 3) lee las mismas vistas que el dashboard (`vw_compliance_kpi`, `vw_compliance_por_tipo`, `vw_compliance_motivos`, `vw_estado_pipeline`) y avisa solo si hay cambios.

**Parches** (despues de la conciliacion, mismo programador): si `PROGRAMADOR_PARCHES` lo permite, `parches_main.py` extrae Patch Manager con `PMP_PATCH_AUTHTOKEN` (clave propia, solo lectura), aplica las reglas de `parches_reglas.py`, pasa su **propia guardia** (caida o mas de `PARCHES_MAX_DESCONOCIDO_PCT` de equipos vigentes en DESCONOCIDO) y carga `parches_equipo` y `parches_pendientes` en una transaccion por dia, con retencion `PARCHES_RETENCION_DIAS`. Tiene su propio tope de tiempo y su estado en `salida/ultima_corrida_parches.json`. Si parches falla, la conciliacion ya quedo publicada y no se reintenta.

**MFA** (despues de la conciliacion, en la primera hora de `PROGRAMADOR_HORA`): `mfa_main.py` lee los usuarios de AD por ADManager y, por cada tenant de `MFA_TENANTS`, los usuarios y metodos de Microsoft Graph; cruza Entra con AD, pasa su **propia guardia** y carga `mfa_usuarios` en una transaccion por tenant y dia. Si un tenant falla, los demas se publican igual. Estado en `salida/ultima_corrida_mfa.json`; la pestaña MFA lo muestra. El dashboard tampoco recibe los secretos `MFA_*`. Detalle en `MFA.md`.

## Login (fase L)
Con `LDAP_SERVIDORES` puesto, `app/middleware.py` exige una sesion en `/api/*`, `/docs` y `/openapi.json` (`/healthz`, `/readyz`, `/api/login`, `/api/sesion` y los estaticos son publicos).
`app/auth.py` valida usuario y clave con `app/ldap_auth.py` (bind LDAPS como `usuario@dominio`, rol por grupo de AD con la regla de cadena para grupos anidados) y entrega una cookie
firmada y sin estado (`app/sesion.py`, HttpOnly, SameSite=Strict). `app/gestion.py` toma de ahi el actor y si es Admin. El dashboard sigue sin recibir credenciales de las fuentes.

## Decisiones

* **La regla de negocio vive en un solo lugar de cada capa**: la clasificacion por equipo en `conciliar.py`; el indicador de compliance en `05_compliance.sql`. El dashboard no recalcula el KPI: lo **contrasta** (`/api/consistencia`, 15 comprobaciones).
* **Guardia antes de borrar.** El patron «borra el dia e inserta» es correcto *si* los datos son buenos; la guardia lo hace seguro.
* **Parches y MFA no bloquean compliance.** Cada modulo tiene su proceso, su guardia y su estado: una falla de parches no revierte ni retrasa la carga de equipos.
* **Un solo repositorio, dos imagenes** (`--target pipeline` / `dashboard`): se construyen con el mismo Dockerfile pero no comparten dependencias ni secretos.
* **Pruebas contra el codigo de produccion, no contra maquetas**: el `pyodbc` de prueba ejecuta el SQL real de `cargar_sql.py` y rechaza textos largos como SQL Server; el SQL de SQLite se **valida contra el T-SQL real** con un parser (`test_sql_contract.py`), de modo que no pueden desviarse.
