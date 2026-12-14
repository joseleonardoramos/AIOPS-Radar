/* =====================================================================
   10-riesgo.js  ·  Pestaña "Riesgo": docs/superpowers/specs/2026-12-14-tablero-riesgo-design.md.
   Una línea por problema (gravedad, casos, desde cuándo, qué hacer) con sus casos en un modal.
   Solo lectura. Las cifras salen de /api/riesgo, que usa las mismas marcas que las demás pestañas.
   ===================================================================== */
(function (A) {
  'use strict';
  const { Api, html, setHTML, $, fmtN, fmtFecha, isAbort, Modal, DataGrid } = A;

  const ORDEN = { 'Crítico': 0, 'Alto': 1, 'Medio': 2 };
  const GRAV = { 'Crítico': ['▲', 'e-critico'], 'Alto': ['△', 'e-alto'], 'Medio': ['•', 'e-medio'] };   /* nunca solo color */
  const FUENTE = { equipos: 'equipos', parches: 'parches', mfa: 'MFA' };
  const fecha = f => f ? fmtFecha(f, 'media') : '—';
  const etiqueta = g => html`<span class="etiqueta ${GRAV[g][1]}">${GRAV[g][0]} ${g}</span>`;
  const abrir = (r, texto) => html`<button type="button" class="boton boton-mini" data-action="riesgo-casos" data-problema="${r.codigo}">${texto}</button>`;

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
    casos(codigo) {
      const p = this.datos.problemas.find(x => x.codigo === codigo), mfa = codigo.startsWith('mfa_');
      Modal.open({
        title: p.titulo, subtitle: `${p.gravedad} · ${p.accion}`, filename: `riesgo_${codigo}`,
        noun: mfa ? 'usuarios' : 'equipos', empty: 'Sin casos',
        columns: [
          { key: 'caso', label: mfa ? 'Usuario' : 'Equipo', width: '1.6fr', val: r => r.caso, html: r => html`<span class="mono">${r.caso}</span>` },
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
  });

  A.Views = A.Views || {};
  A.Views.riesgo = Riesgo;
})(window.App);
