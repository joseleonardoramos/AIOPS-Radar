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
Parches: `PMP_PATCH_AUTHTOKEN` es una clave **nueva**, de solo lectura, del modulo de parches de Patch Manager (configurada el 2026-12-08). Sin ella, `PROGRAMADOR_PARCHES=auto` no corre parches (compliance sigue funcionando).
MFA: un registro de aplicacion por tenant con permisos de **aplicacion** `User.Read.All`, `UserAuthenticationMethod.Read.All`, `Policy.Read.All` y `MailboxSettings.Read` (+ `RoleManagement.Read.Directory` opcional), con consentimiento de administrador. En `.env`: `MFA_TENANTS=catador,bona` y un bloque `MFA_<CLAVE>_TENANT_ID/CLIENT_ID/CLIENT_SECRET` por tenant. Con `MFA_TENANTS` vacio, MFA no corre. Ver `MFA.md`.

### Secretos en archivos (opcional, recomendado)
Cualquier clave o token `X` del `.env` acepta `X_FILE=/run/secrets/<archivo>`: el valor sale del archivo y `X` queda vacio.
`./secretos` se monta en **solo lectura** en `/run/secrets` en todos los contenedores, y no entra al repositorio ni a la imagen.
Aplica a `ADM_AUTHTOKEN`, `PMP_AUTHTOKEN`, `PMP_CLAVE`, `PMP_PATCH_AUTHTOKEN`, `EPDR_API_KEY`, `EPDR_ACCESS_ID`, `EPDR_ACCESS_PASSWORD`,
`SQL_CLAVE`, `MFA_<CLAVE>_CLIENT_SECRET` (pipeline) y `DASH_SQL_CLAVE`, `GESTION_SQL_CLAVE`, `AUTH_BASIC_PASSWORD` (dashboard).
```bash
mkdir -p secretos && chmod 700 secretos
printf '%s' 'VALOR' > secretos/adm_authtoken     # uno por secreto; mejor con un editor que deje el valor fuera del historial
sudo chown -R 10001 secretos && sudo chmod 400 secretos/*
# en .env: deja ADM_AUTHTOKEN vacio y anade ADM_AUTHTOKEN_FILE=/run/secrets/adm_authtoken
docker compose up -d                              # recrea los contenedores con el montaje
```
Un `X_FILE` que apunta a un archivo que no existe o no se puede leer detiene la corrida con el error: no cae en silencio al `.env`.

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
Carga de MFA, a mano (primero sin base, despues real):
```bash
docker compose run --rm --entrypoint python conciliacion extractores/mfa_main.py --modo diagnostico
docker compose run --rm --entrypoint python conciliacion extractores/mfa_main.py
cat salida/ultima_corrida_mfa.json      # estado por tenant: OK · ABORTADO (guardia, con motivo) · ERROR
```
Antes de comunicar el indicador de parches: revisa la distribucion real de endpoints y servidores en la pestaña Parches (las metas y los plazos son supuestos hasta verla).

Primera semana: modo observacion (deja desactivado el ticket de Jira en n8n hasta confiar en los estados).

## 5. Arrancar todo
```bash
docker compose up -d                    # dashboard http://servidor:8081  +  programador (02:00)
python tools/verificar_bd.py --url http://localhost:8081      # contrato de la BD + 15 comprobaciones de consistencia
```
`docker compose ps` debe mostrar `healthy` en `programador` y `dashboard`.

### Login con LDAPS (fase L, opcional)
Diseño: `docs/superpowers/specs/2026-12-09-login-ldap-design.md`. Cada persona de TI entra con su usuario y clave de Windows; los grupos de AD dan el rol
(**Admin** crea, extiende y revoca excepciones; **Viewer** solo mira). Apagado por defecto: mientras `LDAP_SERVIDORES` este vacio todo funciona como antes.
1. **En AD:** crea los grupos `AIOPS-Admins` y `AIOPS-Viewers` y mete a las personas. Anota el DN completo de cada grupo.
2. **Certificado:** exporta la CA interna que firma el LDAPS de los DC en PEM y guardala en `./certs/ca.pem` (la carpeta no entra a git ni a la imagen).
3. **Secreto de sesion:** genera 32+ caracteres al azar en `./secretos/sesion` (`openssl rand -base64 48 > secretos/sesion`) y pon `SESION_SECRETO_FILE=/run/secrets/sesion`. El contenedor corre con UID 10001:
   `sudo chown 10001 secretos/sesion && sudo chmod 400 secretos/sesion` y `chmod 644 certs/ca.pem`.
4. **`.env`:** `LDAP_SERVIDORES=<dc1 FQDN>,<dc2 FQDN>` (el nombre debe coincidir con el certificado), `LDAP_DC_NOMBRE`/`LDAP_DC_IP` (y `LDAP_DC2_*`) para que el
   contenedor los resuelva, `LDAP_CA_FILE=/certs/ca.pem`, `LDAP_GRUPO_ADMIN_DN`, `LDAP_GRUPO_VIEWER_DN`. Revisa `LDAP_SUFIJO_UPN` y `LDAP_BASE_DN` (valen para `elcatador.local`).
5. **Prueba antes de recrear el servicio:** `docker compose run --rm -p 8099:8080 dashboard` y entra con un Viewer y un Admin reales; luego `docker compose up -d`.
6. **Volver atras:** vacia `LDAP_SERVIDORES` y `docker compose up -d`. **Cerrar todas las sesiones a la vez:** cambia el contenido de `./secretos/sesion` y reinicia el dashboard.
Con el login activo el dashboard **no arranca** si falta `SESION_SECRETO` (32+ caracteres), `LDAP_BASE_DN` o algun grupo. Una sesion dura `SESION_HORAS` (8) y no se revoca antes:
quien sale de un grupo pierde el acceso al vencer su sesion. Para activar la gestion de excepciones (`GESTION_SQL_USUARIO`) prueba antes el login con un Viewer y un Admin.

## 6. Reemplazar lo anterior
* **Cron del host / workflow 1 de n8n que ejecuta `docker run`** → retirados: la programacion vive en `programador`. **Desactiva el workflow 1 en n8n**
  (se quito del repositorio): duplicaba las llamadas a las APIs y abria un ticket diario en Jira sin cargar SQL. n8n solo conserva el workflow 3 (reporte).
* **Dashboard v1** (`compliance-dashboard`, puerto 8080): corre en paralelo (la v2 usa 8081). Compara con `python tools/comparar_v1_v2.py --v1 http://localhost:8080 --v2 http://localhost:8081`
  y, cuando coincida, pon `PUERTO=8080` en el `.env`, `docker stop` la v1 y `docker compose up -d`. Regreso atras: `docker compose down && docker start <v1>`.

## Si algo no sale
Ver `OPERACION.md` (tabla de sintomas).
