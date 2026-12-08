# AIOPS-Radar · Tablero de Riesgo TI — conciliacion + SQL Server + dashboard

Une en un solo proyecto lo que tenias en dos carpetas (`conciliacion-backend` y `conciliacion-dashboard`):

```
ADManager Plus ┐
Patch Manager  ├─► extractores/ ─► guardia ─► SQL Server AIOPS ─► vistas vw_* ─► dashboard web (7 vistas, todo clicable)
WatchGuard EPDR┘     (tu codigo)               (tus scripts 00–05 + 06)            └─► n8n (workflows 1 y 3) · Power BI
                          ▲ programador diario 02:00 (reemplaza al cron del host)
```

| Carpeta | Contenido |
|---|---|
| `extractores/` | **Tu pipeline**, con 5 correcciones (ver `docs/REVISION_DEL_CODIGO.md`) + guardia de carga, reintentos HTTP, estado de corrida y programador |
| `sql/` | Tus scripts `00–05` sin cambios, `06_estado_pipeline.sql` (nueva vista), `07_verificar_contrato.sql`, `desplegar.sh/.ps1` |
| `app/` · `frontend/` · `static/` | Dashboard: API FastAPI (solo lectura) + pantalla (sin frameworks) |
| `n8n/` | Workflow 3: reporte diario (lee las vistas del dashboard). El workflow 1 se retiro: la programacion vive en `programador` |
| `tests/` · `tools/` | 145 pruebas · verificador de BD, comparador con la v1, benchmark |
| `docs/` | Revision del codigo, arquitectura, despliegue, operacion, contrato de la API |

## Arranque

```bash
cp .env.ejemplo .env && nano .env && ./ejecutar.sh preparar
docker compose build
docker compose run --rm conciliacion --solo ad          # valida cada fuente (pmp, epdr…) sin tocar la base
docker compose run --rm conciliacion --modo completo    # primera carga real
docker compose up -d                                    # dashboard :8081 + programador (02:00)
```
Base de datos primero: `docs/DESPLIEGUE.md`. Sin nada de esto, para ver la pantalla con datos de ejemplo: `INCLUDE_DEMO=true MODO_DEMO=true docker compose up -d --build dashboard`
(o `./ejecutar.sh demo` sin Docker).

## Que se probo y que no (leelo)

**Probado** (`./ejecutar.sh tests` → 145 pruebas, ~90 s; `python tests/e2e/run_e2e.py` → navegador real):
* Las 45 comprobaciones originales, sin tocarlas.
* **Del dato crudo a la pantalla**: APIs falsas con las trampas reales (limit ≤ 100, fechas con corchetes, epoch en ms, OAuth de WatchGuard) → tus extractores → tu `cargar_sql.py` → vistas → API → navegador.
  Con tus mismas cifras de referencia: AD = **353** (4 llamadas de 100), 344 en alcance, 81,98 %.
* La guardia (EPDR caido, caida brusca, `--forzar`), rollback a mitad de carga, anchos de columna, duplicados, lista blanca de OU, reintentos de red, el programador.
* El T-SQL entregado se **parsea sin errores** y sus columnas coinciden con lo que usan el cargador y el dashboard.

**No probado — no tuve acceso:**
* **Construir la imagen Docker** y que `msodbcsql17` se instale en tu red.
* **SQL Server real**: el SQL se ejecuto contra SQLite con el mismo esquema (y se valido con un parser de T-SQL, pero no se ejecuto en T-SQL).
* **Las APIs reales**: las falsas reproducen lo que documentas en tu README; si una responde distinto, el primer sintoma es `--solo ad|pmp|epdr`.

Los pasos 3 y 4 de `docs/DESPLIEGUE.md` existen justo para validar eso en tu servidor antes de arrancar el programador.
