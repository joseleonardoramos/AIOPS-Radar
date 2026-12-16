"""Estado de la ultima corrida: lo escribe el pipeline y lo lee el dashboard (volumen compartido ./salida)."""
import json
import logging
import os
import tempfile
import time
from pathlib import Path

NOMBRE_ULTIMA = "ultima_corrida.json"
NOMBRE_HISTORIAL = "corridas.jsonl"
HISTORIAL_MAX_BYTES = 5 * 1024 * 1024   # ~5 MB: miles de corridas; al pasarlo se guarda una sola copia (.1)

CSV_DIAS = 30                             # los CSV tienen nombres y correos: no se guardan para siempre
CSV_PIPELINE = ("crudo_*.csv", "conciliado_*.csv", "excepciones_*.csv", "mfa_*.csv")


def purgar_csv(carpeta, dias=CSV_DIAS):
    """Borra los CSV del pipeline con mas de `dias` dias. Un fallo al borrar no detiene la corrida."""
    limite = time.time() - dias * 86400
    for patron in CSV_PIPELINE:
        for f in Path(carpeta).glob(patron):
            try:
                if f.stat().st_mtime < limite:
                    f.unlink()
            except OSError as err:
                logging.getLogger("estado").warning("No se pudo borrar %s: %s", f, err)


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
