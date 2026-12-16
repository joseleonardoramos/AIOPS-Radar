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
    ('vw_estado_pipeline', 'ultima_carga'),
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
    ('vw_compliance_detalle', 'excepcion_id'),
    ('vw_compliance_detalle', 'excepcion_clasificacion'),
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
    ('vw_compliance_kpi', 'excluidos_por_excepcion'),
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
    ('vw_diferencias_inventario', 'patch_sin_agente_real'),
    ('vw_parches_estado', 'ultimo_snapshot'),
    ('vw_parches_estado', 'dias_historico'),
    ('vw_parches_estado', 'ultima_carga'),
    ('vw_parches_detalle', 'snapshot_date'),
    ('vw_parches_detalle', 'host'),
    ('vw_parches_detalle', 'resource_id'),
    ('vw_parches_detalle', 'tipo_equipo'),
    ('vw_parches_detalle', 'en_ad'),
    ('vw_parches_detalle', 'ad_vigente'),
    ('vw_parches_detalle', 'es_legacy'),
    ('vw_parches_detalle', 'legacy_motivo'),
    ('vw_parches_detalle', 'sistema_operativo'),
    ('vw_parches_detalle', 'ultimo_escaneo'),
    ('vw_parches_detalle', 'dias_sin_escaneo'),
    ('vw_parches_detalle', 'escaneo_estado'),
    ('vw_parches_detalle', 'salud_pmp'),
    ('vw_parches_detalle', 'estado_parches'),
    ('vw_parches_detalle', 'dias_atraso'),
    ('vw_parches_detalle', 'estado_parches_con_net'),
    ('vw_parches_detalle', 'dias_atraso_con_net'),
    ('vw_parches_detalle', 'kb_pendiente_mas_antiguo'),
    ('vw_parches_detalle', 'fecha_pendiente_mas_antiguo'),
    ('vw_parches_detalle', 'pend_cuentan'),
    ('vw_parches_detalle', 'pend_net'),
    ('vw_parches_detalle', 'pend_terceros'),
    ('vw_parches_detalle', 'pend_otros'),
    ('vw_parches_detalle', 'pend_reinicio'),
    ('vw_parches_detalle', 'errores_instalacion'),
    ('vw_parches_detalle', 'ultima_vez_parchado'),
    ('vw_parches_detalle', 'cargado_en'),
    ('vw_parches_detalle', 'en_indicador'),
    ('vw_parches_detalle', 'cumple'),
    ('vw_parches_detalle', 'cumple_con_net'),
    ('vw_parches_detalle', 'excepcion_id'),
    ('vw_parches_detalle', 'excepcion_clasificacion'),
    ('vw_parches_kpi', 'snapshot_date'),
    ('vw_parches_kpi', 'tipo_equipo'),
    ('vw_parches_kpi', 'en_indicador'),
    ('vw_parches_kpi', 'cumplen'),
    ('vw_parches_kpi', 'incumplen'),
    ('vw_parches_kpi', 'compliance_pct'),
    ('vw_parches_kpi', 'cumplen_con_net'),
    ('vw_parches_kpi', 'compliance_pct_con_net'),
    ('vw_parches_kpi', 'atrasados'),
    ('vw_parches_kpi', 'muy_atrasados'),
    ('vw_parches_kpi', 'desconocidos'),
    ('vw_parches_kpi', 'legacy'),
    ('vw_parches_kpi', 'cargado_en'),
    ('vw_parches_kpi', 'excluidos_por_excepcion'),
    ('vw_parches_pendientes', 'snapshot_date'),
    ('vw_parches_pendientes', 'host'),
    ('vw_parches_pendientes', 'resource_id'),
    ('vw_parches_pendientes', 'patch_id'),
    ('vw_parches_pendientes', 'kb'),
    ('vw_parches_pendientes', 'titulo'),
    ('vw_parches_pendientes', 'fabricante'),
    ('vw_parches_pendientes', 'tipo_actualizacion'),
    ('vw_parches_pendientes', 'gravedad'),
    ('vw_parches_pendientes', 'boletin'),
    ('vw_parches_pendientes', 'publicado'),
    ('vw_parches_pendientes', 'dias_desde_publicacion'),
    ('vw_parches_pendientes', 'cuenta_indicador'),
    ('vw_parches_pendientes', 'cuenta_indicador_con_net'),
    ('vw_parches_pendientes', 'es_net'),
    ('vw_parches_pendientes', 'es_acumulativo'),
    ('vw_parches_pendientes', 'aprobado'),
    ('vw_parches_pendientes', 'reinicio'),
    ('vw_parches_pendientes', 'codigo_error'),
    ('vw_parches_pendientes', 'cve'),
    ('vw_parches_pendientes', 'cargado_en'),
    ('vw_parches_legacy', 'snapshot_date'),
    ('vw_parches_legacy', 'host'),
    ('vw_parches_legacy', 'tipo_equipo'),
    ('vw_parches_legacy', 'sistema_operativo'),
    ('vw_parches_legacy', 'legacy_motivo'),
    ('vw_parches_legacy', 'ultimo_escaneo'),
    ('vw_parches_legacy', 'dias_sin_escaneo'),
    ('vw_parches_legacy', 'dias_atraso'),
    ('vw_parches_legacy', 'dias_atraso_con_net'),
    ('vw_parches_legacy', 'pend_cuentan'),
    ('vw_parches_legacy', 'kb_pendiente_mas_antiguo'),
    ('vw_parches_legacy', 'fecha_pendiente_mas_antiguo'),
    ('vw_parches_por_kb', 'snapshot_date'),
    ('vw_parches_por_kb', 'kb'),
    ('vw_parches_por_kb', 'titulo'),
    ('vw_parches_por_kb', 'gravedad'),
    ('vw_parches_por_kb', 'equipos_afectados'),
    ('vw_parches_por_kb', 'publicado'),
    ('vw_excepcion', 'id'),
    ('vw_excepcion', 'tipo_objeto'),
    ('vw_excepcion', 'clave'),
    ('vw_excepcion', 'tenant'),
    ('vw_excepcion', 'afecta'),
    ('vw_excepcion', 'clasificacion'),
    ('vw_excepcion', 'motivo'),
    ('vw_excepcion', 'vigente_desde'),
    ('vw_excepcion', 'vigente_hasta'),
    ('vw_excepcion', 'permanente'),
    ('vw_excepcion', 'creado_por'),
    ('vw_excepcion', 'creado_en'),
    ('vw_excepcion', 'revocado_por'),
    ('vw_excepcion', 'revocado_en'),
    ('vw_excepcion', 'hasta_efectiva'),
    ('vw_excepcion', 'estado'),
    ('vw_excepcion', 'ultimo_cambio'),
    -- Seguimiento de riesgos (11_riesgo.sql)
    ('vw_riesgo_seguimiento', 'problema'),
    ('vw_riesgo_seguimiento', 'tenant'),
    ('vw_riesgo_seguimiento', 'caso'),
    ('vw_riesgo_seguimiento', 'racha'),
    ('vw_riesgo_seguimiento', 'responsable'),
    ('vw_riesgo_seguimiento', 'estado'),
    ('vw_riesgo_seguimiento', 'fecha'),
    ('vw_riesgo_seguimiento', 'nota'),
    ('vw_riesgo_seguimiento', 'quitado'),
    ('vw_riesgo_seguimiento', 'creado_por'),
    ('vw_riesgo_seguimiento', 'creado_en'),
    -- MFA (08_mfa.sql)
    ('vw_mfa_kpi', 'snapshot_date'),
    ('vw_mfa_kpi', 'tenant'),
    ('vw_mfa_kpi', 'tenant_nombre'),
    ('vw_mfa_kpi', 'total_usuarios'),
    ('vw_mfa_kpi', 'invitados'),
    ('vw_mfa_kpi', 'deshabilitados'),
    ('vw_mfa_kpi', 'en_alcance'),
    ('vw_mfa_kpi', 'cumplen'),
    ('vw_mfa_kpi', 'sin_mfa'),
    ('vw_mfa_kpi', 'registrados'),
    ('vw_mfa_kpi', 'admins'),
    ('vw_mfa_kpi', 'admins_sin_mfa'),
    ('vw_mfa_kpi', 'cta_servicio'),
    ('vw_mfa_kpi', 'cta_tecnica'),
    ('vw_mfa_kpi', 'cta_compartida'),
    ('vw_mfa_kpi', 'cta_break_glass'),
    ('vw_mfa_kpi', 'cta_otra'),
    ('vw_mfa_kpi', 'cta_admins_sin_mfa'),
    ('vw_mfa_detalle', 'excepcion_clasificacion'),
    ('vw_mfa_kpi', 'sin_contrasena'),
    ('vw_mfa_kpi', 'solo_nube'),
    ('vw_mfa_kpi', 'solo_nube_con_licencia'),
    ('vw_mfa_kpi', 'solo_nube_con_mfa'),
    ('vw_mfa_kpi', 'solo_nube_sin_mfa'),
    ('vw_mfa_kpi', 'solo_nube_mfa_pct'),
    ('vw_mfa_kpi', 'sin_mfa_sin_metodo'),
    ('vw_mfa_kpi', 'sin_mfa_sin_registrar'),
    ('vw_mfa_kpi', 'sin_mfa_estado_off'),
    ('vw_mfa_kpi', 'solo_nube_sin_metodo'),
    ('vw_mfa_kpi', 'solo_nube_sin_registrar'),
    ('vw_mfa_kpi', 'solo_nube_estado_off'),
    ('vw_mfa_kpi', 'buzones_no_personales'),
    ('vw_mfa_kpi', 'deshabilitados_con_licencia'),
    ('vw_mfa_kpi', 'compliance_pct'),
    ('vw_mfa_detalle', 'snapshot_date'),
    ('vw_mfa_detalle', 'cargado_en'),
    ('vw_mfa_detalle', 'tenant'),
    ('vw_mfa_detalle', 'tenant_nombre'),
    ('vw_mfa_detalle', 'upn'),
    ('vw_mfa_detalle', 'nombre'),
    ('vw_mfa_detalle', 'tipo_usuario'),
    ('vw_mfa_detalle', 'habilitado'),
    ('vw_mfa_detalle', 'sincronizado_ad'),
    ('vw_mfa_detalle', 'es_admin'),
    ('vw_mfa_detalle', 'mfa_registrado'),
    ('vw_mfa_detalle', 'mfa_capaz'),
    ('vw_mfa_detalle', 'sin_contrasena'),
    ('vw_mfa_detalle', 'metodo_predeterminado'),
    ('vw_mfa_detalle', 'metodos'),
    ('vw_mfa_detalle', 'sin_datos_registro'),
    ('vw_mfa_detalle', 'en_alcance'),
    ('vw_mfa_detalle', 'cumple'),
    ('vw_mfa_detalle', 'motivo'),
    ('vw_mfa_detalle', 'alcance_ad'),
    ('vw_mfa_detalle', 'con_licencia'),
    ('vw_mfa_detalle', 'creado_en'),
    ('vw_mfa_detalle', 'mfa_ok'),
    ('vw_mfa_detalle', 'cargo'),
    ('vw_mfa_detalle', 'departamento'),
    ('vw_mfa_detalle', 'causa_sin_mfa'),
    ('vw_mfa_detalle', 'tipo_buzon'),
    ('vw_mfa_detalle', 'buzon_no_personal');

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
        SET @detalle = CASE WHEN @vista LIKE 'vw[_]mfa[_]%' THEN 'La vista no existe: ejecuta sql/08_mfa.sql'
                            WHEN @vista LIKE 'vw[_]parches[_]%' THEN 'La vista no existe: ejecuta sql/09_parches.sql'
                            WHEN @vista = 'vw_excepcion' THEN 'La vista no existe: ejecuta sql/10_excepciones.sql'
                            WHEN @vista = 'vw_riesgo_seguimiento' THEN 'La vista no existe: ejecuta sql/11_riesgo.sql'
                            ELSE 'La vista no existe: ejecuta sql/05_compliance.sql y sql/06_estado_pipeline.sql' END;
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
