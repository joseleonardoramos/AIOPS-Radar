# Clases de identidades MFA Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** marcar a mano cuentas no personales, sacarlas del % MFA y verlas aparte por clase.

**Architecture:** la clase es una excepción `USUARIO`/`mfa` de `dbo.excepcion`; las vistas MFA ya la excluyen. Se amplían
las reglas, `vw_mfa_kpi` cuenta por clase, la API filtra y la pestaña muestra la sección.

**Tech Stack:** T-SQL, SQLite (demo), FastAPI, JavaScript sin framework, pytest.

**Spec:** `docs/superpowers/specs/2026-12-10-clases-mfa-design.md`

## Global Constraints
- Clases (valor exacto): `cuenta_servicio`, `cuenta_tecnica`, `cuenta_compartida`, `break_glass`, `otro`. Las cuatro primeras solo `USUARIO`.
- Cuenta de clase = `habilitado`, `tipo_usuario <> 'Guest'` y `excepcion_clasificacion` en la lista.
- El % no cambia por los administradores de clase; sí `admins_sin_mfa`.
- Sin efecto retroactivo. El dashboard no calcula KPI: salen de la vista. SQL parametrizado.
- Frontend solo en `frontend/src`, luego `python frontend/build.py`. Respetar CRLF donde el archivo ya lo usa.
- Rama `fase-mfa-clases`; sin push.

## Review Focus
1. Excepción MFA que no es clase (`falso_positivo`): sale del indicador y **no** aparece en la sección. (Tarea 2)
2. Administrador de clase **con** MFA: no suma en `admins_sin_mfa`. (Tarea 2)
3. Revocar o fecha anterior a `vigente_desde`: la cuenta sigue en el indicador. (Tarea 2)
4. Re-ejecutar `10_excepciones.sql` con filas existentes no falla. (Tarea 1; se verifica en el servidor)
5. Tenant sin ninguna clase: la sección dice 0 y no ofrece lista. (Tarea 3)

---

### Task 1: Reglas — clases nuevas
**Files:** Modify `app/gestion.py:50-53`, `sql/10_excepciones.sql`; Test `tests/test_gestion.py`, `tests/test_excepciones.py`.

**Produces:** `Clasificacion` acepta `cuenta_tecnica` y `cuenta_compartida`; ambas en `SOLO_USUARIO`.

- [ ] **Step 1: pruebas que fallan.** En `test_gestion.py`, parametrizada sobre las dos nuevas: `validar_alta` de un `USUARIO`
  devuelve la clasificación; de un `EQUIPO` lanza 422. En `test_excepciones.py`: el texto de `10_excepciones.sql` contiene
  `'cuenta_tecnica'`, `'cuenta_compartida'`, `DROP CONSTRAINT CK_excepcion_clasif` y `DROP CONSTRAINT CK_excepcion_matriz`.
- [ ] **Step 2:** `python -m pytest -q tests/test_gestion.py tests/test_excepciones.py` → FAIL.
- [ ] **Step 3: implementar.** En `10_excepciones.sql`, añadir las dos clases en el `CREATE TABLE` y, después de él:

```sql
/* Clases de identidad (2026-12-10): la tabla ya existe en produccion, se rehacen las dos reglas */
IF OBJECT_ID('dbo.CK_excepcion_clasif', 'C') IS NOT NULL ALTER TABLE dbo.excepcion DROP CONSTRAINT CK_excepcion_clasif;
ALTER TABLE dbo.excepcion ADD CONSTRAINT CK_excepcion_clasif CHECK (clasificacion IN ('nombre_virtual_cluster', 'infraestructura',
    'sistema_legacy', 'fuera_de_alcance_aprobado', 'falso_positivo', 'cuenta_servicio', 'cuenta_tecnica', 'cuenta_compartida', 'break_glass', 'otro'));
IF OBJECT_ID('dbo.CK_excepcion_matriz', 'C') IS NOT NULL ALTER TABLE dbo.excepcion DROP CONSTRAINT CK_excepcion_matriz;
ALTER TABLE dbo.excepcion ADD CONSTRAINT CK_excepcion_matriz CHECK (
    NOT (clasificacion IN ('cuenta_servicio', 'cuenta_tecnica', 'cuenta_compartida', 'break_glass') AND tipo_objeto <> 'USUARIO')
    AND NOT (clasificacion = 'nombre_virtual_cluster' AND tipo_objeto <> 'EQUIPO'));
GO
```
- [ ] **Step 4:** mismas pruebas → PASS. **Step 5:** commit.

### Task 2: Vistas y API
**Files:** Modify `sql/08_mfa.sql` (`vw_mfa_kpi`), `app/demo/views_sqlite.sql`, `sql/07_verificar_contrato.sql`, `app/mfa_routes.py`;
Test `tests/test_mfa_excepciones.py`.

**Produces:** columnas de `vw_mfa_kpi` y de `/api/mfa/resumen` (enteros): `cta_servicio`, `cta_tecnica`, `cta_compartida`,
`cta_break_glass`, `cta_otra`, `cta_admins_sin_mfa`. `/api/mfa/usuarios?filtro=clase&valor=<clasificacion>` y
`filtro=clase_admins_sin_mfa`; las filas traen `excepcion_clasificacion`.

- [ ] **Step 1: pruebas que fallan** (reutilizan `_alta`, con parámetro `clase="cuenta_servicio"`):
  - `test_la_clase_se_cuenta_y_se_lista`: tras el alta, `cta_servicio == 1`, los otros `cta_*` en 0, `filtro=clase&valor=cuenta_servicio`
    devuelve ese UPN; el `resumen` de ayer tiene `cta_servicio == 0`.
  - `test_una_exclusion_que_no_es_clase_no_sale_en_la_seccion`: `falso_positivo` → `en_alcance` baja 1 y los `cta_*` en 0.
  - `test_admin_de_clase_sin_mfa_sigue_visible`: con un UPN de `filtro=admins_sin_mfa`: `admins_sin_mfa` no cambia,
    `cta_admins_sin_mfa == 1`, `en_alcance` baja 1 y el UPN sigue en `filtro=admins_sin_mfa`.
  - `test_admin_de_clase_con_mfa_no_suma`: UPN con `es_admin` y `cumple` → `admins_sin_mfa` y `cta_admins_sin_mfa` sin cambio.
  - `filtro=clase` sin `valor` o con `valor=falso_positivo` → 422.
- [ ] **Step 2:** `python -m pytest -q tests/test_mfa_excepciones.py` → FAIL.
- [ ] **Step 3: implementar**, igual en 08 y en `views_sqlite.sql`. `es_clase` = `habilitado = 1 AND tipo_usuario <> 'Guest'
  AND excepcion_clasificacion IN (<5 clases>)`. `cta_<x>` = `SUM(CASE WHEN es_clase de esa clase ...)`;
  `cta_admins_sin_mfa` = es_clase y `es_admin = 1 AND mfa_ok = 0`; `admins_sin_mfa` = la condición actual **OR** la anterior.
  En `mfa_routes.py`: columnas en `KPI_COLS`/`INT_K`, `excepcion_clasificacion` en `DET_COLS`, constante `CLASES`,
  los dos filtros en `FILTROS` y `pred` (`admins_sin_mfa` incluye los de clase sin `mfa_ok`). Añadir las columnas a `07`.
- [ ] **Step 4:** `python -m pytest -q` → PASS. **Step 5:** commit.

### Task 3: Pantalla y documentos
**Files:** Modify `frontend/src/js/04-mfa.js`, `07-excepciones.js`, `08-gestion.js`, `static/` (compilado),
`docs/API.md`, `docs/MFA.md`, `docs/OPERACION.md`, `CLAUDE.md` (§9.3); Test `tests/test_mfa_excepciones.py`.

**Consumes:** columnas y filtros de la Tarea 2.

- [ ] **Step 1: prueba que falla:** el JS servido en `static/assets/*.js` contiene `cuenta_tecnica`, `cuenta_compartida`
  y `Cuentas no personales`.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3: implementar.**
  - `07`: `cuenta_tecnica: 'Cuenta técnica'`, `cuenta_compartida: 'Cuenta compartida'` junto a `cuenta_servicio`.
  - `08`: las dos en `SOLO_USUARIO`; en `cambio`, si el campo es `clasificacion` y es una de las cuatro, marcar el radio
    `permanente` (si no, `30`) y aplicar lo mismo al abrir el formulario.
  - `04`: sección tras «Buzones», título «Cuentas no personales · fuera del indicador», un botón numérico por clase
    (Servicio, Técnicas, Compartidas, Break-glass, Otras) con `data-filtro="clase"` y `data-valor`; si
    `cta_admins_sin_mfa > 0`, línea «⚠ N son administradores sin MFA» que abre `clase_admins_sin_mfa`.
    `TITULOS`: `clase: 'Cuentas no personales'`, `clase_admins_sin_mfa: 'Administradores no personales sin MFA'`.
    El título del modal añade la etiqueta de `A.CLASIF[valor]`.
- [ ] **Step 4:** `python frontend/build.py`, `python frontend/build.py --check`, `PYTHONPATH=. python tools/gen_api_doc.py`,
  `python -m pytest -q` → PASS.
- [ ] **Step 5:** comprobar en el navegador con el demo: sección, drill-down y número en 0 deshabilitado. Commit.

## Despliegue
`catsrvdev01`: `sql/10_excepciones.sql`, `sql/08_mfa.sql`, `sql/07_verificar_contrato.sql`. Después, en el servidor Docker,
`git pull && docker compose build && docker compose up -d`.
