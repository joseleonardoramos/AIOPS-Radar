/* =====================================================================
   06-parches.js  ·  Pestaña "Parches": postura de parches por tipo de equipo.
   Alcance: equipos vigentes en AD con indicador (laptops, desktops, servidores). Cada número abre los equipos.
   Depende de App (00-core, 01-ui). Se carga después de 05-main.js (orden alfabético del build) y antes de DOMContentLoaded.
   El estado nunca va solo por color: cada estado lleva símbolo y texto; la barra usa los colores de estado aprobados (§3).
   ===================================================================== */
(function (A) {
  'use strict';
  const { Api, html, raw, setHTML, $, fmtN, fmtPct, fmtFecha, tone, toneVar, ico, isAbort, Modal, LineChart } = A;

  const ESTADOS = { AL_DIA: 'Al día', ATRASADO: 'Atrasado', MUY_ATRASADO: 'Muy atrasado', DESCONOCIDO: 'Sin datos', LEGACY: 'Legacy' };
  const SIMBOLO = { MUY_ATRASADO: '▲', ATRASADO: '△', DESCONOCIDO: '?' };
  const TIPOS = { Laptop: 'Laptops', Desktop: 'Desktops', Servidor: 'Servidores' };
  const COLOR_SERIE = '#262727', COLOR_AREA = '#d6cda5';          /* identidad §5: serie principal y áreas */
  const nombreTipo = t => TIPOS[t] || t || 'Sin clasificar';
  const estado = e => html`${SIMBOLO[e] ? SIMBOLO[e] + ' ' : ''}${ESTADOS[e] || e || '—'}`;
  const variante = d => d.variante_mostrada === 'con' ? 'con .NET' : 'sin .NET (oficial)';

  const COLS = [
    { key: 'host', label: 'Equipo', width: '1.2fr', html: r => html`<span class="mono">${r.host}</span>`, val: r => r.host },
    { key: 'tipo_equipo', label: 'Tipo', width: '.9fr', val: r => nombreTipo(r.tipo_equipo) },
    { key: 'estado', label: 'Estado', width: '1fr', html: r => estado(r.estado), val: r => ESTADOS[r.estado] || r.estado },
    { key: 'dias_atraso', label: 'Días de atraso', width: '100px', align: 'right', val: r => r.estado === 'DESCONOCIDO' ? null : r.dias_atraso },
    { key: 'kb_pendiente_mas_antiguo', label: 'KB más antiguo', width: '1fr', val: r => r.kb_pendiente_mas_antiguo || '—' },
    { key: 'dias_sin_escaneo', label: 'Días sin escaneo', width: '110px', align: 'right', val: r => r.dias_sin_escaneo ?? null },
  ];
  /* En "Sin datos" no hay atraso ni KB que mostrar: lo util es el porqué */
  const COLS_SIN_DATOS = [COLS[0], COLS[1],
    { key: 'sin_datos_motivo', label: 'Motivo', width: '1.8fr', val: r => r.sin_datos_motivo || '—' },
    COLS[5],
  ];
  const COLS_LEGACY = [
    { key: 'host', label: 'Equipo', width: '1.2fr', html: r => html`<span class="mono">${r.host}</span>`, val: r => r.host },
    { key: 'sistema_operativo', label: 'Sistema operativo', width: '1.6fr', val: r => r.sistema_operativo || '—' },
    { key: 'legacy_motivo', label: 'Motivo', width: '1.4fr', val: r => r.legacy_motivo || '—' },
    { key: 'dias_sin_escaneo', label: 'Días sin escaneo', width: '110px', align: 'right', val: r => r.dias_sin_escaneo ?? null },
  ];

  const Parches = {
    id: 'parches', token: 0, fecha: null, datos: null, key: null, metaGlobal: 95,
    async activate(force) {
      const k = String(this.fecha) + '|' + (A.store.get().snapshot || '');
      if (!force && this.key === k) return;
      const t = ++this.token, out = $('#parches-contenido');
      if (!this.datos) setHTML(out, '<div class="skeleton" style="height:180px" aria-busy="true"></div>');
      try {
        const d = await Api.get('/api/parches/resumen', { fecha: this.fecha }, { channel: 'parches' });
        if (t !== this.token) return;
        this.key = k; this.datos = d; this.render(d);
        this.tendencia();
      } catch (e) {
        if (isAbort(e)) return;
        setHTML(out, html`<div class="error-panel" role="alert">${e.status === 404 ? e.message : 'No se pudo cargar Parches: ' + e.message}<br>
          <button class="boton" type="button" data-action="parches-retry">Reintentar</button></div>`);
      }
    },
    render(d) {
      setHTML($('#parches-fecha'), html`Snapshot del <b>${fmtFecha(d.fecha, 'larga')}</b> · ${variante(d)}`);
      const tipos = d.tipos.filter(t => t.en_indicador > 0);
      if (!tipos.length) { setHTML($('#parches-contenido'), '<div class="vacio">Sin equipos con indicador en este snapshot</div>'); return; }
      const en = tipos.reduce((s, t) => s + t.en_indicador, 0);
      this.metaGlobal = Math.round(tipos.reduce((s, t) => s + t.en_indicador * t.meta_pct, 0) / en * 10) / 10;   /* meta del gráfico: ponderada, 1 decimal */
      setHTML($('#parches-contenido'), html`<div class="grid g3">${tipos.map(t => this.tarjeta(t))}</div>${this.filaLegacy(d.legacy)}`);
    },
    chip(t, est, n, texto) {
      if (!n) return '';
      return html`<button type="button" class="parches-chip" data-action="parches-drill" data-tipo="${t.tipo_equipo}" data-estado="${est}">${SIMBOLO[est]} <b>${fmtN(n)}</b> ${texto} ${raw(ico('chevron-right'))}</button>`;
    },
    tarjeta(t) {
      const p = t.compliance_pct ?? 0, e = t.estados || {}, est = tone(p, t.meta_pct);
      return html`<section class="tarjeta" aria-label="${nombreTipo(t.tipo_equipo)}">
        <div class="tarjeta-cabecera"><h3>${nombreTipo(t.tipo_equipo)}</h3><span class="contador">Meta ${t.meta_pct}%</span></div>
        <button type="button" class="kpi" data-action="parches-drill" data-tipo="${t.tipo_equipo}" data-estado="">${fmtPct(p)}<small>%</small></button>
        <div class="kpi-detalle">${fmtN(t.cumplen)} de ${fmtN(t.en_indicador)} al día</div>
        <div class="barra-progreso" style="--meta:${t.meta_pct}"><span style="width:${Math.min(100, p)}%;background:${toneVar(p, t.meta_pct)}"></span></div>
        <div class="kpi-delta"><span class="etiqueta ${{ ok: 'e-ok', warn: 'e-alto', bad: 'e-critico' }[est]}">${{ ok: 'En meta', warn: 'Bajo la meta', bad: 'Lejos de la meta' }[est]}</span></div>
        <div class="parches-chips">
          ${this.chip(t, 'MUY_ATRASADO', e.MUY_ATRASADO, 'muy atrasados')}
          ${this.chip(t, 'ATRASADO', e.ATRASADO, 'atrasados')}
          ${this.chip(t, 'DESCONOCIDO', e.DESCONOCIDO, 'sin datos')}
        </div>
      </section>`;
    },
    filaLegacy(n) {
      return html`<p class="parches-legacy">Sistemas legacy: <button type="button" class="parches-legacy-n" data-action="parches-legacy" ${n ? '' : 'disabled'}>${fmtN(n)}</button> · riesgo aceptado, fuera del indicador</p>`;
    },
    async tendencia() {
      const el = document.getElementById('parches-tend'); if (!el) return;
      try {
        const filas = await Api.get('/api/parches/tendencia', null, { channel: 'parches-t' });
        const dias = new Map();                       /* % global del día: ponderado por equipos en indicador de cada tipo */
        for (const f of filas) {
          if (!f.en_indicador) continue;
          const v = dias.get(f.snapshot_date) || { en: 0, ok: 0 };
          v.en += f.en_indicador; v.ok += f.en_indicador * f.compliance_pct;
          dias.set(f.snapshot_date, v);
        }
        const serie = [...dias].map(([snapshot_date, v]) => ({ snapshot_date, compliance_pct: v.ok / v.en }));
        LineChart(el, serie, { meta: this.metaGlobal, color: COLOR_SERIE, area: COLOR_AREA, label: 'Tendencia de parches' });
      } catch (e) { if (!isAbort(e)) setHTML(el, html`<div class="vacio">${e.message}</div>`); }
    },
    drill(tipo, est) {
      const d = this.datos;
      Modal.open({
        title: `${ESTADOS[est] || 'Equipos'} · ${nombreTipo(tipo)}`,
        subtitle: `Snapshot del ${fmtFecha(d.fecha, 'media')} · ${variante(d)}`,
        columns: (est === 'DESCONOCIDO' ? COLS_SIN_DATOS : COLS).concat(A.Gestion.columna({ tipo: 'EQUIPO', afecta: 'parches', clave: r => r.host }) || []), filename: `parches_${tipo || 'todos'}_${est || 'indicador'}`, noun: 'equipos', empty: 'Sin equipos',
        load: async () => (await Api.get('/api/parches/equipos', { fecha: this.fecha, tipo: tipo || null, estado: est || null },
          { channel: 'parches-e' })).filter(r => r.en_indicador),
      });
    },
    legacy() {
      Modal.open({
        title: 'Sistemas legacy', subtitle: 'Riesgo aceptado · fuera del indicador', columns: COLS_LEGACY, filename: 'parches_legacy',
        noun: 'equipos', empty: 'Sin sistemas legacy',
        load: () => Api.get('/api/parches/legacy', { fecha: this.fecha }, { channel: 'parches-l' }),
      });
    },
  };

  document.addEventListener('click', e => {
    const b = e.target.closest('[data-action^="parches-"]'); if (!b || b.disabled) return;
    const d = b.dataset;
    if (d.action === 'parches-drill') Parches.drill(d.tipo || null, d.estado || null);
    else if (d.action === 'parches-legacy') Parches.legacy();
    else if (d.action === 'parches-retry') Parches.activate(true);
  });

  A.Views = A.Views || {};
  A.Views.parches = Parches;
})(window.App);
