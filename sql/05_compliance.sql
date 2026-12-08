/* =====================================================================
   05 - CAPA DE COMPLIANCE
   Servidor: CATSRVDEV01 (elcatador.local)

       sqlcmd -S catsrvdev01.elcatador.local -E -d AIOPS -i sql/05_compliance.sql

   REGLA DE NEGOCIO
   ----------------
   "Cada equipo que esta en el AD debe estar protegido si esta vigente."

   Denominador  = equipos VIGENTES en AD  (habilitados y con logon reciente)
   Numerador    = equipos PROTEGIDOS      (EPDR + parches, ambos comunicando)

   Los equipos NO vigentes (deshabilitados, fantasmas) quedan FUERA del
   calculo: no son un incumplimiento, son higiene de AD. Mezclarlos
   hunde el indicador y esconde el problema real.

   Los equipos que NO estan en AD tampoco entran al denominador, pero se
   reportan aparte como riesgo de gobierno (vw_compliance_no_gobernados).
   ===================================================================== */

SET NOCOUNT ON;
GO
USE AIOPS;
GO

/* ---------------------------------------------------------------------
   VISTA BASE - Clasificacion de compliance por equipo.
   Todas las demas vistas se construyen sobre esta.

   Dos niveles de exigencia:
     compliance_estricto : EPDR + parches operativos (lo que pediste)
     compliance_minimo   : al menos EPDR (proteccion contra amenazas)

   El minimo sirve para no mostrar 0% el primer dia y para priorizar:
   un equipo sin EPDR es mas urgente que uno sin parches.
   --------------------------------------------------------------------- */
CREATE OR ALTER VIEW dbo.vw_compliance_detalle AS
SELECT
    i.snapshot_date,
    i.host,
    i.tipo_equipo,
    i.ad_ou,
    i.ad_descripcion                                AS asignado_a,
    i.ad_so,
    i.estado,
    i.accion,

    /* Alcance: solo los vigentes en AD entran al indicador, salvo excepcion vigente en esa fecha (10_excepciones.sql) */
    CAST(CASE WHEN i.en_ad = 1 AND i.ad_vigente = 1 AND x.id IS NULL
              THEN 1 ELSE 0 END AS BIT)             AS en_alcance,

    /* Cobertura efectiva por control */
    CAST(ISNULL(i.epdr_efectivo, 0) AS BIT)         AS protegido_epdr,
    CAST(ISNULL(i.pmp_efectivo, 0) AS BIT)          AS gestionado_parches,

    /* Compliance estricto: ambos controles operativos */
    CAST(CASE WHEN i.en_ad = 1 AND i.ad_vigente = 1 AND x.id IS NULL
                   AND ISNULL(i.epdr_efectivo, 0) = 1
                   AND ISNULL(i.pmp_efectivo, 0) = 1
              THEN 1 ELSE 0 END AS BIT)             AS cumple,

    /* Compliance minimo: al menos proteccion EPDR */
    CAST(CASE WHEN i.en_ad = 1 AND i.ad_vigente = 1 AND x.id IS NULL
                   AND ISNULL(i.epdr_efectivo, 0) = 1
              THEN 1 ELSE 0 END AS BIT)             AS cumple_minimo,

    /* Motivo del incumplimiento, para agrupar en el dashboard */
    CASE
        WHEN x.id IS NOT NULL                         THEN 'Excluido por excepcion (' + x.clasificacion + ')'
        WHEN i.en_ad = 0                              THEN 'Fuera del dominio'
        WHEN i.ad_vigente = 0                         THEN 'Fuera de alcance (AD no vigente)'
        WHEN ISNULL(i.epdr_efectivo,0)=0
             AND ISNULL(i.pmp_efectivo,0)=0           THEN 'Sin ningun control'
        WHEN ISNULL(i.epdr_efectivo,0)=0
             AND i.en_epdr = 0                        THEN 'Sin agente EPDR'
        WHEN ISNULL(i.epdr_efectivo,0)=0              THEN 'EPDR sin comunicar'
        WHEN ISNULL(i.pmp_efectivo,0)=0
             AND i.en_pmp = 0                         THEN 'Sin agente de parches'
        WHEN ISNULL(i.pmp_efectivo,0)=0
             AND ISNULL(i.pmp_instalado,0)=0          THEN 'Despliegue de agente fallido'
        WHEN ISNULL(i.pmp_efectivo,0)=0               THEN 'Parches sin comunicar'
        ELSE 'Cumple'
    END                                             AS motivo_incumplimiento,

    /* Severidad para ordenar la cola de trabajo */
    CASE
        WHEN x.id IS NOT NULL                         THEN 9   -- excluido por excepcion
        WHEN i.en_ad = 1 AND i.ad_vigente = 1
             AND ISNULL(i.epdr_efectivo,0)=0
             AND ISNULL(i.pmp_efectivo,0)=0           THEN 1   -- critico
        WHEN i.en_ad = 1 AND i.ad_vigente = 1
             AND ISNULL(i.epdr_efectivo,0)=0          THEN 2   -- alto: sin proteccion
        WHEN i.en_ad = 0                              THEN 3   -- alto: sin gobierno
        WHEN i.en_ad = 1 AND i.ad_vigente = 1
             AND ISNULL(i.pmp_efectivo,0)=0           THEN 4   -- medio: sin parches
        ELSE 9
    END                                             AS severidad,

    i.en_ad, i.en_pmp, i.en_epdr, i.ad_vigente,
    i.pmp_instalado, i.ad_dias_sin_logon,
    i.pmp_dias_sin_contacto, i.epdr_dias_sin_ver,
    i.pmp_estado_instalacion, i.epdr_version_agente, i.pmp_version_agente,
    x.id                                            AS excepcion_id,
    x.clasificacion                                 AS excepcion_clasificacion
FROM dbo.inventario_conciliado i
OUTER APPLY (SELECT TOP (1) e.id, e.clasificacion
             FROM dbo.vw_excepcion e
             WHERE e.tipo_objeto = 'EQUIPO' AND e.afecta = 'compliance' AND e.clave = i.host
               AND i.snapshot_date BETWEEN e.vigente_desde AND COALESCE(e.hasta_efectiva, '9999-12-31')
             ORDER BY e.id DESC) x;
GO

/* ---------------------------------------------------------------------
   KPI 1 - Tasa de compliance por dia.
   Esta es la linea que va al tablero de direccion.
   --------------------------------------------------------------------- */
CREATE OR ALTER VIEW dbo.vw_compliance_kpi AS
SELECT
    snapshot_date,
    SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END)     AS equipos_en_alcance,
    SUM(CASE WHEN cumple = 1 THEN 1 ELSE 0 END)         AS cumplen,
    SUM(CASE WHEN en_alcance = 1 AND cumple = 0
             THEN 1 ELSE 0 END)                         AS incumplen,

    CAST(100.0 * SUM(CASE WHEN cumple = 1 THEN 1 ELSE 0 END)
         / NULLIF(SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END), 0)
         AS DECIMAL(5,2))                               AS compliance_pct,

    CAST(100.0 * SUM(CASE WHEN cumple_minimo = 1 THEN 1 ELSE 0 END)
         / NULLIF(SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END), 0)
         AS DECIMAL(5,2))                               AS proteccion_pct,

    CAST(100.0 * SUM(CASE WHEN en_alcance = 1 AND gestionado_parches = 1
                          THEN 1 ELSE 0 END)
         / NULLIF(SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END), 0)
         AS DECIMAL(5,2))                               AS parches_pct,

    /* Contexto fuera del indicador */
    SUM(CASE WHEN en_ad = 0 THEN 1 ELSE 0 END)          AS no_gobernados,
    SUM(CASE WHEN en_ad = 1 AND ad_vigente = 0
             THEN 1 ELSE 0 END)                         AS fuera_de_alcance,
    COUNT(*)                                            AS total_inventario,
    /* Vigentes en AD sacados por una excepcion: la exclusion nunca es silenciosa */
    SUM(CASE WHEN excepcion_id IS NOT NULL AND en_ad = 1 AND ad_vigente = 1
             THEN 1 ELSE 0 END)                         AS excluidos_por_excepcion
FROM dbo.vw_compliance_detalle
GROUP BY snapshot_date;
GO

/* ---------------------------------------------------------------------
   KPI 2 - Compliance por tipo de equipo.
   "Servidores 100%, laptops 79%" acciona mejor que un promedio.
   --------------------------------------------------------------------- */
CREATE OR ALTER VIEW dbo.vw_compliance_por_tipo AS
SELECT
    snapshot_date,
    ISNULL(tipo_equipo, 'Sin clasificar')               AS tipo_equipo,
    SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END)     AS en_alcance,
    SUM(CASE WHEN cumple = 1 THEN 1 ELSE 0 END)         AS cumplen,
    SUM(CASE WHEN en_alcance = 1 AND cumple = 0
             THEN 1 ELSE 0 END)                         AS incumplen,
    CAST(100.0 * SUM(CASE WHEN cumple = 1 THEN 1 ELSE 0 END)
         / NULLIF(SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END), 0)
         AS DECIMAL(5,2))                               AS compliance_pct
FROM dbo.vw_compliance_detalle
GROUP BY snapshot_date, ISNULL(tipo_equipo, 'Sin clasificar');
GO

/* ---------------------------------------------------------------------
   KPI 3 - Compliance por OU raiz.
   Permite asignar responsabilidad por area.
   --------------------------------------------------------------------- */
CREATE OR ALTER VIEW dbo.vw_compliance_por_ou AS
SELECT
    snapshot_date,
    CASE WHEN CHARINDEX('/', ISNULL(ad_ou,'')) > 0
         THEN LEFT(ad_ou, CHARINDEX('/', ad_ou) - 1)
         ELSE ISNULL(NULLIF(ad_ou, ''), 'Sin OU') END   AS ou_raiz,
    SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END)     AS en_alcance,
    SUM(CASE WHEN cumple = 1 THEN 1 ELSE 0 END)         AS cumplen,
    SUM(CASE WHEN en_alcance = 1 AND cumple = 0
             THEN 1 ELSE 0 END)                         AS incumplen,
    CAST(100.0 * SUM(CASE WHEN cumple = 1 THEN 1 ELSE 0 END)
         / NULLIF(SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END), 0)
         AS DECIMAL(5,2))                               AS compliance_pct
FROM dbo.vw_compliance_detalle
GROUP BY snapshot_date,
    CASE WHEN CHARINDEX('/', ISNULL(ad_ou,'')) > 0
         THEN LEFT(ad_ou, CHARINDEX('/', ad_ou) - 1)
         ELSE ISNULL(NULLIF(ad_ou, ''), 'Sin OU') END;
GO

/* ---------------------------------------------------------------------
   KPI 4 - Motivos de incumplimiento (Pareto).
   Responde "donde invierto el esfuerzo para subir el indicador".
   --------------------------------------------------------------------- */
CREATE OR ALTER VIEW dbo.vw_compliance_motivos AS
SELECT
    snapshot_date,
    motivo_incumplimiento,
    MIN(severidad)                                      AS severidad,
    COUNT(*)                                            AS equipos,
    CAST(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY snapshot_date)
         AS DECIMAL(5,1))                               AS pct_del_total
FROM dbo.vw_compliance_detalle
WHERE en_alcance = 1 AND cumple = 0
GROUP BY snapshot_date, motivo_incumplimiento;
GO

/* ---------------------------------------------------------------------
   KPI 5 - ANTIGUEDAD DEL INCUMPLIMIENTO.
   Cuantos dias consecutivos lleva cada equipo sin cumplir.

   Esta es la vista que convierte el dashboard en una herramienta de
   gestion: un equipo que lleva 45 dias incumpliendo no es lo mismo que
   uno que fallo ayer, aunque en la foto de hoy se vean iguales.
   --------------------------------------------------------------------- */
CREATE OR ALTER VIEW dbo.vw_compliance_antiguedad AS
WITH ultimo_cumplimiento AS (
    SELECT
        host,
        MAX(CASE WHEN cumple = 1 THEN snapshot_date END) AS ultimo_dia_cumplio,
        MAX(snapshot_date)                               AS ultimo_snapshot
    FROM dbo.vw_compliance_detalle
    GROUP BY host
)
SELECT
    d.host,
    d.tipo_equipo,
    d.ad_ou,
    d.asignado_a,
    d.motivo_incumplimiento,
    d.severidad,
    d.accion,
    u.ultimo_dia_cumplio,
    CASE
        WHEN u.ultimo_dia_cumplio IS NULL THEN
            DATEDIFF(DAY, (SELECT MIN(snapshot_date)
                           FROM dbo.inventario_conciliado), d.snapshot_date)
        ELSE DATEDIFF(DAY, u.ultimo_dia_cumplio, d.snapshot_date)
    END                                                 AS dias_incumpliendo,
    CASE
        WHEN u.ultimo_dia_cumplio IS NULL               THEN 'Nunca ha cumplido'
        WHEN DATEDIFF(DAY, u.ultimo_dia_cumplio, d.snapshot_date) > 30
                                                        THEN 'Mas de 30 dias'
        WHEN DATEDIFF(DAY, u.ultimo_dia_cumplio, d.snapshot_date) > 7
                                                        THEN '8 a 30 dias'
        ELSE 'Menos de 7 dias'
    END                                                 AS rango_antiguedad
FROM dbo.vw_compliance_detalle d
JOIN ultimo_cumplimiento u ON u.host = d.host
WHERE d.snapshot_date = (SELECT MAX(snapshot_date) FROM dbo.inventario_conciliado)
  AND d.en_alcance = 1
  AND d.cumple = 0;
GO

/* ---------------------------------------------------------------------
   VISTA 6 - Cola de trabajo priorizada.
   Lo que el equipo de soporte abre cada manana. Una vista no garantiza orden: al consultarla,
   ORDER BY severidad, dias_incumpliendo DESC, host.
   --------------------------------------------------------------------- */
CREATE OR ALTER VIEW dbo.vw_compliance_cola_trabajo AS
SELECT
    a.severidad,
    CASE a.severidad
        WHEN 1 THEN 'CRITICO'
        WHEN 2 THEN 'ALTO'
        WHEN 3 THEN 'ALTO'
        WHEN 4 THEN 'MEDIO'
        ELSE 'BAJO'
    END                                                 AS prioridad,
    a.host, a.tipo_equipo, a.asignado_a, a.ad_ou,
    a.motivo_incumplimiento, a.accion,
    a.dias_incumpliendo, a.rango_antiguedad
FROM dbo.vw_compliance_antiguedad a;
GO

/* ---------------------------------------------------------------------
   VISTA 7 - Equipos fuera de gobierno.
   Tienen agentes pero no existen en AD. No entran al indicador,
   pero son riesgo: nadie sabe quien los administra.
   --------------------------------------------------------------------- */
CREATE OR ALTER VIEW dbo.vw_compliance_no_gobernados AS
SELECT
    host, tipo_equipo, en_pmp, en_epdr,
    epdr_dias_sin_ver, pmp_dias_sin_contacto,
    'Existe con agente(s) pero no esta en Active Directory'  AS riesgo
FROM dbo.vw_compliance_detalle
WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM dbo.inventario_conciliado)
  AND en_ad = 0;
GO

/* ---------------------------------------------------------------------
   VISTA 8 - Brecha entre fuentes (diferencias de inventario).
   Responde: "que conoce cada consola que las otras no".
   --------------------------------------------------------------------- */
CREATE OR ALTER VIEW dbo.vw_diferencias_inventario AS
SELECT
    snapshot_date,
    COUNT(*)                                                        AS total_hosts_unicos,
    SUM(CASE WHEN en_ad = 1 THEN 1 ELSE 0 END)                      AS en_ad,
    SUM(CASE WHEN en_pmp = 1 THEN 1 ELSE 0 END)                     AS en_patch_manager,
    SUM(CASE WHEN en_epdr = 1 THEN 1 ELSE 0 END)                    AS en_epdr,
    SUM(CASE WHEN en_ad=1 AND en_pmp=1 AND en_epdr=1
             THEN 1 ELSE 0 END)                                     AS en_las_tres,
    SUM(CASE WHEN en_ad=1 AND en_pmp=0 THEN 1 ELSE 0 END)           AS ad_sin_patch,
    SUM(CASE WHEN en_ad=1 AND en_epdr=0 THEN 1 ELSE 0 END)          AS ad_sin_epdr,
    SUM(CASE WHEN en_ad=0 AND en_pmp=1 THEN 1 ELSE 0 END)           AS patch_sin_ad,
    SUM(CASE WHEN en_ad=0 AND en_epdr=1 THEN 1 ELSE 0 END)          AS epdr_sin_ad,
    SUM(CASE WHEN en_pmp=1 AND ISNULL(pmp_instalado,0)=0
             THEN 1 ELSE 0 END)                                     AS patch_sin_agente_real
FROM dbo.vw_compliance_detalle
GROUP BY snapshot_date;
GO

/* ---------------------------------------------------------------------
   VISTA 9 - Matriz de diferencias por equipo.
   Alimenta el diagrama de Venn / tabla de brechas del dashboard.
   --------------------------------------------------------------------- */
CREATE OR ALTER VIEW dbo.vw_diferencias_detalle AS
SELECT
    host, tipo_equipo, ad_ou, asignado_a,
    en_ad, en_pmp, en_epdr, ad_vigente,
    CASE
        WHEN en_ad=1 AND en_pmp=1 AND en_epdr=1 THEN 'AD + Patch + EPDR'
        WHEN en_ad=1 AND en_pmp=1               THEN 'AD + Patch (falta EPDR)'
        WHEN en_ad=1 AND en_epdr=1              THEN 'AD + EPDR (falta Patch)'
        WHEN en_ad=1                            THEN 'Solo AD'
        WHEN en_pmp=1 AND en_epdr=1             THEN 'Patch + EPDR (falta AD)'
        WHEN en_pmp=1                           THEN 'Solo Patch Manager'
        WHEN en_epdr=1                          THEN 'Solo EPDR'
        ELSE 'Sin fuente'
    END                                         AS combinacion,
    motivo_incumplimiento, accion
FROM dbo.vw_compliance_detalle
WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM dbo.inventario_conciliado);
GO

/* ---------------------------------------------------------------------
   Permisos de lectura para Power BI
   --------------------------------------------------------------------- */
IF EXISTS (SELECT 1 FROM sys.database_principals WHERE name = 'svc_aiops_lectura')
BEGIN
    GRANT SELECT ON dbo.vw_compliance_detalle       TO svc_aiops_lectura;
    GRANT SELECT ON dbo.vw_compliance_kpi           TO svc_aiops_lectura;
    GRANT SELECT ON dbo.vw_compliance_por_tipo      TO svc_aiops_lectura;
    GRANT SELECT ON dbo.vw_compliance_por_ou        TO svc_aiops_lectura;
    GRANT SELECT ON dbo.vw_compliance_motivos       TO svc_aiops_lectura;
    GRANT SELECT ON dbo.vw_compliance_antiguedad    TO svc_aiops_lectura;
    GRANT SELECT ON dbo.vw_compliance_cola_trabajo  TO svc_aiops_lectura;
    GRANT SELECT ON dbo.vw_compliance_no_gobernados TO svc_aiops_lectura;
    GRANT SELECT ON dbo.vw_diferencias_inventario   TO svc_aiops_lectura;
    GRANT SELECT ON dbo.vw_diferencias_detalle      TO svc_aiops_lectura;
    PRINT 'Permisos concedidos a svc_aiops_lectura.';
END
GO

PRINT 'Capa de compliance creada.';
GO

SELECT name AS vista FROM sys.views
WHERE name LIKE 'vw_compliance%' OR name LIKE 'vw_diferencias%'
ORDER BY name;
GO
