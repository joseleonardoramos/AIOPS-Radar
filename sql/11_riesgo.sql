/* =====================================================================
   11 - SEGUIMIENTO DE RIESGOS (tablero de riesgo, entrega 2)    Base: AIOPS
   docs/superpowers/specs/2026-12-14-tablero-riesgo-design.md §5 y §7.

       sqlcmd -S catsrvdev01.elcatador.local -E -d AIOPS -i sql/11_riesgo.sql

   ORDEN: despues de 03 (concede permisos solo si los usuarios ya existen). Idempotente.
   Tabla de SOLO INSERCION: cada cambio es una fila; la vigente es la ultima por problema, tenant y caso.
   tenant y caso vacios = lo anotado en el problema. Nadie tiene UPDATE ni DELETE: es su propio historial.
   ===================================================================== */
SET NOCOUNT ON;
GO
USE AIOPS;
GO
IF OBJECT_ID('dbo.riesgo_seguimiento', 'U') IS NULL
CREATE TABLE dbo.riesgo_seguimiento (
    id          INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_riesgo_seguimiento PRIMARY KEY,
    problema    VARCHAR(40)    NOT NULL,
    tenant      VARCHAR(40)    NOT NULL CONSTRAINT DF_riesgo_seg_tenant DEFAULT '',
    caso        NVARCHAR(256)  NOT NULL CONSTRAINT DF_riesgo_seg_caso DEFAULT N'',
    racha       DATE           NULL,      -- primer dia de la racha anotada; NULL en lo del problema
    responsable NVARCHAR(100)  NOT NULL CONSTRAINT DF_riesgo_seg_resp DEFAULT N'',
    estado      VARCHAR(10)    NOT NULL,
    fecha       DATE           NULL,      -- compromiso; en Aceptado, fecha de revision
    nota        NVARCHAR(500)  NOT NULL CONSTRAINT DF_riesgo_seg_nota DEFAULT N'',
    quitado     BIT            NOT NULL CONSTRAINT DF_riesgo_seg_quitado DEFAULT 0,
    creado_por  NVARCHAR(256)  NOT NULL,
    creado_en   DATETIME2(0)   NOT NULL CONSTRAINT DF_riesgo_seg_creado DEFAULT SYSUTCDATETIME(),
    request_id  VARCHAR(64)    NULL,
    CONSTRAINT CK_riesgo_seg_estado CHECK (estado IN ('Pendiente', 'En curso', 'Aceptado'))
);
GO
CREATE OR ALTER VIEW dbo.vw_riesgo_seguimiento
AS
SELECT problema, tenant, caso, racha, responsable, estado, fecha, nota, quitado, creado_por, creado_en
FROM   dbo.riesgo_seguimiento
WHERE  id IN (SELECT MAX(id) FROM dbo.riesgo_seguimiento GROUP BY problema, tenant, caso);
GO
IF USER_ID('svc_aiops_lectura') IS NOT NULL
    GRANT SELECT ON dbo.vw_riesgo_seguimiento TO svc_aiops_lectura;
IF USER_ID('svc_aiops_gestion') IS NOT NULL
    GRANT SELECT, INSERT ON dbo.riesgo_seguimiento TO svc_aiops_gestion;   -- SELECT: OUTPUT INSERTED.id
GO
