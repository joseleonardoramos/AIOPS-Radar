"""Contrato de la API (modelos de respuesta). FastAPI genera /openapi.json y /docs a partir de aqui."""
from __future__ import annotations

from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Salud(_M):
    ultimo_snapshot: Optional[str] = None
    fresco: bool
    mensaje: str
    dias_historico: int = 0
    filas_totales: int = 0
    modo_demo: bool = False
    servidor_sql: str = ""
    consultado: str = ""
    pipeline: Optional[dict] = None
    version_datos: str = ""          # cambia con cada carga (aunque sea del mismo dia) y con cada excepcion


class Kpi(_M):
    snapshot_date: str
    equipos_en_alcance: int
    cumplen: int
    incumplen: int
    compliance_pct: Optional[float] = None
    proteccion_pct: Optional[float] = None
    parches_pct: Optional[float] = None
    no_gobernados: int = 0
    fuera_de_alcance: int = 0
    total_inventario: int = 0
    delta_compliance: Optional[float] = None
    delta_proteccion: Optional[float] = None
    delta_parches: Optional[float] = None
    meta_pct: float
    brecha_a_meta: int
    con_epdr: int
    con_parches: int
    sin_epdr: int
    sin_parches: int


class _Corte(_M):
    en_alcance: int
    cumplen: int
    incumplen: int
    compliance_pct: Optional[float] = None


class CorteTipo(_Corte):
    tipo_equipo: Optional[str] = None


class CorteOu(_Corte):
    ou_raiz: Optional[str] = None


class Motivo(_M):
    motivo_incumplimiento: Optional[str] = None
    severidad: int
    equipos: int
    pct_del_total: Optional[float] = None


class Antiguedad(_M):
    rango_antiguedad: str
    equipos: int


class Equipo(_M):
    host: str
    tipo_equipo: Optional[str] = None
    asignado_a: Optional[str] = None
    ad_ou: Optional[str] = None
    estado: Optional[str] = None
    accion: Optional[str] = None
    cumple: bool = False
    protegido_epdr: bool = False
    gestionado_parches: bool = False
    motivo_incumplimiento: Optional[str] = None
    severidad: int = 9
    prioridad: str = "BAJO"
    dias_incumpliendo: Optional[int] = None
    rango_antiguedad: Optional[str] = None
    en_alcance: bool = False
    en_ad: bool = False
    en_pmp: bool = False
    en_epdr: bool = False


class Punto(_M):
    snapshot_date: Optional[str] = None
    periodo: str
    compliance_pct: Optional[float] = None
    compliance_min: Optional[float] = None
    compliance_max: Optional[float] = None
    proteccion_pct: Optional[float] = None
    parches_pct: Optional[float] = None
    equipos_en_alcance: Optional[int] = None
    cumplen: Optional[int] = None
    incumplen: Optional[int] = None
    dias: Optional[int] = None


class Fecha(_M):
    snapshot_date: str
    compliance_pct: Optional[float] = None
    es_ultimo: bool


class Reincidente(_M):
    host: str
    tipo_equipo: Optional[str] = None
    asignado_a: Optional[str] = None
    dias_incumpliendo: int
    dias_en_historico: int
    pct_cumplimiento: float
    ultimo_dia_ok: Optional[str] = None


class Cambio(_M):
    tipo_cambio: str
    host: str
    tipo_equipo: Optional[str] = None
    asignado_a: Optional[str] = None
    estado_inicio: Optional[str] = None
    estado_fin: Optional[str] = None


class ResumenCambios(_M):
    degradados: int
    remediados: int
    nuevos: int
    desaparecidos: int


class Comparacion(_M):
    fecha_inicio: str
    fecha_fin: str
    kpi_inicio: Optional[dict] = None
    kpi_fin: Optional[dict] = None
    variacion_compliance: Optional[float] = None
    resumen: ResumenCambios
    cambios: List[Cambio]


class DiaTrayectoria(_M):
    snapshot_date: str
    tipo_equipo: Optional[str] = None
    asignado_a: Optional[str] = None
    ad_ou: Optional[str] = None
    estado: Optional[str] = None
    cumple: bool
    protegido_epdr: bool
    gestionado_parches: bool
    motivo_incumplimiento: Optional[str] = None
    pmp_dias_sin_contacto: Optional[int] = None
    cambio_estado: bool


class Busqueda(_M):
    host: str
    asignado_a: Optional[str] = None
    ad_ou: Optional[str] = None


class ResumenInventario(_M):
    snapshot_date: Optional[str] = None
    total_hosts_unicos: int
    en_ad: int
    en_patch_manager: int
    en_epdr: int
    en_las_tres: int
    ad_sin_patch: int
    ad_sin_epdr: int
    patch_sin_ad: int
    epdr_sin_ad: int
    patch_sin_agente_real: int
    fuera_de_gobierno: int


class Combinacion(_M):
    combinacion: str
    equipos: int


class Diferencias(_M):
    resumen: ResumenInventario
    combinaciones: List[Combinacion]


class NoGobernado(_M):
    host: str
    tipo_equipo: Optional[str] = None
    en_pmp: int
    en_epdr: int
    epdr_dias_sin_ver: Optional[int] = None
    pmp_dias_sin_contacto: Optional[int] = None
    riesgo: str


class Higiene(_M):
    host: str
    tipo_equipo: Optional[str] = None
    ad_ou: Optional[str] = None
    ad_so: Optional[str] = None
    ad_descripcion: Optional[str] = None
    ad_dias_sin_logon: Optional[int] = None
    en_pmp: int
    en_epdr: int
    motivo: str


class Check(_M):
    nombre: str
    esperado: Any
    obtenido: Any
    ok: bool


class Consistencia(_M):
    fecha: str
    ok: bool
    checks: List[Check]
    alertas: List[str]


class Overview(_M):
    fecha: str
    es_ultimo: bool
    kpi: Kpi
    por_tipo: List[CorteTipo]
    por_ou: List[CorteOu]
    motivos: List[Motivo]
    antiguedad: List[Antiguedad]
    alertas: List[str]
