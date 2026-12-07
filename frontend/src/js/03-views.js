/* 03-views.js · una vista por modulo. Cada vista carga solo si cambio su clave (snapshot/fecha) y descarta respuestas obsoletas (token). */
(function (A) {
  'use strict';
  const { CFG, RANGOS, store, Data, Drill, DataGrid, VTable, LineChart, html, raw, esc, setHTML, setText, $, $$, fmtN, fmtPct, tone, toneVar, ico, isAbort, debounce, idle,
          hostBtn, tagPrio, ctl, diasColor } = A;

  const numBtn = (n, kind, arg, extra = '') => html`<button type="button" class="num-btn" data-action="drill" data-drill="${kind}" data-arg="${arg ?? ''}" ${raw(extra)} ${n ? '' : 'disabled'}>${fmtN(n)}</button>`;
  const vacio = t => html`<div class="vacio">${t}</div>`;
  const errorPanel = (e, vista) => html`<div class="error-panel" role="alert">No se pudo cargar: ${e && e.message || 'error desconocido'}<br><button class="boton" type="button" data-action="retry" data-view="${vista}">Reintentar</button></div>`;
  const keyOf = () => { const s = store.get(); return `${s.fecha || 'actual'}|${s.snapshot}`; };
  const ok = r => r.status === 'fulfilled' ? r.value : null;
  const stale = (t, v) => t !== v.token;

  /* ================================================================ PANORAMA */
  const Panorama = {
    id: 'panorama', token: 0, key: null, ctx: {},
    async activate(force) {
      const k = keyOf(); if (!force && this.key === k) return;
      const t = ++this.token, f = store.get().fecha, skel = ['#kpi-compliance', '#kpi-proteccion', '#kpi-parches'];
      skel.forEach(s => $(s).classList.add('skeleton'));
      let o = null, err = null;
      try { o = await Data.overview(f); } catch (e) { if (isAbort(e)) return; err = e; }
      if (stale(t, this)) return;
      skel.forEach(s => $(s).classList.remove('skeleton'));
      if (err) { setHTML($('#aviso-panorama-kpi'), errorPanel(err, 'panorama')); return; }
      this.key = k; this.ctx = { k: o.kpi, tipos: o.por_tipo, ous: o.por_ou, motivos: o.motivos, antig: o.antiguedad, alertas: o.alertas };
      this.paint(); this.tendencia();
      if (!f) idle(() => Data.cola().catch(() => {}));              /* precarga: los modales abren al instante */
    },
    paint() {
      const c = this.ctx;
      setHTML($('#aviso-panorama-kpi'), ''); this.kpi(c.k);
      setHTML($('#tabla-tipo'), this.tabla(c.tipos, 'tipo_equipo', 'Tipo', 'tipo')); setHTML($('#tabla-ou'), this.tabla(c.ous, 'ou_raiz', 'Unidad organizativa', 'ou'));
      setHTML($('#pareto-motivos'), this.pareto(c.motivos)); setHTML($('#antiguedad-resumen'), this.antiguedad(c.antig));
      const al = c.alertas || [];
      setHTML($('#aviso-calidad'), al.length ? html`<div class="aviso warn" role="status"><span><b>Los datos no cuadran entre sí.</b> ${al.join(' · ')}. Revisa las vistas vw_compliance_* antes de usar estas cifras en un reporte.</span></div>` : '');
    },
    kpi(k) {
      const meta = k.meta_pct || CFG.META_DEFAULT; if (meta !== store.get().meta) store.set({ meta });
      const alcance = k.equipos_en_alcance || 0;
      const defs = [['compliance', k.compliance_pct, k.delta_compliance, `${fmtN(k.cumplen)} de ${fmtN(alcance)} equipos en alcance`],
        ['proteccion', k.proteccion_pct, k.delta_proteccion, `${fmtN(k.con_epdr)} de ${fmtN(alcance)} con antivirus operativo`],
        ['parches', k.parches_pct, k.delta_parches, `${fmtN(k.con_parches)} de ${fmtN(alcance)} con agente activo`]];
      for (const [id, pct, d, detalle] of defs) {
        const v = Number(pct || 0), el = $(`#kpi-${id}`);
        setHTML(el, `${esc(fmtPct(v))}<small>%</small>`); setText($(`#kpi-${id}-detalle`), detalle);
        const b = $(`#kpi-${id}-barra`); b.style.width = Math.min(100, v) + '%'; b.style.background = toneVar(v, meta); b.parentElement.style.setProperty('--meta', meta);
        const t = tone(v, meta), est = $(`#kpi-${id}-estado`);        /* el estado va en texto, no solo en color */
        est.className = 'etiqueta ' + { ok: 'e-ok', warn: 'e-alto', bad: 'e-critico' }[t]; setText(est, { ok: 'En meta', warn: 'Bajo la meta', bad: 'Lejos de la meta' }[t]);
        this.delta(d, $(`#kpi-${id}-delta`));
      }
      this.chip('#chip-epdr', k.sin_epdr, 'sin EPDR operativo', 'rojo'); this.chip('#chip-parches', k.sin_parches, 'sin agente de parches', 'ambar');
      setText($('#kpi-incumplen'), fmtN(k.incumplen ?? 0));
      setHTML($('#kpi-brecha'), html`Faltan <b>${fmtN(k.brecha_a_meta ?? 0)}</b> equipos para llegar a la meta de ${meta}%`);
    },
    delta(v, el) {
      if (v == null) { setText(el, ''); return; }
      const n = Number(v); el.className = n > 0.01 ? 'sube' : n < -0.01 ? 'baja' : 'igual';
      setText(el, n > 0.01 ? `+${fmtPct(n)} pts vs snapshot anterior` : n < -0.01 ? `${fmtPct(n)} pts vs snapshot anterior` : 'Sin cambio vs snapshot anterior');
    },
    chip(sel, n, texto, tono) {
      const b = $(sel); if (n == null) { b.hidden = true; return; }
      b.hidden = false; b.disabled = n === 0; b.className = 'chip ' + tono;
      setHTML(b, n === 0 ? `${ico('check')} Ninguno pendiente` : `<b>${fmtN(n)}</b> ${esc(texto)} ${ico('chevron-right')}`);
    },
    /* Una barra apilada (cuanto pesa cada antiguedad) y debajo las filas con el numero; ambas abren la lista */
    antiguedad(filas) {
      const col = { 'Nunca ha cumplido': 'var(--texto)', 'Mas de 30 dias': 'var(--gris)', '8 a 30 dias': 'var(--c-acento)', 'Menos de 7 dias': 'rgba(38,39,39,.12)' };
      const nombre = f => RANGOS[f.rango_antiguedad] || f.rango_antiguedad;
      return html`<div class="pila" role="group" aria-label="Equipos incumpliendo por antigüedad">${(filas || []).filter(f => f.equipos > 0).map(f => html`<button type="button" style="flex:${f.equipos} 1 0;background:${col[f.rango_antiguedad]}" data-action="drill" data-drill="antiguedad" data-arg="${f.rango_antiguedad}" aria-label="${nombre(f)}: ${f.equipos} equipos" title="${nombre(f)}: ${f.equipos}"></button>`)}</div>
        ${(filas || []).map(f => html`<button type="button" class="mini-fila" data-action="drill" data-drill="antiguedad" data-arg="${f.rango_antiguedad}"><span><i class="cuadro" style="background:${col[f.rango_antiguedad]}"></i>${nombre(f)}</span><b>${f.equipos}</b></button>`)}`;
    },
    tabla(filas, campo, etiqueta, kind) {
      if (!filas.length) return vacio('Sin datos');
      const meta = store.get().meta;
      return html`<table><thead><tr><th>${etiqueta}</th><th class="num">Alcance</th><th class="num">Cumplen</th><th class="num">Incumplen</th><th class="num">%</th></tr></thead><tbody>${filas.map(f => {
        const p = Number(f.compliance_pct || 0), a = f[campo];
        return html`<tr><td>${a}</td><td class="num">${numBtn(f.en_alcance, kind, a, 'data-modo="alcance"')}</td><td class="num">${numBtn(f.cumplen, kind, a, 'data-modo="cumplen"')}</td>
          <td class="num">${numBtn(f.incumplen, kind, a, 'data-modo="incumplen"')}</td><td class="num"><b style="color:${tone(p, meta) === 'ok' ? 'var(--texto)' : toneVar(p, meta)}">${fmtPct(p, 1)}</b></td></tr>`; })}</tbody></table>`;
    },
    pareto(ms) {
      if (!ms.length) return vacio('Sin incumplimientos');
      const max = Math.max(...ms.map(x => x.equipos), 1), top = Math.max(...ms.map(x => x.equipos));   /* el motivo que mas pesa lidera, el resto en gris */
      const col = n => n === top ? 'var(--texto)' : 'rgba(74,79,79,.45)';
      return html`${ms.map(x => html`<button type="button" class="pareto" data-action="drill" data-drill="motivo" data-arg="${x.motivo_incumplimiento}" title="Ver los ${x.equipos} equipos">
        <div class="pareto-top"><span>${x.motivo_incumplimiento}</span><b>${x.equipos}</b></div><div class="pareto-bar"><span style="width:${x.equipos / max * 100}%;background:${col(x.equipos)}"></span></div></button>`)}`;
    },
    async tendencia() {
      const t = this.token, dias = Number($('#dias-tendencia').value);
      try { const serie = await Data.tendenciaCorta(dias); if (t === this.token) LineChart($('#grafico-tendencia'), serie, { alto: 260, meta: store.get().meta, onPick: f => A.Dates.go(f, true) }); }
      catch (e) { if (!isAbort(e)) setHTML($('#grafico-tendencia'), errorPanel(e, 'panorama')); }
    },
  };

  /* ================================================================ COLA */
  const Cola = {
    id: 'cola', token: 0, key: null, grid: null,
    cols: [
      { key: 'severidad', label: 'Prioridad', width: '96px', val: r => r.severidad, html: r => tagPrio(r.prioridad), csv: r => r.prioridad },
      { key: 'host', label: 'Equipo', width: '1.3fr', html: r => hostBtn(r.host), val: r => r.host },
      { key: 'tipo_equipo', label: 'Tipo', width: '.8fr', val: r => r.tipo_equipo || '—' }, { key: 'asignado_a', label: 'Asignado a', width: '1.1fr', val: r => r.asignado_a || '—' },
      { key: 'ad_ou', label: 'Unidad organizativa', width: '1.6fr', val: r => r.ad_ou || '—' }, { key: 'motivo_incumplimiento', label: 'Motivo', width: '1.4fr', val: r => r.motivo_incumplimiento || '' },
      { key: 'dias_incumpliendo', label: 'Días', width: '64px', align: 'right', val: r => r.dias_incumpliendo ?? null, html: r => html`<b style="color:${diasColor(r.dias_incumpliendo)}">${r.dias_incumpliendo ?? '—'}</b>` },
    ],
    init() {
      if (this.grid) return;
      const sel = (field, label, opts) => `<select data-grid="cola" data-field="${field}" aria-label="${label}"><option value="">${label}</option>${opts}</select>`;
      this.grid = DataGrid($('#grid-cola'), { columns: this.cols.concat(A.Gestion.columna({ tipo: 'EQUIPO', afecta: 'compliance', clave: r => r.host }) || []), filename: 'cola_de_trabajo', noun: 'equipos', height: 600, label: 'Cola de trabajo',
        placeholder: 'Buscar equipo, persona, OU o motivo…', sort: { key: 'severidad', asc: true },
        searchText: r => `${r.host} ${r.asignado_a || ''} ${r.ad_ou || ''} ${r.motivo_incumplimiento || ''}`,
        bar: sel('prioridad', 'Todas las prioridades', '<option value="CRITICO">Crítico</option><option value="ALTO">Alto</option><option value="MEDIO">Medio</option>') + sel('tipo_equipo', 'Todos los tipos', '') +
             sel('rango_antiguedad', 'Toda antigüedad', Object.entries(RANGOS).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join('')) +
             '<button class="boton" type="button" data-action="reset-cola">Limpiar filtros</button>' });
    },
    setField(field, value) { this.grid && this.grid.setFilter(field, value ? r => r[field] === value : null); },
    reset() { $$('select[data-grid=cola]').forEach(s => s.value = ''); this.grid.reset(); },
    async activate(force) {
      this.init(); const k = keyOf(); if (!force && this.key === k) return;
      const t = ++this.token;
      try {
        const rows = await Data.cola(store.get().fecha); if (stale(t, this)) return;
        this.key = k; const sel = $('select[data-field=tipo_equipo]', $('#grid-cola')), cur = sel.value;
        sel.innerHTML = '<option value="">Todos los tipos</option>' + [...new Set(rows.map(r => r.tipo_equipo).filter(Boolean))].sort().map(v => `<option>${esc(v)}</option>`).join('');
        sel.value = cur; this.grid.setRows(rows); setHTML($('#cola-error'), '');
      } catch (e) { if (!isAbort(e)) setHTML($('#cola-error'), errorPanel(e, 'cola')); }
    },
  };

  /* ================================================================ EVOLUCION */
  const Evolucion = {
    id: 'evolucion', token: 0, key: null, grid: null,
    async activate(force) { const k = String(store.get().snapshot); if (!force && this.key === k) return; this.key = k; await Promise.allSettled([this.grafico(), this.reincidentes()]); },
    async grafico() {
      const t = ++this.token, g = $('#granularidad').value, dias = Number($('#rango-dias').value);
      try { const serie = await Data.tendenciaRango(g, dias); if (t === this.token) LineChart($('#grafico-tendencia-larga'), serie, { granularidad: g, meta: store.get().meta, onPick: f => A.Dates.go(f, true), alto: 280 }); }
      catch (e) { if (!isAbort(e)) setHTML($('#grafico-tendencia-larga'), errorPanel(e, 'evolucion')); }
    },
    async reincidentes() {
      if (!this.grid) this.grid = DataGrid($('#grid-reincidentes'), { noun: 'equipos', filename: 'reincidentes', height: 420, label: 'Equipos reincidentes', columns: [
        { key: 'host', label: 'Equipo', width: '1.3fr', html: r => hostBtn(r.host), val: r => r.host }, { key: 'tipo_equipo', label: 'Tipo', width: '.8fr', val: r => r.tipo_equipo || '—' },
        { key: 'asignado_a', label: 'Asignado a', width: '1.2fr', val: r => r.asignado_a || '—' },
        { key: 'dias_incumpliendo', label: 'Días incumpliendo', width: '1fr', align: 'right', val: r => r.dias_incumpliendo,
          html: r => html`<b style="color:var(--rojo)">${r.dias_incumpliendo}</b><span style="color:var(--gris)"> / ${r.dias_en_historico}</span>`, csv: r => `${r.dias_incumpliendo}/${r.dias_en_historico}` },
        { key: 'pct_cumplimiento', label: '% cumplimiento', width: '1fr', align: 'right', val: r => Number(r.pct_cumplimiento || 0), html: r => html`<b style="color:${toneVar(r.pct_cumplimiento, store.get().meta)}">${fmtPct(r.pct_cumplimiento, 1)}%</b>` },
        { key: 'ultimo_dia_ok', label: 'Último día OK', width: '1fr', val: r => r.ultimo_dia_ok ? String(r.ultimo_dia_ok).slice(0, 10) : 'nunca' }] });
      try { this.grid.setRows(await Data.reincidentes()); } catch (e) { if (!isAbort(e)) setHTML($('#error-reincidentes'), errorPanel(e, 'evolucion')); }
    },
  };

  /* ================================================================ COMPARAR */
  const Comparar = {
    id: 'comparar', activate() {},
    async run() {
      const a = $('#cmp-fecha-a').value, b = $('#cmp-fecha-b').value, out = $('#resultado-comparacion'); if (!a || !b) return;
      if (a === b) { setHTML(out, html`<div class="aviso info"><span>Selecciona dos fechas distintas.</span></div>`); return; }
      setHTML(out, '<div class="skeleton" style="height:140px" aria-busy="true"></div>');
      try {
        const r = A.lastCompare = await Data.comparar(a, b), v = r.variacion_compliance, cls = v > 0 ? 'sube' : v < 0 ? 'baja' : 'igual', res = r.resumen || {}, cambios = r.cambios || [];
        const grupos = [['DEGRADADO', 'Degradados', 'var(--rojo)'], ['NUEVO', 'Nuevos', 'var(--azul)'], ['DESAPARECIDO', 'Desaparecidos', 'var(--gris)'], ['REMEDIADO', 'Remediados', 'var(--verde)'], ['CAMBIO', 'Otros cambios', 'var(--gris)']];
        const secciones = grupos.map(([clave, titulo, col]) => {
          const filas = cambios.filter(c => c.tipo_cambio === clave); if (!filas.length) return '';
          return html`<h4 class="seccion-cambio" style="color:${col}">${titulo} (${filas.length}) ${filas.length > 25 ? html`<button type="button" class="boton" data-action="drill" data-drill="cambios" data-arg="${clave}">Ver los ${filas.length}</button>` : ''}</h4>
            <table><thead><tr><th>Equipo</th><th>Tipo</th><th>Asignado a</th><th>Estado inicial</th><th>Estado final</th></tr></thead><tbody>${filas.slice(0, 25).map(c => html`<tr><td>${hostBtn(c.host)}</td><td>${c.tipo_equipo || '—'}</td><td>${c.asignado_a || '—'}</td>
              <td style="color:var(--gris)">${c.estado_inicio || '—'}</td><td><b>${c.estado_fin || '—'}</b></td></tr>`)}</tbody></table>`; });
        const btn = (n, tipo) => html`<button type="button" class="kpi" style="font-size:32px" data-action="drill" data-drill="cambios" data-arg="${tipo}" ${n ? '' : 'disabled'}>${n || 0}</button>`;
        const card = (t, n, sub, tipo) => html`<div class="tarjeta"><h3>${t}</h3>${btn(n, tipo)}<div class="kpi-detalle">${sub}</div></div>`;
        const dir = { sube: ['e-ok', 'Mejoró'], baja: ['e-critico', 'Empeoró'], igual: ['', 'Sin cambio'] }[cls];
        setHTML(out, html`<div class="grid g4" style="margin-bottom:16px"><div class="tarjeta"><h3>Variación de compliance</h3><div class="kpi" style="font-size:32px">${v > 0 ? '+' : ''}${v ?? '—'}<small> pts</small></div>
          <div class="kpi-delta"><span class="etiqueta ${dir[0]}">${dir[1]}</span><span>${fmtPct(r.kpi_inicio?.compliance_pct)}% → <b>${fmtPct(r.kpi_fin?.compliance_pct)}%</b></span></div></div>
          ${card('Degradados', res.degradados, 'Cumplían y dejaron de cumplir', 'DEGRADADO')}${card('Remediados', res.remediados, 'Incumplían y se resolvieron', 'REMEDIADO')}
          <div class="tarjeta"><h3>Altas y bajas</h3><div style="display:flex;align-items:baseline;gap:8px">${btn(res.nuevos, 'NUEVO')}<span class="kpi" style="font-size:20px;color:var(--gris)">/</span>${btn(res.desaparecidos, 'DESAPARECIDO')}</div><div class="kpi-detalle">Equipos nuevos / desaparecidos</div></div></div>
          <div class="tarjeta"><h3>Detalle de cambios entre ${a} y ${b}</h3>${secciones.some(Boolean) ? secciones : vacio('Sin cambios de estado entre estas fechas')}</div>`);
      } catch (e) { if (!isAbort(e)) setHTML(out, html`<div class="aviso alerta"><span>${e.message}</span></div>`); }
    },
  };

  /* ================================================================ TRAYECTORIA */
  const Trayectoria = {
    id: 'trayectoria', token: 0, host: null, filas: [], grid: null,
    activate() { const h = store.get().host; if (h && h !== this.host) this.show(h); },
    suggest: debounce(async function () {
      const q = $('#busca-equipo').value.trim(), box = $('#sugerencias'); if (q.length < 2) { setHTML(box, ''); return; }
      try { const r = await Data.buscar(q);
        setHTML(box, r.length ? html`${r.map(e => html`<button type="button" class="sugerencia" role="option" data-action="host" data-host="${e.host}"><b class="mono">${e.host}</b><small>${e.asignado_a || 'sin asignar'} · ${e.ad_ou || ''}</small></button>`)}` : html`<div class="vacio" style="padding:14px">Sin coincidencias</div>`);
      } catch (e) { if (!isAbort(e)) setHTML(box, html`<div class="vacio" style="padding:14px">${e.message}</div>`); }
    }, 260),
    async show(host) {
      const t = ++this.token, out = $('#resultado-trayectoria'); this.host = host; $('#busca-equipo').value = host; setHTML($('#sugerencias'), '');
      setHTML(out, '<div class="skeleton" style="height:160px" aria-busy="true"></div>');
      try {
        const filas = await Data.trayectoria(host, $('#solo-cambios').checked); if (t !== this.token) return; this.filas = filas;
        if (!filas.length) { setHTML(out, vacio(`Sin historial para ${host}`)); return; }
        const info = filas[0], cumplidos = filas.filter(x => x.cumple).length, pct = cumplidos / filas.length * 100, cambios = filas.filter(x => x.cambio_estado).length, meta = store.get().meta;
        const celdas = filas.map((x, i) => [x, i]).reverse().map(([x, i]) => {
          const c = x.cumple ? 'var(--verde)' : x.estado === 'AGENTE_MUDO' ? 'var(--ambar)' : 'var(--rojo)', d = String(x.snapshot_date).slice(0, 10);
          return html`<button type="button" class="celda-tiempo" style="background:${c}" data-action="dia" data-i="${i}" title="${d}: ${x.estado}" aria-label="${d}: ${x.estado}"></button>`; });
        setHTML(out, html`<div class="grid g4" style="margin-bottom:16px"><div class="tarjeta"><h3>Equipo</h3><div class="mono" style="font-size:20px;font-weight:600">${host}</div><div class="kpi-detalle">${info.tipo_equipo || ''} · ${info.asignado_a || 'sin asignar'}</div><div class="kpi-detalle">${info.ad_ou || ''}</div></div>
          <div class="tarjeta"><h3>Cumplimiento histórico</h3><div class="kpi" style="font-size:32px">${fmtPct(pct, 1)}<small>%</small></div><div class="kpi-detalle">${cumplidos} de ${filas.length} días registrados</div>
            <div class="barra-progreso" style="--meta:${meta}"><span style="width:${Math.min(100, pct)}%;background:${toneVar(pct, meta)}"></span></div></div>
          <div class="tarjeta"><h3>Estado actual</h3><div style="margin-top:8px"><span class="etiqueta ${info.cumple ? 'e-ok' : 'e-critico'}">${info.cumple ? 'Cumple' : 'Incumple'}</span></div><div class="mono" style="font-size:var(--t16);margin-top:8px">${info.estado}</div><div class="kpi-detalle">${info.motivo_incumplimiento || ''}</div></div>
          <div class="tarjeta"><h3>Cambios de estado</h3><div class="kpi" style="font-size:32px">${cambios}</div><div class="kpi-detalle">En el histórico consultado</div></div></div>
          <div class="tarjeta"><h3>Línea de tiempo</h3><div class="linea-tiempo">${celdas}</div><div class="leyenda"><span><span class="punto-leyenda" style="background:var(--verde)"></span> Cumple</span>
            <span><span class="punto-leyenda" style="background:var(--ambar)"></span> Agente mudo</span><span><span class="punto-leyenda" style="background:var(--rojo)"></span> Incumple</span><span>· haz clic en un día para ver el detalle</span></div></div>
          <div class="tarjeta"><h3>Detalle por día</h3><div id="grid-dias"></div></div>`);
        this.grid && this.grid.destroy();
        this.grid = VTable($('#grid-dias'), { height: 420, label: 'Detalle por día', columns: [
          { key: 'snapshot_date', label: 'Fecha', width: '110px', val: r => String(r.snapshot_date).slice(0, 10) },
          { key: 'estado', label: 'Estado', width: '1.4fr', html: r => html`<span class="etiqueta ${r.cumple ? 'e-ok' : 'e-critico'}">${r.estado}</span>${r.cambio_estado ? raw(' <span style="color:var(--azul);font-size:11px">● cambió</span>') : ''}` },
          { key: 'epdr', label: 'EPDR', width: '70px', html: r => ctl(r.protegido_epdr), val: r => r.protegido_epdr ? 1 : 0 }, { key: 'parches', label: 'Parches', width: '80px', html: r => ctl(r.gestionado_parches), val: r => r.gestionado_parches ? 1 : 0 },
          { key: 'motivo_incumplimiento', label: 'Motivo', width: '1.6fr', val: r => r.motivo_incumplimiento || '' }, { key: 'pmp_dias_sin_contacto', label: 'Días sin contacto', width: '120px', align: 'right', val: r => r.pmp_dias_sin_contacto ?? null }] });
        this.grid.setRows(filas);
      } catch (e) { if (!isAbort(e)) setHTML(out, html`<div class="aviso alerta"><span>${e.message}</span></div>`); }
    },
    dia(i) { const f = this.filas[i]; if (f) Drill.dia(this.host, f); },
  };

  /* ================================================================ DIFERENCIAS */
  const Diferencias = {
    id: 'diferencias', token: 0, key: null,
    async activate(force) {
      const k = keyOf(); if (!force && this.key === k) return;
      const t = ++this.token, f = store.get().fecha, [rd, rn] = await Promise.allSettled([Data.diferencias(f), Data.noGobernados(f)]);
      if (stale(t, this)) return; this.key = k; const d = ok(rd), ng = ok(rn);
      if (d) this.resumen(d); else setHTML($('#tabla-brechas'), errorPanel(rd.reason, 'diferencias'));
      setHTML($('#tabla-no-gobernados'), !ng ? errorPanel(rn.reason, 'diferencias') : !ng.length ? vacio('Todos los equipos con agente están en Active Directory')
        : html`<table><thead><tr><th>Equipo</th><th>Tipo</th><th class="num">Patch</th><th class="num">EPDR</th><th class="num">Días sin ver (EPDR)</th></tr></thead><tbody>${ng.map(x => html`<tr><td class="mono">${x.host}</td><td>${x.tipo_equipo || '—'}</td><td class="num">${x.en_pmp ? 'Sí' : '—'}</td><td class="num">${x.en_epdr ? 'Sí' : '—'}</td><td class="num">${x.epdr_dias_sin_ver ?? '—'}</td></tr>`)}</tbody></table>`);
    },
    resumen(d) {
      const r = d.resumen || {}, tile = (n, l, f) => html`<button type="button" data-action="drill" data-drill="fuente" data-arg="${f}"><span class="n">${n ?? '—'}</span><span class="l">${l}</span></button>`;
      setHTML($('#venn-fuentes'), html`${tile(r.en_ad, 'Active Directory', 'ad')}${tile(r.en_patch_manager, 'Patch Manager', 'patch')}${tile(r.en_epdr, 'WatchGuard EPDR', 'epdr')}`);
      const brechas = [['En AD, sin Patch Manager', r.ad_sin_patch, 'Sin gestión de parches', 'ad_sin_patch'], ['En AD, sin EPDR', r.ad_sin_epdr, 'Sin protección', 'ad_sin_epdr'],
        ['Con agente, sin AD', r.fuera_de_gobierno ?? 0, 'Fuera de gobierno', 'fuera_gobierno'], ['En Patch Manager sin agente real', r.patch_sin_agente_real, 'Despliegue fallido', 'patch_sin_agente'], ['Presentes en las tres fuentes', r.en_las_tres, 'Cobertura completa', 'tres_fuentes']];
      setHTML($('#tabla-brechas'), html`<table><thead><tr><th>Brecha</th><th class="num">Equipos</th><th>Significa</th></tr></thead><tbody>${brechas.map(([n, v, s, g]) => html`<tr><td>${n}</td><td class="num">${numBtn(v || 0, 'grupo', g, `data-titulo="${esc(n)}"`)}</td><td style="font-size:12px;color:var(--gris)">${s}</td></tr>`)}</tbody></table>`);
      const combos = d.combinaciones || [], max = Math.max(...combos.map(c => c.equipos), 1);
      setHTML($('#tabla-combinaciones'), combos.length ? html`${combos.map(c => html`<button type="button" class="pareto" data-action="drill" data-drill="combo" data-arg="${c.combinacion}"><div class="pareto-top"><span>${c.combinacion}</span><b>${c.equipos}</b></div><div class="pareto-bar"><span style="width:${c.equipos / max * 100}%;background:${c.combinacion === 'AD + Patch + EPDR' ? 'var(--texto)' : 'var(--ambar)'}"></span></div></button>`)}` : vacio('Sin datos'));
    },
  };

  /* ================================================================ HIGIENE */
  const Higiene = {
    id: 'higiene', token: 0, key: null, grid: null,
    async activate(force) {
      const k = keyOf(); if (!force && this.key === k) return;
      if (!this.grid) this.grid = DataGrid($('#grid-higiene'), { noun: 'equipos', filename: 'higiene_ad', height: 560, label: 'Objetos candidatos a limpieza', placeholder: 'Buscar equipo, SO, OU…',
        searchText: r => `${r.host} ${r.ad_descripcion || ''} ${r.ad_ou || ''} ${r.ad_so || ''} ${r.motivo || ''}`, columns: [
          { key: 'host', label: 'Equipo', width: '1.3fr', html: r => hostBtn(r.host), val: r => r.host }, { key: 'tipo_equipo', label: 'Tipo', width: '.9fr', val: r => r.tipo_equipo || '—' },
          { key: 'ad_descripcion', label: 'Asignado a', width: '1.2fr', val: r => r.ad_descripcion || '—' }, { key: 'ad_ou', label: 'Unidad organizativa', width: '1.6fr', val: r => r.ad_ou || '—' },
          { key: 'ad_dias_sin_logon', label: 'Días sin logon', width: '110px', align: 'right', val: r => r.ad_dias_sin_logon ?? null, html: r => html`<b style="color:${(r.ad_dias_sin_logon || 0) > 365 ? 'var(--rojo)' : 'var(--ambar)'}">${r.ad_dias_sin_logon ?? '—'}</b>` },
          { key: 'motivo', label: 'Motivo', width: '1.3fr', val: r => r.motivo || '' }] });
      const t = ++this.token;
      try { const rows = await Data.higiene(store.get().fecha); if (stale(t, this)) return; this.key = k; this.grid.setRows(rows); setHTML($('#error-higiene'), ''); }
      catch (e) { if (!isAbort(e)) setHTML($('#error-higiene'), errorPanel(e, 'higiene')); }
    },
  };

  A.Views = { panorama: Panorama, cola: Cola, evolucion: Evolucion, comparar: Comparar, trayectoria: Trayectoria, diferencias: Diferencias, higiene: Higiene };
})(window.App);
