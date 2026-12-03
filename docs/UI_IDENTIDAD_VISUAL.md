# AIOPS-Radar — Identidad visual (Paleta El Catador)

> Decisión del usuario (2026-12-03). Aplica a todo el frontend (`frontend/src/`).
> La paleta es **obligatoria**: ninguna habilidad (unslop incluida) puede reemplazarla.

## 1. Paleta

| Token CSS | Color | Uso |
|---|---|---|
| `--c-fondo` | `#efeeea` | Fondo de la página |
| `--c-superficie` | `#f6f4ee` | Tarjetas, paneles, modales, tablas |
| `--c-texto` | `#262727` | Texto principal, cifras, títulos; barra superior en modo oscuro |
| `--c-texto-2` | `#4a4f4f` | Texto secundario, etiquetas, ejes de gráficos, iconos |
| `--c-acento` | `#d6cda5` | Pestaña activa, selección, rellenos de gráficos, chips, bordes destacados |

Variaciones permitidas: transparencias de estos cinco colores (por ejemplo, bordes con
`#4a4f4f` al 20%). **No agregar matices nuevos** salvo los de estado (§3).

## 2. Contraste (WCAG, calculado)

| Combinación | Contraste | Uso permitido |
|---|---|---|
| `#262727` sobre `#efeeea` / `#f6f4ee` | 12.9 / 13.6 | Todo texto |
| `#4a4f4f` sobre `#efeeea` / `#f6f4ee` | 7.2 / 7.6 | Todo texto |
| `#262727` sobre `#d6cda5` | 9.4 | Texto sobre chips o pestaña activa |
| `#f6f4ee` sobre `#262727` | 13.6 | Texto claro sobre barra oscura |
| `#d6cda5` sobre `#efeeea` / `#f6f4ee` | 1.4 | **Nunca como texto ni como única señal**: solo rellenos y bordes |

## 3. Colores de estado (pendiente de aprobación)

La paleta no tiene verde, ámbar ni rojo, y el tablero los necesita (semáforo de KPIs, estados
`AL_DIA` / `ATRASADO` / `MUY_ATRASADO`, críticos).

Reglas:
- Proponer **tres colores de estado** sobrios, desaturados, coherentes con la paleta.
- Cada uno con contraste ≥ 4.5:1 sobre `#f6f4ee` (si se usa como texto) y ≥ 3:1 como elemento gráfico.
- El estado **nunca** se comunica solo con color: siempre con texto o icono.
- Mostrar la propuesta (muestras y contrastes) al usuario y **esperar aprobación** antes de aplicarla.
- Un sistema legacy o un dato `DESCONOCIDO` nunca usa el color de "al día".

## 4. Tipografía

- Por defecto: pila del sistema (`"Segoe UI", system-ui, sans-serif`); cifras con
  `font-variant-numeric: tabular-nums`.
- Si El Catador tiene tipografía de marca, se usa **autoalojada** en `frontend/src/`:
  la CSP del dashboard no permite fuentes ni recursos de CDN externos.
- Preguntar al usuario si hay tipografía de marca antes de cambiarla.

## 5. Gráficos

Serie principal `#262727`; meta con línea discontinua `#4a4f4f`; áreas y barras `#d6cda5`;
estados con los colores aprobados en §3; ejes y rejilla `#4a4f4f` con transparencia.

## 6. Restricciones técnicas

- Solo `frontend/src/`; después `python frontend/build.py` y `--check`. Nunca `static/`.
- Mantener: accesibilidad existente (roles, foco, teclado, `prefers-reduced-motion`),
  drill-down de cada número, `html`/`raw()`, `DataGrid`/`VTable`, `Api`.
- No cambiar ids ni textos de los que dependen `tests/e2e/run_e2e.py` y `tests/test_api.py`
  sin actualizar esas pruebas en el mismo cambio (el E2E verifica, entre otros, el color del semáforo).
- Sin gradientes, brillos, emojis como etiqueta ni animaciones decorativas.
- Nombre visible: **AIOPS-Radar · Tablero de Riesgo TI**.
