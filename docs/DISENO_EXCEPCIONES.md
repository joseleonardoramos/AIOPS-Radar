# Diseño · Excepciones gestionadas

Estado: **aprobado** (2026-12-07), con las cuatro recomendaciones de §9. Parte de `CLAUDE.md` §9.2 y §9.3 y de lo verificado en el código.
E0 implementada (rama `fase-e0-excepciones`, `tests/test_excepciones.py`) y validada en `catsrvdev01` el 2026-12-07: contrato `07` OK; alta de CATSRVPR05 dentro del alcance → KPI de hoy 306 en alcance y `excluidos_por_excepcion = 1`, días anteriores sin cambio; revocada el mismo día → vuelve a 307 y queda `REVOCADA` con `hasta_efectiva` = día anterior. CATCLDB01 queda con excepción permanente (ya estaba fuera por AD no vigente). No probado aún: cruce en parches y MFA (sin excepciones de esos tipos).
E1 implementada (rama `fase-e1-excepciones`, `tests/test_excepciones_api.py`): `GET /api/excepciones` (lista, conteo por estado y, por indicador, `en_indicador`, `excluidos`, `pct` = excluidos / (en indicador + excluidos) y `aviso`) y `GET /api/excepciones/excluidos` (drill-down). Siguen el patrón de `parches_routes.py` (router propio, sin pasar por `service.py`); un indicador sin vistas desplegadas se omite. Falta validarla contra SQL Server.

E2 implementada (rama `fase-e2-excepciones`, plan `docs/superpowers/plans/2026-12-07-excepciones-e2.md`, `tests/test_gestion.py` y `tests/test_gestion_api.py`): `GET /api/gestion/yo` y `POST /api/gestion/excepciones`, `/{id}/extender` y `/{id}/revocar`, con la conexión `svc_aiops_gestion` (`GESTION_SQL_USUARIO`; sin ella los POST dan 404), identidad de `X-Auth-Request-Email` solo con `CONFIAR_CABECERAS_PROXY=true`, Admin por `GESTION_ADMINS`, CSRF (JSON + `X-AIOPS-Gestion: 1` + `Origin` del mismo host) y cada cambio con su evento en una transacción (`OUTPUT INSERTED.id`). `vw_excepcion.ultimo_cambio` entra en la versión de datos, así que el KPI cambia sin esperar a la próxima carga. Formulario «Clasificar / excluir» en las listas de equipos, la Cola, Parches y MFA, y Extender / Revocar en la pestaña. Falta validarla contra SQL Server y detrás de oauth2-proxy (§9.1).
Decisiones de implementación de E0: `OUTER APPLY … TOP (1) ORDER BY id DESC` (dos excepciones solapadas no duplican filas);
columnas nuevas al final de cada vista; la fecha local de la revocación es UTC − 4 (Santo Domingo no tiene horario de verano);
la matriz tipo ↔ indicador también va en la base (EQUIPO: compliance o parches, sin tenant; USUARIO: mfa, con tenant).

## 1. Qué resuelve

Hoy un objeto que no puede cumplir (nombre virtual de clúster, cuenta de servicio, break-glass) cuenta como incumplimiento, o se oculta con
`DESCRIPCION_EXCLUIDAS` (vacío, sin motivo ni caducidad). Se necesita sacarlo del indicador **con motivo, dueño y fecha de caducidad**,
sin borrarlo y sin reescribir el histórico.

Criterio de aceptación (CLAUDE.md §10): un objeto de clúster excluido con motivo queda fuera del KPI y visible en "Excepciones".

## 2. Hechos del código que condicionan el diseño

| Hecho | Consecuencia |
|---|---|
| Las vistas se calculan por `snapshot_date` sobre tablas inmutables (`inventario_conciliado`, `mfa_usuarios`, `parches_equipo`) | Las excepciones **no tocan** esas tablas: se cruzan en la vista por fecha. El histórico queda intacto por construcción |
| El indicador se define en tres sitios: `en_alcance` en `vw_compliance_detalle` (05), `en_alcance` en `vw_mfa_detalle` (08) y `en_indicador` en `vw_parches_detalle` (09) | Son los tres únicos puntos a cambiar; las demás vistas heredan |
| `app/middleware.py` solo tiene login Basic de un usuario y toma el correo de cabeceras de proxy sin validar; no hay roles ni POST | La identidad y los roles **no existen**; es la mayor decisión de este diseño (§6) |
| El dashboard usa `svc_aiops_lectura`, sin acceso a tablas base | Escribir exige una segunda conexión con `svc_aiops_gestion` (cambio de principio ya aprobado) |
| `normalizar_host` es la llave de cruce de equipos | `clave` de un EQUIPO = hostname normalizado, reutilizando esa función |
| En SQL Server un `UPDATE … WHERE` exige también `SELECT` | La especificación decía "solo INSERT/UPDATE"; hace falta además `SELECT` sobre `dbo.excepcion` |

## 3. Modelo de datos (`sql/10_excepciones.sql`, idempotente)

Se ejecuta **después de 03 y antes de 05** (las vistas dependen de la tabla). `desplegar.sh/.ps1` y el orden de CLAUDE.md §10 P3 se actualizan.

`dbo.excepcion`, columnas de §9.2 más lo imprescindible:

| Columna | Notas |
|---|---|
| `id` | `INT IDENTITY` PK |
| `tipo_objeto` | `EQUIPO` \| `USUARIO` (CHECK) |
| `clave` | EQUIPO: hostname normalizado. USUARIO: UPN en minúsculas |
| `tenant` | NULL para EQUIPO; obligatorio para USUARIO |
| `afecta` | `compliance` \| `parches` \| `mfa` (CHECK). Una excepción afecta **un** indicador; para dos se crean dos |
| `clasificacion` | nombre_virtual_cluster, infraestructura, sistema_legacy, fuera_de_alcance_aprobado, falso_positivo, cuenta_servicio, break_glass, otro (CHECK) |
| `motivo` | `NVARCHAR(500)` obligatorio, mínimo 15 caracteres |
| `vigente_desde` | `DATE`, por defecto hoy |
| `vigente_hasta` | `DATE` NULL = permanente. Permanente exige `motivo` y la marca `permanente=1` |
| `creado_por`, `creado_en` | del actor autenticado y `SYSUTCDATETIME()` |
| `revocado_por`, `revocado_en` | NULL mientras esté activa |

Reglas en la base, no solo en la API:
- Índice único filtrado `(tipo_objeto, clave, tenant, afecta) WHERE revocado_en IS NULL`: un objeto no puede tener dos excepciones activas para el mismo indicador. Para renovar se revoca y se crea otra.
- `CHECK (vigente_hasta IS NULL OR vigente_hasta >= vigente_desde)`.
- Matriz clasificación ↔ tipo: `cuenta_servicio` y `break_glass` solo USUARIO; `nombre_virtual_cluster` solo EQUIPO.
- Nunca se hace `DELETE`: `svc_aiops_gestion` no tiene ese permiso.

`dbo.excepcion_evento` (solo `INSERT`): una fila por crear / extender / revocar, con el estado anterior y el nuevo en texto. La excepción se **modifica solo** al revocar o al extender `vigente_hasta`; el evento conserva el valor previo. Es lo que hace la tabla auditable.

Vista `dbo.vw_excepcion`: excepciones con `estado` calculado (`VIGENTE`, `POR_VENCER` ≤ 14 días, `VENCIDA`, `REVOCADA`) y `hasta_efectiva` = el menor entre `vigente_hasta` y el día anterior a `revocado_en`. Es lo que lee el dashboard con `svc_aiops_lectura`.

## 4. Cómo se aplican a los indicadores

En cada una de las tres vistas, un `OUTER APPLY` busca la excepción que cubre esa fila **en su propia fecha**:

```
snapshot_date BETWEEN vigente_desde AND COALESCE(hasta_efectiva, '9999-12-31')
```

- La fila **no se borra ni se oculta**: `en_alcance` / `en_indicador` pasa a 0, `cumple` a 0 y se agregan `excepcion_id` y `excepcion_clasificacion`; el `motivo` pasa a "Excluido por excepción (clasificación)".
- Una excepción vencida deja de cubrir fechas posteriores y el objeto vuelve solo al indicador. Una revocada hoy cubre hasta ayer.
- Una excepción creada hoy cubre desde hoy: **los días anteriores no cambian**. Consecuencia visible: el indicador "salta" el día que se excluye, y la tendencia lo muestra tal cual. Es la lectura honesta del histórico.
- Los KPI agregan un contador `excluidos_por_excepcion` junto al denominador, para que una exclusión nunca sea silenciosa. El dashboard avisa si superan un porcentaje configurable del universo (`EXCEPCIONES_AVISO_PCT`, sugerido 5 %).
- Contrato: `07_verificar_contrato.sql`, `CONTRATO` en `app/repo.py`, `test_sql_contract.py` y `app/demo/views_sqlite.sql` cambian en el mismo commit. MFA y parches en SQLite solo si ya tienen equivalente.

## 5. API (solo Admin; `routes → service → repo`)

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/gestion/yo` | rol del actor y si la gestión está habilitada (para mostrar u ocultar el botón) |
| GET | `/api/excepciones` | lista con estado y filtros (lectura, `svc_aiops_lectura`, disponible sin ser Admin) |
| POST | `/api/gestion/excepciones` | crea |
| POST | `/api/gestion/excepciones/{id}/extender` | cambia `vigente_hasta` |
| POST | `/api/gestion/excepciones/{id}/revocar` | revoca con motivo |

Validaciones del servidor, no del navegador: el objeto existe en el último snapshot (si no, 422); `clave` normalizada; motivo mínimo; clasificación válida para el tipo; caducidad 30 / 90 días, fecha (máximo 365 días) o permanente justificada; parámetros siempre vinculados, nunca concatenados.

Seguridad de escritura:
- **CSRF**: se exige `Content-Type: application/json`, una cabecera propia (`X-AIOPS-Gestion`) y que `Origin` coincida con el host. Sin CORS abierto, un formulario de otro sitio no puede producirla. Importa porque el navegador reenvía solas las credenciales Basic.
- **Registro**: cada escritura loguea actor, acción, id y `request_id` por el logger de acceso existente, además del evento en SQL.
- **Atomicidad**: crear, extender o revocar y su fila en `excepcion_evento` van en **una sola transacción**; si falla una, no queda ninguna. El id se toma con `OUTPUT INSERTED.id`, nunca con `SCOPE_IDENTITY()`/`@@IDENTITY`: en la validación de E0 (2026-12-07) un alta rechazada por `UX_excepcion_activa` dejó un evento `crear` huérfano sobre la excepción 1, porque `SCOPE_IDENTITY()` devolvió el id de una ejecución anterior. Ese evento se conserva (la bitácora es de solo inserción).
- Conexión de gestión en un pool aparte y solo si `GESTION_SQL_USUARIO` está definido; sin él los endpoints responden 404 y el dashboard sigue siendo de solo lectura. `config.py` admite `GESTION_SQL_CLAVE_FILE`, pero el compose del dashboard no la pasa ni monta archivos: hoy la clave va en el `.env`.
- Contenedor sin cambios de endurecimiento (UID 10001, `read_only`, `cap_drop`).

## 6. Identidad y roles (la decisión grande)

> **Actualización 2026-12-09:** la identidad ya sale del login con LDAPS (`docs/superpowers/specs/2026-12-09-login-ldap-design.md`): `creado_por` es el usuario de AD y Admin es pertenecer al grupo de AD. `GESTION_ADMINS` y la cabecera del proxy solo rigen sin login.

Hoy no hay forma fiable de saber **quién** hace un cambio. Con el login Basic compartido, `creado_por` sería siempre el mismo usuario y la auditoría no valdría nada. Y las cabeceras `X-Auth-Request-Email` se aceptan sin comprobar de dónde vienen.

Opciones:
1. **Esperar al login con Entra ID (§9.1)** y construir la gestión encima. Correcto, pero retrasa excepciones.
2. **Lista de Admins por correo** (`GESTION_ADMINS`), leyendo la identidad solo de la cabecera de proxy y solo si `CONFIAR_CABECERAS_PROXY=true`, con el puerto del dashboard inaccesible salvo desde el proxy. Sirve ya, y migra a grupos de Entra sin cambiar tablas ni API.
3. Basic con un usuario por persona. Descartada: contradice "no guardar usuarios ni contraseñas propias".

**Recomendación: opción 2** y construir el proxy (oauth2-proxy) como paso inmediato, no al final. Los Operators que proponen (§9.2) se dejan para después del login por grupos: añadir `aprobado_por` / `aprobado_en` luego es un `ALTER` idempotente.

## 7. Dashboard

- Pestaña **Excepciones**: vigentes, por vencer (14 días) y vencidas, con clasificación, motivo, dueño y fecha. Es el destino del criterio de aceptación.
- Botón **Clasificar / excluir** en las filas de las listas de equipos y de usuarios MFA, visible solo si `/api/gestion/yo` dice Admin; abre un formulario modal (clasificación, motivo, caducidad) y repite las reglas del servidor solo como ayuda.
- Todo número sigue con drill-down; la paleta y la accesibilidad de `docs/UI_IDENTIDAD_VISUAL.md` no cambian.

## 8. Fases

| Fase | Entrega | Valor |
|---|---|---|
| **E0** | `10_excepciones.sql`, cruce en las tres vistas, contrato, SQLite, pruebas | Con un `INSERT` de DBA ya se cumple el criterio de aceptación |
| **E1** | `GET /api/excepciones` y pestaña de lectura, contadores y aviso de porcentaje | Se ven y se vigilan |
| **E2** | Identidad (§6), `svc_aiops_gestion`, endpoints de escritura, CSRF, formulario | Gestión desde la interfaz |

Cada fase en su rama, con prueba primero. `DESCRIPCION_EXCLUIDAS` (config, prueba y mención en `docs/REVISION_DEL_CODIGO.md`) se retira cuando E0 esté validada, en un cambio aparte.

## 9. Decisiones (aprobadas 2026-12-07)

1. **Sin efecto retroactivo** (§4): las excepciones cubren desde su fecha de alta y no cambian el pasado. Recomendado. La alternativa, un permiso explícito de retroactividad, reescribe cifras ya reportadas.
2. **Identidad** (§6): opción 2 con proxy primero.
3. **`SELECT` para `svc_aiops_gestion`** y una tabla `excepcion_evento` de solo inserción: amplía algo lo aprobado en §9.2, pero sin ellas ni funciona el `UPDATE` ni hay auditoría real.
4. **Orden**: E0 primero (entrega valor sin tocar autenticación) y E2 cuando exista la identidad.

## 10. Lo que no verifiqué

El diseño no se ha probado contra SQL Server. La unicidad con `NULL` en `tenant` (índice filtrado) y el `OUTER APPLY` por fecha se validan en E0 con prueba en el servidor. No leí `app/demo/views_sqlite.sql` ni `desplegar.sh` en esta pasada, y el alcance de las vistas de MFA y parches se tomó de `08_mfa.sql` y `09_parches.sql`.
