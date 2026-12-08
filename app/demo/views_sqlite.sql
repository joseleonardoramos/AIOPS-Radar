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

-- Excepciones: emulacion de sql/10_excepciones.sql (tabla y vista; las reglas CHECK viven en el T-SQL)
CREATE TABLE excepcion (
    id INTEGER PRIMARY KEY AUTOINCREMENT, tipo_objeto TEXT NOT NULL, clave TEXT NOT NULL, tenant TEXT, afecta TEXT NOT NULL,
    clasificacion TEXT NOT NULL, motivo TEXT NOT NULL, vigente_desde TEXT NOT NULL, vigente_hasta TEXT,
    permanente INTEGER NOT NULL DEFAULT 0, creado_por TEXT NOT NULL, creado_en TEXT NOT NULL DEFAULT (datetime('now')),
    revocado_por TEXT, revocado_en TEXT, modificado_en TEXT
);

CREATE TABLE excepcion_evento (
    id INTEGER PRIMARY KEY AUTOINCREMENT, excepcion_id INTEGER NOT NULL REFERENCES excepcion (id),
    accion TEXT NOT NULL CHECK (accion IN ('crear', 'extender', 'revocar')), antes TEXT, despues TEXT, motivo TEXT,
    actor TEXT NOT NULL, request_id TEXT, registrado_en TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE VIEW vw_excepcion AS
SELECT e.id, e.tipo_objeto, e.clave, e.tenant, e.afecta, e.clasificacion, e.motivo, e.vigente_desde, e.vigente_hasta,
    e.permanente, e.creado_por, e.creado_en, e.revocado_por, e.revocado_en,
    CASE WHEN e.revocado_en IS NULL THEN e.vigente_hasta
         WHEN e.vigente_hasta IS NULL OR date(e.revocado_en, '-4 hours', '-1 day') < e.vigente_hasta
              THEN date(e.revocado_en, '-4 hours', '-1 day')
         ELSE e.vigente_hasta END AS hasta_efectiva,
    CASE WHEN e.revocado_en IS NOT NULL THEN 'REVOCADA'
         WHEN e.vigente_hasta < date('now', '-4 hours') THEN 'VENCIDA'
         WHEN e.vigente_hasta <= date('now', '-4 hours', '+14 days') THEN 'POR_VENCER'
         ELSE 'VIGENTE' END AS estado,
    COALESCE(e.modificado_en, e.revocado_en, e.creado_en) AS ultimo_cambio
FROM excepcion e;

CREATE VIEW vw_estado_pipeline AS
SELECT MAX(snapshot_date) AS ultimo, COUNT(DISTINCT snapshot_date) AS dias_historico, COUNT(*) AS filas_totales, MAX(cargado_en) AS ultima_carga FROM inventario_conciliado;

CREATE VIEW vw_compliance_detalle AS
SELECT i.snapshot_date, i.host, i.tipo_equipo, i.ad_ou, i.ad_descripcion AS asignado_a, i.ad_so, i.estado, i.accion,
    CASE WHEN i.en_ad = 1 AND i.ad_vigente = 1 AND x.id IS NULL THEN 1 ELSE 0 END AS en_alcance,
    COALESCE(i.epdr_efectivo, 0) AS protegido_epdr, COALESCE(i.pmp_efectivo, 0) AS gestionado_parches,
    CASE WHEN i.en_ad = 1 AND i.ad_vigente = 1 AND x.id IS NULL AND COALESCE(i.epdr_efectivo,0) = 1 AND COALESCE(i.pmp_efectivo,0) = 1 THEN 1 ELSE 0 END AS cumple,
    CASE WHEN i.en_ad = 1 AND i.ad_vigente = 1 AND x.id IS NULL AND COALESCE(i.epdr_efectivo,0) = 1 THEN 1 ELSE 0 END AS cumple_minimo,
    CASE WHEN x.id IS NOT NULL THEN 'Excluido por excepcion (' || x.clasificacion || ')'
         WHEN i.en_ad = 0 THEN 'Fuera del dominio'
         WHEN i.ad_vigente = 0 THEN 'Fuera de alcance (AD no vigente)'
         WHEN COALESCE(i.epdr_efectivo,0)=0 AND COALESCE(i.pmp_efectivo,0)=0 THEN 'Sin ningun control'
         WHEN COALESCE(i.epdr_efectivo,0)=0 AND i.en_epdr = 0 THEN 'Sin agente EPDR'
         WHEN COALESCE(i.epdr_efectivo,0)=0 THEN 'EPDR sin comunicar'
         WHEN COALESCE(i.pmp_efectivo,0)=0 AND i.en_pmp = 0 THEN 'Sin agente de parches'
         WHEN COALESCE(i.pmp_efectivo,0)=0 AND COALESCE(i.pmp_instalado,0)=0 THEN 'Despliegue de agente fallido'
         WHEN COALESCE(i.pmp_efectivo,0)=0 THEN 'Parches sin comunicar'
         ELSE 'Cumple' END AS motivo_incumplimiento,
    CASE WHEN x.id IS NOT NULL THEN 9
         WHEN i.en_ad = 1 AND i.ad_vigente = 1 AND COALESCE(i.epdr_efectivo,0)=0 AND COALESCE(i.pmp_efectivo,0)=0 THEN 1
         WHEN i.en_ad = 1 AND i.ad_vigente = 1 AND COALESCE(i.epdr_efectivo,0)=0 THEN 2
         WHEN i.en_ad = 0 THEN 3
         WHEN i.en_ad = 1 AND i.ad_vigente = 1 AND COALESCE(i.pmp_efectivo,0)=0 THEN 4
         ELSE 9 END AS severidad,
    i.en_ad, i.en_pmp, i.en_epdr, i.ad_vigente, i.pmp_instalado, i.ad_dias_sin_logon, i.pmp_dias_sin_contacto, i.epdr_dias_sin_ver,
    i.pmp_estado_instalacion, i.epdr_version_agente, i.pmp_version_agente,
    x.id AS excepcion_id, x.clasificacion AS excepcion_clasificacion
FROM inventario_conciliado i
LEFT JOIN vw_excepcion x ON x.id = (
    SELECT e.id FROM vw_excepcion e WHERE e.tipo_objeto = 'EQUIPO' AND e.afecta = 'compliance' AND e.clave = i.host
      AND i.snapshot_date BETWEEN e.vigente_desde AND COALESCE(e.hasta_efectiva, '9999-12-31')
    ORDER BY e.id DESC LIMIT 1);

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
    COUNT(*) AS total_inventario,
    SUM(CASE WHEN excepcion_id IS NOT NULL AND en_ad = 1 AND ad_vigente = 1 THEN 1 ELSE 0 END) AS excluidos_por_excepcion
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

-- Parches: emulacion de sql/09_parches.sql (mismas columnas y misma logica de agregacion; el calculo de estados vive en Python)
CREATE TABLE parches_equipo (
    snapshot_date TEXT NOT NULL, host TEXT NOT NULL, resource_id TEXT NOT NULL, tipo_equipo TEXT,
    en_ad INTEGER NOT NULL, ad_vigente INTEGER NOT NULL, es_legacy INTEGER NOT NULL, legacy_motivo TEXT, sistema_operativo TEXT,
    ultimo_escaneo TEXT, dias_sin_escaneo INTEGER, escaneo_estado INTEGER, salud_pmp INTEGER, estado_parches TEXT, dias_atraso INTEGER,
    estado_parches_con_net TEXT, dias_atraso_con_net INTEGER, kb_pendiente_mas_antiguo TEXT, fecha_pendiente_mas_antiguo TEXT,
    pend_cuentan INTEGER NOT NULL, pend_net INTEGER NOT NULL, pend_terceros INTEGER NOT NULL, pend_otros INTEGER NOT NULL,
    pend_reinicio INTEGER NOT NULL, errores_instalacion INTEGER NOT NULL, ultima_vez_parchado TEXT,
    cargado_en TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (snapshot_date, host)
);

CREATE TABLE parches_pendientes (
    snapshot_date TEXT NOT NULL, host TEXT NOT NULL, resource_id TEXT NOT NULL, patch_id TEXT NOT NULL, kb TEXT, titulo TEXT,
    fabricante TEXT, tipo_actualizacion TEXT, gravedad TEXT, boletin TEXT, publicado TEXT, dias_desde_publicacion INTEGER,
    cuenta_indicador INTEGER NOT NULL, cuenta_indicador_con_net INTEGER NOT NULL, es_net INTEGER NOT NULL, es_acumulativo INTEGER NOT NULL,
    aprobado TEXT, reinicio TEXT, codigo_error TEXT, cve TEXT, cargado_en TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (snapshot_date, host, patch_id)
);

CREATE VIEW vw_parches_estado AS
SELECT MAX(snapshot_date) AS ultimo_snapshot, COUNT(DISTINCT snapshot_date) AS dias_historico, MAX(cargado_en) AS ultima_carga
FROM parches_equipo;

CREATE VIEW vw_parches_detalle AS
SELECT p.snapshot_date, p.host, p.resource_id, p.tipo_equipo, p.en_ad, p.ad_vigente, p.es_legacy, p.legacy_motivo, p.sistema_operativo,
    p.ultimo_escaneo, p.dias_sin_escaneo, p.escaneo_estado, p.salud_pmp, p.estado_parches, p.dias_atraso,
    p.estado_parches_con_net, p.dias_atraso_con_net, p.kb_pendiente_mas_antiguo, p.fecha_pendiente_mas_antiguo,
    p.pend_cuentan, p.pend_net, p.pend_terceros, p.pend_otros, p.pend_reinicio, p.errores_instalacion, p.ultima_vez_parchado, p.cargado_en,
    CASE WHEN p.ad_vigente = 1 AND p.es_legacy = 0 AND p.estado_parches IS NOT NULL AND x.id IS NULL THEN 1 ELSE 0 END AS en_indicador,
    CASE WHEN p.ad_vigente = 1 AND p.es_legacy = 0 AND p.estado_parches = 'AL_DIA' AND x.id IS NULL THEN 1 ELSE 0 END AS cumple,
    CASE WHEN p.ad_vigente = 1 AND p.es_legacy = 0 AND p.estado_parches_con_net = 'AL_DIA' AND x.id IS NULL THEN 1 ELSE 0 END AS cumple_con_net,
    x.id AS excepcion_id, x.clasificacion AS excepcion_clasificacion
FROM parches_equipo p
LEFT JOIN vw_excepcion x ON x.id = (
    SELECT e.id FROM vw_excepcion e WHERE e.tipo_objeto = 'EQUIPO' AND e.afecta = 'parches' AND e.clave = p.host
      AND p.snapshot_date BETWEEN e.vigente_desde AND COALESCE(e.hasta_efectiva, '9999-12-31')
    ORDER BY e.id DESC LIMIT 1);

CREATE VIEW vw_parches_kpi AS
SELECT snapshot_date, tipo_equipo,
    SUM(en_indicador) AS en_indicador,
    SUM(cumple) AS cumplen,
    SUM(en_indicador) - SUM(cumple) AS incumplen,
    ROUND(100.0 * SUM(cumple) / NULLIF(SUM(en_indicador), 0), 2) AS compliance_pct,
    SUM(cumple_con_net) AS cumplen_con_net,
    ROUND(100.0 * SUM(cumple_con_net) / NULLIF(SUM(en_indicador), 0), 2) AS compliance_pct_con_net,
    SUM(CASE WHEN en_indicador = 1 AND estado_parches = 'ATRASADO' THEN 1 ELSE 0 END) AS atrasados,
    SUM(CASE WHEN en_indicador = 1 AND estado_parches = 'MUY_ATRASADO' THEN 1 ELSE 0 END) AS muy_atrasados,
    SUM(CASE WHEN en_indicador = 1 AND estado_parches = 'DESCONOCIDO' THEN 1 ELSE 0 END) AS desconocidos,
    SUM(CASE WHEN ad_vigente = 1 AND es_legacy = 1 THEN 1 ELSE 0 END) AS legacy,
    MAX(cargado_en) AS cargado_en,
    SUM(CASE WHEN excepcion_id IS NOT NULL AND ad_vigente = 1 AND es_legacy = 0 AND estado_parches IS NOT NULL THEN 1 ELSE 0 END) AS excluidos_por_excepcion
FROM vw_parches_detalle GROUP BY snapshot_date, tipo_equipo;

CREATE VIEW vw_parches_pendientes AS
SELECT snapshot_date, host, resource_id, patch_id, kb, titulo, fabricante, tipo_actualizacion, gravedad, boletin, publicado,
    dias_desde_publicacion, cuenta_indicador, cuenta_indicador_con_net, es_net, es_acumulativo, aprobado, reinicio,
    codigo_error, cve, cargado_en
FROM parches_pendientes;

CREATE VIEW vw_parches_legacy AS
SELECT snapshot_date, host, tipo_equipo, sistema_operativo, legacy_motivo, ultimo_escaneo, dias_sin_escaneo,
    dias_atraso, dias_atraso_con_net, pend_cuentan, kb_pendiente_mas_antiguo, fecha_pendiente_mas_antiguo
FROM parches_equipo WHERE es_legacy = 1;

CREATE VIEW vw_parches_por_kb AS
SELECT snapshot_date, kb, MAX(titulo) AS titulo, MAX(gravedad) AS gravedad,
    COUNT(DISTINCT host) AS equipos_afectados, MIN(publicado) AS publicado
FROM parches_pendientes WHERE kb IS NOT NULL GROUP BY snapshot_date, kb;
