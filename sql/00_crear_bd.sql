/* =====================================================================
   00 - CREACION DE LA BASE DE DATOS
   Servidor destino: CATSRVDEV01 (elcatador.local)

       sqlcmd -S catsrvdev01.elcatador.local -E -i sql/00_crear_bd.sql
   ===================================================================== */
SET NOCOUNT ON;
GO
USE master;
GO

/* Crear solo si no existe. Nunca DROP: si ya hay historico cargado,
   perderlo destruye el KPI de tendencia que es el valor del proyecto. */
IF DB_ID('AIOPS') IS NULL
BEGIN
    PRINT 'Creando base de datos AIOPS...';

    DECLARE @ruta_datos NVARCHAR(260) = CAST(
        SERVERPROPERTY('InstanceDefaultDataPath') AS NVARCHAR(260));
    DECLARE @ruta_log NVARCHAR(260) = CAST(
        SERVERPROPERTY('InstanceDefaultLogPath') AS NVARCHAR(260));

    IF @ruta_datos IS NULL SET @ruta_datos = N'C:\SQLData\';
    IF @ruta_log   IS NULL SET @ruta_log   = N'C:\SQLLog\';

    DECLARE @sql NVARCHAR(MAX) = N'
    CREATE DATABASE AIOPS
    ON PRIMARY (
        NAME = N''AIOPS_datos'',
        FILENAME = N''' + @ruta_datos + N'AIOPS_datos.mdf'',
        SIZE = 256MB, FILEGROWTH = 128MB )
    LOG ON (
        NAME = N''AIOPS_log'',
        FILENAME = N''' + @ruta_log + N'AIOPS_log.ldf'',
        SIZE = 64MB, FILEGROWTH = 64MB );';

    EXEC sp_executesql @sql;
    PRINT 'Base de datos AIOPS creada.';
END
ELSE
    PRINT 'La base de datos AIOPS ya existe. No se modifica.';
GO

/* RECOVERY SIMPLE: es un almacen analitico reconstruible corriendo el
   pipeline. No necesita recuperacion punto-en-tiempo y asi el log de
   transacciones no crece sin control.
   Volumen esperado: ~350 filas/dia = ~128k filas/ano. */
ALTER DATABASE AIOPS SET RECOVERY SIMPLE;
ALTER DATABASE AIOPS SET AUTO_CREATE_STATISTICS ON;
ALTER DATABASE AIOPS SET AUTO_UPDATE_STATISTICS ON;
GO

SELECT name AS base_datos, state_desc AS estado,
       recovery_model_desc AS modelo_recuperacion, create_date AS creada
FROM sys.databases WHERE name = 'AIOPS';
GO
