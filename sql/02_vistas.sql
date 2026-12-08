/* =====================================================================
   02 - VISTAS PARA POWER BI Y ALERTAS
       sqlcmd -S catsrvdev01.elcatador.local -E -d AIOPS -i sql/02_vistas.sql

   Usa CREATE OR ALTER: es seguro re-ejecutarlo tras cada cambio.
   ===================================================================== */
SET NOCOUNT ON;
GO
USE AIOPS;
GO

/* VISTA 1 - Snapshot mas reciente. Tabla principal del dashboard. */
CREATE OR ALTER VIEW dbo.vw_cobertura_actual AS
SELECT *
FROM dbo.inventario_conciliado
WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM dbo.inventario_conciliado);
GO

/* VISTA 2 - KPI ejecutivo por dia. Meta: >= 98%. */
CREATE OR ALTER VIEW dbo.vw_kpi_cobertura AS
SELECT
    snapshot_date,
    COUNT(*)                                                        AS total_equipos,
    SUM(CASE WHEN en_ad = 1 AND ad_vigente = 1 THEN 1 ELSE 0 END)   AS base_activa_ad,
    SUM(CASE WHEN estado = 'COMPLETO' THEN 1 ELSE 0 END)            AS con_cobertura,
    CAST(100.0 * SUM(CASE WHEN estado = 'COMPLETO' THEN 1 ELSE 0 END)
         / NULLIF(SUM(CASE WHEN en_ad = 1 AND ad_vigente = 1 THEN 1 ELSE 0 END), 0)
         AS DECIMAL(5,2))                                           AS cobertura_pct,
    SUM(CASE WHEN critico = 1 THEN 1 ELSE 0 END)                    AS criticos,
    SUM(CASE WHEN estado = 'SIN_EPDR'          THEN 1 ELSE 0 END)   AS sin_epdr,
    SUM(CASE WHEN estado = 'SIN_PARCHES'       THEN 1 ELSE 0 END)   AS sin_parches,
    SUM(CASE WHEN estado = 'SIN_AMBOS_AGENTES' THEN 1 ELSE 0 END)   AS sin_ambos,
    SUM(CASE WHEN estado = 'AGENTE_FALLIDO'    THEN 1 ELSE 0 END)   AS agentes_fallidos,
    SUM(CASE WHEN estado = 'AGENTE_MUDO'       THEN 1 ELSE 0 END)   AS agentes_mudos,
    SUM(CASE WHEN estado = 'NO_GOBERNADO'      THEN 1 ELSE 0 END)   AS no_gobernados,
    SUM(CASE WHEN estado = 'FANTASMA_AD'       THEN 1 ELSE 0 END)   AS fantasmas_ad
FROM dbo.inventario_conciliado
GROUP BY snapshot_date;
GO

/* VISTA 3 - Cobertura por tipo de equipo.
   "Servidores 100%, laptops 91%" pesa mas que un numero global. */
CREATE OR ALTER VIEW dbo.vw_kpi_por_tipo AS
SELECT
    snapshot_date,
    ISNULL(tipo_equipo, 'Sin clasificar')                   AS tipo_equipo,
    COUNT(*)                                                AS total,
    SUM(CASE WHEN estado = 'COMPLETO' THEN 1 ELSE 0 END)    AS completos,
    SUM(CASE WHEN critico = 1 THEN 1 ELSE 0 END)            AS criticos,
    CAST(100.0 * SUM(CASE WHEN estado = 'COMPLETO' THEN 1 ELSE 0 END)
         / NULLIF(COUNT(*), 0) AS DECIMAL(5,2))             AS cobertura_pct
FROM dbo.inventario_conciliado
GROUP BY snapshot_date, ISNULL(tipo_equipo, 'Sin clasificar');
GO

/* VISTA 4 - Cobertura por OU raiz.
   Agrupa por el primer nivel: "Laptop Computers/Finanzas/X" -> "Laptop Computers" */
CREATE OR ALTER VIEW dbo.vw_kpi_por_ou AS
SELECT
    snapshot_date,
    CASE
        WHEN CHARINDEX('/', ISNULL(ad_ou, epdr_ou)) > 0
            THEN LEFT(ISNULL(ad_ou, epdr_ou),
                      CHARINDEX('/', ISNULL(ad_ou, epdr_ou)) - 1)
        ELSE ISNULL(NULLIF(ISNULL(ad_ou, epdr_ou), ''), 'Sin OU')
    END                                                     AS ou_raiz,
    COUNT(*)                                                AS total,
    SUM(CASE WHEN estado = 'COMPLETO' THEN 1 ELSE 0 END)    AS completos,
    SUM(CASE WHEN critico = 1 THEN 1 ELSE 0 END)            AS criticos,
    CAST(100.0 * SUM(CASE WHEN estado = 'COMPLETO' THEN 1 ELSE 0 END)
         / NULLIF(COUNT(*), 0) AS DECIMAL(5,2))             AS cobertura_pct
FROM dbo.inventario_conciliado
GROUP BY snapshot_date,
    CASE
        WHEN CHARINDEX('/', ISNULL(ad_ou, epdr_ou)) > 0
            THEN LEFT(ISNULL(ad_ou, epdr_ou),
                      CHARINDEX('/', ISNULL(ad_ou, epdr_ou)) - 1)
        ELSE ISNULL(NULLIF(ISNULL(ad_ou, epdr_ou), ''), 'Sin OU')
    END;
GO

/* VISTA 5 - DELTA DIARIO. Esto es lo unico que se manda por Teams/correo.
   Nadie lee 300 filas; si lee "3 equipos nuevos sin EPDR". */
CREATE OR ALTER VIEW dbo.vw_delta_diario AS
WITH u AS (
    SELECT
        MAX(snapshot_date) AS hoy,
        (SELECT MAX(snapshot_date) FROM dbo.inventario_conciliado
         WHERE snapshot_date < (SELECT MAX(snapshot_date)
                                FROM dbo.inventario_conciliado)) AS ayer
    FROM dbo.inventario_conciliado
),
h AS (SELECT i.* FROM dbo.inventario_conciliado i CROSS JOIN u
      WHERE i.snapshot_date = u.hoy),
a AS (SELECT i.* FROM dbo.inventario_conciliado i CROSS JOIN u
      WHERE i.snapshot_date = u.ayer)
SELECT
    COALESCE(h.host, a.host)        AS host,
    a.estado                        AS estado_ayer,
    h.estado                        AS estado_hoy,
    CASE
        WHEN a.host IS NULL          THEN 'NUEVO'
        WHEN h.host IS NULL          THEN 'DESAPARECIDO'
        WHEN h.estado = 'COMPLETO'   THEN 'REMEDIADO'
        WHEN h.critico = 1           THEN 'DEGRADADO'
        ELSE 'CAMBIO'
    END                             AS tipo_cambio,
    h.tipo_equipo, h.ad_ou, h.ad_descripcion, h.accion
FROM h
FULL OUTER JOIN a ON a.host = h.host
WHERE a.host IS NULL OR h.host IS NULL OR h.estado <> a.estado;
GO

/* VISTA 6 - Licencias EPDR recuperables. Conversacion con finanzas. */
CREATE OR ALTER VIEW dbo.vw_licencias_recuperables AS
SELECT
    host, tipo_equipo, epdr_device_id, epdr_dias_sin_ver, epdr_duplicados,
    en_ad, ad_vigente, ad_descripcion,
    CASE
        WHEN en_ad = 0              THEN 'No existe en AD'
        WHEN ad_vigente = 0         THEN 'Objeto AD inactivo o deshabilitado'
        WHEN epdr_duplicados > 1    THEN 'Registro duplicado tras reimagen'
        ELSE 'Sin comunicar mas de 60 dias'
    END                             AS motivo
FROM dbo.vw_cobertura_actual
WHERE en_epdr = 1
  AND (en_ad = 0 OR ad_vigente = 0 OR epdr_dias_sin_ver > 60 OR epdr_duplicados > 1);
GO

/* VISTA 7 - Despliegues de agente que nunca se completaron.
   installation_status distinto de 22. El hallazgo mas accionable. */
CREATE OR ALTER VIEW dbo.vw_agentes_no_instalados AS
SELECT
    host, tipo_equipo, ad_ou, ad_descripcion, pmp_resource_id,
    pmp_estado_instalacion, pmp_codigo_instalacion, pmp_estado_vivo,
    pmp_dias_sin_contacto, pmp_oficina, en_epdr
FROM dbo.vw_cobertura_actual
WHERE en_pmp = 1 AND ISNULL(pmp_instalado, 0) = 0;
GO

/* VISTA 8 - Higiene de AD. Excluye cuentas que legitimamente
   nunca hacen logon (AZUREADSSOACC, servidores DMZ). */
CREATE OR ALTER VIEW dbo.vw_higiene_ad AS
SELECT
    host, tipo_equipo, ad_ou, ad_so, ad_descripcion,
    ad_dias_sin_logon, ad_habilitado, en_pmp, en_epdr,
    CASE
        WHEN ad_habilitado = 0        THEN 'Deshabilitado: candidato a eliminar'
        WHEN ad_dias_sin_logon > 365  THEN 'Sin logon mas de un ano'
        ELSE 'Sin logon mas de 90 dias'
    END                               AS motivo
FROM dbo.vw_cobertura_actual
WHERE en_ad = 1
  AND (ad_habilitado = 0 OR ad_dias_sin_logon > 90)
  AND ISNULL(ad_nunca_logon, 0) = 0;
GO

PRINT 'Vistas creadas o actualizadas.';
GO

/* Vistas de la v1 (8080, apagada): ya no se crean; se borran si quedaron en AIOPS. */
DROP VIEW IF EXISTS dbo.vw_fechas_disponibles, dbo.vw_trayectoria_equipo, dbo.vw_compliance_semanal,
                    dbo.vw_compliance_mensual, dbo.vw_equipos_reincidentes;
GO

SELECT name AS vista, modify_date AS modificada
FROM sys.views WHERE name LIKE 'vw_%' ORDER BY name;
GO
