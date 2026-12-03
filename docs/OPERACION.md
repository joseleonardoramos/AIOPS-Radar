# Operacion

## Comandos
| Para | Comando |
|---|---|
| Una corrida manual completa | `docker compose run --rm conciliacion --modo completo` (agrega `--forzar` solo si la guardia la rechazo y **sabes** que el resultado es correcto) |
| Ver por que fallo la ultima | `cat salida/ultima_corrida.json` · historial: `salida/corridas.jsonl` · el dashboard lo muestra en un banner |
| Logs | `docker compose logs -f programador` · `docker compose logs -f dashboard` (incluye quien exporto que) |
| Estado | `curl localhost:8081/healthz` · `/readyz` (toca la BD) · `/api/salud` · `/api/consistencia` |
| Verificar la BD | `python tools/verificar_bd.py --url http://localhost:8081` |
| Medir | `python tools/benchmark.py --url http://localhost:8081` |
| Pruebas | `./ejecutar.sh prueba` (las 45 originales) · `./ejecutar.sh tests` (toda la suite) |

## Codigos de salida de `main.py`
`0` ok · `1` fuente fallo (`--solo`) · `3` la guardia rechazo la carga (**la base no se modifico**) · `4` fallo la carga a SQL (rollback hecho).

## Si algo falla
| Sintoma | Causa mas probable | Que hacer |
|---|---|---|
| Banner rojo «Carga abortada… WatchGuard EPDR…» | La fuente fallo o devolvio muchos menos equipos | Mira el motivo. Si es un corte, el programador reintenta solo. Si cambiaste filtros a proposito: sube `UMBRAL_CAIDA_PCT` o usa `--forzar` una vez |
| Banner «Datos desactualizados» | No corrio ninguna carga | `docker compose ps` (¿esta `programador`?), `logs programador`, `ultima_corrida.json` |
| `El proceso termino con codigo 1… Falta la variable de entorno: X` | Falta una variable en `.env` | Agregala (`.env.ejemplo` lista todas) |
| `HTTPError 401… not authorized to perform this operation in the domain` (ADManager) | El token es valido pero la delegacion no cubre ese dominio | Delegation > Help Desk Delegation: rol *All Computers Report* sobre `elcatador.local` |
| `Login failed for user` | Clave mal puesta (docker compose v1 conserva las comillas del `.env`) | Quita las comillas o usa compose v2 |
| Dashboard: «Falta un objeto en la base de datos» | No se ejecutaron `05_compliance.sql` / `06_estado_pipeline.sql` | `sql/desplegar.sh` |
| Dashboard: «Permiso denegado» | `svc_aiops_lectura` sin `SELECT` en una vista | `07_verificar_contrato.sql` dice cual |
| Banner amarillo «Los datos no cuadran entre si» | Dos vistas SQL dicen cosas distintas | `/api/consistencia` indica la comprobacion; se corrige la **vista** |
| `PermissionError` al escribir `salida/` | El dueño de `./salida` no es el del contenedor | `./ejecutar.sh preparar` o `PIPELINE_USER=0` |
| El contenedor no resuelve `elcatador.local` | DNS de Docker | `extra_hosts` con IPs (`docker-compose.hosts.yml`), `SQL_SERVIDOR=<ip>` en el `.env`, o `--network host` |

## Acceso
Sin login por defecto (red interna). Los nombres de usuario asignados a cada equipo son datos personales: antes de abrirlo mas alla de TI, `AUTH_BASIC_USER/PASSWORD` o un proxy con Entra ID (oauth2-proxy);
con el proxy, `FORWARDED_ALLOW_IPS=<ip del proxy>` hace que el log de exportaciones muestre la IP real, y la cabecera `X-Forwarded-Email` el usuario.

## Respaldo
La aplicacion no guarda estado propio. Respalda la base `AIOPS` (el historico es el valor del proyecto) y tu `.env` (fuera de OneDrive compartido).
