# MFA de usuarios

Indicador diario de MFA por tenant de Entra ID (El Catador y Bona). Las reglas aprobadas están en `CLAUDE.md` §3.2 y §9.3.1;
este documento explica cómo funciona y cómo se opera.

## Qué mide

```
indicador % = usuarios en alcance que cumplen / usuarios en alcance
en alcance  = habilitado en Entra, miembro (no invitado), buzón personal o sin buzón, sin excepción vigente,
              y cruzado con una cuenta HABILITADA de AD dentro de una de las OU de alcance
cumple      = método fuerte registrado (MFA_METODOS_VALIDOS) Y MFA por usuario "enabled" o "enforced"
```

| Caso | Dónde aparece |
|---|---|
| Invitados (`userType = Guest`) | fuera; nota "Excluidos" de la tarjeta |
| Deshabilitados en Entra | fuera; nota "Excluidos" |
| Solo en la nube (sin cuenta de AD que cruce) | sección "Solo en la nube", con su propio % de MFA |
| En AD fuera de la OU, o deshabilitados en AD | fuera del indicador |
| Buzón compartido, sala, equipo o reservas (`userPurpose`) | sección "Buzones no personales": la acción es bloquear su inicio de sesión |
| Excepción vigente `afecta = mfa` (§9.2) | fuera; pestaña Excepciones |
| Excepción con clase `cuenta_servicio`, `cuenta_tecnica`, `cuenta_compartida`, `break_glass` u `otro` | además, sección "Cuentas no personales", por clase |
| Deshabilitados en Entra **con licencia asignada** | sección "Licencias sin uso": alerta de costo, la acción es quitar la licencia |

**Métodos:** con `MFA_FUENTE=metodos` (predeterminado) cuentan los de `MFA_METODOS_VALIDOS`, cuyo valor por defecto es
Authenticator, códigos TOTP/OTP, FIDO2, Windows Hello, llave macOS y teléfono. El correo, el TAP y las preguntas de seguridad
**nunca** cuentan; la pestaña los marca "(no cuenta)" y al teléfono "(débil)".

**Sin MFA, por causa** (`causa_sin_mfa`): `sin_metodo` (ningún método fuerte) · `sin_registrar` (MFA enabled sin registro completo)
· `estado_off` (tiene método, pero el MFA por usuario está `disabled`). Riesgo conocido: un usuario protegido solo por Acceso
Condicional sale `disabled` y no cuenta.

**Administradores:** usuarios con un rol de directorio **activo** (`directoryRoles/{id}/members`). Sin P1/P2 no hay PIM ni grupos
con rol, así que hoy la lista está completa (`CLAUDE.md` §10 P2-17). Administrador sin MFA se muestra siempre en rojo.

**Clases de cuenta:** se marcan a mano con "Clasificar / excluir" (solo Admin). Un administrador marcado sale del porcentaje, pero
sigue en "administradores sin MFA" mientras no tenga MFA. Esa alerta también incluye a los administradores solo en la nube sin MFA. Para las cuatro primeras clases el formulario propone caducidad permanente.
Al actualizar: ejecutar `10`, `08` y `07` en SQL Server antes del dashboard.

## Cruce con Active Directory

ADManager (`GET /api/v2/users`, dominios de `ADM_DOMINIOS_USUARIOS`) da las cuentas de AD. Cada usuario de Entra se cruza primero
por correo (`EMAIL_ADDRESS` ↔ `mail`) y, si no hay, por UPN (`LOGON_NAME` ↔ `userPrincipalName`). El resultado queda en
`alcance_ad`: `en_alcance`, `solo_nube`, `ad_fuera_de_ou` o `ad_deshabilitado`. OU de alcance
(`extractores/cruce_usuarios_ad.py`, `OUS`):

| Dominio | OU |
|---|---|
| El Catador | `OU=ElCatador,DC=elcatador,DC=local` |
| Bona | `OU=Bona SA,DC=bona,DC=com,DC=do` |

Si ADManager falla o devuelve 0 usuarios, **ningún** tenant se publica en esa corrida (estado `ERROR`).

## Flujo

```
programador (primera hora de PROGRAMADOR_HORA, tras la conciliación)
  └─ mfa_main.py ─ ADManager usuarios ─┐
                  Graph, por tenant ───┴─ consolidar → aplicar_alcance → guardia → mfa_sql.cargar
                                                                                    (1 transacción por tenant y día)
SQL: dbo.mfa_usuarios → vw_mfa_detalle → vw_mfa_kpi → dashboard (pestaña MFA, svc_aiops_lectura)
salida/: mfa_<tenant>_<AAAAMMDD>.csv · ultima_corrida_mfa.json (estado y motivo por tenant, lo muestra la pestaña)
```

Cada tenant va aparte: si Bona falla, El Catador se publica y Bona conserva su último snapshot bueno. La pestaña avisa del
tenant que no publicó. Una carga repetida el mismo día cambia `version_datos` y el navegador abierto se refresca solo.

### Guardia (no publica si…)

| Condición | Límite |
|---|---|
| Graph devolvió 0 usuarios en alcance, o el registro de métodos vino vacío | — |
| Usuarios en alcance sin datos de registro, sin estado MFA (`Policy.Read.All`) o sin tipo de buzón (`MailboxSettings.Read`) | `MFA_MAX_SIN_REGISTRO_PCT` (20 %) cada uno |
| Los usuarios en alcance cayeron frente al último snapshot | `UMBRAL_CAIDA_PCT` (30 %) |

`--forzar` publica igual: úsalo solo si sabes que la cifra es correcta (por ejemplo, tras cambiar el alcance a propósito).

Códigos de salida de `mfa_main.py`: `0` todos cargados · `2` algún tenant falló (los demás sí se cargaron) · `3` ninguno cargado.

## Configuración

Por tenant, un bloque `MFA_<CLAVE>_*` (la clave en mayúsculas):

| Variable | Qué es |
|---|---|
| `MFA_TENANTS` | claves separadas por coma, p. ej. `catador,bona`. Vacío = MFA apagado (`PROGRAMADOR_MFA=auto`) |
| `MFA_<CLAVE>_NOMBRE` | nombre visible (`El Catador`, `Bona`) |
| `MFA_<CLAVE>_TENANT_ID` · `MFA_<CLAVE>_CLIENT_ID` | registro de aplicación del tenant |
| `MFA_<CLAVE>_CLIENT_SECRET` | secreto; o `MFA_<CLAVE>_CLIENT_SECRET_FILE` con la ruta a un archivo |
| `MFA_FUENTE` | `metodos` (predeterminado, sin P1/P2) o `informe` (requiere P1/P2) |
| `MFA_METODOS_VALIDOS` | métodos que cuentan como fuertes (lista separada por comas) |
| `MFA_MAX_SIN_REGISTRO_PCT` · `UMBRAL_CAIDA_PCT` | guardia |
| `ADM_DOMINIOS_USUARIOS` | dominios de AD para el cruce (`elcatador.local,bona.com.do`) |
| `PROGRAMADOR_MFA` · `PROGRAMADOR_MFA_HORA` · `PROGRAMADOR_MFA_TIMEOUT_MIN` | cuándo corre (auto · primera hora · 30 min) |
| `META_MFA` | meta del indicador en el dashboard (%) |

**Permisos de aplicación** (no Delegated) con consentimiento de administrador, en **cada** tenant: `User.Read.All`,
`UserAuthenticationMethod.Read.All`, `Policy.Read.All`, `MailboxSettings.Read` y, opcional, `RoleManagement.Read.Directory`
(sin él nadie sale como administrador). Si falta uno obligatorio, la guardia no publica y el motivo lo dice.

## Operación

| Para | Comando |
|---|---|
| Ver sin tocar la base | `docker compose run --rm --entrypoint python conciliacion extractores/mfa_main.py --modo diagnostico` |
| Cargar un solo tenant | `docker compose run --rm --entrypoint python conciliacion extractores/mfa_main.py --tenant bona` |
| Cargar todos | el mismo comando sin `--tenant` |
| Ver cómo salió | `cat salida/ultima_corrida_mfa.json` (la pestaña MFA muestra lo mismo) |

**Un solo programador por base:** dos programadores contra la misma `AIOPS` se sobrescriben el snapshot MFA del día
(pasó del 06-12 al 08-12 de 2026 con la versión vieja de `catsrvdkrdvm01`).

## Base de datos

`sql/08_mfa.sql`: tabla `dbo.mfa_usuarios` (un snapshot por tenant y día), vistas `vw_mfa_detalle` (una fila por usuario, con
`motivo`, `causa_sin_mfa` y la excepción vigente) y `vw_mfa_kpi` (cifras por tenant y día). Va después de `10_excepciones.sql`
(sus vistas leen `vw_excepcion`) y antes de `07_verificar_contrato.sql`, que comprueba las columnas que usa el dashboard
(`CONTRATO_MFA` en `app/mfa_routes.py`). Sin `08` desplegado, el resto del dashboard funciona y `/api/diagnostico` lo indica.

En el modo demo, `app/demo/mfa.py` genera 14 días por tenant con el mismo código de carga.
