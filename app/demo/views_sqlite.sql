-- Emulacion en SQLite de sql/01_tabla.sql + sql/05_compliance.sql + sql/06_estado_pipeline.sql (T-SQL) para el modo demo y las
-- pruebas. Mismas columnas y misma logica de negocio. NO se usa contra SQL Server. Una prueba verifica que no se desvia del T-SQL.

CREATE TABLE inventario_conciliado (
    id INTEGER PRIMARY KEY AUTOINCREMENT, snapshot_date TEXT NOT NULL, host TEXT NOT NULL, estado TEXT NOT NULL, accion TEXT,
    critico INTEGER NOT NULL DEFAULT 0, tipo_equipo TEXT, es_virtual INTEGER,
    en_ad INTEGER NOT NULL DEFAULT 0, en_pmp INTEGER NOT NULL DEFAULT 0, en_epdr INTEGER NOT NULL DEFAULT 0,
    ad_vigente INTEGER, pmp_instalado INTEGER, pmp_efectivo INTEGER, epdr_efectivo INTEGER,
    ad_habilitado INTEGER, ad_dias_sin_logon INTEGER, ad_nunca_logon INTEGER, ad_ou TEXT, ad_so TEXT, ad_descripcion TEXT, ad_object_guid TEXT,
    pmp_resource_id TEXT, pmp_estado_instalacion TEXT, pmp_codigo_instalacion INTEGER, pmp_estado_vivo TEXT, pmp_dias_sin_contacto INTEGER,
    pmp_version_agente TEXT, pmp_oficina TEXT, epdr_device_id TEXT, epdr_dias_sin_ver INTEGER, epdr_version_agente TEXT, epdr_sitio TEXT,
    epdr_ou TEXT, epdr_en_dominio INTEGER, epdr_codigo_licencia INTEGER, epdr_duplicados INTEGER, serial TEXT, ip TEXT,
    cargado_en TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (snapshot_date, host)
);

CREATE VIEW vw_estado_pipeline AS
SELECT MAX(snapshot_date) AS ultimo, COUNT(DISTINCT snapshot_date) AS dias_historico, COUNT(*) AS filas_totales FROM inventario_conciliado;

CREATE VIEW vw_compliance_detalle AS
SELECT i.snapshot_date, i.host, i.tipo_equipo, i.ad_ou, i.ad_descripcion AS asignado_a, i.ad_so, i.estado, i.accion,
    CASE WHEN i.en_ad = 1 AND i.ad_vigente = 1 THEN 1 ELSE 0 END AS en_alcance,
    COALESCE(i.epdr_efectivo, 0) AS protegido_epdr, COALESCE(i.pmp_efectivo, 0) AS gestionado_parches,
    CASE WHEN i.en_ad = 1 AND i.ad_vigente = 1 AND COALESCE(i.epdr_efectivo,0) = 1 AND COALESCE(i.pmp_efectivo,0) = 1 THEN 1 ELSE 0 END AS cumple,
    CASE WHEN i.en_ad = 1 AND i.ad_vigente = 1 AND COALESCE(i.epdr_efectivo,0) = 1 THEN 1 ELSE 0 END AS cumple_minimo,
    CASE WHEN i.en_ad = 0 THEN 'Fuera del dominio'
         WHEN i.ad_vigente = 0 THEN 'Fuera de alcance (AD no vigente)'
         WHEN COALESCE(i.epdr_efectivo,0)=0 AND COALESCE(i.pmp_efectivo,0)=0 THEN 'Sin ningun control'
         WHEN COALESCE(i.epdr_efectivo,0)=0 AND i.en_epdr = 0 THEN 'Sin agente EPDR'
         WHEN COALESCE(i.epdr_efectivo,0)=0 THEN 'EPDR sin comunicar'
         WHEN COALESCE(i.pmp_efectivo,0)=0 AND i.en_pmp = 0 THEN 'Sin agente de parches'
         WHEN COALESCE(i.pmp_efectivo,0)=0 AND COALESCE(i.pmp_instalado,0)=0 THEN 'Despliegue de agente fallido'
         WHEN COALESCE(i.pmp_efectivo,0)=0 THEN 'Parches sin comunicar'
         ELSE 'Cumple' END AS motivo_incumplimiento,
    CASE WHEN i.en_ad = 1 AND i.ad_vigente = 1 AND COALESCE(i.epdr_efectivo,0)=0 AND COALESCE(i.pmp_efectivo,0)=0 THEN 1
         WHEN i.en_ad = 1 AND i.ad_vigente = 1 AND COALESCE(i.epdr_efectivo,0)=0 THEN 2
         WHEN i.en_ad = 0 THEN 3
         WHEN i.en_ad = 1 AND i.ad_vigente = 1 AND COALESCE(i.pmp_efectivo,0)=0 THEN 4
         ELSE 9 END AS severidad,
    i.en_ad, i.en_pmp, i.en_epdr, i.ad_vigente, i.pmp_instalado, i.ad_dias_sin_logon, i.pmp_dias_sin_contacto, i.epdr_dias_sin_ver,
    i.pmp_estado_instalacion, i.epdr_version_agente, i.pmp_version_agente
FROM inventario_conciliado i;

CREATE VIEW vw_compliance_kpi AS
SELECT snapshot_date,
    SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END) AS equipos_en_alcance,
    SUM(CASE WHEN cumple = 1 THEN 1 ELSE 0 END) AS cumplen,
    SUM(CASE WHEN en_alcance = 1 AND cumple = 0 THEN 1 ELSE 0 END) AS incumplen,
    ROUND(100.0 * SUM(CASE WHEN cumple = 1 THEN 1 ELSE 0 END) / NULLIF(SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END), 0), 2) AS compliance_pct,
    ROUND(100.0 * SUM(CASE WHEN cumple_minimo = 1 THEN 1 ELSE 0 END) / NULLIF(SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END), 0), 2) AS proteccion_pct,
    ROUND(100.0 * SUM(CASE WHEN en_alcance = 1 AND gestionado_parches = 1 THEN 1 ELSE 0 END) / NULLIF(SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END), 0), 2) AS parches_pct,
    SUM(CASE WHEN en_ad = 0 THEN 1 ELSE 0 END) AS no_gobernados,
    SUM(CASE WHEN en_ad = 1 AND ad_vigente = 0 THEN 1 ELSE 0 END) AS fuera_de_alcance,
    COUNT(*) AS total_inventario
FROM vw_compliance_detalle GROUP BY snapshot_date;

CREATE VIEW vw_compliance_por_tipo AS
SELECT snapshot_date, COALESCE(tipo_equipo, 'Sin clasificar') AS tipo_equipo,
    SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END) AS en_alcance, SUM(CASE WHEN cumple = 1 THEN 1 ELSE 0 END) AS cumplen,
    SUM(CASE WHEN en_alcance = 1 AND cumple = 0 THEN 1 ELSE 0 END) AS incumplen,
    ROUND(100.0 * SUM(CASE WHEN cumple = 1 THEN 1 ELSE 0 END) / NULLIF(SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END), 0), 2) AS compliance_pct
FROM vw_compliance_detalle GROUP BY snapshot_date, COALESCE(tipo_equipo, 'Sin clasificar');

CREATE VIEW vw_compliance_por_ou AS
SELECT snapshot_date,
    CASE WHEN INSTR(COALESCE(ad_ou,''), '/') > 0 THEN SUBSTR(ad_ou, 1, INSTR(ad_ou, '/') - 1) ELSE COALESCE(NULLIF(ad_ou, ''), 'Sin OU') END AS ou_raiz,
    SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END) AS en_alcance, SUM(CASE WHEN cumple = 1 THEN 1 ELSE 0 END) AS cumplen,
    SUM(CASE WHEN en_alcance = 1 AND cumple = 0 THEN 1 ELSE 0 END) AS incumplen,
    ROUND(100.0 * SUM(CASE WHEN cumple = 1 THEN 1 ELSE 0 END) / NULLIF(SUM(CASE WHEN en_alcance = 1 THEN 1 ELSE 0 END), 0), 2) AS compliance_pct
FROM vw_compliance_detalle
GROUP BY snapshot_date, CASE WHEN INSTR(COALESCE(ad_ou,''), '/') > 0 THEN SUBSTR(ad_ou, 1, INSTR(ad_ou, '/') - 1) ELSE COALESCE(NULLIF(ad_ou, ''), 'Sin OU') END;

CREATE VIEW vw_compliance_motivos AS
SELECT snapshot_date, motivo_incumplimiento, MIN(severidad) AS severidad, COUNT(*) AS equipos,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY snapshot_date), 1) AS pct_del_total
FROM vw_compliance_detalle WHERE en_alcance = 1 AND cumple = 0 GROUP BY snapshot_date, motivo_incumplimiento;

CREATE VIEW vw_compliance_antiguedad AS
WITH ultimo_cumplimiento AS (
    SELECT host, MAX(CASE WHEN cumple = 1 THEN snapshot_date END) AS ultimo_dia_cumplio, MAX(snapshot_date) AS ultimo_snapshot
    FROM vw_compliance_detalle GROUP BY host)
SELECT d.host, d.tipo_equipo, d.ad_ou, d.asignado_a, d.motivo_incumplimiento, d.severidad, d.accion, u.ultimo_dia_cumplio,
    CASE WHEN u.ultimo_dia_cumplio IS NULL THEN CAST(julianday(d.snapshot_date) - julianday((SELECT MIN(snapshot_date) FROM inventario_conciliado)) AS INTEGER)
         ELSE CAST(julianday(d.snapshot_date) - julianday(u.ultimo_dia_cumplio) AS INTEGER) END AS dias_incumpliendo,
    CASE WHEN u.ultimo_dia_cumplio IS NULL THEN 'Nunca ha cumplido'
         WHEN CAST(julianday(d.snapshot_date) - julianday(u.ultimo_dia_cumplio) AS INTEGER) > 30 THEN 'Mas de 30 dias'
         WHEN CAST(julianday(d.snapshot_date) - julianday(u.ultimo_dia_cumplio) AS INTEGER) > 7 THEN '8 a 30 dias'
         ELSE 'Menos de 7 dias' END AS rango_antiguedad
FROM vw_compliance_detalle d JOIN ultimo_cumplimiento u ON u.host = d.host
WHERE d.snapshot_date = (SELECT MAX(snapshot_date) FROM inventario_conciliado) AND d.en_alcance = 1 AND d.cumple = 0;

CREATE VIEW vw_diferencias_inventario AS
SELECT snapshot_date, COUNT(*) AS total_hosts_unicos, SUM(CASE WHEN en_ad = 1 THEN 1 ELSE 0 END) AS en_ad,
    SUM(CASE WHEN en_pmp = 1 THEN 1 ELSE 0 END) AS en_patch_manager, SUM(CASE WHEN en_epdr = 1 THEN 1 ELSE 0 END) AS en_epdr,
    SUM(CASE WHEN en_ad=1 AND en_pmp=1 AND en_epdr=1 THEN 1 ELSE 0 END) AS en_las_tres,
    SUM(CASE WHEN en_ad=1 AND en_pmp=0 THEN 1 ELSE 0 END) AS ad_sin_patch, SUM(CASE WHEN en_ad=1 AND en_epdr=0 THEN 1 ELSE 0 END) AS ad_sin_epdr,
    SUM(CASE WHEN en_ad=0 AND en_pmp=1 THEN 1 ELSE 0 END) AS patch_sin_ad, SUM(CASE WHEN en_ad=0 AND en_epdr=1 THEN 1 ELSE 0 END) AS epdr_sin_ad,
    SUM(CASE WHEN en_pmp=1 AND COALESCE(pmp_instalado,0)=0 THEN 1 ELSE 0 END) AS patch_sin_agente_real
FROM vw_compliance_detalle GROUP BY snapshot_date;
