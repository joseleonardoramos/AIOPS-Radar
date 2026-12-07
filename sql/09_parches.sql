/* =====================================================================
   09 - POSTURA DE PARCHES (Patch Manager)                 Base: AIOPS
   Idempotente: se puede ejecutar varias veces. No toca las tablas ni vistas de 01 a 08.
   Reglas: docs/PARCHES_ESPECIFICACION.md §3. El pipeline calcula los estados (extractores/parches_reglas.py);
   las vistas solo agregan y no recalculan.
   Largos VARCHAR/NVARCHAR PROVISIONALES: confirmar con el maximo real de Patch Manager antes de desplegar
   (docs/PARCHES_PLAN_IMPLEMENTACION.md, Fase 3).
   ===================================================================== */
USE AIOPS;
GO
IF OBJECT_ID('dbo.parches_equipo', 'U') IS NULL
CREATE TABLE dbo.parches_equipo (
    snapshot_date               DATE           NOT NULL,
    host                        VARCHAR(64)    NOT NULL,      -- hostname normalizado: llave de cruce
    resource_id                 VARCHAR(32)    NOT NULL,      -- id de Patch Manager
    tipo_equipo                 VARCHAR(40)    NULL,          -- de la conciliacion: Laptop | Desktop | Servidor | ...
    en_ad                       BIT            NOT NULL,
    ad_vigente                  BIT            NOT NULL,
    es_legacy                   BIT            NOT NULL,
    legacy_motivo               VARCHAR(120)   NULL,          -- so:<texto> | manual:lista
    sistema_operativo           NVARCHAR(200)  NULL,
    ultimo_escaneo              DATETIME2(0)   NULL,
    dias_sin_escaneo            INT            NULL,
    escaneo_estado              INT            NULL,
    salud_pmp                   INT            NULL,
    estado_parches              VARCHAR(20)    NULL,          -- AL_DIA | ATRASADO | MUY_ATRASADO | DESCONOCIDO | LEGACY; NULL = sin indicador
    dias_atraso                 INT            NULL,
    estado_parches_con_net      VARCHAR(20)    NULL,          -- misma regla, variante con .NET
    dias_atraso_con_net         INT            NULL,
    kb_pendiente_mas_antiguo    VARCHAR(12)    NULL,
    fecha_pendiente_mas_antiguo DATE           NULL,
    pend_cuentan                INT            NOT NULL,
    pend_net                    INT            NOT NULL,
    pend_terceros               INT            NOT NULL,
    pend_otros                  INT            NOT NULL,
    pend_reinicio               INT            NOT NULL,
    errores_instalacion         INT            NOT NULL,
    ultima_vez_parchado         DATETIME2(0)   NULL,
    cargado_en                  DATETIME2(0)   NOT NULL CONSTRAINT DF_parches_equipo_cargado DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_parches_equipo PRIMARY KEY CLUSTERED (snapshot_date, host)
);
GO
IF OBJECT_ID('dbo.parches_pendientes', 'U') IS NULL
CREATE TABLE dbo.parches_pendientes (
    snapshot_date            DATE           NOT NULL,
    host                     VARCHAR(64)    NOT NULL,
    resource_id              VARCHAR(32)    NOT NULL,
    patch_id                 VARCHAR(32)    NOT NULL,
    kb                       VARCHAR(12)    NULL,
    titulo                   NVARCHAR(400)  NULL,
    fabricante               NVARCHAR(120)  NULL,
    tipo_actualizacion       NVARCHAR(80)   NULL,
    gravedad                 VARCHAR(20)    NULL,
    boletin                  VARCHAR(40)    NULL,
    publicado                DATE           NULL,
    dias_desde_publicacion   INT            NULL,
    cuenta_indicador         BIT            NOT NULL,
    cuenta_indicador_con_net BIT            NOT NULL,
    es_net                   BIT            NOT NULL,
    es_acumulativo           BIT            NOT NULL,
    aprobado                 VARCHAR(20)    NULL,          -- solo dato: no entra al estado
    reinicio                 NVARCHAR(40)   NULL,
    codigo_error             VARCHAR(20)    NULL,
    cve                      VARCHAR(40)    NULL,          -- informativo
    cargado_en               DATETIME2(0)   NOT NULL CONSTRAINT DF_parches_pendientes_cargado DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_parches_pendientes PRIMARY KEY CLUSTERED (snapshot_date, host, patch_id)
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_parches_equipo_estado')
    CREATE INDEX IX_parches_equipo_estado ON dbo.parches_equipo (snapshot_date, estado_parches);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_parches_equipo_tipo')
    CREATE INDEX IX_parches_equipo_tipo ON dbo.parches_equipo (snapshot_date, tipo_equipo);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_parches_pendientes_kb')
    CREATE INDEX IX_parches_pendientes_kb ON dbo.parches_pendientes (snapshot_date, kb);
GO
CREATE OR ALTER VIEW dbo.vw_parches_estado AS
SELECT  MAX(snapshot_date) AS ultimo_snapshot, COUNT(DISTINCT snapshot_date) AS dias_historico, MAX(cargado_en) AS ultima_carga
FROM    dbo.parches_equipo;
GO
/* en_indicador excluye ademas los equipos con excepcion de parches vigente en esa fecha (10_excepciones.sql) */
CREATE OR ALTER VIEW dbo.vw_parches_detalle AS
SELECT  p.snapshot_date, p.host, p.resource_id, p.tipo_equipo, p.en_ad, p.ad_vigente, p.es_legacy, p.legacy_motivo, p.sistema_operativo,
        p.ultimo_escaneo, p.dias_sin_escaneo, p.escaneo_estado, p.salud_pmp, p.estado_parches, p.dias_atraso,
        p.estado_parches_con_net, p.dias_atraso_con_net, p.kb_pendiente_mas_antiguo, p.fecha_pendiente_mas_antiguo,
        p.pend_cuentan, p.pend_net, p.pend_terceros, p.pend_otros, p.pend_reinicio, p.errores_instalacion, p.ultima_vez_parchado, p.cargado_en,
        CAST(CASE WHEN p.ad_vigente = 1 AND p.es_legacy = 0 AND p.estado_parches IS NOT NULL AND x.id IS NULL THEN 1 ELSE 0 END AS BIT) AS en_indicador,
        CAST(CASE WHEN p.ad_vigente = 1 AND p.es_legacy = 0 AND p.estado_parches = 'AL_DIA' AND x.id IS NULL THEN 1 ELSE 0 END AS BIT) AS cumple,
        CAST(CASE WHEN p.ad_vigente = 1 AND p.es_legacy = 0 AND p.estado_parches_con_net = 'AL_DIA' AND x.id IS NULL THEN 1 ELSE 0 END AS BIT) AS cumple_con_net,
        x.id AS excepcion_id, x.clasificacion AS excepcion_clasificacion
FROM    dbo.parches_equipo p
OUTER APPLY (SELECT TOP (1) e.id, e.clasificacion
             FROM dbo.vw_excepcion e
             WHERE e.tipo_objeto = 'EQUIPO' AND e.afecta = 'parches' AND e.clave = p.host
               AND p.snapshot_date BETWEEN e.vigente_desde AND COALESCE(e.hasta_efectiva, '9999-12-31')
             ORDER BY e.id DESC) x;
GO
CREATE OR ALTER VIEW dbo.vw_parches_kpi AS
SELECT  snapshot_date, tipo_equipo,
        SUM(CAST(en_indicador AS INT))                                                       AS en_indicador,
        SUM(CAST(cumple AS INT))                                                             AS cumplen,
        SUM(CAST(en_indicador AS INT)) - SUM(CAST(cumple AS INT))                            AS incumplen,
        CAST(ROUND(100.0 * SUM(CAST(cumple AS INT)) / NULLIF(SUM(CAST(en_indicador AS INT)), 0), 2) AS DECIMAL(5,2)) AS compliance_pct,
        SUM(CAST(cumple_con_net AS INT))                                                     AS cumplen_con_net,
        CAST(ROUND(100.0 * SUM(CAST(cumple_con_net AS INT)) / NULLIF(SUM(CAST(en_indicador AS INT)), 0), 2) AS DECIMAL(5,2)) AS compliance_pct_con_net,
        SUM(CASE WHEN en_indicador = 1 AND estado_parches = 'ATRASADO' THEN 1 ELSE 0 END)     AS atrasados,
        SUM(CASE WHEN en_indicador = 1 AND estado_parches = 'MUY_ATRASADO' THEN 1 ELSE 0 END) AS muy_atrasados,
        SUM(CASE WHEN en_indicador = 1 AND estado_parches = 'DESCONOCIDO' THEN 1 ELSE 0 END)  AS desconocidos,
        SUM(CASE WHEN ad_vigente = 1 AND es_legacy = 1 THEN 1 ELSE 0 END)                    AS legacy,
        MAX(cargado_en)                                                                      AS cargado_en,
        SUM(CASE WHEN excepcion_id IS NOT NULL AND ad_vigente = 1 AND es_legacy = 0 AND estado_parches IS NOT NULL
                 THEN 1 ELSE 0 END)                                                          AS excluidos_por_excepcion
FROM    dbo.vw_parches_detalle
GROUP BY snapshot_date, tipo_equipo;
GO
CREATE OR ALTER VIEW dbo.vw_parches_pendientes AS
SELECT  snapshot_date, host, resource_id, patch_id, kb, titulo, fabricante, tipo_actualizacion, gravedad, boletin, publicado,
        dias_desde_publicacion, cuenta_indicador, cuenta_indicador_con_net, es_net, es_acumulativo, aprobado, reinicio,
        codigo_error, cve, cargado_en
FROM    dbo.parches_pendientes;
GO
CREATE OR ALTER VIEW dbo.vw_parches_legacy AS
SELECT  snapshot_date, host, tipo_equipo, sistema_operativo, legacy_motivo, ultimo_escaneo, dias_sin_escaneo,
        dias_atraso, dias_atraso_con_net, pend_cuentan, kb_pendiente_mas_antiguo, fecha_pendiente_mas_antiguo
FROM    dbo.parches_equipo
WHERE   es_legacy = 1;
GO
CREATE OR ALTER VIEW dbo.vw_parches_por_kb AS
SELECT  snapshot_date, kb, MAX(titulo) AS titulo, MAX(gravedad) AS gravedad,
        COUNT(DISTINCT host) AS equipos_afectados, MIN(publicado) AS publicado
FROM    dbo.parches_pendientes
WHERE   kb IS NOT NULL
GROUP BY snapshot_date, kb;
GO
/* Permisos: el pipeline escribe, el dashboard solo lee vistas (mismos usuarios de 03_usuarios.sql) */
IF USER_ID('svc_aiops_carga') IS NOT NULL
BEGIN
    GRANT SELECT, INSERT, DELETE ON dbo.parches_equipo     TO svc_aiops_carga;
    GRANT SELECT, INSERT, DELETE ON dbo.parches_pendientes TO svc_aiops_carga;
END
IF USER_ID('svc_aiops_lectura') IS NOT NULL
BEGIN
    GRANT SELECT ON dbo.vw_parches_estado     TO svc_aiops_lectura;
    GRANT SELECT ON dbo.vw_parches_detalle    TO svc_aiops_lectura;
    GRANT SELECT ON dbo.vw_parches_kpi        TO svc_aiops_lectura;
    GRANT SELECT ON dbo.vw_parches_pendientes TO svc_aiops_lectura;
    GRANT SELECT ON dbo.vw_parches_legacy     TO svc_aiops_lectura;
    GRANT SELECT ON dbo.vw_parches_por_kb     TO svc_aiops_lectura;
END
GO
