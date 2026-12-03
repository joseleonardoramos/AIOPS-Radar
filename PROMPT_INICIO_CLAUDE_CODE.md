Vamos a continuar el desarrollo de este sistema, que pasa a llamarse **AIOPS-Radar · Tablero de Riesgo TI** (antes compliance-system 2.0).

Lee completos, antes de cualquier otra cosa:
1. `CLAUDE.md`
2. `docs/RENOMBRADO_AIOPS_RADAR.md`
3. `docs/PARCHES_ESPECIFICACION.md`
4. `docs/PARCHES_PLAN_IMPLEMENTACION.md`
5. `docs/DECISIONES_PARCHES.md`

El orden de trabajo es:
- **Fase R:** renombrado a AIOPS-Radar, aislado, sin funcionalidad nueva.
- **Después:** módulo de postura de parches, Fase 0 a Fase 8.

Ahora ejecuta solo el reconocimiento, **sin modificar archivos**, y entrégame:
- El resultado de `git status`, `make test` y `docker compose ps`.
- El inventario de nombres viejos (el `grep` del paso 1 de `RENOMBRADO_AIOPS_RADAR.md`) agrupado por archivo, y la lista de archivos que cambiarías en la Fase R.
- Cómo se integra MFA al programador y a SQL, porque parches seguirá ese patrón.
- Toda contradicción entre los documentos y el código actual, con archivo y línea.
- Qué pendientes de la §10 de `CLAUDE.md` siguen vigentes.

Espera mi confirmación antes de empezar la Fase R.

Reglas:
- Una fase por vez. Al cerrar cada una, muestra la salida de `make test` y espera mi aprobación.
- No leas ni muestres valores del `.env` ni el contenido de `salida/`. Si necesitas saber si una variable tiene valor, pregúntame.
- No ejecutes comandos de Docker que bajen o levanten servicios: dame los comandos y yo los ejecuto.
- No inventes campos de la API de Patch Manager; usa solo los documentados. Si necesitas otro, pídeme una muestra real.
- Las decisiones de `docs/DECISIONES_PARCHES.md` ya están tomadas: no las reabras salvo que el código las contradiga.
- No edites `static/` ni `docs/API.md` a mano y no relajes el endurecimiento de los contenedores.
- En cada entrega dime qué verificaste y qué no (SQL Server real, API real, imagen construida), y los comandos exactos para probarlo en catsrvdkrdvm01.
