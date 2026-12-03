"""
Controles de calidad ANTES de publicar en SQL Server.

Por que existe
--------------
La carga es "borra el snapshot del dia e inserta el nuevo". Si una fuente fallo (WatchGuard
caido, token vencido, delegacion de ADManager revocada) la conciliacion se calcula igual con
esa fuente vacia: todos los equipos aparecen SIN_EPDR, el snapshot bueno del dia se borra y el
workflow abre decenas de tickets falsos. Peor que no correr.

La guardia decide si el resultado es publicable:
  1. Ninguna fuente fallo.
  2. La conciliacion produjo filas.
  3. Ninguna fuente (ni el total) cayo mas de UMBRAL_CAIDA_PCT % contra el ultimo snapshot.

Si no pasa, NO se toca la base y la corrida termina con codigo 3. `--forzar` la omite.
"""
import logging

log = logging.getLogger("guardia")

# Con pocos equipos un cambio pequeno es un porcentaje enorme: no se evalua por debajo de esto.
MINIMO_PARA_COMPARAR = 10
NOMBRES_FUENTE = {"ad": "ADManager Plus", "pmp": "Patch Manager Plus", "epdr": "WatchGuard EPDR"}


class Veredicto:
    def __init__(self, motivos, actual, previo):
        self.motivos = motivos
        self.actual = actual
        self.previo = previo

    @property
    def ok(self):
        return not self.motivos

    def como_dict(self):
        return {"ok": self.ok, "motivos": list(self.motivos), "actual": self.actual, "previo": self.previo}


def conteos_de(filas):
    return {
        "filas": len(filas),
        "en_ad": sum(1 for f in filas if f.get("en_ad")),
        "en_pmp": sum(1 for f in filas if f.get("en_pmp")),
        "en_epdr": sum(1 for f in filas if f.get("en_epdr")),
    }


def evaluar_carga(errores, filas, previo, umbral_caida_pct=30.0):
    """`previo` = conteos del ultimo snapshot cargado (o None si es la primera corrida)."""
    motivos = []
    for fuente, detalle in sorted((errores or {}).items()):
        motivos.append(f"Fallo la extraccion de {NOMBRES_FUENTE.get(fuente, fuente)}: {detalle}")
    actual = conteos_de(filas)
    if not filas:
        motivos.append("La conciliacion no produjo ninguna fila")
    elif previo:
        for clave, etiqueta in (("filas", "equipos en el snapshot"), ("en_ad", "equipos en AD"),
                                ("en_pmp", "equipos en Patch Manager"), ("en_epdr", "equipos en EPDR")):
            antes, ahora = previo.get(clave) or 0, actual[clave]
            if antes >= MINIMO_PARA_COMPARAR and ahora < antes * (1 - umbral_caida_pct / 100.0):
                caida = round(100.0 * (antes - ahora) / antes, 1)
                motivos.append(f"Caida de {caida}% en {etiqueta}: {ahora} hoy vs {antes} el {previo.get('snapshot_date')} "
                               f"(limite {umbral_caida_pct:g}%)")
    return Veredicto(motivos, actual, previo)


# ------------------------------------------------------------ duplicados por hostname
def deduplicar(equipos, prioridad, nombre="fuente"):
    """
    Un hostname repetido (reimagen, dos dominios, objeto viejo) se resolvia por orden de la API:
    el ULTIMO ganaba. Aqui gana el de mayor `prioridad(equipo)`; en empate, el primero.
    Devuelve (lista_sin_duplicados, cantidad_de_duplicados_descartados).
    """
    elegidos, orden, sin_host, descartados = {}, [], [], 0
    for e in equipos:
        host = e.get("host")
        if not host:
            sin_host.append(e)
            continue
        actual = elegidos.get(host)
        if actual is None:
            elegidos[host] = e
            orden.append(host)
        else:
            descartados += 1
            if prioridad(e) > prioridad(actual):
                elegidos[host] = e
    if descartados:
        log.warning("%s: %s registros con hostname repetido descartados (se conserva el de mayor prioridad)",
                    nombre, descartados)
    return [elegidos[h] for h in orden] + sin_host, descartados


def prioridad_ad(e):
    """Habilitado primero; luego el logon mas reciente (None = el peor)."""
    d = e.get("dias_sin_logon")
    return (1 if e.get("habilitado") else 0, -(d if d is not None else 10 ** 9))


def prioridad_pmp(e):
    """Agente instalado primero; luego el contacto mas reciente."""
    d = e.get("dias_sin_contacto")
    return (1 if e.get("agente_instalado") else 0, -(d if d is not None else 10 ** 9))
