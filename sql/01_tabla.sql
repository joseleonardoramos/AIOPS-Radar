/* =====================================================================
   01 - TABLA PRINCIPAL
       sqlcmd -S catsrvdev01.elcatador.local -E -d AIOPS -i sql/01_tabla.sql

   Un snapshot por dia, historico acumulativo. NUNCA truncar.
   ===================================================================== */
SET NOCOUNT ON;
GO
USE AIOPS;
GO

IF OBJECT_ID('dbo.inventario_conciliado') IS NULL
BEGIN
    PRINT 'Creando dbo.inventario_conciliado...';

    CREATE TABLE dbo.inventario_conciliado (
        id                      BIGINT IDENTITY(1,1) NOT NULL,
        snapshot_date           DATE            NOT NULL,
        host                    VARCHAR(64)     NOT NULL,
        estado                  VARCHAR(32)     NOT NULL,
        accion                  VARCHAR(80)     NULL,
        critico                 BIT             NOT NULL CONSTRAINT DF_inv_critico DEFAULT (0),

        tipo_equipo             VARCHAR(24)     NULL,
        es_virtual              BIT             NULL,

        en_ad                   BIT             NOT NULL CONSTRAINT DF_inv_en_ad   DEFAULT (0),
        en_pmp                  BIT             NOT NULL CONSTRAINT DF_inv_en_pmp  DEFAULT (0),
        en_epdr                 BIT             NOT NULL CONSTRAINT DF_inv_en_epdr DEFAULT (0),

        ad_vigente              BIT             NULL,
        pmp_instalado           BIT             NULL,   -- installation_status = 22
        pmp_efectivo            BIT             NULL,   -- instalado Y comunicando
        epdr_efectivo           BIT             NULL,

        ad_habilitado           BIT             NULL,
        ad_dias_sin_logon       INT             NULL,
        ad_nunca_logon          BIT             NULL,
        ad_ou                   VARCHAR(255)    NULL,
        ad_so                   VARCHAR(128)    NULL,
        ad_descripcion          VARCHAR(255)    NULL,   -- usuario asignado
        ad_object_guid          VARCHAR(64)     NULL,

        pmp_resource_id         VARCHAR(32)     NULL,
        pmp_estado_instalacion  VARCHAR(48)     NULL,
        pmp_codigo_instalacion  INT             NULL,   -- 21/22/23/24/29
        pmp_estado_vivo         VARCHAR(24)     NULL,
        pmp_dias_sin_contacto   INT             NULL,
        pmp_version_agente      VARCHAR(48)     NULL,
        pmp_oficina             VARCHAR(96)     NULL,

        epdr_device_id          VARCHAR(64)     NULL,
        epdr_dias_sin_ver       INT             NULL,
        epdr_version_agente     VARCHAR(48)     NULL,
        epdr_sitio              VARCHAR(96)     NULL,
        epdr_ou                 VARCHAR(255)    NULL,
        epdr_en_dominio         BIT             NULL,
        epdr_codigo_licencia    INT             NULL,
        epdr_duplicados         INT             NULL,

        serial                  VARCHAR(128)    NULL,
        ip                      VARCHAR(64)     NULL,

        cargado_en              DATETIME2(0)    NOT NULL
                                CONSTRAINT DF_inv_cargado DEFAULT (SYSUTCDATETIME()),

        CONSTRAINT PK_inventario_conciliado PRIMARY KEY CLUSTERED (id),
        CONSTRAINT UQ_inventario_snapshot_host UNIQUE (snapshot_date, host)
    );
    PRINT 'Tabla creada.';
END
ELSE
    PRINT 'dbo.inventario_conciliado ya existe. No se modifica.';
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='IX_inv_estado'
               AND object_id=OBJECT_ID('dbo.inventario_conciliado'))
    CREATE NONCLUSTERED INDEX IX_inv_estado
        ON dbo.inventario_conciliado (snapshot_date, estado)
        INCLUDE (host, tipo_equipo, critico);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='IX_inv_host'
               AND object_id=OBJECT_ID('dbo.inventario_conciliado'))
    CREATE NONCLUSTERED INDEX IX_inv_host
        ON dbo.inventario_conciliado (host, snapshot_date) INCLUDE (estado);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='IX_inv_critico'
               AND object_id=OBJECT_ID('dbo.inventario_conciliado'))
    CREATE NONCLUSTERED INDEX IX_inv_critico
        ON dbo.inventario_conciliado (snapshot_date, critico)
        INCLUDE (host, estado, accion, ad_descripcion);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='IX_inv_tipo'
               AND object_id=OBJECT_ID('dbo.inventario_conciliado'))
    CREATE NONCLUSTERED INDEX IX_inv_tipo
        ON dbo.inventario_conciliado (snapshot_date, tipo_equipo)
        INCLUDE (estado, critico);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='IX_inv_ou'
               AND object_id=OBJECT_ID('dbo.inventario_conciliado'))
    CREATE NONCLUSTERED INDEX IX_inv_ou
        ON dbo.inventario_conciliado (snapshot_date, ad_ou)
        INCLUDE (estado, critico, tipo_equipo);
GO

PRINT 'Indices verificados.';
GO
