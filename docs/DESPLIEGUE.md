# Despliegue paso a paso

Requisitos: Docker + Docker Compose v2 en un host que llegue a ADManager (8444), Patch Manager (8443), `api.*.cloud.watchguard.com` (443) y SQL Server (1433).

## 1. Base de datos (una vez, con un administrador)
```bash
cd sql
# edita las claves en 03_usuarios.sql (CAMBIAR_...) y luego:
INCLUIR_USUARIOS=1 ./desplegar.sh          # Windows: .\desplegar.ps1 -IncluirUsuarios
```
Si la base ya existe, **solo** hacen falta `05_compliance.sql`, `06_estado_pipeline.sql` y `09_parches.sql` (idempotentes: `CREATE OR ALTER` y tablas e indices creados solo si faltan). Nada de esto modifica datos.
Comprueba con el usuario de lectura (la app usa ese): `sqlcmd -S catsrvdev01.elcatador.local -U svc_aiops_lectura -P '***' -i 07_verificar_contrato.sql` → todo en `OK`, segunda tabla vacia.

## 2. Configuracion
```bash
cp .env.ejemplo .env && nano .env      # tu .env actual sirve: solo agrega DASH_SQL_CLAVE y, si quieres, PUERTO
./ejecutar.sh preparar                  # crea ./salida con el dueño del contenedor
```
`SQL_CLAVE` = clave de **carga** (`svc_aiops_carga`) · `DASH_SQL_CLAVE` = clave de **lectura** (`svc_aiops_lectura`).
Parches: `PMP_PATCH_AUTHTOKEN` es una clave **nueva**, de solo lectura, del modulo de parches de Patch Manager. **Pendiente**: la pone el usuario en `.env`. Sin ella, `PROGRAMADOR_PARCHES=auto` no corre parches (compliance sigue funcionando).

## 3. Comprobar las fuentes, sin tocar la base
```bash
docker compose build
docker compose run --rm conciliacion --solo ad
docker compose run --rm conciliacion --solo pmp
docker compose run --rm conciliacion --solo epdr
docker compose run --rm conciliacion --listar-ous
docker compose run --rm conciliacion --modo diagnostico      # CSV completo en ./salida, sin base
```
Si no resuelve `elcatador.local`: completa las IPs de `extra_hosts` (compose) o usa `--network host`.

## 4. Primera carga real
```bash
docker compose run --rm conciliacion --modo completo
cat salida/ultima_corrida.json          # estado, filas, motivos
```
Carga de parches, a mano (despues de la conciliacion del dia):
```bash
docker compose run --rm --entrypoint python conciliacion extractores/parches_main.py
cat salida/ultima_corrida_parches.json  # codigo 0 cargado · 3 guardia · 4 carga · 5 falta la conciliacion del dia
```
Antes de comunicar el indicador de parches: revisa la distribucion real de endpoints y servidores en la pestaña Parches (las metas y los plazos son supuestos hasta verla).

Primera semana: modo observacion (deja desactivado el ticket de Jira en n8n hasta confiar en los estados).

## 5. Arrancar todo
```bash
docker compose up -d                    # dashboard http://servidor:8081  +  programador (02:00)
python tools/verificar_bd.py --url http://localhost:8081      # contrato de la BD + 15 comprobaciones de consistencia
```
`docker compose ps` debe mostrar `healthy` en `programador` y `dashboard`.

## 6. Reemplazar lo anterior
* **Cron del host / workflow 1 que ejecuta `docker run`** → ya no hace falta el cron (lo hace `programador`). Si mantienes n8n: la imagen es `aiops-radar-pipeline:2.0`
  (workflow 1 ya lo trae). **No dejes ambos ejecutando `--modo completo`**: no rompe nada (es idempotente) pero duplica llamadas a las APIs.
* **Dashboard v1** (`compliance-dashboard`, puerto 8080): corre en paralelo (la v2 usa 8081). Compara con `python tools/comparar_v1_v2.py --v1 http://localhost:8080 --v2 http://localhost:8081`
  y, cuando coincida, pon `PUERTO=8080` en el `.env`, `docker stop` la v1 y `docker compose up -d`. Regreso atras: `docker compose down && docker start <v1>`.

## Si algo no sale
Ver `OPERACION.md` (tabla de sintomas).
