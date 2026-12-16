# Riesgo, entrega 2: seguimiento

Diseño: `docs/superpowers/specs/2026-12-14-tablero-riesgo-design.md` §5 y §7. Responsable = texto libre (confirmado el 2026-12-16).

## Decisiones al construir

- **Sin `vw_riesgo_item`** (§7): «desde cuándo» ya se calcula en Python; la vista no aportaba nada. Solo se crea la tabla y su vista de lectura.
- **Lo anotado en un problema vale para todas las empresas.** Los casos sueltos sí van por empresa.
- **Regla 3:** cada anotación de caso guarda el día en que empezó su racha; si el caso reaparece, el día cambia y la anotación deja de aplicar.

## Tareas (prueba primero en cada una)

1. `tests/test_riesgo_seguimiento.py` y `app/seguimiento.py`: validación, precedencia, vencimientos, lectura y escritura.
2. `app/riesgo_routes.py`: `seguimiento`, `propios`, `responsables` en `/api/riesgo`; `seguimiento` y `propio` en `/casos`; `aceptados` en `/trimestre`;
   `POST /api/riesgo/seguimiento` con los controles de `gestion_routes._admin`.
3. `sql/11_riesgo.sql` (tabla de solo inserción, `vw_riesgo_seguimiento`, permisos), `views_sqlite.sql`, `07_verificar_contrato.sql`, `desplegar.*`.
4. `frontend/src/js/10-riesgo.js`: etiqueta en cada barra, columnas en el modal, formulario, aceptados en Trimestre y en el reporte, CSV.
5. `make api-doc`, `docs/OPERACION.md`, `CLAUDE.md` §9.4; suite completa y e2e.
