# AIOPS-Radar — Decisiones de implementación

| # | Fecha | Decisión | Motivo | Descartado |
|---|---|---|---|---|
| F-R1 | 2026-12-03 | Renombrado de imágenes (`aiops-radar-pipeline:2.0`, `aiops-radar-dashboard:2.0`), contenedores (`aiops-radar-job`, `aiops-radar-programador`, `aiops-radar-dashboard`) y proyecto Compose (`aiops-radar`) | Nombre del sistema según `RENOMBRADO_AIOPS_RADAR.md` | Mantener nombres viejos |
| F-R2 | 2026-12-03 | El servicio Compose del job se llama `conciliacion` (sin cambio) | Evita romper comandos y documentación de operación | Renombrar el servicio |
| F-R3 | 2026-12-03 | Las etiquetas `APP=` de las conexiones SQL pasan a `aiops-radar-dashboard` y `aiops-radar-mfa` | Identificación consistente en `sys.dm_exec_sessions`; no es un objeto de base de datos | Dejar los nombres viejos |
| F-R4 | 2026-12-03 | La palabra "conciliación" como término funcional (módulos, mensajes de log, `prueba_conciliacion.py`) no cambia | El renombrado cubre nombres de producto, imagen y contenedor, no el vocabulario del proceso | Renombrar todas las apariciones |
| F-R5 | 2026-12-03 | El dashboard v1 (`compliance-dashboard`, puerto 8080) no se toca | Sigue en paralelo hasta que se apague (CLAUDE §12, pregunta 16) | Renombrarlo |
| F-R6 | 2026-12-03 | Base `AIOPS`, usuarios `svc_aiops_*`, vistas `vw_*` y variables del `.env` sin cambio | Ver `RENOMBRADO_AIOPS_RADAR.md` §2 | — |
| P0-1 | 2026-12-07 | Las listas de OU (`OU_INCLUIDAS`, `OU_EXCLUIDAS`) solo filtran objetos de AD. Un equipo con agente (Patch Manager o EPDR) y sin AD es siempre `NO_GOBERNADO`, `en_ad=0`, crítico, fuera del KPI y visible en "Fuera de gobierno" | Antes se filtraba por la OU que reporta EPDR y esos equipos se descartaban sin dejar rastro (2 en los datos de prueba) | Filtrarlos por la OU de EPDR |
| P1-8 | 2026-12-08 | Se retira `EXCLUIR_DESHABILITADOS`: un equipo deshabilitado en AD nunca se descarta. Queda con `ad_vigente=0`, fuera del KPI, y aparece en higiene (y en el detalle si aún tiene agente) | Con `true` el equipo desaparecía entero, también con un agente activo, y la higiene no podía mostrar deshabilitados. El KPI no cambia: el alcance ya exige `ad_vigente=1` | Dejar la opción con `false` por defecto |
| P1-9 | 2026-12-08 | `SIN_LOGON_ESPERADO` (`fuente_admanager.py`) = `AZUREADSSOACC` y los nombres que terminan en `DMZ`, `WEB` u `OS01` (más dígitos). La marca deja el equipo **vigente** aunque no haga logon: cuenta en el KPI y debe tener EPDR y agente de parches | Son servidores de la DMZ fuera del dominio con objeto en AD; sin la marca saldrían como "sin logon" y fuera del indicador. Snapshot 2026-12-08: CATSRVOS01, CATSRVDMZ01, CATSRVDMZ02 y CATSRVWEB01 en AD, vigentes y `COMPLETO` | Excluirlos del KPI; un servidor nuevo de la DMZ con otro nombre necesita agregarse al patrón |

Historial de decisiones de parches: `docs/DECISIONES_PARCHES.md`.
