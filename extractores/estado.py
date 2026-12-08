"""Estado de la ultima corrida: lo escribe el pipeline y lo lee el dashboard (volumen compartido ./salida)."""
import json
import os
import tempfile

NOMBRE_ULTIMA = "ultima_corrida.json"
NOMBRE_HISTORIAL = "corridas.jsonl"
HISTORIAL_MAX_BYTES = 5 * 1024 * 1024   # ~5 MB: miles de corridas; al pasarlo se guarda una sola copia (.1)


def escribir_estado(carpeta, datos):
    """Escritura atomica: el dashboard nunca lee un JSON a medias."""
    os.makedirs(carpeta, exist_ok=True)
    destino = os.path.join(carpeta, NOMBRE_ULTIMA)
    fd, tmp = tempfile.mkstemp(dir=carpeta, prefix=".ultima_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(datos, fh, ensure_ascii=False, default=str, indent=1)
        os.replace(tmp, destino)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    historial = os.path.join(carpeta, NOMBRE_HISTORIAL)
    if os.path.exists(historial) and os.path.getsize(historial) > HISTORIAL_MAX_BYTES:
        os.replace(historial, historial + ".1")
    with open(historial, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(datos, ensure_ascii=False, default=str) + "\n")
    return destino


def leer_estado(carpeta):
    try:
        with open(os.path.join(carpeta, NOMBRE_ULTIMA), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None
