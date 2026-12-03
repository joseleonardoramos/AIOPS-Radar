# Fase R — Renombrado a AIOPS-Radar

> Fase aislada. **No mezclar con funcionalidad nueva.** Se hace antes del módulo de parches.

## 1. Alcance

| Elemento | Antes | Después |
|---|---|---|
| Nombre visible (título, encabezado, pie, `<title>`, OpenAPI `title`, correos n8n, mensajes de log de arranque) | Compliance de Controles / compliance-system | **AIOPS-Radar · Tablero de Riesgo TI** |
| Documentación (`README.md`, `docs/*.md`) | compliance-system 2.0 | AIOPS-Radar |
| Proyecto Compose (`name:`) | `compliance` | `aiops-radar` |
| Imagen pipeline | `conciliacion-aiops:2.0` | `aiops-radar-pipeline:2.0` |
| Imagen dashboard | `compliance-dashboard:2.0` | `aiops-radar-dashboard:2.0` |
| Contenedor job | `conciliacion-aiops` | `aiops-radar-job` |
| Contenedor programador | `conciliacion-programador` | `aiops-radar-programador` |
| Contenedor dashboard | `compliance-dashboard-v2` | `aiops-radar-dashboard` |
| Nombre del servicio Compose del job | `conciliacion` | **sin cambio** (evita romper comandos y documentación de operación); evaluar en una fase posterior |
| Carpeta del repositorio | `~/compliance2.0/compliance-system` | Opcional: `~/aiops-radar` (paso manual del usuario, §4) |

## 2. Fuera de alcance (no tocar)

- Base de datos `AIOPS`, usuarios `svc_aiops_*`, tablas y vistas `vw_*`.
- Variables del `.env` (nombres y valores).
- Rutas de la API (`/api/*`), contrato SQL, lógica de negocio.
- Volumen `./salida` y su dueño UID 10001.

## 3. Pasos para Claude

1. Inventario: `grep -rnI -e compliance-dashboard -e conciliacion-aiops -e conciliacion-programador
   -e "Compliance de Controles" -e "compliance-system" -e "name: compliance" .
   --exclude-dir={.git,salida,static,node_modules}` y presentar la lista al usuario antes de cambiar.
2. Cambiar: `docker-compose.yml`, `docker-compose.hosts.yml`, `Dockerfile` (comentarios),
   `Makefile`, `ejecutar.sh`, `README.md`, `docs/*.md` (excepto `API.md`), `app/main.py` (título
   OpenAPI), `frontend/src/index.template.html` y textos de `frontend/src/js/*`, `n8n/*.json`
   (texto visible y nombre de imagen en el workflow 1), `tests/test_deploy_files.py` y cualquier
   prueba que fije nombres.
3. Regenerar: `make frontend`, `python frontend/build.py --check`, `make api-doc`.
4. Verificar: `make test` y `make e2e`; volver a ejecutar el `grep` del paso 1 → solo deben quedar
   referencias históricas justificadas (por ejemplo en `docs/DECISIONES*`).
5. Registrar la decisión en `docs/DECISIONES.md`.
6. Entregar los comandos de migración de §4 sin ejecutarlos.

## 4. Migración en el servidor (la ejecuta el usuario)

Bajar los contenedores con el nombre de proyecto viejo **antes** de levantar los nuevos; si no, quedan
huérfanos ocupando el puerto.

```bash
cd ~/compliance2.0/compliance-system

# 1. Estado actual y respaldo del código
docker compose ps
git status && git log --oneline -1

# 2. Bajar el proyecto viejo (no borra ./salida ni la base de datos)
docker compose -p compliance down

# 3. Construir y levantar con el nombre nuevo
docker compose build
docker compose up -d
docker compose ps                                  # proyecto aiops-radar
curl -s localhost:${PUERTO:-8081}/healthz && echo

# 4. Una corrida manual para confirmar el pipeline
docker compose run --rm conciliacion --modo completo

# 5. (Opcional) mover la carpeta
cd ~ && mv ~/compliance2.0/compliance-system ~/aiops-radar
cd ~/aiops-radar && docker compose ps

# 6. Limpiar imágenes viejas cuando todo funcione
docker image rm conciliacion-aiops:2.0 compliance-dashboard:2.0
```

Si mueves la carpeta, actualiza también: rutas en n8n (si alguna apunta al repositorio), atajos,
y la ubicación indicada en `CLAUDE.md`.

## 5. Rollback

```bash
docker compose -p aiops-radar down
git checkout <commit anterior al renombrado>
docker compose -p compliance up -d
```

## 6. Hecho cuando

- `make test` y `make e2e` pasan.
- `docker compose ps` muestra `aiops-radar-programador` y `aiops-radar-dashboard` saludables.
- El dashboard muestra "AIOPS-Radar" en título y encabezado.
- El latido del programador se actualiza y una corrida manual publica normalmente.
