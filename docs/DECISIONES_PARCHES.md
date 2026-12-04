# AIOPS-Radar — Decisiones del módulo de parches

| # | Fecha | Decisión | Motivo | Descartado |
|---|---|---|---|---|
| R-01 | 2026-12-03 | El sistema se llama **AIOPS-Radar · Tablero de Riesgo TI** | Ya no mide solo compliance: parches, MFA y riesgo | Mantener "compliance-system" |
| R-02 | 2026-12-03 | No renombrar base `AIOPS`, usuarios `svc_aiops_*` ni vistas | Migrar histórico y credenciales sin beneficio | Renombrar todo |
| R-03 | 2026-12-03 | Renombrado como fase aislada antes de parches | No mezclar cambios de nombre con funcionalidad | Hacerlo junto al módulo |
| P-01 | 2026-12-03 | Fuente principal `/dcapi/threats/systemreport/patches` (`pageLimit=300`) | Todos los equipos y su lista en una llamada | `api/1.4/patch/systemreport?resid=` (vacío) |
| P-02 | 2026-12-03 | Clave separada `PMP_PATCH_AUTHTOKEN`, solo lectura | La clave SoM no tiene acceso y tenía escritura | Ampliar la clave SoM |
| P-03 | 2026-12-03 | Solo cuentan acumulativos de Windows (Cumulative Update, sin Preview) | Decisión del usuario | Cualquier crítico (99% en rojo) |
| P-04 | 2026-12-03 | Gravedades Critical, Important y Unrated; Unrated solo pesa al superar el umbral | El acumulativo del mes llega sin clasificar | Ignorar Unrated |
| P-05 | 2026-12-03 | Estado solo con lo pendiente | El instalado deja de listarse al salir uno nuevo | Disponible vs. instalado |
| P-06 | 2026-12-03 | No usar aprobación para el estado, ni en servidores | Hay instalados `unapproved` | Solo aprobados en servidores |
| P-07 | 2026-12-03 | Endpoints 30 / 60 días | Un ciclo mensual de margen | — |
| P-08 | 2026-12-03 | Servidores 50 / 90 días | Ventanas de mantenimiento más largas | Igual que endpoints |
| P-09 | 2026-12-03 | Indicadores separados endpoints / servidores | Reglas y dueños distintos | Un solo indicador |
| P-10 | 2026-12-03 | .NET fuera del oficial; ambas variantes guardadas; interruptor solo de vista | No se aplica .NET hoy; decidir luego sin perder histórico | Botón que escriba configuración |
| P-11 | 2026-12-03 | Legacy fuera del indicador, sección aparte, nunca verde | Riesgo aceptado visible | Excluir sin mostrar |
| P-12 | 2026-12-03 | Vigentes sin datos de Patch Manager = DESCONOCIDO y restan | Lo no visto no cumple | Excluirlos |
| P-13 | 2026-12-03 | No guardar instalados; pendientes 90 días + resumen por equipo | Decisión del usuario; volumen | Historial completo |
| P-14 | 2026-12-03 | `install_error_code` -1 no es error | Viene con mensaje de éxito | Todo código numérico es error |
| P-15 | 2026-12-03 | Terceros, Office, SSU, opcionales, Moderate y Low visibles sin incumplimiento | Decisión del usuario | Incluirlos |
| P-16 | 2026-12-04 | Metas 95 % endpoints y 98 % servidores (`META_PARCHES_*`) | Respuesta del usuario en Fase 0 | Meta única |
| P-17 | 2026-12-04 | Legacy por sistema operativo: Windows Server 2012 R2, Windows 7 y Windows 8 (`PARCHES_SO_LEGACY`) | Respuesta del usuario en Fase 0 | Detectar legacy por fecha del último parche |
| P-18 | 2026-12-04 | Parches corren en cada corrida del programador, tras la conciliación | Respuesta del usuario en Fase 0 | Corrida aparte o solo una vez al día |
| P-19 | 2026-12-04 | Estados de parches sin color (símbolo + texto) hasta aprobar §3 de la identidad visual | La paleta de estado no está aprobada | Rojo y ámbar en barras y fichas |
| P-20 | 2026-12-04 | En móvil se ocultan las fichas de estado; el porcentaje de cada tipo sigue abriendo el listado | Pantalla estrecha; las cifras y la tendencia van primero | Fichas también en móvil |
| P-21 | 2026-12-04 | Escaneo con más de 7 días (`PARCHES_ESCANEO_DIAS_MAX=7`) cuenta como DESCONOCIDO | Decisión del usuario tras revisar 14 portátiles apagados o fuera de red | Plazo mayor (p. ej. 30 días) |

## Pendiente de decisión

* **Guardia `PARCHES_MAX_DESCONOCIDO_PCT=20`:** sin validar con datos reales. En el demo hay muchos vigentes sin datos; en producción el número puede pasar del 20 % y bloquear la carga.
* **Token `PMP_PATCH_AUTHTOKEN`:** lo pone el usuario en `.env`. Sin él, parches no corre.
* **Identidad §3 y §4:** colores de estado y tipografía de marca pendientes de aprobación.
* **Distribución real:** metas y plazos (30/60 y 50/90 días) son supuestos hasta ver la distribución real de endpoints y servidores en `catsrvdev01`.
