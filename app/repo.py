"""Todo el SQL del dashboard. Una consulta = un metodo, SIEMPRE contra vistas (nunca la tabla base) y con parametros `?`."""
from __future__ import annotations

import logging

from .db import Database, DbError

log = logging.getLogger("compliance.repo")

DETALLE_COLS = ("snapshot_date", "host", "tipo_equipo", "ad_ou", "asignado_a", "ad_so", "estado", "accion", "en_alcance",
                "protegido_epdr", "gestionado_parches", "cumple", "cumple_minimo", "motivo_incumplimiento", "severidad",
                "en_ad", "en_pmp", "en_epdr", "ad_vigente", "pmp_instalado", "ad_dias_sin_logon", "pmp_dias_sin_contacto",
                "epdr_dias_sin_ver")
KPI_COLS = ("snapshot_date", "equipos_en_alcance", "cumplen", "incumplen", "compliance_pct", "proteccion_pct", "parches_pct",
            "no_gobernados", "fuera_de_alcance", "total_inventario")
TIPO_COLS = ("snapshot_date", "tipo_equipo", "en_alcance", "cumplen", "incumplen", "compliance_pct")
OU_COLS = ("snapshot_date", "ou_raiz", "en_alcance", "cumplen", "incumplen", "compliance_pct")
MOTIVOS_COLS = ("snapshot_date", "motivo_incumplimiento", "severidad", "equipos", "pct_del_total")
DIF_COLS = ("snapshot_date", "total_hosts_unicos", "en_ad", "en_patch_manager", "en_epdr", "en_las_tres", "ad_sin_patch",
            "ad_sin_epdr", "patch_sin_ad", "epdr_sin_ad", "patch_sin_agente_real")
ESTADO_COLS = ("ultimo", "dias_historico", "filas_totales", "ultima_carga")
PARCHES_ESTADO_COLS = ("ultimo_snapshot", "dias_historico", "ultima_carga")
PARCHES_DETALLE_COLS = ("snapshot_date", "host", "resource_id", "tipo_equipo", "en_ad", "ad_vigente", "es_legacy", "legacy_motivo",
                        "sistema_operativo", "ultimo_escaneo", "dias_sin_escaneo", "escaneo_estado", "salud_pmp", "estado_parches",
                        "dias_atraso", "estado_parches_con_net", "dias_atraso_con_net", "kb_pendiente_mas_antiguo",
                        "fecha_pendiente_mas_antiguo", "pend_cuentan", "pend_net", "pend_terceros", "pend_otros", "pend_reinicio",
                        "errores_instalacion", "ultima_vez_parchado", "cargado_en", "en_indicador", "cumple", "cumple_con_net")
PARCHES_KPI_COLS = ("snapshot_date", "tipo_equipo", "en_indicador", "cumplen", "incumplen", "compliance_pct", "cumplen_con_net",
                    "compliance_pct_con_net", "atrasados", "muy_atrasados", "desconocidos", "legacy", "cargado_en")
PARCHES_PENDIENTES_COLS = ("snapshot_date", "host", "resource_id", "patch_id", "kb", "titulo", "fabricante", "tipo_actualizacion",
                           "gravedad", "boletin", "publicado", "dias_desde_publicacion", "cuenta_indicador",
                           "cuenta_indicador_con_net", "es_net", "es_acumulativo", "aprobado", "reinicio", "codigo_error", "cve",
                           "cargado_en")
PARCHES_LEGACY_COLS = ("snapshot_date", "host", "tipo_equipo", "sistema_operativo", "legacy_motivo", "ultimo_escaneo",
                       "dias_sin_escaneo", "dias_atraso", "dias_atraso_con_net", "pend_cuentan", "kb_pendiente_mas_antiguo",
                       "fecha_pendiente_mas_antiguo")
PARCHES_POR_KB_COLS = ("snapshot_date", "kb", "titulo", "gravedad", "equipos_afectados", "publicado")
EXCEPCION_COLS = ("id", "tipo_objeto", "clave", "tenant", "afecta", "clasificacion", "motivo", "vigente_desde", "vigente_hasta",
                  "permanente", "creado_por", "creado_en", "revocado_por", "revocado_en", "hasta_efectiva", "estado", "ultimo_cambio")

# Lo que lee app/excepciones_routes.py de las vistas de cada indicador (fase E0)
EXCEPCION_DET_COLS = ("excepcion_id", "excepcion_clasificacion")
EXCEPCION_KPI_COLS = ("excluidos_por_excepcion",)

#: vista -> columnas que la app necesita (lo usan /api/diagnostico, tools/verificar_bd.py y sql/07_verificar_contrato.sql)
CONTRATO: dict[str, tuple[str, ...]] = {
    "vw_estado_pipeline": ESTADO_COLS, "vw_compliance_detalle": DETALLE_COLS + EXCEPCION_DET_COLS,
    "vw_compliance_kpi": KPI_COLS + EXCEPCION_KPI_COLS,
    "vw_compliance_por_tipo": TIPO_COLS, "vw_compliance_por_ou": OU_COLS, "vw_compliance_motivos": MOTIVOS_COLS,
    "vw_diferencias_inventario": DIF_COLS,
    "vw_parches_estado": PARCHES_ESTADO_COLS, "vw_parches_detalle": PARCHES_DETALLE_COLS + EXCEPCION_DET_COLS,
    "vw_parches_kpi": PARCHES_KPI_COLS + EXCEPCION_KPI_COLS,
    "vw_parches_pendientes": PARCHES_PENDIENTES_COLS, "vw_parches_legacy": PARCHES_LEGACY_COLS,
    "vw_parches_por_kb": PARCHES_POR_KB_COLS, "vw_excepcion": EXCEPCION_COLS,
}


class Repo:
    def __init__(self, db: Database, schema: str = "dbo."):
        self.db, self.s = db, schema
        self._huella_rota = False

    def _v(self, name: str) -> str:
        return f"{self.s}{name}"

    def _por_fecha(self, vista: str, cols: tuple, fecha: str) -> list[dict]:
        return self.db.query(f"SELECT {', '.join(cols[1:])} FROM {self._v(vista)} WHERE snapshot_date = ?", (fecha,))

    def estado(self) -> dict | None:
        rows = self.db.query(f"SELECT {', '.join(ESTADO_COLS)} FROM {self._v('vw_estado_pipeline')}")
        return rows[0] if rows else None

    def kpi_serie(self) -> list[dict]:
        return self.db.query(f"SELECT {', '.join(KPI_COLS)} FROM {self._v('vw_compliance_kpi')} ORDER BY snapshot_date")

    def por_tipo(self, fecha: str) -> list[dict]:
        return self._por_fecha("vw_compliance_por_tipo", TIPO_COLS, fecha)

    def por_ou(self, fecha: str) -> list[dict]:
        return self._por_fecha("vw_compliance_por_ou", OU_COLS, fecha)

    def motivos(self, fecha: str) -> list[dict]:
        return self._por_fecha("vw_compliance_motivos", MOTIVOS_COLS, fecha)

    def diferencias(self, fecha: str) -> dict | None:
        rows = self.db.query(f"SELECT {', '.join(DIF_COLS)} FROM {self._v('vw_diferencias_inventario')} WHERE snapshot_date = ?", (fecha,))
        return rows[0] if rows else None

    def detalle(self, fecha: str) -> list[dict]:
        return self.db.query(f"SELECT {', '.join(DETALLE_COLS)} FROM {self._v('vw_compliance_detalle')} WHERE snapshot_date = ?", (fecha,))

    def ultimo_cumplimiento(self, fecha: str) -> list[dict]:
        return self.db.query("SELECT host, MAX(CASE WHEN cumple = 1 THEN snapshot_date END) AS ultimo_ok "
                             f"FROM {self._v('vw_compliance_detalle')} WHERE snapshot_date <= ? GROUP BY host", (fecha,))

    def reincidencia(self) -> list[dict]:
        return self.db.query("SELECT host, SUM(CASE WHEN cumple = 0 THEN 1 ELSE 0 END) AS dias_incumpliendo, COUNT(*) AS dias_en_historico, "
                             "MAX(CASE WHEN cumple = 1 THEN snapshot_date END) AS ultimo_dia_ok "
                             f"FROM {self._v('vw_compliance_detalle')} WHERE en_alcance = 1 GROUP BY host")

    def trayectoria(self, host: str) -> list[dict]:
        return self.db.query("SELECT snapshot_date, host, tipo_equipo, asignado_a, ad_ou, estado, cumple, en_alcance, protegido_epdr, "
                             "gestionado_parches, motivo_incumplimiento, pmp_dias_sin_contacto "
                             f"FROM {self._v('vw_compliance_detalle')} WHERE host = ? ORDER BY snapshot_date DESC", (host,))

    def huella_excepciones(self) -> str | None:
        """Cambia con cada alta, extension o revocacion: entra en la version de datos. None si vw_excepcion no esta desplegada."""
        try:
            r = self.db.query(f"SELECT COUNT(*) AS n, MAX(ultimo_cambio) AS u FROM {self._v('vw_excepcion')}")[0]
        except DbError as e:
            if not self._huella_rota:        # una vez por proceso y caida: la version se revisa cada VERSION_TTL segundos
                log.warning("Sin huella de vw_excepcion (%s): tras crear, extender o revocar una excepcion el KPI no se "
                            "refresca hasta la proxima carga. Aplica sql/10_excepciones.sql de E2 y verifica con 07.", e)
            self._huella_rota = True
            return None
        self._huella_rota = False
        return f"{r['n']}:{r['u']}"

    def huella_mfa(self) -> str | None:
        """Hora de la ultima carga MFA del ultimo dia: MFA carga aparte y se puede repetir por tenant. None sin 08_mfa.sql."""
        v = self._v("vw_mfa_detalle")
        try:
            u = self.db.query(f"SELECT MAX(cargado_en) AS u FROM {v} WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM {v})")[0]["u"]
        except DbError:
            return None                      # MFA sin desplegar es normal (demo viejo, 08 sin ejecutar); el diagnostico lo dice
        return str(u) if u is not None else None

    def probar_columna(self, vista: str, columna: str) -> str | None:
        """None si existe; el mensaje (ya sanitizado) si falla. Solo acepta nombres del CONTRATO."""
        from .mfa_routes import CONTRATO_MFA
        if columna not in {**CONTRATO, **CONTRATO_MFA}.get(vista, ()):
            raise ValueError("objeto fuera del contrato")
        try:
            self.db.query(f"SELECT {columna} FROM {self._v(vista)} WHERE 1 = 0")
            return None
        except Exception as exc:  # noqa: BLE001
            return str(exc)

    def antiguedad_vista(self) -> list[dict] | None:
        try:
            return self.db.query(f"SELECT host, dias_incumpliendo, rango_antiguedad FROM {self._v('vw_compliance_antiguedad')}")
        except Exception:  # noqa: BLE001
            return None
