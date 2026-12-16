# Operacion

## Comandos
| Para | Comando |
|---|---|
| Una corrida manual completa | `docker compose run --rm conciliacion --modo completo` (agrega `--forzar` solo si la guardia la rechazo y **sabes** que el resultado es correcto) |
| Ver por que fallo la ultima | `cat salida/ultima_corrida.json` · historial: `salida/corridas.jsonl` (al pasar 5 MB se mueve a `corridas.jsonl.1`) · el dashboard lo muestra en un banner |
| Logs | `docker compose logs -f programador` · `docker compose logs -f dashboard` (incluye quien exporto que) |
| Estado | `curl localhost:8081/healthz` · `/readyz` (toca la BD) · `/api/salud` · `/api/consistencia` |
| Verificar la BD | `python tools/verificar_bd.py --url http://localhost:8081` |
| CSV de `salida/` | Cada corrida borra los `crudo_*`, `conciliado_*`, `excepciones_*` y `mfa_*` de mas de 30 dias; copia antes los que quieras conservar |
| Renovar una excepcion vencida | Revocarla y crear otra: una vencida no se extiende |
| Carga de parches a mano | `docker compose run --rm --entrypoint python conciliacion extractores/parches_main.py` · estado: `salida/ultima_corrida_parches.json` (`--forzar` solo con el mismo criterio que la guardia) |
| Carga de MFA a mano | `docker compose run --rm --entrypoint python conciliacion extractores/mfa_main.py` (`--tenant bona` para uno solo) · estado: `salida/ultima_corrida_mfa.json` · ver `MFA.md` |
| Medir | `python tools/benchmark.py --url http://localhost:8081` |
| Pruebas | `./ejecutar.sh prueba` (las 45 originales) · `./ejecutar.sh tests` (toda la suite) |

## Codigos de salida de `main.py`
`0` ok · `1` fuente fallo (`--solo`) · `3` la guardia rechazo la carga (**la base no se modifico**) · `4` fallo la carga a SQL (rollback hecho).

Codigos de `mfa_main.py`: `0` todos los tenants cargados · `2` alguno fallo (los demas si se cargaron) · `3` ninguno.

Codigos de `parches_main.py`: `0` cargado · `1` extraccion · `3` guardia · `4` carga · `5` no hay snapshot de compliance del dia (corre primero la conciliacion).

## Si algo falla
| Sintoma | Causa mas probable | Que hacer |
|---|---|---|
| Banner rojo «Carga abortada… WatchGuard EPDR…» | La fuente fallo o devolvio muchos menos equipos | Mira el motivo. Si es un corte, el programador reintenta solo. Si cambiaste filtros a proposito: sube `UMBRAL_CAIDA_PCT` o usa `--forzar` una vez |
| Banner «Datos desactualizados» | No corrio ninguna carga | `docker compose ps` (¿esta `programador`?), `logs programador`, `ultima_corrida.json` |
| `El proceso termino con codigo 1… Falta la variable de entorno: X` | Falta una variable en `.env` | Agregala (`.env.ejemplo` lista todas) |
| `HTTPError 401… not authorized to perform this operation in the domain` (ADManager) | El token es valido pero la delegacion no cubre ese dominio | Delegation > Help Desk Delegation: rol *All Computers Report* sobre `elcatador.local` |
| `Login failed for user` | Clave mal puesta (docker compose v1 conserva las comillas del `.env`) | Quita las comillas o usa compose v2 |
| Dashboard: «Falta un objeto en la base de datos» | No se ejecutaron `05_compliance.sql` / `06_estado_pipeline.sql` | `sql/desplegar.sh` |
| Dashboard: «Falta una columna esperada» en todas las pestañas tras actualizar | La imagen nueva lee `vw_estado_pipeline.ultima_carga` y no se re-ejecuto `06_estado_pipeline.sql` | Ejecuta `06` y luego `07` en `catsrvdev01` **antes** de desplegar el dashboard |
| Dashboard: «Permiso denegado» | `svc_aiops_lectura` sin `SELECT` en una vista | `07_verificar_contrato.sql` dice cual |
| Banner amarillo «Los datos no cuadran entre si» | Dos vistas SQL dicen cosas distintas | `/api/consistencia` indica la comprobacion; se corrige la **vista** |
| `PermissionError` al escribir `salida/` | El dueño de `./salida` no es el del contenedor | `./ejecutar.sh preparar` o `PIPELINE_USER=0` |
| El contenedor no resuelve `elcatador.local` | DNS de Docker | `extra_hosts` con IPs (en `docker-compose.yml`), `SQL_SERVIDOR=<ip>` en el `.env`, o `--network host` |
| Pestaña Parches: «Aun no hay datos de parches» | Parches nunca corrio (falta `PMP_PATCH_AUTHTOKEN` o `PROGRAMADOR_PARCHES=false`) | Pon el token en `.env` y corre la carga manual de parches |
| Pestaña Parches: error al cargar o «Falta un objeto» | No se ejecuto `09_parches.sql` | `sql/desplegar.sh` |
| `parches_main` codigo 3: «…con agente quedo DESCONOCIDO (limite 20%)» | Muchos equipos **con agente** de Patch Manager sin escaneo reciente (los sin agente no cuentan para esta guardia) | Revisa la lista «sin datos» de la pestaña antes de tocar nada. Si el numero es real, decide tu si subes `PARCHES_MAX_DESCONOCIDO_PCT` o usas `--forzar` una vez |
| Pestaña MFA: aviso rojo «la carga MFA … no se publico (ABORTADO)» | La guardia MFA rechazo ese tenant; el motivo sale en el aviso | «sin estado MFA por usuario» → falta `Policy.Read.All`; «sin tipo de buzon» → falta `MailboxSettings.Read`; «cayeron de X a Y» → mira si cambio el alcance en AD o si hay **dos programadores** contra la misma base. Corregido, `mfa_main.py --tenant <clave>` |
| Pestaña MFA: todos los tenants en `ERROR` con «ADManager…» | ADManager fallo o devolvio 0 usuarios para `ADM_DOMINIOS_USUARIOS` | Revisa el token y las columnas activas de la API de usuarios en ADManager (CLAUDE §7) |
| Pestaña MFA: «Falta un objeto» o MFA no aparece en `/api/diagnostico` | No se ejecuto `08_mfa.sql` | Ejecuta `08` y luego `07` |
| `parches_main` codigo 5 | La conciliacion de hoy no cargo | Corre primero `--modo completo` |

## Acceso
Sin login por defecto (red interna). Los nombres de usuario asignados a cada equipo son datos personales: antes de abrirlo mas alla de TI, `AUTH_BASIC_USER/PASSWORD` o un proxy con Entra ID (oauth2-proxy);
con el proxy, `FORWARDED_ALLOW_IPS=<ip del proxy>` hace que el log de exportaciones muestre la IP real, y la cabecera `X-Forwarded-Email` el usuario.

## Login con LDAPS (fase L)
Activo solo con `LDAP_SERVIDORES`. Cada intento (bueno o malo) queda en el log del dashboard (`aiops.login`, con usuario e IP, **nunca** la clave): `docker compose logs dashboard | grep login`.

| Sintoma en la pantalla | Causa probable | Que hacer |
|---|---|---|
| "Usuario o contraseña incorrectos" | Clave mala, cuenta deshabilitada, expirada o bloqueada en AD (no se distingue a proposito) | Comprobar la cuenta en AD |
| "Su usuario no tiene permiso" (403) | La clave es buena pero no esta en `AIOPS-Admins` ni `AIOPS-Viewers` (ni anidado) | Agregarlo al grupo; entra en la sesion siguiente |
| "Servicio de acceso no disponible" (503) | Los DC no responden o el certificado no valida (CA mal, nombre distinto al del certificado) | `docker compose logs dashboard | grep LDAP`; probar `LDAP_CA_FILE` y que `LDAP_DC_NOMBRE/IP` resuelvan |
| "Demasiados intentos" (429) | 5 fallos seguidos del mismo usuario o de la misma IP | Esperar 15 minutos (`LOGIN_BLOQUEO_MIN`); no consulta a AD durante el bloqueo |
| El dashboard no arranca | Con LDAP puesto falta `SESION_SECRETO` (32+), `LDAP_BASE_DN` o un grupo | Leer el error de `docker compose logs dashboard` |

## Gestion de excepciones (E2)
Apagada por defecto: sin `GESTION_SQL_USUARIO` los `POST /api/gestion/*` responden 404 y no se ve ningun boton. Para activarla:
1. En `catsrvdev01`, **en este orden** y con los archivos de la misma rama que la imagen del dashboard:
   1. `sql/03_usuarios.sql` (o solo su bloque de `svc_aiops_gestion`): crea el login y el usuario.
   - `sql/11_riesgo.sql` (seguimiento del tablero de riesgo): después de 03 y antes del dashboard; concede los permisos solo si los usuarios ya
     existen. Sin él la pestaña Riesgo funciona igual, sin el botón «Anotar».
   2. `sql/10_excepciones.sql`: columna `modificado_en`, `vw_excepcion.ultimo_cambio` y los permisos (`SELECT/INSERT/UPDATE` sobre `excepcion` y solo `INSERT` sobre `excepcion_evento`; sin `DELETE`). Concede los permisos solo si el usuario ya existe: si corre antes que 03 no da error, pero los omite, y el alta falla con 229 (`SELECT permission was denied on the object 'excepcion'`).
   3. `sql/07_verificar_contrato.sql`: no debe faltar ninguna columna (en particular `vw_excepcion.ultimo_cambio`).
   4. Comprueba los permisos:
      ```sql
      EXECUTE AS USER = 'svc_aiops_gestion';
      SELECT 'excepcion' AS tabla, permission_name FROM fn_my_permissions('dbo.excepcion', 'OBJECT')
      UNION ALL SELECT 'excepcion_evento', permission_name FROM fn_my_permissions('dbo.excepcion_evento', 'OBJECT');
      REVERT;
      ```
   Sintomas si falta un paso: 229 al crear (falta 10 tras 03); "Falta una columna esperada" al extender o revocar y el KPI que no cambia tras crear (falta el 10 de E2). En este ultimo caso el log del dashboard avisa una vez por worker: `Sin huella de vw_excepcion`.
2. En el `.env`: `GESTION_SQL_USUARIO=svc_aiops_gestion`, `GESTION_SQL_CLAVE_FILE` (o `GESTION_SQL_CLAVE`, ver `DESPLIEGUE.md` §2) y `VERSION_TTL=5`: cada worker (2 por defecto) revisa la huella de las excepciones cada `VERSION_TTL` segundos, y solo el que atendio el alta la ve al instante; con 30 s la vista recargada puede seguir mostrando el KPI anterior medio minuto.
3. Requisito: el login con LDAPS activo (`DESPLIEGUE.md`). Es Admin quien esta en el grupo `LDAP_GRUPO_ADMIN_DN`; `CONFIAR_CABECERAS_PROXY` se queda en `false` y `GESTION_ADMINS` no se usa. (Sin login, la identidad solo puede venir de un proxy que envie `X-Auth-Request-Email`, con `CONFIAR_CABECERAS_PROXY=true`, `GESTION_ADMINS` y el puerto del contenedor inaccesible salvo desde ese proxy.)
4. `docker compose up -d dashboard` y comprueba `GET /api/gestion/yo` (`habilitada` y `admin` verdaderos para un Admin).
Cada alta, extension o revocacion queda en `dbo.excepcion_evento` y en el log `compliance.access` (`gestion <accion> id= actor= rid=`). Nunca se borra una excepcion.

## Respaldo
La aplicacion no guarda estado propio. Respalda la base `AIOPS` (el historico es el valor del proyecto) y tu `.env` (fuera de OneDrive compartido).
