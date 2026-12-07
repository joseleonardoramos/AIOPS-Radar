"""
Motor de conciliacion: cruza las tres fuentes por hostname normalizado
y calcula la cobertura real de controles de cada equipo.

Aqui vive TODA la logica de negocio. El reporte, el dashboard y la
remediacion automatica usan exactamente el mismo criterio.

DOS REGLAS QUE HACEN CREIBLE EL REPORTE
---------------------------------------
1. AGENTE_FALLIDO
   SoM lista equipos donde el agente nunca quedo instalado
   (installation_status 21/23/24/29). Presencia != cobertura.

2. AGENTE_MUDO
   Un equipo puede estar en las tres consolas y NO estar protegido.
   Caso real: WORKSTATION05 reporto por ultima vez el 2026-02-03
   (~224 dias) con agente 1.24.02 mientras el resto va en 1.25.13.

FILTRO DE ALCANCE POR OU
------------------------
OU_INCLUIDAS actua como lista blanca. Se evalua ANTES de cualquier otra
comprobacion, asi que tambien filtra equipos que solo existen en EPDR o
Patch Manager (usando la OU que reporta EPDR).

La coincidencia es exacta o seguida de '/': 'SERVERS' incluye
'Servers/Preproduccion' pero NO 'Servers Unix' ni 'Servers Deshabilitados'.

FALSOS POSITIVOS FILTRADOS (verificados en produccion)
------------------------------------------------------
  AZUREADSSOACC  -> cuenta de Azure AD Seamless SSO, nunca hace logon
  CATSRVWEB01, CATSRVDMZ01, CATSRVDMZ02 -> servidores DMZ que no
      autentican contra el dominio interno
"""
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from normalizar import ou_coincide


def fecha_snapshot(umbrales=None):
    """
    Fecha del snapshot en hora LOCAL. Antes era la fecha UTC: una corrida manual despues de las
    8 pm en Santo Domingo quedaba guardada como 'manana' y el semaforo de frescura se confundia.
    """
    nombre = (getattr(umbrales, "zona_horaria", "") or os.getenv("TZ") or "America/Santo_Domingo")
    try:
        return datetime.now(ZoneInfo(nombre)).date().isoformat()
    except Exception:  # zona invalida o sin tzdata: cae a UTC, como antes
        return datetime.now(timezone.utc).date().isoformat()

ESTADOS = {
    "COMPLETO": "Presente y comunicando en AD, Patch Manager y EPDR",
    "SIN_EPDR": "En AD y Patch Manager, sin proteccion EPDR",
    "SIN_PARCHES": "En AD y EPDR, sin agente de parches operativo",
    "SIN_AMBOS_AGENTES": "En AD, sin ningun agente",
    "AGENTE_FALLIDO": "Agente de parches pendiente, desinstalado o con fallo",
    "AGENTE_MUDO": "Agente instalado pero sin comunicar: no cuenta como cobertura",
    "NO_GOBERNADO": "Con agente(s) pero no existe en AD",
    "FANTASMA_AD": "Solo en AD, deshabilitado o sin logon prolongado",
}

CRITICOS = {"SIN_EPDR", "SIN_PARCHES", "SIN_AMBOS_AGENTES",
            "AGENTE_FALLIDO", "AGENTE_MUDO", "NO_GOBERNADO"}

ACCIONES = {
    "COMPLETO": "Sin accion",
    "SIN_EPDR": "CRITICO - Desplegar agente EPDR",
    "SIN_PARCHES": "CRITICO - Desplegar agente Patch Manager",
    "SIN_AMBOS_AGENTES": "CRITICO - Equipo sin ningun control",
    "AGENTE_FALLIDO": "CRITICO - Reintentar despliegue del agente",
    "AGENTE_MUDO": "Revisar agente: instalado pero sin comunicar",
    "NO_GOBERNADO": "Investigar: equipo fuera del dominio",
    "FANTASMA_AD": "Limpieza de AD",
}


def _indexar(lista):
    return {r["host"]: r for r in lista if r.get("host")}


def conciliar(equipos_ad, equipos_pmp, equipos_epdr, umbrales, fecha=None):
    ad = _indexar(equipos_ad)
    pmp = _indexar(equipos_pmp)
    epdr = _indexar(equipos_epdr)

    fecha = fecha or fecha_snapshot(umbrales)
    todos = sorted(set(ad) | set(pmp) | set(epdr))
    filas = []
    descartados = {"fuera_de_ou": 0, "ou_excluida": 0, "deshabilitado": 0}
    desc_excl = [x.upper() for x in (getattr(umbrales, "descripcion_excluidas", None) or [])]
    if desc_excl:
        descartados["por_descripcion"] = 0

    for host in todos:
        a, p, e = ad.get(host), pmp.get(host), epdr.get(host)

        # ---------- Filtros de alcance (solo objetos de AD) ----------
        # Un equipo con agente y sin AD nunca se descarta: es NO_GOBERNADO, en_ad=0, fuera del KPI
        # y visible en "Fuera de gobierno" (CLAUDE.md §10 P0-1). Antes se filtraba por la OU de EPDR y se perdia.
        if a:
            ou_txt = a.get("ou") or ""
            dn_txt = (a.get("distinguished_name") or "").upper()

            # LISTA BLANCA: si esta definida, solo pasan las OUs indicadas.
            if umbrales.ou_incluidas and not ou_coincide(ou_txt, umbrales.ou_incluidas):
                descartados["fuera_de_ou"] += 1
                continue

            # LISTA NEGRA: se evalua despues, por si una sub-OU de la lista
            # blanca debe excluirse igualmente.
            ou_upper = ou_txt.upper()
            if any(x in dn_txt or x in ou_upper for x in umbrales.ou_excluidas):
                descartados["ou_excluida"] += 1
                continue

            if umbrales.excluir_deshabilitados and not a.get("habilitado"):
                descartados["deshabilitado"] += 1
                continue
            if umbrales.excluir_servidores and a.get("tipo_equipo") == "Servidor":
                continue
            # Objetos que no son equipos (p. ej. nombre virtual de un cluster): no pueden tener agente.
            if desc_excl and any(x in str(a.get("descripcion") or "").upper() for x in desc_excl):
                descartados["por_descripcion"] += 1
                continue

        dias_p = p.get("dias_sin_contacto") if p else None
        dias_e = e.get("dias_sin_ver") if e else None

        # ---------- Patch Manager: presencia != agente instalado ----------
        pmp_instalado = bool(p) and bool(p.get("agente_instalado"))
        pmp_mudo = pmp_instalado and dias_p is not None and dias_p > umbrales.dias_agente_mudo
        pmp_efectivo = pmp_instalado and not pmp_mudo

        # ---------- EPDR: presencia + recencia ----------
        epdr_mudo = bool(e) and dias_e is not None and dias_e > umbrales.dias_agente_mudo
        epdr_efectivo = bool(e) and not epdr_mudo

        # ---------- Vigencia en AD ----------
        ad_vigente = False
        if a:
            dias_logon = a.get("dias_sin_logon")
            sin_logon_ok = a.get("sin_logon_esperado")   # DMZ, cuentas de servicio
            ad_vigente = bool(a.get("habilitado")) and (
                sin_logon_ok or dias_logon is None
                or dias_logon <= umbrales.dias_inactivo_ad)

        estado = _estado(a, ad_vigente, p, e, pmp_instalado, pmp_efectivo,
                         pmp_mudo, epdr_efectivo, epdr_mudo)

        tipo = ((a or {}).get("tipo_equipo") or (p or {}).get("tipo_equipo")
                or (e or {}).get("tipo_equipo") or "Sin clasificar")

        filas.append({
            "snapshot_date": fecha,
            "host": host,
            "estado": estado,
            "accion": ACCIONES.get(estado, "Revisar"),
            "critico": estado in CRITICOS,
            "tipo_equipo": tipo,
            "es_virtual": bool((a or {}).get("es_virtual")),
            "en_ad": bool(a), "en_pmp": bool(p), "en_epdr": bool(e),
            "ad_vigente": ad_vigente,
            "pmp_instalado": pmp_instalado,
            "pmp_efectivo": pmp_efectivo,
            "epdr_efectivo": epdr_efectivo,
            # --- Contexto AD ---
            "ad_habilitado": (a or {}).get("habilitado"),
            "ad_dias_sin_logon": (a or {}).get("dias_sin_logon"),
            "ad_nunca_logon": (a or {}).get("nunca_logon"),
            "ad_ou": (a or {}).get("ou"),
            "ad_so": (a or {}).get("sistema_operativo"),
            "ad_descripcion": (a or {}).get("descripcion"),   # usuario asignado
            "ad_object_guid": (a or {}).get("object_guid"),
            # --- Contexto Patch Manager ---
            "pmp_resource_id": (p or {}).get("resource_id"),
            "pmp_estado_instalacion": (p or {}).get("estado_instalacion"),
            "pmp_codigo_instalacion": (p or {}).get("codigo_instalacion"),
            "pmp_estado_vivo": (p or {}).get("estado_vivo"),
            "pmp_dias_sin_contacto": dias_p,
            "pmp_version_agente": (p or {}).get("version_agente"),
            "pmp_oficina": (p or {}).get("oficina"),
            # --- Contexto EPDR ---
            "epdr_device_id": (e or {}).get("device_id"),
            "epdr_dias_sin_ver": dias_e,
            "epdr_version_agente": (e or {}).get("version_agente"),
            "epdr_sitio": (e or {}).get("sitio"),
            "epdr_ou": (e or {}).get("ou_epdr"),
            "epdr_en_dominio": (e or {}).get("en_dominio"),
            "epdr_codigo_licencia": (e or {}).get("codigo_licencia"),
            "epdr_duplicados": (e or {}).get("duplicados_epdr"),
            # --- Auditoria (no se usa para el join) ---
            "serial": (p or {}).get("serial"),
            "ip": (p or {}).get("ip") or (e or {}).get("ip"),
        })

    return filas, descartados


def _estado(a, ad_vigente, p, e, pmp_instalado, pmp_efectivo,
            pmp_mudo, epdr_efectivo, epdr_mudo):
    if not a:
        return "NO_GOBERNADO"
    if not ad_vigente and not p and not e:
        return "FANTASMA_AD"
    if not p and not e:
        return "SIN_AMBOS_AGENTES"
    if p and not pmp_instalado:
        return "AGENTE_FALLIDO"
    if pmp_efectivo and epdr_efectivo:
        return "COMPLETO"
    if (pmp_mudo or epdr_mudo) and pmp_instalado and bool(e):
        return "AGENTE_MUDO"
    if not e:
        return "SIN_EPDR"
    if not p:
        return "SIN_PARCHES"
    return "AGENTE_MUDO"


def resumir(filas, descartados=None):
    """KPI ejecutivo + desglose por tipo de equipo y por OU."""
    conteo, por_tipo, por_ou = {}, {}, {}

    for f in filas:
        conteo[f["estado"]] = conteo.get(f["estado"], 0) + 1

        t = f["tipo_equipo"]
        por_tipo.setdefault(t, {"total": 0, "completos": 0, "criticos": 0})
        por_tipo[t]["total"] += 1
        if f["estado"] == "COMPLETO":
            por_tipo[t]["completos"] += 1
        if f["critico"]:
            por_tipo[t]["criticos"] += 1

        # Primer nivel de la OU: "Laptop Computers/Finanzas/X" -> "Laptop Computers"
        raiz = (f.get("ad_ou") or f.get("epdr_ou") or "Sin OU").split("/")[0]
        por_ou.setdefault(raiz, {"total": 0, "completos": 0, "criticos": 0})
        por_ou[raiz]["total"] += 1
        if f["estado"] == "COMPLETO":
            por_ou[raiz]["completos"] += 1
        if f["critico"]:
            por_ou[raiz]["criticos"] += 1

    for grupo in (por_tipo, por_ou):
        for _, d in grupo.items():
            d["cobertura_pct"] = (round(d["completos"] / d["total"] * 100, 1)
                                  if d["total"] else 0.0)

    base = [f for f in filas if f["en_ad"] and f["ad_vigente"]]
    completos = [f for f in base if f["estado"] == "COMPLETO"]
    cobertura = round(len(completos) / len(base) * 100, 2) if base else 0.0

    resumen = {
        "snapshot_date": filas[0]["snapshot_date"] if filas else None,
        "total_equipos": len(filas),
        "base_activa_ad": len(base),
        "cobertura_completa_pct": cobertura,
        "criticos": sum(1 for f in filas if f["critico"]),
        "por_estado": dict(sorted(conteo.items(), key=lambda x: -x[1])),
        "por_tipo": por_tipo,
        "por_ou": dict(sorted(por_ou.items(), key=lambda x: -x[1]["total"])),
    }
    if descartados:
        resumen["descartados_por_filtro"] = descartados
    return resumen
