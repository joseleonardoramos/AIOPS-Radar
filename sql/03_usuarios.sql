/* =====================================================================
   03 - USUARIOS Y PERMISOS
       sqlcmd -S catsrvdev01.elcatador.local -E -i sql/03_usuarios.sql

   Tres principales con privilegio minimo:
     svc_aiops_carga    -> lo usa el contenedor Python. Escribe.
     svc_aiops_lectura  -> lo usa Power BI y n8n. Solo lee las vistas.
     svc_aiops_gestion  -> lo usa el dashboard para gestionar excepciones (E2). Permisos en 10_excepciones.sql.

   CAMBIA LAS CONTRASENAS antes de ejecutar.
   ===================================================================== */
SET NOCOUNT ON;
GO
USE master;
GO

DECLARE @clave_carga   NVARCHAR(128) = N'CAMBIAR_Clave_Carga_2026!';
DECLARE @clave_lectura NVARCHAR(128) = N'CAMBIAR_Clave_Lectura_2026!';
DECLARE @clave_gestion NVARCHAR(128) = N'CAMBIAR_Clave_Gestion_2026!';

IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = 'svc_aiops_carga')
BEGIN
    DECLARE @s1 NVARCHAR(MAX) = N'
        CREATE LOGIN svc_aiops_carga
        WITH PASSWORD = ''' + REPLACE(@clave_carga, '''', '''''') + N''',
             DEFAULT_DATABASE = AIOPS, CHECK_POLICY = ON, CHECK_EXPIRATION = OFF;';
    EXEC sp_executesql @s1;
    PRINT 'Login svc_aiops_carga creado.';
END
ELSE PRINT 'Login svc_aiops_carga ya existe.';

IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = 'svc_aiops_lectura')
BEGIN
    DECLARE @s2 NVARCHAR(MAX) = N'
        CREATE LOGIN svc_aiops_lectura
        WITH PASSWORD = ''' + REPLACE(@clave_lectura, '''', '''''') + N''',
             DEFAULT_DATABASE = AIOPS, CHECK_POLICY = ON, CHECK_EXPIRATION = OFF;';
    EXEC sp_executesql @s2;
    PRINT 'Login svc_aiops_lectura creado.';
END
ELSE PRINT 'Login svc_aiops_lectura ya existe.';

IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = 'svc_aiops_gestion')
BEGIN
    DECLARE @s3 NVARCHAR(MAX) = N'
        CREATE LOGIN svc_aiops_gestion
        WITH PASSWORD = ''' + REPLACE(@clave_gestion, '''', '''''') + N''',
             DEFAULT_DATABASE = AIOPS, CHECK_POLICY = ON, CHECK_EXPIRATION = OFF;';
    EXEC sp_executesql @s3;
    PRINT 'Login svc_aiops_gestion creado.';
END
ELSE PRINT 'Login svc_aiops_gestion ya existe.';
GO

USE AIOPS;
GO

/* Carga: INSERT/DELETE solo sobre la tabla. Nada de db_owner. */
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = 'svc_aiops_carga')
    CREATE USER svc_aiops_carga FOR LOGIN svc_aiops_carga;
GO
GRANT SELECT, INSERT, DELETE ON dbo.inventario_conciliado TO svc_aiops_carga;
GO

/* Gestion (excepciones, fase E2): sus permisos se conceden en 10_excepciones.sql, sobre dbo.excepcion y su bitacora. */
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = 'svc_aiops_gestion')
    CREATE USER svc_aiops_gestion FOR LOGIN svc_aiops_gestion;
GO

/* Lectura: SOLO las vistas. No ve la tabla base, asi que si cambia
   el esquema los reportes no se rompen. */
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = 'svc_aiops_lectura')
    CREATE USER svc_aiops_lectura FOR LOGIN svc_aiops_lectura;
GO
GRANT SELECT ON dbo.vw_cobertura_actual        TO svc_aiops_lectura;
GRANT SELECT ON dbo.vw_kpi_cobertura           TO svc_aiops_lectura;
GRANT SELECT ON dbo.vw_kpi_por_tipo            TO svc_aiops_lectura;
GRANT SELECT ON dbo.vw_kpi_por_ou              TO svc_aiops_lectura;
GRANT SELECT ON dbo.vw_delta_diario            TO svc_aiops_lectura;
GRANT SELECT ON dbo.vw_licencias_recuperables  TO svc_aiops_lectura;
GRANT SELECT ON dbo.vw_agentes_no_instalados   TO svc_aiops_lectura;
GRANT SELECT ON dbo.vw_higiene_ad              TO svc_aiops_lectura;
GO
PRINT 'Permisos aplicados.';
GO

/* ALTERNATIVA: autenticacion integrada de Windows.
   Preferible si el contenedor corre en un host del dominio: elimina
   la contrasena del .env por completo.

   USE master;
   CREATE LOGIN [ELCATADOR\svc_aiops] FROM WINDOWS;
   USE AIOPS;
   CREATE USER [ELCATADOR\svc_aiops] FOR LOGIN [ELCATADOR\svc_aiops];
   GRANT SELECT, INSERT, DELETE ON dbo.inventario_conciliado
       TO [ELCATADOR\svc_aiops];
*/

SELECT dp.name AS usuario, p.permission_name AS permiso,
       OBJECT_NAME(p.major_id) AS objeto
FROM sys.database_permissions p
JOIN sys.database_principals dp ON dp.principal_id = p.grantee_principal_id
WHERE dp.name LIKE 'svc_aiops%'
ORDER BY dp.name, objeto, permiso;
GO
