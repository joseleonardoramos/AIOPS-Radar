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

- **IBM Plex Sans** (400 y 500) e **IBM Plex Mono** (400), aprobadas por el usuario (2026-12-05), autoalojadas en
  `frontend/src/fonts/` (licencia OFL en esa carpeta; subconjunto latino de `@fontsource` 5.3.0). `frontend/build.py` las
  copia a `static/assets/fonts/`; la CSP no permite CDN. Respaldo: `"Segoe UI", system-ui, sans-serif`.
- Escala de tamaños 12 / 14 / 16 / 20 / 32 / 40, pesos 400 y 500, cifras con `font-variant-numeric: tabular-nums`.
- Espaciado en múltiplos de 4 px; radios 6 / 8 / 12; bordes finos al 12 % de `#262727`.
- Firma del producto: la **marca de meta**, una línea fina al `--meta` % en cada barra de progreso.

## 5. Gráficos

Serie principal `#262727`; meta con línea discontinua `#4a4f4f`; áreas y barras `#d6cda5`;
estados con los colores aprobados en §3; ejes y rejilla `#4a4f4f` con transparencia.

## 6. Restricciones técnicas

- Solo `frontend/src/`; después `python frontend/build.py` y `--check`. Nunca `static/`.
- Mantener: accesibilidad existente (roles, foco, teclado, `prefers-reduced-motion`),
  drill-down de cada número, `html`/`raw()`, `DataGrid`/`VTable`, `Api`.
- No cambiar ids ni textos de los que dependen `tests/e2e/run_e2e.py` y `tests/test_api.py`
  sin actualizar esas pruebas en el mismo cambio (el E2E verifica, entre otros, el color del semáforo).
- Sin gradientes, brillos ni emojis como etiqueta. Sin animaciones decorativas, salvo la entrada de los gráficos de la
  pestaña Riesgo (pedida por el usuario el 2026-12-14): corta, una sola vez y apagada con `prefers-reduced-motion`.
- Nombre visible: **AIOPS-Radar · Tablero de Riesgo TI**.
