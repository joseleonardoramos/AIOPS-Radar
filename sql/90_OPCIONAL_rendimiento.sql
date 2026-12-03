/* =====================================================================
   90 - OPCIONAL.  NO ES NECESARIO PARA PUBLICAR EL DASHBOARD.
   01_tabla.sql ya crea los indices (snapshot_date, estado), (host, snapshot_date), (snapshot_date, critico), etc., que cubren
   las consultas del dashboard. Ejecuta esto SOLO si, tras medir (tools/benchmark.py), la lectura de un snapshot completo
   o la trayectoria de un equipo tardan mas de lo aceptable (tipicamente pasado el millon de filas). Revisalo con tu DBA.
   ===================================================================== */
USE AIOPS;
GO
-- Lectura de un snapshot completo (la consulta mas frecuente del dashboard): todas las columnas que pide vw_compliance_detalle
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_inv_snapshot_cobertura' AND object_id = OBJECT_ID('dbo.inventario_conciliado'))
    CREATE NONCLUSTERED INDEX IX_inv_snapshot_cobertura
        ON dbo.inventario_conciliado (snapshot_date)
        INCLUDE (host, estado, en_ad, ad_vigente, en_pmp, en_epdr, pmp_instalado, pmp_efectivo, epdr_efectivo, tipo_equipo, ad_ou);
GO
