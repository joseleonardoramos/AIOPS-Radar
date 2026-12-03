/* =====================================================================
   07 - VERIFICAR EL CONTRATO DEL DASHBOARD   (solo lectura: no crea, no modifica, no borra nada)
       sqlcmd -S catsrvdev01.elcatador.local -d AIOPS -U svc_aiops_lectura -P '***' -i sql/07_verificar_contrato.sql
   Ejecutalo con el MISMO usuario que usa el dashboard: asi se comprueban tambien los permisos.

   Resultado 1: una fila por vista con ESTADO = OK | FALTA | SIN_PERMISO (y el detalle del error)
   Resultado 2: columnas que faltan en alguna vista (vacio = todo bien)
   Resultado 3: ultimo snapshot, dias de historico y dias transcurridos desde la ultima carga
   La lista de columnas se genera desde app/repo.py (CONTRATO); una prueba exige que este archivo este sincronizado.
   ===================================================================== */
SET NOCOUNT ON;
USE AIOPS;

DECLARE @esperadas TABLE (vista sysname, columna sysname);
INSERT INTO @esperadas (vista, columna) VALUES
    ('vw_estado_pipeline', 'ultimo'),
    ('vw_estado_pipeline', 'dias_historico'),
    ('vw_estado_pipeline', 'filas_totales'),
    ('vw_compliance_detalle', 'snapshot_date'),
    ('vw_compliance_detalle', 'host'),
    ('vw_compliance_detalle', 'tipo_equipo'),
    ('vw_compliance_detalle', 'ad_ou'),
    ('vw_compliance_detalle', 'asignado_a'),
    ('vw_compliance_detalle', 'ad_so'),
    ('vw_compliance_detalle', 'estado'),
    ('vw_compliance_detalle', 'accion'),
    ('vw_compliance_detalle', 'en_alcance'),
    ('vw_compliance_detalle', 'protegido_epdr'),
    ('vw_compliance_detalle', 'gestionado_parches'),
    ('vw_compliance_detalle', 'cumple'),
    ('vw_compliance_detalle', 'cumple_minimo'),
    ('vw_compliance_detalle', 'motivo_incumplimiento'),
    ('vw_compliance_detalle', 'severidad'),
    ('vw_compliance_detalle', 'en_ad'),
    ('vw_compliance_detalle', 'en_pmp'),
    ('vw_compliance_detalle', 'en_epdr'),
    ('vw_compliance_detalle', 'ad_vigente'),
    ('vw_compliance_detalle', 'pmp_instalado'),
    ('vw_compliance_detalle', 'ad_dias_sin_logon'),
    ('vw_compliance_detalle', 'pmp_dias_sin_contacto'),
    ('vw_compliance_detalle', 'epdr_dias_sin_ver'),
    ('vw_compliance_kpi', 'snapshot_date'),
    ('vw_compliance_kpi', 'equipos_en_alcance'),
    ('vw_compliance_kpi', 'cumplen'),
    ('vw_compliance_kpi', 'incumplen'),
    ('vw_compliance_kpi', 'compliance_pct'),
    ('vw_compliance_kpi', 'proteccion_pct'),
    ('vw_compliance_kpi', 'parches_pct'),
    ('vw_compliance_kpi', 'no_gobernados'),
    ('vw_compliance_kpi', 'fuera_de_alcance'),
    ('vw_compliance_kpi', 'total_inventario'),
    ('vw_compliance_por_tipo', 'snapshot_date'),
    ('vw_compliance_por_tipo', 'tipo_equipo'),
    ('vw_compliance_por_tipo', 'en_alcance'),
    ('vw_compliance_por_tipo', 'cumplen'),
    ('vw_compliance_por_tipo', 'incumplen'),
    ('vw_compliance_por_tipo', 'compliance_pct'),
    ('vw_compliance_por_ou', 'snapshot_date'),
    ('vw_compliance_por_ou', 'ou_raiz'),
    ('vw_compliance_por_ou', 'en_alcance'),
    ('vw_compliance_por_ou', 'cumplen'),
    ('vw_compliance_por_ou', 'incumplen'),
    ('vw_compliance_por_ou', 'compliance_pct'),
    ('vw_compliance_motivos', 'snapshot_date'),
    ('vw_compliance_motivos', 'motivo_incumplimiento'),
    ('vw_compliance_motivos', 'severidad'),
    ('vw_compliance_motivos', 'equipos'),
    ('vw_compliance_motivos', 'pct_del_total'),
    ('vw_diferencias_inventario', 'snapshot_date'),
    ('vw_diferencias_inventario', 'total_hosts_unicos'),
    ('vw_diferencias_inventario', 'en_ad'),
    ('vw_diferencias_inventario', 'en_patch_manager'),
    ('vw_diferencias_inventario', 'en_epdr'),
    ('vw_diferencias_inventario', 'en_las_tres'),
    ('vw_diferencias_inventario', 'ad_sin_patch'),
    ('vw_diferencias_inventario', 'ad_sin_epdr'),
    ('vw_diferencias_inventario', 'patch_sin_ad'),
    ('vw_diferencias_inventario', 'epdr_sin_ad'),
    ('vw_diferencias_inventario', 'patch_sin_agente_real');

DECLARE @res TABLE (vista sysname, estado varchar(16), detalle nvarchar(400));
DECLARE @vista sysname, @estado varchar(16), @detalle nvarchar(400), @sql nvarchar(400);

DECLARE c CURSOR LOCAL FAST_FORWARD FOR SELECT DISTINCT vista FROM @esperadas ORDER BY vista;
OPEN c;
FETCH NEXT FROM c INTO @vista;
WHILE @@FETCH_STATUS = 0
BEGIN
    SET @estado = 'OK';
    SET @detalle = NULL;
    IF OBJECT_ID('dbo.' + @vista, 'V') IS NULL
    BEGIN
        SET @estado = 'FALTA';
        SET @detalle = 'La vista no existe: ejecuta sql/05_compliance.sql y sql/06_estado_pipeline.sql';
    END
    ELSE
    BEGIN
        BEGIN TRY
            SET @sql = N'SELECT TOP (0) * FROM dbo.' + QUOTENAME(@vista);
            EXEC sp_executesql @sql;
        END TRY
        BEGIN CATCH
            SET @estado = 'SIN_PERMISO';
            SET @detalle = LEFT(ERROR_MESSAGE(), 400);
        END CATCH
    END
    INSERT INTO @res (vista, estado, detalle) VALUES (@vista, @estado, @detalle);
    FETCH NEXT FROM c INTO @vista;
END
CLOSE c;
DEALLOCATE c;

SELECT vista, estado, detalle FROM @res ORDER BY vista;

SELECT e.vista, e.columna AS columna_que_falta
FROM   @esperadas e
JOIN   @res r ON r.vista = e.vista AND r.estado = 'OK'
WHERE  NOT EXISTS (SELECT 1 FROM sys.columns c
                   WHERE c.object_id = OBJECT_ID('dbo.' + e.vista) AND c.name = e.columna)
ORDER BY e.vista, e.columna;

IF EXISTS (SELECT 1 FROM @res WHERE vista = 'vw_estado_pipeline' AND estado = 'OK')
    SELECT ultimo AS ultimo_snapshot, dias_historico, filas_totales,
           DATEDIFF(DAY, ultimo, CAST(GETDATE() AS date)) AS dias_desde_la_ultima_carga
    FROM dbo.vw_estado_pipeline;
