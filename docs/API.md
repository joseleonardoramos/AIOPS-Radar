# Contrato de la API

> Generado con `python tools/gen_api_doc.py`. Documentacion interactiva en `/docs`.

Todos los endpoints son **GET** y de solo lectura, salvo los **POST** de `/api/gestion/*` (excepciones, solo Admin). Los que llevan `fecha` aceptan `YYYY-MM-DD` (sin ella, el ultimo snapshot). Fecha sin snapshot: **404**; mal escrita: **422**; fallo de SQL Server: **503** (mensaje sin datos sensibles).

| Endpoint | Para que sirve | Parametros |
|---|---|---|
| `/api/salud` | Estado del pipeline y frescura de los datos | — |
| `/api/fechas` | Catalogo de snapshots disponibles | `limite` |
| `/api/overview` | KPI + cortes + motivos + antiguedad en una sola llamada | `fecha` |
| `/api/kpi` | KPIs con variacion vs. dia anterior y brecha a meta | `fecha` |
| `/api/por-tipo` | Compliance por tipo de equipo | `fecha` |
| `/api/por-ou` | Compliance por OU raiz | `fecha` |
| `/api/motivos` | Pareto de motivos de incumplimiento | `fecha` |
| `/api/antiguedad` | Distribucion del incumplimiento por rango de dias | `fecha` |
| `/api/tendencia` | Serie de los ultimos N dias (compat. v1) | `dias` |
| `/api/tendencia-rango` | Serie por dia, semana o mes | `granularidad`, `desde`, `hasta` |
| `/api/cola` | Cola de trabajo priorizada | `fecha`, `prioridad`, `tipo`, `ou`, `q`, `limite` |
| `/api/equipos` | Lista de equipos detras de un numero (drill-down) | `filtro`*, `fecha`, `valor`, `tipo`, `ou`, `limite` |
| `/api/diferencias` | Brechas entre Active Directory, Patch Manager y EPDR | `fecha` |
| `/api/no-gobernados` | Equipos con agente que no estan en AD | `fecha` |
| `/api/higiene` | Objetos de AD candidatos a limpieza | `fecha`, `limite` |
| `/api/reincidentes` | Equipos con mas dias incumpliendo | `limite`, `minimo_dias` |
| `/api/comparar` | Que cambio entre dos fechas | `fecha_a`*, `fecha_b`* |
| `/api/buscar-equipo` | Autocompletado de equipos | `q`* |
| `/api/trayectoria/{host}` | Historial dia a dia de un equipo | `host`*, `solo_cambios` |
| `/api/consistencia` | ¿Las vistas SQL cuadran entre si y con el detalle? | `fecha` |
| `/api/diagnostico` | Verifica que la BD cumple el contrato que la app espera | — |
| `/api/exportar/{recurso}` | CSV con BOM para Excel (queda en el log de auditoria) | `recurso`*, `fecha` |
| `/api/mfa/fechas` | Fechas con snapshot de MFA | — |
| `/api/mfa/resumen` | Cumplimiento MFA por tenant (habilitados, sin invitados) | `fecha` |
| `/api/mfa/usuarios` | Usuarios detras de cada numero (drill-down) | `tenant`*, `filtro`, `valor`, `fecha` |
| `/api/mfa/tendencia` | Serie diaria del % de cumplimiento de un tenant | `tenant`*, `dias` |
| `/api/parches/fechas` | Fechas con snapshot de parches | — |
| `/api/parches/resumen` | KPI de parches por tipo de equipo, en la variante pedida | `fecha`, `net` |
| `/api/parches/equipos` | Equipos con su estado de parches (drill-down) | `fecha`, `net`, `estado`, `tipo` |
| `/api/parches/equipo/{host}` | Pendientes y trayectoria de atraso de un equipo | `host`*, `fecha`, `net` |
| `/api/parches/por-kb` | KB pendientes que mas equipos afectan | `fecha` |
| `/api/parches/legacy` | Sistemas legacy: riesgo aceptado, fuera del indicador | `fecha` |
| `/api/parches/tendencia` | Serie diaria del % de parcheo por tipo de equipo | `desde`, `net` |
| `/api/excepciones` | Excepciones con su estado, conteo por estado y contador de excluidos por indicador | `estado`, `afecta` |
| `/api/excepciones/excluidos` | Objetos que una excepcion saca hoy del indicador (drill-down del contador) | `afecta`*, `tenant` |
| `/api/riesgo` | Problemas abiertos, por gravedad, con desde cuando y cuantos casos | `empresa` |
| `/api/riesgo/casos` | Casos abiertos de un problema: equipo o usuario, de quien es y desde cuando | `problema`*, `empresa` |
| `POST /api/riesgo/seguimiento` | Anota responsable, estado y fecha de un problema o de un caso (solo Admin) | — |
| `/api/riesgo/trimestre` | Resumen de un trimestre: inicio frente a fin | `t`, `empresa` |
| `/api/gestion/yo` | Quien soy para la gestion: si esta activa, mi correo y si soy Admin | — |
| `POST /api/gestion/excepciones` | Crea una excepcion (solo Admin) | — |
| `POST /api/gestion/excepciones/{id_}/extender` | Extiende la vigencia de una excepcion activa (solo Admin) | `id_`* |
| `POST /api/gestion/excepciones/{id_}/revocar` | Revoca una excepcion; nunca se borra (solo Admin) | `id_`* |
| `POST /api/login` | Entra con usuario y clave de AD; pone la cookie de sesion | — |
| `POST /api/logout` | Cierra la sesion (borra la cookie) | — |
| `/api/sesion` | Quien soy: si el login esta activo, mi usuario y mi rol | — |

`*` = obligatorio.
