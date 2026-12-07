/* 02-data.js · capa de datos (un metodo por endpoint) y drill-down: cada numero abre los equipos que lo componen */
(function (A) {
  'use strict';
  const { CFG, Api, store, html, raw, fmtFecha, controles, sinEPDR, sinParches, daysAgoISO, Modal, isAbort } = A;

  const Data = {
    salud: () => Api.get('/api/salud', null, { force: true }),
    overview: f => Api.get('/api/overview', { fecha: f }, { channel: 'overview' }),            /* KPI + cortes + motivos + antiguedad en UNA llamada */
    tendenciaCorta: dias => Api.get('/api/tendencia-rango', { granularidad: 'dia', desde: daysAgoISO(dias) }, { channel: 'tend' }),
    tendenciaRango: (gran, dias) => Api.get('/api/tendencia-rango', { granularidad: gran, desde: dias > 0 ? daysAgoISO(dias) : null }, { channel: 'evol' }),
    cola: f => Api.get('/api/cola', { fecha: f, limite: CFG.COLA_LIMIT }, { channel: 'cola' }),
    diferencias: f => Api.get('/api/diferencias', { fecha: f }, { channel: 'dif' }),
    noGobernados: f => Api.get('/api/no-gobernados', { fecha: f }, { channel: 'nogob' }),
    higiene: f => Api.get('/api/higiene', { fecha: f, limite: CFG.HIGIENE_LIMIT }, { channel: 'hig' }),
    fechas: () => Api.get('/api/fechas', { limite: 400 }),
    reincidentes: () => Api.get('/api/reincidentes', { limite: 60, minimo_dias: 3 }, { channel: 'reinc' }),
    comparar: (a, b) => Api.get('/api/comparar', { fecha_a: a, fecha_b: b }, { channel: 'cmp' }),
    buscar: q => Api.get('/api/buscar-equipo', { q }, { channel: 'buscar', ttl: 30000 }),
    trayectoria: (host, solo) => Api.get('/api/trayectoria/' + encodeURIComponent(host), { solo_cambios: !!solo }, { channel: 'tray' }),
    equipos: params => Api.get('/api/equipos', params, { channel: 'equipos' }),
  };

  const ctl = v => v === true ? raw('<span style="color:var(--verde)" title="Operativo">✓</span>') : v === false ? raw('<span style="color:var(--rojo)" title="Falta o no comunica">✗</span>') : '—';
  const hostBtn = h => html`<button type="button" class="link mono" data-action="host" data-host="${h}">${h}</button>`;
  const tagPrio = p => html`<span class="etiqueta ${p === 'CRITICO' ? 'e-critico' : p === 'ALTO' ? 'e-alto' : p === 'MEDIO' ? 'e-medio' : 'e-bajo'}">${p}</span>`;
  const diasColor = d => d > 30 ? 'var(--rojo)' : d > 7 ? 'var(--ambar)' : 'var(--gris)';
  const si = c => c === null ? '' : c ? 'Sí' : 'No';

  const COLS_EQUIPO = [
    { key: 'host', label: 'Equipo', width: '1.25fr', html: r => hostBtn(r.host), val: r => r.host },
    { key: 'tipo_equipo', label: 'Tipo', width: '.8fr', val: r => r.tipo_equipo || '—' },
    { key: 'asignado_a', label: 'Asignado a', width: '1.1fr', val: r => r.asignado_a || '—' },
    { key: 'ad_ou', label: 'Unidad organizativa', width: '1.5fr', val: r => r.ad_ou || '—' },
    { key: 'epdr', label: 'EPDR', width: '54px', val: r => si(controles(r).epdr), html: r => ctl(controles(r).epdr), csv: r => si(controles(r).epdr) },
    { key: 'parches', label: 'Parches', width: '64px', val: r => si(controles(r).parches), html: r => ctl(controles(r).parches), csv: r => si(controles(r).parches) },
    { key: 'motivo_incumplimiento', label: 'Motivo', width: '1.4fr', val: r => r.motivo_incumplimiento || (r.cumple === true ? 'Cumple' : '—') },
    { key: 'dias_incumpliendo', label: 'Días', width: '60px', align: 'right', val: r => r.dias_incumpliendo ?? null,
      html: r => r.dias_incumpliendo == null ? '—' : html`<b style="color:${diasColor(r.dias_incumpliendo)}">${r.dias_incumpliendo}</b>` },
  ];
  const COLS_CAMBIOS = [
    { key: 'host', label: 'Equipo', width: '1.3fr', html: r => hostBtn(r.host), val: r => r.host }, { key: 'tipo_equipo', label: 'Tipo', width: '.8fr', val: r => r.tipo_equipo || '—' },
    { key: 'asignado_a', label: 'Asignado a', width: '1.2fr', val: r => r.asignado_a || '—' }, { key: 'estado_inicio', label: 'Estado inicial', width: '1.2fr', val: r => r.estado_inicio || '—' },
    { key: 'estado_fin', label: 'Estado final', width: '1.2fr', val: r => r.estado_fin || '—' },
  ];

  /* Si se mira el snapshot mas reciente y la lista sale de la cola (ya en memoria) se abre al instante; si no, se pide a /api/equipos?fecha= */
  function listado(params, pred) {
    return async () => {
      const f = store.get().fecha;
      if (!f && pred) { try { return (await Data.cola()).filter(pred); } catch (e) { if (isAbort(e)) throw e; } }
      return Data.equipos({ fecha: f, ...params });
    };
  }
  const MODO = { alcance: 'en alcance', cumplen: 'que cumplen', incumplen: 'incumpliendo' };
  const SPECS = {
    'incumplen': () => ({ title: 'Equipos incumpliendo', params: { filtro: 'incumplen' }, pred: () => true }),
    'sin-epdr': () => ({ title: 'Equipos sin EPDR operativo', sub: 'Sin agente instalado o sin comunicar', params: { filtro: 'sin_epdr' }, pred: sinEPDR }),
    'sin-parches': () => ({ title: 'Equipos sin gestión de parches', sub: 'Sin agente de Patch Manager, con despliegue fallido o sin comunicar', params: { filtro: 'sin_parches' }, pred: sinParches }),
    'motivo': arg => ({ title: arg, sub: 'Motivo de incumplimiento', params: { filtro: 'motivo', valor: arg }, pred: r => r.motivo_incumplimiento === arg }),
    'antiguedad': arg => ({ title: `Incumpliendo: ${A.RANGOS[arg] || arg}`, params: { filtro: 'antiguedad', valor: arg }, pred: r => r.rango_antiguedad === arg }),
    'tipo': (arg, ex) => ({ title: `${arg} · ${MODO[ex.modo]}`, params: { filtro: ex.modo, tipo: arg }, pred: ex.modo === 'incumplen' ? r => r.tipo_equipo === arg || (!r.tipo_equipo && arg === 'Sin clasificar') : null }),
    'ou': (arg, ex) => ({ title: `${arg} · ${MODO[ex.modo]}`, sub: 'Unidad organizativa', params: { filtro: ex.modo, ou: arg }, pred: ex.modo === 'incumplen' ? r => String(r.ad_ou || 'Sin OU').split('/')[0] === arg : null }),
    'fuente': arg => ({ title: { ad: 'Equipos en Active Directory', patch: 'Equipos en Patch Manager', epdr: 'Equipos en WatchGuard EPDR' }[arg], params: { filtro: 'fuente', valor: arg } }),
    'grupo': (arg, ex) => ({ title: ex.titulo || arg, params: { filtro: 'grupo', valor: arg } }),
    'combo': arg => ({ title: arg, sub: 'Combinación de presencia', params: { filtro: 'combo', valor: arg } }),
  };
  const Drill = {
    open(kind, arg, ex = {}) {
      if (kind === 'cambios') return Drill.cambios(arg);
      const mk = SPECS[kind]; if (!mk) return;
      const s = mk(arg, ex), f = store.get().fecha;
      Modal.open({ title: s.title, subtitle: [s.sub, f ? `Snapshot del ${fmtFecha(f, 'media')}` : 'Snapshot más reciente'].filter(Boolean).join(' · '),
        columns: COLS_EQUIPO.concat(A.Gestion.columna({ tipo: 'EQUIPO', afecta: 'compliance', clave: r => r.host }) || []), filename: 'equipos_' + kind, noun: 'equipos', load: listado(s.params, s.pred) });
    },
    cambios(tipo) {
      const r = A.lastCompare; if (!r) return;
      const T = { DEGRADADO: 'Degradados', REMEDIADO: 'Remediados', NUEVO: 'Equipos nuevos', DESAPARECIDO: 'Equipos desaparecidos', CAMBIO: 'Otros cambios' };
      Modal.open({ title: T[tipo] || tipo, subtitle: `Entre ${r.fecha_inicio || ''} y ${r.fecha_fin || ''}`, columns: COLS_CAMBIOS, filename: 'cambios_' + tipo.toLowerCase(),
        noun: 'equipos', load: async () => (r.cambios || []).filter(c => c.tipo_cambio === tipo) });
    },
    dia(host, fila) {
      const c = controles(fila), d = String(fila.snapshot_date).slice(0, 10);
      Modal.open({ title: `${host} · ${fmtFecha(d, 'larga')}`, subtitle: 'Estado del equipo ese día', load: async () => fila,
        render: f => html`<table><tbody><tr><td>Estado</td><td><b>${f.estado}</b>${f.cambio_estado ? raw(' <span style="color:var(--azul)">● cambió ese día</span>') : ''}</td></tr>
          <tr><td>EPDR</td><td>${ctl(c.epdr)}</td></tr><tr><td>Gestión de parches</td><td>${ctl(c.parches)}</td></tr><tr><td>Motivo</td><td>${f.motivo_incumplimiento || '—'}</td></tr>
          <tr><td>Días sin contacto (Patch Manager)</td><td>${f.pmp_dias_sin_contacto ?? '—'}</td></tr></tbody></table>
          <div style="margin-top:14px"><button class="boton primario" type="button" data-action="fecha" data-fecha="${d}">Ver el panorama de ese día</button></div>` });
    },
  };
  Object.assign(A, { Data, Drill, COLS_EQUIPO, hostBtn, tagPrio, ctl, diasColor });
})(window.App);
