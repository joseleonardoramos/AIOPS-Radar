# Tablero de riesgo · diseño (CLAUDE.md §9.4)

Fecha: 2026-12-14. Estado: **aprobado el 2026-12-14**. Lo marcado *(mi decisión)* no se habló: corrígelo si no vale.

## 1. Para qué

- El equipo de TI ve en una sola lista qué hay que arreglar y quién se ocupa.
- El gerente presenta a la dirección cada trimestre: si se mejoró, qué es lo más grave, qué se resolvió y qué se aceptó.

Cada problema responde: **qué está mal, desde cuándo, de quién es y qué hacer**.

**Fuera de este diseño:** puntuaciones o pesos, fuentes de datos nuevas, Jira, avisos por correo o Teams, y cambios a los indicadores actuales.

## 2. Enfoques

| | Seguimiento | A favor | En contra |
|---|---|---|---|
| A | Por equipo o usuario | Preciso | Cientos de líneas que mantener |
| B | Por problema | Pocas líneas | No se asigna un caso suelto |
| **C (elegido)** | Por problema, y por caso cuando haga falta | Cubre los dos | Más que construir; hay que definir cuál manda |

## 3. Los problemas

Lista fija *(mi decisión)*. La gravedad es una etiqueta, no una puntuación.

| Código | Problema | Gravedad | Sale de |
|---|---|---|---|
| `mfa_admin` | Administradores sin MFA | Crítico | MFA |
| `epdr_servidor` | Servidores sin antivirus funcionando | Crítico | Equipos |
| `parches_muy_servidor` | Servidores muy atrasados en parches | Crítico | Parches |
| `epdr_equipo` | Laptops y desktops sin antivirus funcionando | Alto | Equipos |
| `fuera_gobierno` | Equipos con agente que no están en AD | Alto | Equipos |
| `parches_sin_agente` | Equipos sin agente de parches | Alto | Parches |
| `parches_muy_equipo` | Laptops y desktops muy atrasados | Alto | Parches |
| `mfa_usuario` | Usuarios sin MFA | Alto | MFA |
| `mfa_solo_nube` | Cuentas solo en la nube sin MFA | Alto | MFA |
| `parches_sin_escaneo` | Equipos sin escaneo reciente | Medio | Parches |
| `parches_atrasado` | Equipos atrasados en parches | Medio | Parches |
| `mfa_buzon` | Buzones compartidos o salas con inicio de sesión habilitado | Medio | MFA |

Reglas:

- **Las cifras deben coincidir con las pestañas actuales**: se usan las marcas que ya calculan las vistas, no reglas nuevas.
- Cada usuario sale en un solo problema de MFA: administrador, luego solo nube, luego usuario.
- Un equipo puede salir en varios problemas. El resumen dice también cuántos equipos distintos hay.
- Lo excluido por excepción no aparece. Los sistemas legacy se muestran como riesgo aceptado.

## 4. La lista (primera entrega, solo lectura)

Pestaña nueva **Riesgo**. Una línea por problema, ordenada por gravedad y luego por cantidad:

```text
Gravedad  Problema                      Casos  Desde     Responsable  Estado     Compromiso
Crítico   Administradores sin MFA          10  08 dic    —            Pendiente  —
Alto      Equipos sin agente de parches    38  08 dic    —            Pendiente  —
```

- Al pulsar, se abre la lista de casos con: equipo o usuario, de quién es (descripción en AD o departamento), desde cuándo, qué hacer y CSV.
- **Desde cuándo** = primer día de la racha actual. No puede ser anterior al primer dato guardado; se indica. En la línea del problema es la del caso más antiguo.
- **Qué hacer** = un texto fijo por problema *(mi decisión)*.

## 5. El seguimiento (segunda entrega)

Campos: **responsable** (texto libre, sugiere los ya usados *(mi decisión)*), **estado** (Pendiente, En curso, Aceptado), **fecha comprometida**, **nota**.

Cuál manda:

1. Lo anotado en un caso manda sobre lo anotado en su problema.
2. «Volver al del problema» quita lo propio del caso.
3. Si un caso se resuelve y reaparece, lo anotado antes ya no le aplica. Lo del problema sí se conserva.
4. La línea del problema indica cuántos casos tienen seguimiento propio.

Aceptar un riesgo exige motivo (15 caracteres o más) y fecha de revisión (máximo un año). **No lo borra ni mejora ningún porcentaje.** Vencida la fecha, vuelve a Pendiente y se marca «revisión vencida». Una fecha comprometida pasada se marca «vencida».

«Resuelto» no se puede marcar a mano.

Solo Admin escribe; Viewer lee. Quien del equipo vaya a anotar debe estar en el grupo Admin, que también permite excluir equipos y usuarios. Se reutiliza la protección de las excepciones (sesión, CSRF, registro).

## 6. El resumen trimestral (primera entrega, se completa en la segunda)

Vista dentro de la pestaña, para imprimir o guardar como PDF desde el navegador *(mi decisión; sin librerías nuevas)*. Trimestre natural, elegible. Compara el primer y el último día con datos del trimestre.

- **¿Mejoramos?** Compliance, parches y MFA al inicio y al final, con su meta.
- **Lo más grave:** los problemas críticos y altos que siguen abiertos.
- **Qué cambió:** casos resueltos (ahora cumplen), **salidos del alcance** (deshabilitados o excluidos, aparte, para no contarlos como logro) y nuevos.
- **Riesgos aceptados**, con motivo y fecha de revisión, y los sistemas legacy.
- Si los datos empiezan después del inicio del trimestre, lo dice. MFA y parches son fiables desde el 8 de diciembre de 2026.

## 7. Cómo se construye

El plan de la entrega 1 cambia un punto: la clasificación va en `app/riesgo.py` sobre las vistas actuales, sin `sql/11_riesgo.sql`. La tabla de seguimiento llega con la entrega 2.

- `sql/11_riesgo.sql`: vista `vw_riesgo_item` (fecha, problema, caso, tenant, de quién) que une las tres vistas de detalle. Va en el contrato, en `07_verificar_contrato.sql`, en los scripts de despliegue y en el demo (SQLite).
- Tabla `dbo.riesgo_seguimiento` de **solo inserción**: cada cambio es una fila, la vigente es la última por problema, caso y tenant. Sirve de historial sin una tabla aparte.
- `svc_aiops_gestion` recibe `SELECT` e `INSERT` sobre ella. Es una ampliación de la regla aprobada en §9.2.
- API en `app/riesgo_routes.py`; pantalla en `frontend/src/js/`, reutilizando `DataGrid`, `Modal` y la paleta.
- No se guardan copias de cifras: todo sale del histórico que ya existe. La retención de parches solo borra los KB pendientes, no los equipos.

## 8. Pruebas

- Cada problema da la misma cifra que su pestaña sobre los datos del demo.
- Las cuatro reglas de precedencia, la aceptación vencida y que aceptar no cambie porcentajes.
- Resuelto frente a salido del alcance entre dos fechas.
- Escritura: 401, 403, 404 y 422 como en excepciones.
