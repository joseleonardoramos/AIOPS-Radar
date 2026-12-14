/* =====================================================================
   10-riesgo.js  ·  Pestaña "Riesgo": docs/superpowers/specs/2026-12-14-tablero-riesgo-design.md.
   Una línea por problema (gravedad, casos, desde cuándo, qué hacer) con sus casos en un modal.
   Solo lectura. Las cifras salen de /api/riesgo, que usa las mismas marcas que las demás pestañas.
   ===================================================================== */
(function (A) {
  'use strict';
  const { Api, html, setHTML, $, fmtN, fmtPct, fmtFecha, isAbort, Modal, DataGrid } = A;

  const ORDEN = { 'Crítico': 0, 'Alto': 1, 'Medio': 2 };
  const GRAV = { 'Crítico': ['▲', 'e-critico'], 'Alto': ['△', 'e-alto'], 'Medio': ['•', 'e-medio'] };   /* nunca solo color */
  const FUENTE = { equipos: 'equipos', parches: 'parches', mfa: 'MFA' };
  const fecha = f => f ? fmtFecha(f, 'media') : '—';
  const etiqueta = g => html`<span class="etiqueta ${GRAV[g][1]}">${GRAV[g][0]} ${g}</span>`;
  const abrir = (r, texto) => html`<button type="button" class="boton boton-mini" data-action="riesgo-casos" data-problema="${r.codigo}">${texto}</button>`;

  const nombreTrimestre = t => t ? `${t.slice(-1)}.º trimestre de ${t.slice(0, 4)}` : '';
  const pct = v => v == null ? '—' : `${fmtPct(v)} %`;
  const cambio = i => i.inicio == null || i.fin == null ? '—' : `${i.fin >= i.inicio ? '▲ +' : '▼ '}${fmtPct(i.fin - i.inicio)}`;
  const lineas = (filas, vacio) => filas.length
    ? html`<ul class="riesgo-lista">${filas.map(f => html`<li><span>${etiqueta(f.gravedad)} ${f.titulo}</span><b>${fmtN(f.casos)}</b></li>`)}</ul>`
    : html`<p class="nota-vista">${vacio}</p>`;

  const COLS = [
    { key: 'gravedad', label: 'Gravedad', width: '110px', val: r => ORDEN[r.gravedad], csv: r => r.gravedad, html: r => etiqueta(r.gravedad) },
    { key: 'titulo', label: 'Problema', width: '2fr', val: r => r.titulo },
    { key: 'casos', label: 'Casos', width: '90px', align: 'right', val: r => r.casos, html: r => abrir(r, fmtN(r.casos)) },
    { key: 'desde', label: 'Desde', width: '1fr', val: r => r.desde, html: r => fecha(r.desde) },
    { key: 'accion', label: 'Qué hacer', width: '2.2fr', val: r => r.accion },
  ];

  const Riesgo = {
    id: 'riesgo', token: 0, key: null, grid: null, datos: null,
    async activate(force) {
      const k = A.store.get().snapshot || '';
      if (!force && this.key === k) return;
      if (!this.grid) this.grid = DataGrid($('#grid-riesgo'), { columns: COLS, filename: 'riesgo', noun: 'problemas', height: 460,
        label: 'Problemas abiertos', emptyText: 'Sin problemas abiertos', placeholder: 'Buscar problema…' });
      const t = ++this.token;
      try {
        const d = await Api.get('/api/riesgo', null, { channel: 'riesgo' });
        if (t !== this.token) return;
        this.key = k; this.datos = d; this.render(d);
        setHTML($('#riesgo-error'), '');
        await this.trimestre();
      } catch (e) {
        if (isAbort(e)) return;
        setHTML($('#riesgo-error'), html`<div class="error-panel" role="alert">No se pudo cargar el riesgo: ${e.message}<br>
          <button class="boton" type="button" data-action="riesgo-retry">Reintentar</button></div>`);
      }
    },
    render(d) {
      const con = Object.entries(d.fuentes).filter(([, f]) => f);
      const sin = Object.entries(d.fuentes).filter(([, f]) => !f);
      setHTML($('#riesgo-fuentes'), html`${sin.length ? html`<div class="aviso warn" role="status">Sin datos de ${sin.map(([n]) => FUENTE[n]).join(', ')}: sus problemas no aparecen en la lista.</div>` : ''}
        <div class="nota-vista"><b>${fmtN(d.equipos_distintos)}</b> equipos distintos con algún problema.
          ${con.map(([n, f]) => ` ${FUENTE[n]}: al ${fecha(f.fecha)}, datos desde el ${fecha(f.desde_datos)}.`)}</div>`);
      this.grid.setRows(d.problemas);
    },
    async trimestre() {
      const sel = $('#riesgo-t');
      try {
        const d = await Api.get('/api/riesgo/trimestre', { t: sel.value || null }, { channel: 'riesgo-t' });
        setHTML(sel, html`${d.disponibles.map(t => html`<option value="${t}">${nombreTrimestre(t)}</option>`)}`);
        sel.value = d.t || '';
        this.resumen(d);
      } catch (e) {
        if (!isAbort(e)) setHTML($('#riesgo-resumen'), html`<div class="error-panel" role="alert">No se pudo cargar el resumen: ${e.message}</div>`);
      }
    },
    resumen(d) {
      if (!d.t) { setHTML($('#riesgo-resumen'), '<div class="vacio">Sin datos</div>'); return; }
      const faltan = Object.entries(d.fuentes).filter(([, hay]) => !hay).map(([n]) => FUENTE[n]);   /* va dentro: se imprime */
      const sinComparar = 'Todavía no hay con qué comparar: este trimestre tiene un solo día de datos.';
      setHTML($('#riesgo-resumen'), html`
        <h2 class="riesgo-titulo">Riesgo TI · ${nombreTrimestre(d.t)}</h2>
        <p class="nota-vista">Hasta el ${fecha(d.fin)}. Cada indicador compara desde su primer día con datos en el trimestre.</p>
        ${d.comparable ? '' : html`<div class="aviso info">${sinComparar}</div>`}
        ${faltan.length ? html`<div class="aviso warn" role="status">Sin datos de ${faltan.join(', ')}: este resumen está incompleto.</div>` : ''}
        <h4>¿Mejoramos?</h4>
        <table><thead><tr><th>Indicador</th><th>Desde</th><th>Inicio</th><th>Al final</th><th>Cambio</th><th>Meta</th></tr></thead>
          <tbody>${d.indicadores.map(i => { const hay = i.desde < i.hasta; return html`<tr><td>${i.nombre}</td><td>${fmtFecha(i.desde, 'corta')}</td>
            <td>${hay ? pct(i.inicio) : '—'}</td><td><b>${pct(i.fin)}</b></td><td>${hay ? cambio(i) : '—'}</td><td>${pct(i.meta)}</td></tr>`; })}</tbody></table>
        <h4>Lo más grave que sigue abierto</h4>${lineas(d.graves, 'Sin problemas críticos ni altos.')}
        ${d.comparable ? html`<h4>Qué cambió</h4><div class="grid g3 riesgo-cambios">
          <div><h5>Resueltos</h5>${lineas(d.resueltos, 'Ninguno.')}</div>
          <div><h5>Salidos del alcance</h5><p class="nota-vista">Deshabilitados o excluidos: no son un logro.</p>${lineas(d.salidos, 'Ninguno.')}</div>
          <div><h5>Nuevos</h5>${lineas(d.nuevos, 'Ninguno.')}</div></div>` : ''}
        <h4>Riesgos aceptados</h4>
        <p>${d.legacy == null ? '— (sin datos de parches)' : d.legacy ? `${fmtN(d.legacy)} ${d.legacy === 1 ? 'equipo legacy' : 'equipos legacy'} fuera del indicador de parches.` : 'Ninguno registrado.'}</p>`);
    },
    casos(codigo) {
      const p = this.datos.problemas.find(x => x.codigo === codigo), mfa = codigo.startsWith('mfa_');
      Modal.open({
        title: p.titulo, subtitle: `${p.gravedad} · ${p.accion}`, filename: `riesgo_${codigo}`,
        noun: mfa ? 'usuarios' : 'equipos', empty: 'Sin casos',
        columns: [
          { key: 'caso', label: mfa ? 'Usuario' : 'Equipo', width: '1.6fr', val: r => r.caso, html: r => html`<span class="mono">${r.caso}</span>` },
          ...(mfa ? [{ key: 'tenant', label: 'Empresa', width: '.8fr', val: r => r.tenant }] : []),
          { key: 'de_quien', label: 'De quién', width: '1.6fr', val: r => r.de_quien || '—' },
          { key: 'desde', label: 'Desde', width: '1fr', val: r => r.desde, html: r => fecha(r.desde) },
          { key: 'accion', label: 'Qué hacer', width: '1.8fr', val: () => p.accion },
        ],
        load: () => Api.get('/api/riesgo/casos', { problema: codigo }, { channel: 'riesgo-x' }),
      });
    },
  };

  document.addEventListener('click', e => {
    const b = e.target.closest('[data-action^="riesgo-"]'); if (!b || b.disabled) return;
    if (b.dataset.action === 'riesgo-casos') Riesgo.casos(b.dataset.problema);
    else if (b.dataset.action === 'riesgo-retry') Riesgo.activate(true);
    else if (b.dataset.action === 'riesgo-imprimir') window.print();
  });
  document.addEventListener('change', e => { if (e.target.id === 'riesgo-t') Riesgo.trimestre(); });
  /* la hoja de impresión solo aplica con la pestaña Riesgo a la vista */
  window.addEventListener('beforeprint', () => document.body.classList.toggle('imprime-riesgo', $('#vista-riesgo').classList.contains('activa')));
  window.addEventListener('afterprint', () => document.body.classList.remove('imprime-riesgo'));

  A.Views = A.Views || {};
  A.Views.riesgo = Riesgo;
})(window.App);
