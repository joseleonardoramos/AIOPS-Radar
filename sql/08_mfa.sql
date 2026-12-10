/* =====================================================================
   08 - CUMPLIMIENTO MFA POR TENANT (Entra ID)            Base: AIOPS
   Idempotente: se puede ejecutar varias veces. No toca las tablas ni vistas existentes.
   ORDEN: despues de 10_excepciones.sql (vw_mfa_detalle lee dbo.vw_excepcion).
   Alcance del indicador: usuarios HABILITADOS y que NO son invitados (Guest).
   Cumple = isMfaCapable de Graph (tiene un metodo fuerte registrado y permitido por la politica).
   ===================================================================== */
USE AIOPS;
GO
IF OBJECT_ID('dbo.mfa_usuarios', 'U') IS NULL
CREATE TABLE dbo.mfa_usuarios (
    snapshot_date          DATE           NOT NULL,
    tenant                 VARCHAR(40)    NOT NULL,
    tenant_nombre          NVARCHAR(80)   NOT NULL,
    user_id                VARCHAR(36)    NOT NULL,
    upn                    NVARCHAR(256)  NOT NULL,
    nombre                 NVARCHAR(256)  NULL,
    tipo_usuario           VARCHAR(20)    NOT NULL,      -- Member | Guest
    habilitado             BIT            NOT NULL,
    sincronizado_ad        BIT            NOT NULL,
    es_admin               BIT            NOT NULL,
    mfa_registrado         BIT            NOT NULL,
    mfa_capaz              BIT            NOT NULL,
    sin_contrasena         BIT            NOT NULL,
    metodo_predeterminado  VARCHAR(60)    NULL,
    metodos                NVARCHAR(400)  NULL,          -- lista separada por comas
    sin_datos_registro     BIT            NOT NULL,      -- el usuario no aparece en el informe de registro
    registro_actualizado   DATETIME2(0)   NULL,
    cargado_en             DATETIME2(0)   NOT NULL CONSTRAINT DF_mfa_usuarios_cargado DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_mfa_usuarios PRIMARY KEY CLUSTERED (snapshot_date, tenant, user_id)
);
GO
/* alcance_ad: en_alcance | ad_deshabilitado | ad_fuera_de_ou | solo_nube (CLAUDE §9.3.1). NULL = snapshot anterior. */
IF COL_LENGTH('dbo.mfa_usuarios', 'alcance_ad') IS NULL
    ALTER TABLE dbo.mfa_usuarios ADD alcance_ad VARCHAR(20) NULL;
GO
/* estado_mfa: perUserMfaState de Graph (disabled | enabled | enforced) o 'desconocido' si no se pudo leer. NULL = snapshot anterior.
   Cumple = metodo fuerte registrado Y estado enabled/enforced (CLAUDE §9.3.1 punto 2). */
IF COL_LENGTH('dbo.mfa_usuarios', 'estado_mfa') IS NULL
    ALTER TABLE dbo.mfa_usuarios ADD estado_mfa VARCHAR(20) NULL;
GO
/* con_licencia y creado_en (Graph assignedLicenses y createdDateTime): ayudan a revisar los usuarios solo en la nube.
   Entra ID sin P1 no entrega el ultimo inicio de sesion (signInActivity da 403), asi que no hay columna de actividad. */
IF COL_LENGTH('dbo.mfa_usuarios', 'con_licencia') IS NULL
    ALTER TABLE dbo.mfa_usuarios ADD con_licencia BIT NULL;
GO
IF COL_LENGTH('dbo.mfa_usuarios', 'creado_en') IS NULL
    ALTER TABLE dbo.mfa_usuarios ADD creado_en DATETIME2(0) NULL;
GO
/* cargo y departamento (Graph jobTitle y department): para ordenar y repartir el trabajo por area. NULL = sin dato en Entra. */
IF COL_LENGTH('dbo.mfa_usuarios', 'cargo') IS NULL
    ALTER TABLE dbo.mfa_usuarios ADD cargo NVARCHAR(256) NULL;
GO
IF COL_LENGTH('dbo.mfa_usuarios', 'departamento') IS NULL
    ALTER TABLE dbo.mfa_usuarios ADD departamento NVARCHAR(256) NULL;
GO
/* tipo_buzon: userPurpose de Exchange (user | shared | room | equipment | others | linked), 'sin_buzon' o 'desconocido'.
   shared, room, equipment y others no son personas: salen del indicador y de "solo nube" (CLAUDE §9.3.1 punto 5). NULL = snapshot anterior. */
IF COL_LENGTH('dbo.mfa_usuarios', 'tipo_buzon') IS NULL
    ALTER TABLE dbo.mfa_usuarios ADD tipo_buzon VARCHAR(20) NULL;
GO
CREATE OR ALTER VIEW dbo.vw_mfa_detalle AS
SELECT  snapshot_date, tenant, tenant_nombre, user_id, upn, nombre, tipo_usuario, habilitado, sincronizado_ad, es_admin,
        mfa_registrado, mfa_capaz, sin_contrasena, metodo_predeterminado, metodos, sin_datos_registro, registro_actualizado, cargado_en,
        alcance_ad, estado_mfa, con_licencia, creado_en, cargo, departamento, tipo_buzon,
        CAST(CASE WHEN tipo_buzon IN ('shared', 'room', 'equipment', 'others') THEN 1 ELSE 0 END AS BIT) AS buzon_no_personal,
        /* solo_nube_revisar: persona activa solo en la nube (seccion aparte del indicador, sin buzones no personales) */
        CAST(CASE WHEN habilitado = 1 AND tipo_usuario <> 'Guest' AND alcance_ad = 'solo_nube' AND x.id IS NULL
                       AND (tipo_buzon IS NULL OR tipo_buzon NOT IN ('shared', 'room', 'equipment', 'others')) THEN 1 ELSE 0 END AS BIT) AS solo_nube_revisar,
        /* causa_sin_mfa: por que no cumple MFA (NULL si cumple): sin_metodo | sin_registrar (Enabled sin completar registro) | estado_off (metodo registrado, MFA por usuario desactivado o sin leer) */
        CASE WHEN mfa_capaz = 1 AND (estado_mfa IS NULL OR estado_mfa IN ('enabled', 'enforced')) THEN NULL
             WHEN mfa_capaz = 1                                 THEN 'estado_off'
             WHEN estado_mfa IN ('enabled', 'enforced')         THEN 'sin_registrar'
             ELSE                                                    'sin_metodo' END AS causa_sin_mfa,
        CAST(CASE WHEN habilitado = 1 AND tipo_usuario <> 'Guest' AND (alcance_ad IS NULL OR alcance_ad = 'en_alcance') AND x.id IS NULL
                       AND (tipo_buzon IS NULL OR tipo_buzon NOT IN ('shared', 'room', 'equipment', 'others')) THEN 1 ELSE 0 END AS BIT) AS en_alcance,
        CAST(CASE WHEN habilitado = 1 AND tipo_usuario <> 'Guest' AND (alcance_ad IS NULL OR alcance_ad = 'en_alcance') AND mfa_capaz = 1 AND x.id IS NULL
                       AND (tipo_buzon IS NULL OR tipo_buzon NOT IN ('shared', 'room', 'equipment', 'others'))
                       AND (estado_mfa IS NULL OR estado_mfa IN ('enabled', 'enforced')) THEN 1 ELSE 0 END AS BIT) AS cumple,
        /* mfa_ok: mismo criterio de MFA que cumple, sin exigir estar en alcance (se usa para los usuarios solo en la nube) */
        CAST(CASE WHEN mfa_capaz = 1 AND (estado_mfa IS NULL OR estado_mfa IN ('enabled', 'enforced')) THEN 1 ELSE 0 END AS BIT) AS mfa_ok,
        CASE WHEN tipo_usuario = 'Guest'          THEN 'Excluido: invitado'
             WHEN x.id IS NOT NULL                THEN 'Excluido por excepcion (' + x.clasificacion + ')'
             WHEN tipo_buzon IN ('shared', 'room', 'equipment', 'others') THEN 'Excluido: buzon no personal (compartido, sala, recurso o reservas)'
             WHEN alcance_ad = 'solo_nube'        THEN 'Excluido: solo en la nube (revisar)'
             WHEN alcance_ad IN ('ad_fuera_de_ou', 'ad_deshabilitado') THEN 'Excluido: fuera de la OU o deshabilitado en AD'
             WHEN habilitado = 0                  THEN 'Excluido: deshabilitado'
             WHEN mfa_capaz = 1 AND (estado_mfa IS NULL OR estado_mfa IN ('enabled', 'enforced')) THEN 'Cumple'
             WHEN mfa_capaz = 1 AND estado_mfa = 'disabled'   THEN 'Metodo registrado, pero MFA por usuario desactivado'
             WHEN mfa_capaz = 1                   THEN 'Metodo registrado, estado MFA por usuario sin leer'
             WHEN sin_datos_registro = 1          THEN 'Sin datos en el informe de registro'
             WHEN mfa_registrado = 1              THEN 'Registrado, pero sin metodo fuerte permitido'
             WHEN estado_mfa IN ('enabled', 'enforced') THEN 'MFA habilitado, registro sin completar'
             ELSE                                      'Sin MFA registrado' END AS motivo,
        x.id AS excepcion_id, x.clasificacion AS excepcion_clasificacion
FROM    dbo.mfa_usuarios m
/* Excepcion de MFA vigente en la fecha del snapshot (10_excepciones.sql): clave = UPN, por tenant */
OUTER APPLY (SELECT TOP (1) e.id, e.clasificacion
             FROM dbo.vw_excepcion e
             WHERE e.tipo_objeto = 'USUARIO' AND e.afecta = 'mfa' AND e.tenant = m.tenant AND e.clave = m.upn
               AND m.snapshot_date BETWEEN e.vigente_desde AND COALESCE(e.hasta_efectiva, '9999-12-31')
             ORDER BY e.id DESC) x;
GO
CREATE OR ALTER VIEW dbo.vw_mfa_kpi AS
SELECT  snapshot_date, tenant, MAX(tenant_nombre) AS tenant_nombre,
        COUNT(*)                                                                         AS total_usuarios,
        SUM(CASE WHEN tipo_usuario = 'Guest' THEN 1 ELSE 0 END)                          AS invitados,
        SUM(CASE WHEN tipo_usuario <> 'Guest' AND habilitado = 0 THEN 1 ELSE 0 END)      AS deshabilitados,
        SUM(CAST(en_alcance AS INT))                                                     AS en_alcance,
        SUM(CAST(cumple AS INT))                                                         AS cumplen,
        SUM(CASE WHEN en_alcance = 1 AND cumple = 0 THEN 1 ELSE 0 END)                   AS sin_mfa,
        SUM(CASE WHEN en_alcance = 1 AND mfa_registrado = 1 THEN 1 ELSE 0 END)           AS registrados,
        SUM(CASE WHEN en_alcance = 1 AND es_admin = 1 THEN 1 ELSE 0 END)                 AS admins,
        /* un administrador fuera del % (solo en la nube o cuenta no personal) sigue visible si no tiene MFA */
        SUM(CASE WHEN es_admin = 1 AND ((en_alcance = 1 AND cumple = 0) OR (solo_nube_revisar = 1 AND mfa_ok = 0) OR (mfa_ok = 0 AND habilitado = 1 AND tipo_usuario <> 'Guest'
                 AND excepcion_clasificacion IN ('cuenta_servicio', 'cuenta_tecnica', 'cuenta_compartida', 'break_glass', 'otro'))) THEN 1 ELSE 0 END) AS admins_sin_mfa,
        /* cuentas no personales por clase (excepcion USUARIO/mfa), fuera del indicador */
        SUM(CASE WHEN habilitado = 1 AND tipo_usuario <> 'Guest' AND excepcion_clasificacion = 'cuenta_servicio'   THEN 1 ELSE 0 END) AS cta_servicio,
        SUM(CASE WHEN habilitado = 1 AND tipo_usuario <> 'Guest' AND excepcion_clasificacion = 'cuenta_tecnica'    THEN 1 ELSE 0 END) AS cta_tecnica,
        SUM(CASE WHEN habilitado = 1 AND tipo_usuario <> 'Guest' AND excepcion_clasificacion = 'cuenta_compartida' THEN 1 ELSE 0 END) AS cta_compartida,
        SUM(CASE WHEN habilitado = 1 AND tipo_usuario <> 'Guest' AND excepcion_clasificacion = 'break_glass'       THEN 1 ELSE 0 END) AS cta_break_glass,
        SUM(CASE WHEN habilitado = 1 AND tipo_usuario <> 'Guest' AND excepcion_clasificacion = 'otro'              THEN 1 ELSE 0 END) AS cta_otra,
        SUM(CASE WHEN es_admin = 1 AND mfa_ok = 0 AND habilitado = 1 AND tipo_usuario <> 'Guest'
                 AND excepcion_clasificacion IN ('cuenta_servicio', 'cuenta_tecnica', 'cuenta_compartida', 'break_glass', 'otro') THEN 1 ELSE 0 END) AS cta_admins_sin_mfa,
        SUM(CASE WHEN en_alcance = 1 AND sin_contrasena = 1 THEN 1 ELSE 0 END)           AS sin_contrasena,
        SUM(CASE WHEN solo_nube_revisar = 1 THEN 1 ELSE 0 END)                  AS solo_nube,
        SUM(CASE WHEN solo_nube_revisar = 1 AND con_licencia = 1 THEN 1 ELSE 0 END) AS solo_nube_con_licencia,
        SUM(CASE WHEN solo_nube_revisar = 1 AND mfa_ok = 1 THEN 1 ELSE 0 END)   AS solo_nube_con_mfa,
        SUM(CASE WHEN solo_nube_revisar = 1 AND mfa_ok = 0 THEN 1 ELSE 0 END)   AS solo_nube_sin_mfa,
        CAST(ROUND(100.0 * SUM(CASE WHEN solo_nube_revisar = 1 AND mfa_ok = 1 THEN 1 ELSE 0 END)
                   / NULLIF(SUM(CASE WHEN solo_nube_revisar = 1 THEN 1 ELSE 0 END), 0), 2) AS DECIMAL(5,2)) AS solo_nube_mfa_pct,
        SUM(CASE WHEN en_alcance = 1 AND causa_sin_mfa = 'sin_metodo'    THEN 1 ELSE 0 END)   AS sin_mfa_sin_metodo,
        SUM(CASE WHEN en_alcance = 1 AND causa_sin_mfa = 'sin_registrar' THEN 1 ELSE 0 END)   AS sin_mfa_sin_registrar,
        SUM(CASE WHEN en_alcance = 1 AND causa_sin_mfa = 'estado_off'    THEN 1 ELSE 0 END)   AS sin_mfa_estado_off,
        SUM(CASE WHEN solo_nube_revisar = 1 AND causa_sin_mfa = 'sin_metodo'    THEN 1 ELSE 0 END) AS solo_nube_sin_metodo,
        SUM(CASE WHEN solo_nube_revisar = 1 AND causa_sin_mfa = 'sin_registrar' THEN 1 ELSE 0 END) AS solo_nube_sin_registrar,
        SUM(CASE WHEN solo_nube_revisar = 1 AND causa_sin_mfa = 'estado_off'    THEN 1 ELSE 0 END) AS solo_nube_estado_off,
        SUM(CASE WHEN habilitado = 1 AND tipo_usuario <> 'Guest' AND buzon_no_personal = 1 THEN 1 ELSE 0 END)     AS buzones_no_personales,
        /* P2-22: deshabilitada en Entra con licencia asignada = licencia pagada sin uso (alerta de costo, fuera del indicador) */
        SUM(CASE WHEN habilitado = 0 AND con_licencia = 1 THEN 1 ELSE 0 END)                AS deshabilitados_con_licencia,
        SUM(CASE WHEN habilitado = 1 AND tipo_usuario <> 'Guest' AND excepcion_id IS NOT NULL THEN 1 ELSE 0 END)  AS excluidos_por_excepcion,
        CAST(ROUND(100.0 * SUM(CAST(cumple AS INT)) / NULLIF(SUM(CAST(en_alcance AS INT)), 0), 2) AS DECIMAL(5,2)) AS compliance_pct,
        MAX(cargado_en)                                                                  AS cargado_en
FROM    dbo.vw_mfa_detalle
GROUP BY snapshot_date, tenant;
GO
/* Permisos: el pipeline escribe, el dashboard solo lee vistas (mismos usuarios de 03_usuarios.sql) */
IF USER_ID('svc_aiops_carga') IS NOT NULL
    GRANT SELECT, INSERT, DELETE ON dbo.mfa_usuarios TO svc_aiops_carga;
IF USER_ID('svc_aiops_lectura') IS NOT NULL
BEGIN
    GRANT SELECT ON dbo.vw_mfa_detalle TO svc_aiops_lectura;
    GRANT SELECT ON dbo.vw_mfa_kpi     TO svc_aiops_lectura;
END
GO
