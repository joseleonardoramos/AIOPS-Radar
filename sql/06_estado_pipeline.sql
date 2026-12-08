/* =====================================================================
   06 - ESTADO DEL PIPELINE  (lo usa el dashboard web)
       sqlcmd -S catsrvdev01.elcatador.local -E -d AIOPS -i sql/06_estado_pipeline.sql
   Una vista de una fila con el ultimo snapshot, los dias de historico y las filas totales: el dashboard
   la consulta cada 30 s para saber si hay datos nuevos y si el job de las 02:00 corrio.
   Usa CREATE OR ALTER: es seguro re-ejecutarlo. No modifica datos.
   ===================================================================== */
SET NOCOUNT ON;
GO
USE AIOPS;
GO
CREATE OR ALTER VIEW dbo.vw_estado_pipeline AS
SELECT
    MAX(snapshot_date)            AS ultimo,
    COUNT(DISTINCT snapshot_date) AS dias_historico,
    COUNT(*)                      AS filas_totales,
    MAX(cargado_en)               AS ultima_carga     -- cambia con una segunda carga del mismo dia
FROM dbo.inventario_conciliado;
GO
IF EXISTS (SELECT 1 FROM sys.database_principals WHERE name = 'svc_aiops_lectura')
BEGIN
    GRANT SELECT ON dbo.vw_estado_pipeline TO svc_aiops_lectura;
    PRINT 'Permiso concedido a svc_aiops_lectura sobre vw_estado_pipeline.';
END
GO
PRINT 'Vista vw_estado_pipeline creada o actualizada.';
GO
SELECT ultimo, dias_historico, filas_totales, ultima_carga FROM dbo.vw_estado_pipeline;
GO
