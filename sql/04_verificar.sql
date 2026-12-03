/* =====================================================================
   04 - VERIFICACION Y CONSULTAS DE OPERACION
       sqlcmd -S catsrvdev01.elcatador.local -E -d AIOPS -i sql/04_verificar.sql
   No modifica nada.
   ===================================================================== */
SET NOCOUNT ON;
GO
USE AIOPS;
GO

PRINT '=== 1. OBJETOS CREADOS ===';
SELECT 'Tabla' AS tipo, name AS objeto FROM sys.tables WHERE name='inventario_conciliado'
UNION ALL SELECT 'Vista', name FROM sys.views WHERE name LIKE 'vw_%'
UNION ALL SELECT 'Indice', name FROM sys.indexes
WHERE object_id=OBJECT_ID('dbo.inventario_conciliado') AND index_id>0
ORDER BY tipo, objeto;
GO

PRINT '';
PRINT '=== 2. SNAPSHOTS CARGADOS ===';
SELECT snapshot_date, COUNT(*) AS equipos, MIN(cargado_en) AS cargado_utc,
       SUM(CASE WHEN critico=1 THEN 1 ELSE 0 END) AS criticos
FROM dbo.inventario_conciliado
GROUP BY snapshot_date ORDER BY snapshot_date DESC;
GO

PRINT '';
PRINT '=== 3. KPI ULTIMOS 30 DIAS ===';
SELECT TOP (30) * FROM dbo.vw_kpi_cobertura ORDER BY snapshot_date DESC;
GO

PRINT '';
PRINT '=== 4. COBERTURA POR TIPO (hoy) ===';
SELECT * FROM dbo.vw_kpi_por_tipo
WHERE snapshot_date=(SELECT MAX(snapshot_date) FROM dbo.inventario_conciliado)
ORDER BY total DESC;
GO

PRINT '';
PRINT '=== 5. COBERTURA POR OU (hoy) ===';
SELECT * FROM dbo.vw_kpi_por_ou
WHERE snapshot_date=(SELECT MAX(snapshot_date) FROM dbo.inventario_conciliado)
ORDER BY total DESC;
GO

PRINT '';
PRINT '=== 6. DISTRIBUCION DE ESTADOS (hoy) ===';
SELECT estado, COUNT(*) AS equipos,
       CAST(100.0*COUNT(*)/SUM(COUNT(*)) OVER () AS DECIMAL(5,1)) AS porcentaje
FROM dbo.vw_cobertura_actual GROUP BY estado ORDER BY equipos DESC;
GO

PRINT '';
PRINT '=== 7. TOP 20 CRITICOS (con usuario asignado) ===';
SELECT TOP (20) host, tipo_equipo, estado, accion, ad_descripcion, ad_ou
FROM dbo.vw_cobertura_actual WHERE critico=1
ORDER BY CASE estado
    WHEN 'SIN_AMBOS_AGENTES' THEN 1 WHEN 'AGENTE_FALLIDO' THEN 2
    WHEN 'SIN_EPDR' THEN 3 WHEN 'SIN_PARCHES' THEN 4
    WHEN 'AGENTE_MUDO' THEN 5 ELSE 6 END, host;
GO

PRINT '';
PRINT '=== 8. CAMBIOS DESDE AYER ===';
SELECT * FROM dbo.vw_delta_diario ORDER BY tipo_cambio, host;
GO

PRINT '';
PRINT '=== 9. TAMANO DE LA BASE ===';
SELECT DB_NAME() AS base_datos,
       CAST(SUM(size)*8.0/1024 AS DECIMAL(10,2)) AS mb_total,
       (SELECT COUNT(*) FROM dbo.inventario_conciliado) AS filas,
       (SELECT COUNT(DISTINCT snapshot_date) FROM dbo.inventario_conciliado) AS dias_historico
FROM sys.database_files;
GO

/* --- CONSULTAS SUELTAS (descomenta la que necesites) ---

-- Trayectoria de un equipo
SELECT snapshot_date, estado, pmp_dias_sin_contacto, epdr_dias_sin_ver
FROM dbo.inventario_conciliado WHERE host='LAPTOPCAT26' ORDER BY snapshot_date DESC;

-- Criticos que llevan 7 dias sin remediarse
SELECT host, tipo_equipo, estado, ad_descripcion, COUNT(*) AS dias_critico
FROM dbo.inventario_conciliado
WHERE critico=1 AND snapshot_date >= DATEADD(DAY,-7,CAST(GETDATE() AS DATE))
GROUP BY host, tipo_equipo, estado, ad_descripcion
HAVING COUNT(*)>=7 ORDER BY host;

-- Tendencia semanal
SELECT DATEPART(YEAR,snapshot_date) AS anio, DATEPART(WEEK,snapshot_date) AS semana,
       CAST(AVG(cobertura_pct) AS DECIMAL(5,2)) AS promedio,
       MIN(cobertura_pct) AS minima, MAX(cobertura_pct) AS maxima
FROM dbo.vw_kpi_cobertura
GROUP BY DATEPART(YEAR,snapshot_date), DATEPART(WEEK,snapshot_date)
ORDER BY anio DESC, semana DESC;
*/
