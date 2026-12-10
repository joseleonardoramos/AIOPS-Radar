/* =====================================================================
   10 - EXCEPCIONES GESTIONADAS                           Base: AIOPS
   Diseno aprobado: docs/DISENO_EXCEPCIONES.md (CLAUDE.md §9.2). Fase E0.

       sqlcmd -S catsrvdev01.elcatador.local -E -d AIOPS -i sql/10_excepciones.sql

   ORDEN: despues de 03 y ANTES de 05, 08 y 09 (sus vistas leen dbo.vw_excepcion).
   Idempotente: se puede ejecutar varias veces sin perder datos.

   Una excepcion saca UN objeto de UN indicador desde vigente_desde hasta vigente_hasta (o la revocacion).
   Las vistas la aplican por la fecha de cada snapshot: el historico no se reescribe y una excepcion vencida
   devuelve sola el objeto al indicador. Nunca se borra nada: ni el objeto ni la excepcion.

   Alta manual en E0 (la interfaz llega en E2). Excepcion y evento en UNA transaccion: si el alta falla
   (p. ej. UX_excepcion_activa) no queda evento. No usar SCOPE_IDENTITY(): tras un INSERT fallido devuelve el id
   de una ejecucion anterior en la misma conexion y el evento cae sobre otra excepcion (visto en catsrvdev01).
     SET XACT_ABORT ON;
     BEGIN TRAN;
     DECLARE @nueva TABLE (id INT);
     INSERT INTO dbo.excepcion (tipo_objeto, clave, afecta, clasificacion, motivo, vigente_hasta, permanente, creado_por)
     OUTPUT INSERTED.id INTO @nueva
     VALUES ('EQUIPO', 'CATCLDB01', 'compliance', 'nombre_virtual_cluster',
             N'Nombre virtual del cluster SQL: no es un equipo y no admite agente', NULL, 1, N'dba@elcatador.com');
     INSERT INTO dbo.excepcion_evento (excepcion_id, accion, despues, actor)
     SELECT id, 'crear', N'compliance CATCLDB01 permanente', N'dba@elcatador.com' FROM @nueva;
     COMMIT;
   Revocar (misma regla: UPDATE y evento juntos):
     SET XACT_ABORT ON;
     BEGIN TRAN;
     DECLARE @rev TABLE (id INT);
     UPDATE dbo.excepcion SET revocado_por = N'...', revocado_en = SYSUTCDATETIME(), modificado_en = SYSUTCDATETIME()
     OUTPUT INSERTED.id INTO @rev
     WHERE id = <id> AND revocado_en IS NULL;
     INSERT INTO dbo.excepcion_evento (excepcion_id, accion, despues, actor)
     SELECT id, 'revocar', N'...', N'...' FROM @rev;
     COMMIT;
   Para renovar: revocar y crear otra.
   ===================================================================== */
SET NOCOUNT ON;
SET QUOTED_IDENTIFIER ON;   /* la tabla tiene un indice filtrado y sqlcmd lo trae apagado */
GO
USE AIOPS;
GO
IF OBJECT_ID('dbo.excepcion', 'U') IS NULL
CREATE TABLE dbo.excepcion (
    id              INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_excepcion PRIMARY KEY,
    tipo_objeto     VARCHAR(10)    NOT NULL,      -- EQUIPO | USUARIO
    clave           NVARCHAR(256)  NOT NULL,      -- EQUIPO: hostname normalizado (normalizar_host). USUARIO: UPN en minusculas
    tenant          VARCHAR(40)    NULL,          -- NULL para EQUIPO; clave del tenant de MFA_TENANTS para USUARIO
    afecta          VARCHAR(20)    NOT NULL,      -- compliance | parches | mfa (una excepcion, un indicador)
    clasificacion   VARCHAR(40)    NOT NULL,
    motivo          NVARCHAR(500)  NOT NULL,
    vigente_desde   DATE           NOT NULL CONSTRAINT DF_excepcion_desde DEFAULT CAST(DATEADD(HOUR, -4, SYSUTCDATETIME()) AS DATE),
    vigente_hasta   DATE           NULL,          -- NULL = permanente (exige permanente = 1)
    permanente      BIT            NOT NULL CONSTRAINT DF_excepcion_permanente DEFAULT 0,
    creado_por      NVARCHAR(256)  NOT NULL,
    creado_en       DATETIME2(0)   NOT NULL CONSTRAINT DF_excepcion_creado DEFAULT SYSUTCDATETIME(),
    revocado_por    NVARCHAR(256)  NULL,
    revocado_en     DATETIME2(0)   NULL,          -- UTC, como creado_en
    CONSTRAINT CK_excepcion_tipo     CHECK (tipo_objeto IN ('EQUIPO', 'USUARIO')),
    CONSTRAINT CK_excepcion_afecta   CHECK (afecta IN ('compliance', 'parches', 'mfa')),
    CONSTRAINT CK_excepcion_clasif   CHECK (clasificacion IN ('nombre_virtual_cluster', 'infraestructura', 'sistema_legacy',
                                       'fuera_de_alcance_aprobado', 'falso_positivo', 'cuenta_servicio', 'cuenta_tecnica',
                                       'cuenta_compartida', 'break_glass', 'otro')),
    CONSTRAINT CK_excepcion_motivo   CHECK (LEN(motivo) >= 15),
    CONSTRAINT CK_excepcion_fechas   CHECK (vigente_hasta IS NULL OR vigente_hasta >= vigente_desde),
    CONSTRAINT CK_excepcion_perm     CHECK ((vigente_hasta IS NULL AND permanente = 1) OR (vigente_hasta IS NOT NULL AND permanente = 0)),
    /* EQUIPO afecta compliance o parches y no lleva tenant; USUARIO afecta mfa y lleva tenant */
    CONSTRAINT CK_excepcion_objeto   CHECK ((tipo_objeto = 'EQUIPO' AND tenant IS NULL AND afecta IN ('compliance', 'parches'))
                                         OR (tipo_objeto = 'USUARIO' AND tenant IS NOT NULL AND afecta = 'mfa')),
    /* Matriz clasificacion <-> tipo */
    CONSTRAINT CK_excepcion_matriz   CHECK (NOT (clasificacion IN ('cuenta_servicio', 'cuenta_tecnica', 'cuenta_compartida', 'break_glass') AND tipo_objeto <> 'USUARIO')
                                         AND NOT (clasificacion = 'nombre_virtual_cluster' AND tipo_objeto <> 'EQUIPO')),
    CONSTRAINT CK_excepcion_revocada CHECK ((revocado_en IS NULL AND revocado_por IS NULL) OR (revocado_en IS NOT NULL AND revocado_por IS NOT NULL))
);
GO
/* Clases de identidad (2026-12-10): la tabla ya existe en produccion, asi que las dos reglas se rehacen */
IF OBJECT_ID('dbo.CK_excepcion_clasif', 'C') IS NOT NULL ALTER TABLE dbo.excepcion DROP CONSTRAINT CK_excepcion_clasif;
ALTER TABLE dbo.excepcion ADD CONSTRAINT CK_excepcion_clasif CHECK (clasificacion IN ('nombre_virtual_cluster', 'infraestructura',
    'sistema_legacy', 'fuera_de_alcance_aprobado', 'falso_positivo', 'cuenta_servicio', 'cuenta_tecnica', 'cuenta_compartida',
    'break_glass', 'otro'));
IF OBJECT_ID('dbo.CK_excepcion_matriz', 'C') IS NOT NULL ALTER TABLE dbo.excepcion DROP CONSTRAINT CK_excepcion_matriz;
ALTER TABLE dbo.excepcion ADD CONSTRAINT CK_excepcion_matriz CHECK (
    NOT (clasificacion IN ('cuenta_servicio', 'cuenta_tecnica', 'cuenta_compartida', 'break_glass') AND tipo_objeto <> 'USUARIO')
    AND NOT (clasificacion = 'nombre_virtual_cluster' AND tipo_objeto <> 'EQUIPO'));
GO
/* modificado_en (UTC): lo fija cada extension o revocacion; vw_excepcion.ultimo_cambio alimenta la version de datos del dashboard */
IF COL_LENGTH('dbo.excepcion', 'modificado_en') IS NULL
    ALTER TABLE dbo.excepcion ADD modificado_en DATETIME2(0) NULL;
GO
/* Un objeto no puede tener dos excepciones activas para el mismo indicador (tenant NULL cuenta como igual en un indice unico) */
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_excepcion_activa')
    CREATE UNIQUE INDEX UX_excepcion_activa ON dbo.excepcion (tipo_objeto, clave, tenant, afecta)
        WHERE revocado_en IS NULL;
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_excepcion_cruce')
    CREATE INDEX IX_excepcion_cruce ON dbo.excepcion (tipo_objeto, afecta, clave) INCLUDE (tenant, vigente_desde, vigente_hasta, revocado_en, clasificacion);
GO
/* Bitacora de solo insercion: una fila por crear / extender / revocar, con el estado anterior y el nuevo */
IF OBJECT_ID('dbo.excepcion_evento', 'U') IS NULL
CREATE TABLE dbo.excepcion_evento (
    id            BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_excepcion_evento PRIMARY KEY,
    excepcion_id  INT            NOT NULL CONSTRAINT FK_excepcion_evento_excepcion REFERENCES dbo.excepcion (id),
    accion        VARCHAR(20)    NOT NULL CONSTRAINT CK_excepcion_evento_accion CHECK (accion IN ('crear', 'extender', 'revocar')),
    antes         NVARCHAR(1000) NULL,
    despues       NVARCHAR(1000) NULL,
    motivo        NVARCHAR(500)  NULL,
    actor         NVARCHAR(256)  NOT NULL,
    request_id    VARCHAR(64)    NULL,
    registrado_en DATETIME2(0)   NOT NULL CONSTRAINT DF_excepcion_evento_en DEFAULT SYSUTCDATETIME()
);
GO
/* ---------------------------------------------------------------------
   Excepciones con su estado. hasta_efectiva = ultimo dia que cubre:
   el menor entre vigente_hasta y el dia anterior a la revocacion.
   shortcut: la fecha local es UTC - 4 (America/Santo_Domingo no tiene horario de verano);
   si la zona cambia, usar AT TIME ZONE.
   --------------------------------------------------------------------- */
CREATE OR ALTER VIEW dbo.vw_excepcion AS
SELECT  e.id, e.tipo_objeto, e.clave, e.tenant, e.afecta, e.clasificacion, e.motivo, e.vigente_desde, e.vigente_hasta,
        e.permanente, e.creado_por, e.creado_en, e.revocado_por, e.revocado_en,
        r.hasta_efectiva,
        CASE WHEN e.revocado_en IS NOT NULL                       THEN 'REVOCADA'
             WHEN e.vigente_hasta < h.hoy                         THEN 'VENCIDA'
             WHEN e.vigente_hasta <= DATEADD(DAY, 14, h.hoy)      THEN 'POR_VENCER'
             ELSE                                                      'VIGENTE' END AS estado,
        COALESCE(e.modificado_en, e.revocado_en, e.creado_en) AS ultimo_cambio
FROM    dbo.excepcion e
CROSS APPLY (SELECT CAST(DATEADD(HOUR, -4, SYSUTCDATETIME()) AS DATE) AS hoy) h
CROSS APPLY (SELECT CASE WHEN e.revocado_en IS NULL THEN e.vigente_hasta
                         WHEN e.vigente_hasta IS NULL
                              OR DATEADD(DAY, -1, CAST(DATEADD(HOUR, -4, e.revocado_en) AS DATE)) < e.vigente_hasta
                              THEN DATEADD(DAY, -1, CAST(DATEADD(HOUR, -4, e.revocado_en) AS DATE))
                         ELSE e.vigente_hasta END AS hasta_efectiva) r;
GO
/* Permisos. svc_aiops_gestion (fase E2) no tiene DELETE en ninguna tabla; los eventos son solo de insercion.
   SELECT sobre dbo.excepcion hace falta para el UPDATE ... WHERE de revocar y extender. */
IF USER_ID('svc_aiops_lectura') IS NOT NULL
    GRANT SELECT ON dbo.vw_excepcion TO svc_aiops_lectura;
IF USER_ID('svc_aiops_gestion') IS NOT NULL
BEGIN
    GRANT SELECT, INSERT, UPDATE ON dbo.excepcion TO svc_aiops_gestion;
    GRANT INSERT ON dbo.excepcion_evento TO svc_aiops_gestion;
END
GO
