# Clases de identidades MFA (CLAUDE.md §9.3)

## Qué y para qué
El % de MFA debe medir solo personas y administradores. Las demás cuentas se marcan **a mano, una por una**,
salen del indicador y se ven aparte, por clase.

## Enfoques
- **A (elegido):** reutilizar `dbo.excepcion`. Ya trae formulario, permisos, auditoría y vigencia por fecha.
  Contra: las clases aparecen en la pestaña Excepciones junto a las exclusiones temporales.
- **B:** tabla propia de clases. Más ordenado, pero tabla, pantalla, permisos y despliegue nuevos para casi lo mismo.

## Reglas
| Clase | Valor en `clasificacion` |
|---|---|
| Cuenta de servicio | `cuenta_servicio` (existe) |
| Cuenta técnica | `cuenta_tecnica` (nueva) |
| Cuenta compartida | `cuenta_compartida` (nueva) |
| Break-glass | `break_glass` (existe) |
| Otra | `otro` (existe) |

- Las cinco son clases de identidad cuando `tipo_objeto='USUARIO'`. Las dos nuevas solo aplican a usuarios.
- Las demás clasificaciones (falso positivo, fuera de alcance, etc.) siguen siendo exclusiones, no clases.
- Humano y administrador no se marcan: humano es lo que no tiene clase; administrador ya sale del rol en Entra.
- **Administrador sin MFA siempre visible:** `admins_sin_mfa` cuenta los administradores sin MFA del indicador
  **y** los que tengan una de las cinco clases. El % no cambia por ellos.
- Sin efecto retroactivo: cuenta desde `vigente_desde`. Revocar devuelve la cuenta al indicador.
- En el formulario, las cuatro clases con nombre propio preseleccionan «Permanente»; «Otro» no. El motivo sigue obligatorio.
- Cuenta cualquier usuario habilitado no invitado con clase, también los de «solo nube» (salen de esa sección).

## Cambios
- `sql/10_excepciones.sql`: rehacer de forma idempotente `CK_excepcion_clasif` y `CK_excepcion_matriz` (la tabla ya existe en producción).
- `sql/08_mfa.sql`: `vw_mfa_kpi` suma `cta_servicio`, `cta_tecnica`, `cta_compartida`, `cta_break_glass`, `cta_otra`,
  `cta_admins_sin_mfa`, y cambia `admins_sin_mfa`. Equivalente en `app/demo/views_sqlite.sql`; contrato en 07 y `CONTRATO_MFA`.
- `app/gestion.py`: las dos clases nuevas, solo para usuarios.
- `app/mfa_routes.py`: filtros de drill-down `clase` (con `valor`) y los administradores sin MFA con clase.
- Frontend: sección «Cuentas no personales · fuera del indicador» en cada tarjeta MFA, con un número por clase y drill-down;
  etiquetas nuevas y caducidad por defecto.

## Despliegue
En `catsrvdev01`: `10`, `08` y `07`, antes de actualizar el dashboard. El pipeline no cambia.

## Fuera de alcance
Reglas automáticas por nombre u OU, dueños de cada cuenta y clasificación de equipos.
