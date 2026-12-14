# Tablero de riesgo · Entrega 1 (lista y resumen trimestral)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pestaña «Riesgo», de solo lectura: los problemas abiertos con sus casos y un resumen trimestral imprimible.

**Architecture:** La clasificación son funciones puras en `app/riesgo.py` sobre las filas que ya entregan `vw_compliance_detalle`, `vw_parches_detalle` y `vw_mfa_detalle`. `app/riesgo_routes.py` consulta y responde; la pantalla usa `DataGrid` y `Modal`.

**Tech Stack:** FastAPI, SQLite (demo y pruebas), JS sin librerías, pytest.

**Spec:** `docs/superpowers/specs/2026-12-14-tablero-riesgo-design.md`

**Cambio respecto al diseño §7:** no hay `sql/11_riesgo.sql` en esta entrega. Las vistas actuales bastan y clasificar en Python evita duplicar la regla en SQL Server y en SQLite. Esta entrega no toca la base de datos.

## Global Constraints

- Las cifras de cada problema coinciden con las pestañas actuales: se usan las marcas de las vistas, no reglas nuevas.
- Sin puntuaciones ni pesos; gravedad = `Crítico` | `Alto` | `Medio`.
- Solo lectura; SQL parametrizado; esquema como en `parches_routes._esquema`.
- Frontend en `frontend/src`, compilado con `python frontend/build.py`; paleta de `docs/UI_IDENTIDAD_VISUAL.md`.
- Endpoint nuevo: `python tools/gen_api_doc.py` en el mismo commit.
- Textos en español.

## Review Focus

1. Una fuente sin datos o sin vistas (MFA sin configurar): la pestaña funciona y dice cuál falta. No muestra 0 casos como si estuviera bien.
2. Un tenant que hoy no publicó: sus casos salen de su último día, no desaparecen ni cuentan como resueltos.
3. Capturas de MFA anteriores a `alcance_ad` (cifras infladas): no entran en «desde» ni en el trimestre.
4. Trimestre con un solo día de datos: dice «todavía no hay con qué comparar», no ceros.
5. El mismo UPN en dos tenants: son dos casos.

---

### Task 1: Reglas (`app/riesgo.py`)

**Files:** Create `app/riesgo.py`, `tests/test_riesgo.py`

**Interfaces — Produces:**
- `PROBLEMAS: dict[str, Problema]` con `Problema(titulo, gravedad, accion, familia)`; familia = `epdr` | `gobierno` | `parches` | `mfa`.
- `problema_equipo(fila: dict) -> str | None`
- `problema_parches(fila: dict, estado: str) -> str | None`
- `problema_mfa(fila: dict) -> str | None`
- `desde(fechas_fuente: list[str], fechas_caso: set[str]) -> str | None`: primer día de la racha que llega al último día de la fuente.
- `comparar(inicio: set, fin: set, alcance_fin: set) -> tuple[set, set, set]` (resueltos, salidos, nuevos); cada elemento es `(familia, tenant, caso)`.
- `trimestre(fecha: str) -> str` (`"2026-T4"`) y `limites(t: str) -> tuple[str, str]`.

Clasificación (los títulos son los de la tabla §3 del diseño):

| Código | Condición sobre la fila | Gravedad | Qué hacer (texto exacto) |
|---|---|---|---|
| `mfa_admin` | `es_admin` y la condición de `admins_sin_mfa` de `vw_mfa_kpi` | Crítico | Registrar MFA hoy o quitarle el rol |
| `epdr_servidor` | `en_alcance`, no `protegido_epdr`, tipo `Servidor` | Crítico | Instalar o reparar el antivirus |
| `parches_muy_servidor` | `en_indicador`, `MUY_ATRASADO`, tipo `Servidor` | Crítico | Instalar los parches en la próxima ventana |
| `epdr_equipo` | como `epdr_servidor`, otro tipo | Alto | Instalar o reparar el antivirus |
| `fuera_gobierno` | no `en_ad` (compliance) | Alto | Unirlo al dominio o retirarlo |
| `parches_sin_agente` | `en_indicador`, `DESCONOCIDO`, `resource_id` vacío | Alto | Instalar el agente de parches |
| `parches_muy_equipo` | `en_indicador`, `MUY_ATRASADO`, otro tipo | Alto | Instalar los parches pendientes |
| `mfa_usuario` | `en_alcance`, no `cumple` | Alto | Que complete el registro de MFA |
| `mfa_solo_nube` | `solo_nube_revisar`, no `mfa_ok` | Alto | Confirmar que la cuenta se usa; activar MFA o bloquearla |
| `parches_sin_escaneo` | `en_indicador`, `DESCONOCIDO`, con `resource_id` | Medio | Revisar el agente y lanzar un escaneo |
| `parches_atrasado` | `en_indicador`, `ATRASADO` | Medio | Instalar los parches pendientes |
| `mfa_buzon` | habilitado, no invitado, `buzon_no_personal` | Medio | Bloquear el inicio de sesión en Entra |

En MFA el orden de la tabla decide: un usuario sale en un solo problema.

- [ ] **Step 1: Pruebas que fallan** en `tests/test_riesgo.py`:
  - `test_cada_fila_cae_en_su_problema`: parametrizada, una fila por cada línea de la tabla y `None` para una que cumple.
  - `test_admin_solo_nube_con_buzon_sale_una_vez`: devuelve `"mfa_admin"`.
  - `test_desde_es_el_inicio_de_la_racha`: `desde(["01","02","03","04"], {"01","03","04"}) == "03"`; `{"01"}` → `None`.
  - `test_comparar_separa_resuelto_de_salido`: el que falta al final y sigue en alcance es resuelto; fuera de alcance es salido; pasar de atrasado a muy atrasado (misma familia) no es ninguno.
  - `test_trimestre`: `trimestre("2026-12-14") == "2026-T4"`; `limites("2027-T1") == ("2027-01-01", "2027-03-31")`.
- [ ] **Step 2:** `python -m pytest -q tests/test_riesgo.py` → FAIL por importación.
- [ ] **Step 3:** Implementar. Los booleanos llegan como 0/1 o `bool`.
- [ ] **Step 4:** misma orden → PASS. **Step 5:** commit.

### Task 2: API (`/api/riesgo`)

**Files:** Create `app/riesgo_routes.py`, `tests/test_riesgo_api.py`; Modify `app/main.py` (registrar el router), `docs/API.md` (generado)

**Interfaces — Consumes:** todo lo de Task 1. **Produces:**
- `GET /api/riesgo` → `{"fuentes": {"equipos": {"fecha","desde_datos"} | null, "parches": …, "mfa": …}, "equipos_distintos": int, "legacy": int, "problemas": [{"codigo","titulo","gravedad","accion","casos","desde"}]}`. Solo problemas con `casos > 0`, por gravedad y luego por casos.
- `GET /api/riesgo/casos?problema=<código>` → `[{"caso","tenant","de_quien","desde"}]`; código desconocido → 422.
- `GET /api/riesgo/trimestre?t=2026-T4` → `{"t","disponibles","inicio","fin","comparable": bool, "indicadores":[{"nombre","inicio","fin","meta"}], "graves":[problemas Crítico y Alto], "resueltos":[{"problema","casos"}], "salidos":[…], "nuevos":[…], "legacy"}`.

Decisiones:
- Cada fuente usa su último día; MFA, el de cada tenant. Solo filas MFA con `alcance_ad` no nulo.
- `de_quien`: equipos `asignado_a` (parches lo toma de compliance por host); usuarios `nombre · departamento`.
- Parches usa la variante oficial (`parches_routes.INCLUIR_NET`).
- `alcance_fin` por familia: `epdr` = `en_alcance`; `parches` = `en_indicador`; `mfa` = `en_alcance` o `solo_nube_revisar` o buzón habilitado; `gobierno` = presente en el snapshot.
- Indicadores: compliance de `vw_compliance_kpi`, parches de `vw_parches_kpi` (suma de tipos), MFA de `vw_mfa_kpi` por tenant; metas como en cada pestaña.
- Vistas ausentes (`DbError`) → esa fuente `null`.
- Se calcula en cada petición; comentario `shortcut:` para cachear por versión de datos si tarda.

- [ ] **Step 1: Pruebas que fallan** sobre `seed.build` en SQLite, con los routers de MFA, parches y riesgo (`DbFalsa` de `test_parches_api`):
  - `test_las_cifras_coinciden_con_las_pestanas`: `mfa_admin` = suma de `admins_sin_mfa`; `mfa_usuario` = suma de `sin_mfa` menos los administradores en alcance sin MFA; la suma de los cinco `parches_*` = `atrasados + muy_atrasados + desconocidos`; `epdr_servidor + epdr_equipo` = equipos en alcance sin EPDR del panorama.
  - `test_casos_igualan_la_cifra` para cada problema devuelto.
  - `test_fuente_sin_vistas_sale_null` (`DROP VIEW vw_mfa_detalle`).
  - `test_tenant_atrasado_conserva_sus_casos` (borrar el último día de un tenant).
  - `test_mismo_upn_en_dos_tenants_son_dos`.
  - `test_trimestre_de_un_dia_no_es_comparable`.
- [ ] **Step 2:** ejecutar → FAIL (404).
- [ ] **Step 3:** Implementar y registrar.
- [ ] **Step 4:** `python tools/gen_api_doc.py`; `python -m pytest -q` → PASS. **Step 5:** commit.

### Task 3: Pestaña «Riesgo» (lista y casos)

**Files:** Create `frontend/src/js/10-riesgo.js`; Modify `frontend/src/index.template.html` (botón `data-vista="riesgo"` antes de Excepciones y `section#vista-riesgo`), `frontend/src/css/app.css`, `static/` (generado)

**Interfaces — Consumes:** Task 2. **Produces:** `A.Views.riesgo` con `activate(force)`, como `07-excepciones.js`.

- Columnas: Gravedad, Problema, Casos, Desde, Qué hacer. Pulsar una línea abre `Modal.open` con Equipo o usuario, De quién, Desde, Qué hacer (la `accion` del problema), y CSV.
- Encabezado: «N equipos distintos» y «Datos desde <fecha>» por fuente.
- Gravedad con símbolo y texto, no solo color. Fuente `null` → aviso «Sin datos de X».

- [ ] **Step 1:** Implementar y `python frontend/build.py && python frontend/build.py --check`.
- [ ] **Step 2:** En el demo: las líneas salen ordenadas, el total del modal iguala «Casos», sin errores de consola, también a 375 px.
- [ ] **Step 3:** commit.

### Task 4: Resumen trimestral imprimible

**Files:** Modify `frontend/src/js/10-riesgo.js`, `index.template.html`, `css/app.css`, `static/`, `CLAUDE.md` (§9.4: entrega 1 hecha)

- Selector de trimestre; bloques «¿Mejoramos?», «Lo más grave», «Qué cambió» (resueltos, salidos del alcance, nuevos) y «Riesgos aceptados» (hoy solo legacy).
- Sin comparación → el texto del punto 4 de Review Focus. Si `inicio` es posterior al del trimestre: «Datos desde <fecha>».
- Botón «Imprimir / PDF» (`data-action`, `window.print()`); `@media print` deja solo el resumen, en A4, sin pestañas ni botones.

- [ ] **Step 1:** Implementar, compilar y `--check`.
- [ ] **Step 2:** En el demo: cifras iguales a las de la API; vista de impresión en una o dos páginas.
- [ ] **Step 3:** `python -m pytest -q` → PASS; commit.
