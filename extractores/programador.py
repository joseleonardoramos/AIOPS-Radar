#!/usr/bin/env python3
"""
Programador de la conciliacion: corre `main.py --modo completo` todos los dias a la hora
configurada y, despues, la carga de MFA (`mfa_main.py`). Reemplaza al cron del host
y no necesita /var/run/docker.sock: vive en su propio contenedor.

    python extractores/programador.py                      # queda corriendo (servicio)
    python extractores/programador.py --ahora              # conciliacion + MFA una vez (con reintentos) y sale
    python extractores/programador.py --ahora --solo-mfa   # solo MFA, una vez

Variables de entorno
    PROGRAMADOR_HORA            una o varias horas locales HH:MM, separadas por coma   (02:00)
                                ej. 02:00,06:00,10:00,14:00,18:00,22:00
    PROGRAMADOR_DIAS            dias ISO separados por coma, 1=lunes     (1,2,3,4,5,6,7)
    PROGRAMADOR_REINTENTOS      reintentos si la conciliacion falla      (2)
    PROGRAMADOR_ESPERA_MIN      minutos entre reintentos                 (15)
    PROGRAMADOR_AL_INICIAR      "true" = corre una vez al arrancar       (false)
    PROGRAMADOR_TIMEOUT_MIN     una corrida colgada se corta a los N min (60)
    PROGRAMADOR_MFA             auto | true | false                      (auto = si MFA_TENANTS esta definido)
    PROGRAMADOR_MFA_HORA        hora(s) HH:MM en que tambien corre MFA   (la primera de PROGRAMADOR_HORA)
                                "todas" = despues de cada corrida
    PROGRAMADOR_MFA_TIMEOUT_MIN la carga MFA se corta a los N min        (30)
    PROGRAMADOR_PARCHES         auto | true | false                      (auto = si PMP_PATCH_AUTHTOKEN esta definido)
    PROGRAMADOR_PARCHES_TIMEOUT_MIN la carga de parches se corta a los N min (30)
    SALIDA                      carpeta de CSV / estado                  (./salida)
    TZ                          zona horaria                             (America/Santo_Domingo)

Parches y MFA corren DESPUES de la conciliacion, haya salido bien o mal, y nunca cambian su resultado:
un fallo de parches o MFA no reintenta la conciliacion ni la marca como fallida. Sus estados quedan en
salida/ultima_corrida_parches.json y salida/ultima_corrida_mfa.json.
Una corrida fallida de conciliacion deja el motivo en salida/ultima_corrida.json (lo muestra el dashboard).
El archivo salida/.programador_latido se actualiza cada minuto, tambien mientras corre un proceso: sirve de healthcheck.
"""
import argparse
import logging
import os
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

from estado import escribir_estado, leer_estado          # noqa: E402
from http_util import ocultar_secretos                   # noqa: E402

log = logging.getLogger("programador")
LATIDO = ".programador_latido"
MFA_CODIGOS = {0: "todos los tenants cargados", 2: "carga parcial (algun tenant fallo o fue abortado)",
               3: "ningun tenant cargado"}
PARCHES_CODIGOS = {1: "fallo la extraccion de Patch Manager", 3: "guardia: no se publico",
                   4: "fallo la carga (la base quedo como estaba)",
                   5: "no hay snapshot de compliance del dia (la conciliacion no cargo)"}


@dataclass
class ConfigProgramador:
    hora: str = "02:00"
    horas: tuple = ()
    mfa_horas: tuple = ()
    dias: tuple = (1, 2, 3, 4, 5, 6, 7)
    reintentos: int = 2
    espera_min: int = 15
    al_iniciar: bool = False
    timeout_min: int = 60
    salida: str = "./salida"
    tz: str = "America/Santo_Domingo"
    argumentos: list = field(default_factory=list)
    mfa: bool = False
    mfa_timeout_min: int = 30
    parches: bool = False
    parches_timeout_min: int = 30

    @classmethod
    def desde_entorno(cls, env=None):
        e = os.environ if env is None else env

        def entero(nombre, defecto):
            try:
                return int(e.get(nombre, defecto))
            except (TypeError, ValueError):
                return defecto
        modo_mfa = str(e.get("PROGRAMADOR_MFA", "auto")).strip().lower()
        if modo_mfa in ("1", "true", "yes", "si"):
            mfa = True
        elif modo_mfa in ("0", "false", "no"):
            mfa = False
        else:                                                    # auto: solo si MFA esta configurado
            mfa = bool(str(e.get("MFA_TENANTS", "")).strip())
        modo_parches = str(e.get("PROGRAMADOR_PARCHES", "auto")).strip().lower()
        parches = modo_parches in ("1", "true", "yes", "si") or (
            modo_parches == "auto" and bool(str(e.get("PMP_PATCH_AUTHTOKEN", "")).strip()))
        cfg = cls(
            parches=parches,
            parches_timeout_min=entero("PROGRAMADOR_PARCHES_TIMEOUT_MIN", 30),
            hora=(e.get("PROGRAMADOR_HORA") or "02:00").strip(),
            dias=tuple(int(x) for x in (e.get("PROGRAMADOR_DIAS") or "1,2,3,4,5,6,7").split(",") if x.strip()),
            reintentos=entero("PROGRAMADOR_REINTENTOS", 2),
            espera_min=entero("PROGRAMADOR_ESPERA_MIN", 15),
            al_iniciar=str(e.get("PROGRAMADOR_AL_INICIAR", "false")).strip().lower() in ("1", "true", "yes", "si"),
            timeout_min=entero("PROGRAMADOR_TIMEOUT_MIN", 60),
            salida=e.get("SALIDA") or "./salida",
            tz=e.get("TZ") or "America/Santo_Domingo",
            mfa=mfa,
            mfa_timeout_min=entero("PROGRAMADOR_MFA_TIMEOUT_MIN", 30),
        )
        cfg.horas = parsear_horas(cfg.hora)                      # falla temprano si esta mal escrita
        mh = str(e.get("PROGRAMADOR_MFA_HORA") or "").strip().lower()
        if mh in ("todas", "todos", "all", "*"):
            cfg.mfa_horas = cfg.horas
        elif mh:
            cfg.mfa_horas = parsear_horas(mh)
            fuera = [h for h in cfg.mfa_horas if h not in cfg.horas]
            if fuera:
                raise ValueError(f"PROGRAMADOR_MFA_HORA {', '.join(f'{h:02d}:{m:02d}' for h, m in fuera)} "
                                 "no esta en PROGRAMADOR_HORA")
        else:
            cfg.mfa_horas = cfg.horas[:1]
        if not cfg.dias or any(d < 1 or d > 7 for d in cfg.dias):
            raise ValueError("PROGRAMADOR_DIAS debe listar dias 1..7 (1=lunes)")
        return cfg


def parsear_hora(texto):
    try:
        h, m = texto.split(":")
        h, m = int(h), int(m)
        if not (0 <= h < 24 and 0 <= m < 60):
            raise ValueError
        return h, m
    except ValueError:
        raise ValueError(f"PROGRAMADOR_HORA invalida: {texto!r} (use HH:MM)") from None


def parsear_horas(texto):
    """'02:00, 6:00,10:00,' -> ((2,0),(6,0),(10,0)): admite espacios, comas sobrantes y horas sin cero; ordena y quita repetidas."""
    partes = [p.strip() for p in str(texto).replace(";", ",").split(",") if p.strip()]
    if not partes:
        raise ValueError("PROGRAMADOR_HORA vacia (use HH:MM o HH:MM,HH:MM,...)")
    return tuple(sorted({parsear_hora(p) for p in partes}))


def proxima_ejecucion(ahora, hora="02:00", dias=(1, 2, 3, 4, 5, 6, 7)):
    """Primer instante POSTERIOR a `ahora` que cae en alguna de las horas (`hora` acepta varias) en uno de los `dias` (ISO)."""
    horas = parsear_horas(hora) if isinstance(hora, str) else tuple(hora)
    for delta in range(0, 9):
        dia = ahora + timedelta(days=delta)
        if dia.isoweekday() not in dias:
            continue
        for h, m in horas:
            candidato = dia.replace(hour=h, minute=m, second=0, microsecond=0)
            if candidato > ahora:
                return candidato
    raise ValueError("No hay ningun dia valido en PROGRAMADOR_DIAS")


def latido(salida):
    try:
        os.makedirs(salida, exist_ok=True)
        with open(os.path.join(salida, LATIDO), "w", encoding="utf-8") as fh:
            fh.write(datetime.now().astimezone().isoformat(timespec="seconds"))
    except OSError:
        pass


def _correr_proceso(orden, cfg, timeout_min, env=None):
    """Corre `orden` en un proceso aparte (un fallo duro no mata al programador). -> (codigo, cola_de_log)
    Un vigilante lo mata si excede `timeout_min` aunque no escriba nada (una conexion colgada no emite logs).
    Mientras corre, un hilo mantiene el latido para que el healthcheck no marque el contenedor como caido."""
    cola = deque(maxlen=25)
    proc = subprocess.Popen(orden, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", env=env)
    expirado, fin = threading.Event(), threading.Event()

    def matar():
        expirado.set()
        proc.kill()

    def mantener_latido():
        while not fin.wait(60):
            latido(cfg.salida)
    vigilante = threading.Timer(timeout_min * 60, matar)
    vigilante.daemon = True
    vigilante.start()
    pulso = threading.Thread(target=mantener_latido, daemon=True)
    pulso.start()
    try:
        for linea in proc.stderr:
            linea = linea.rstrip()
            print(linea, file=sys.stderr, flush=True)
            cola.append(linea)
        proc.wait()
    finally:
        vigilante.cancel()
        fin.set()
        if proc.poll() is None:
            proc.kill()
    if expirado.is_set():
        cola.append(f"Corrida cortada por exceder {timeout_min} minutos")
        return 124, list(cola)
    return (proc.returncode if proc.returncode is not None else 1), list(cola)


def ejecutar_pipeline(cfg):
    orden = [sys.executable, os.path.join(AQUI, "main.py"), "--modo", "completo", "--salida", cfg.salida, *cfg.argumentos]
    return _correr_proceso(orden, cfg, cfg.timeout_min)


def ejecutar_mfa(cfg):
    """mfa_main.py escribe sus CSV y ultima_corrida_mfa.json en la MISMA carpeta de salida que la conciliacion."""
    orden = [sys.executable, os.path.join(AQUI, "mfa_main.py")]
    env = {**os.environ, "MFA_SALIDA": os.path.abspath(cfg.salida)}
    return _correr_proceso(orden, cfg, cfg.mfa_timeout_min, env)


def ejecutar_parches(cfg):
    """parches_main.py escribe ultima_corrida_parches.json en la MISMA carpeta de salida que la conciliacion."""
    orden = [sys.executable, os.path.join(AQUI, "parches_main.py")]
    env = {**os.environ, "PARCHES_SALIDA": os.path.abspath(cfg.salida)}
    return _correr_proceso(orden, cfg, cfg.parches_timeout_min, env)


def _registrar_fallo_si_falta(cfg, inicio, codigo, cola):
    """Si main.py murio antes de escribir su estado (config rota, excepcion), lo deja el programador."""
    previo = leer_estado(cfg.salida)
    if previo and previo.get("fin") and previo["fin"] >= inicio.isoformat(timespec="seconds"):
        return previo
    texto = ocultar_secretos(" | ".join(cola[-6:]))[:600]
    datos = {
        "estado": "ERROR", "codigo_salida": codigo,
        "mensaje": f"El proceso termino con codigo {codigo} antes de publicar: {texto}",
        "inicio": inicio.isoformat(timespec="seconds"),
        "fin": datetime.now().astimezone().isoformat(timespec="seconds"),
        "motivos": [texto], "errores_extraccion": {}, "filas_cargadas": 0,
    }
    try:
        escribir_estado(cfg.salida, datos)
    except OSError as error:
        log.warning("No se pudo escribir el estado: %s", error)
    return datos


def ciclo_conciliacion(cfg, ejecutar=None, dormir=None, reloj=None):
    """La conciliacion con reintentos. Devuelve el codigo de salida del ultimo intento."""
    ejecutar = ejecutar or ejecutar_pipeline
    dormir = dormir or time.sleep
    reloj = reloj or (lambda: datetime.now(ZoneInfo(cfg.tz)))
    codigo = 1
    for intento in range(1, cfg.reintentos + 2):
        inicio = reloj()
        log.info("Corrida %s/%s iniciada", intento, cfg.reintentos + 1)
        try:
            codigo, cola = ejecutar(cfg)
        except Exception as error:                              # noqa: BLE001
            codigo, cola = 1, [f"{type(error).__name__}: {error}"]
        if codigo == 0:
            log.info("Corrida terminada correctamente")
            return 0
        _registrar_fallo_si_falta(cfg, inicio, codigo, cola)
        if intento <= cfg.reintentos:
            log.warning("Corrida fallida (codigo %s). Reintento en %s min", codigo, cfg.espera_min)
            _dormir_con_latido(cfg, cfg.espera_min * 60, dormir)
    log.error("Corrida fallida tras %s intentos (codigo %s). Se intentara de nuevo en el siguiente horario",
              cfg.reintentos + 1, codigo)
    return codigo


def ciclo_mfa(cfg, ejecutar_mfa_fn=None):
    """Una sola corrida de MFA (sin reintentos: Graph ya reintenta cada peticion y el informe cambia poco en el dia).
    Nunca lanza excepciones hacia afuera. Devuelve el codigo de mfa_main.py (0 / 2 / 3, 124 = timeout)."""
    ejecutar_mfa_fn = ejecutar_mfa_fn or ejecutar_mfa
    log.info("Carga MFA iniciada")
    try:
        codigo, cola = ejecutar_mfa_fn(cfg)
    except Exception as error:                                  # noqa: BLE001
        codigo, cola = 1, [f"{type(error).__name__}: {error}"]
    if codigo == 0:
        log.info("Carga MFA terminada: %s", MFA_CODIGOS[0])
    else:
        detalle = MFA_CODIGOS.get(codigo) or ocultar_secretos(" | ".join(cola[-3:]))[:300]
        log.error("Carga MFA con problemas (codigo %s): %s. Ver %s/ultima_corrida_mfa.json",
                  codigo, detalle, cfg.salida)
    return codigo


def ciclo_parches(cfg, ejecutar_parches_fn=None):
    """Una corrida de parches tras la conciliacion. Nunca lanza excepciones hacia afuera. Devuelve el codigo de parches_main.py."""
    ejecutar_parches_fn = ejecutar_parches_fn or ejecutar_parches
    log.info("Carga de parches iniciada")
    try:
        codigo, cola = ejecutar_parches_fn(cfg)
    except Exception as error:                                  # noqa: BLE001
        codigo, cola = 1, [f"{type(error).__name__}: {error}"]
    if codigo == 0:
        log.info("Carga de parches terminada")
    else:
        detalle = PARCHES_CODIGOS.get(codigo) or ocultar_secretos(" | ".join(cola[-3:]))[:300]
        log.error("Carga de parches con problemas (codigo %s): %s. Ver %s/ultima_corrida_parches.json",
                  codigo, detalle, cfg.salida)
    return codigo


def ciclo(cfg, ejecutar=None, dormir=None, reloj=None, ejecutar_mfa_fn=None, con_mfa=True, ejecutar_parches_fn=None):
    """Conciliacion (con reintentos), luego parches y MFA si estan activos. Devuelve el codigo de la CONCILIACION:
    ni parches ni MFA lo cambian."""
    codigo = ciclo_conciliacion(cfg, ejecutar, dormir, reloj)
    if cfg.parches:
        ciclo_parches(cfg, ejecutar_parches_fn)
    if cfg.mfa and con_mfa:
        ciclo_mfa(cfg, ejecutar_mfa_fn)
    return codigo


def _dormir_con_latido(cfg, segundos, dormir):
    restante = segundos
    while restante > 0:
        latido(cfg.salida)
        paso = min(60, restante)
        dormir(paso)
        restante -= paso


def bucle(cfg, ejecutar=None, dormir=None, reloj=None, max_corridas=None, ejecutar_mfa_fn=None):
    dormir = dormir or time.sleep
    reloj = reloj or (lambda: datetime.now(ZoneInfo(cfg.tz)))
    hechas = 0
    fmt = lambda hs: ",".join(f"{h:02d}:{m:02d}" for h, m in hs)  # noqa: E731
    horas = cfg.horas or parsear_horas(cfg.hora)
    mfa_horas = cfg.mfa_horas or horas[:1]
    log.info("Programador activo: %s (%s), dias %s, reintentos %s, MFA %s",
             fmt(horas), cfg.tz, ",".join(map(str, cfg.dias)), cfg.reintentos,
             f"si ({fmt(mfa_horas)})" if cfg.mfa else "no")
    if cfg.al_iniciar:
        ciclo(cfg, ejecutar, dormir, reloj, ejecutar_mfa_fn)
        hechas += 1
        if max_corridas and hechas >= max_corridas:
            return hechas
    while True:
        objetivo = proxima_ejecucion(reloj(), horas, cfg.dias)
        log.info("Proxima corrida: %s", objetivo.isoformat(timespec="minutes"))
        while True:
            ahora = reloj()
            if ahora >= objetivo:
                break
            latido(cfg.salida)
            dormir(max(1, min(60, (objetivo - ahora).total_seconds())))
        ciclo(cfg, ejecutar, dormir, reloj, ejecutar_mfa_fn, con_mfa=(objetivo.hour, objetivo.minute) in mfa_horas)
        hechas += 1
        if max_corridas and hechas >= max_corridas:
            return hechas


def main(argv=None):
    ap = argparse.ArgumentParser(description="Programador diario de la conciliacion (+ MFA)")
    ap.add_argument("--ahora", action="store_true", help="Corre una vez (con reintentos) y termina")
    ap.add_argument("--forzar", action="store_true", help="Pasa --forzar a main.py")
    ap.add_argument("--solo-mfa", action="store_true", help="Con --ahora: corre solo la carga MFA")
    args = ap.parse_args(argv)
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), stream=sys.stderr,
                        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    cfg = ConfigProgramador.desde_entorno()
    if args.forzar:
        cfg.argumentos.append("--forzar")
    latido(cfg.salida)
    if args.ahora:
        if args.solo_mfa:
            return ciclo_mfa(cfg)
        return ciclo(cfg)
    bucle(cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())

