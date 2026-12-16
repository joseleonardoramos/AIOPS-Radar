/* =====================================================================
   07-excepciones.js  ·  Pestaña "Excepciones" (fase E1, solo lectura): docs/DISENO_EXCEPCIONES.md §7.
   Arriba, cuántos objetos saca hoy cada indicador por excepción (con drill-down y aviso de porcentaje);
   abajo, todas las excepciones con su estado. Crear, extender y revocar (solo Admin) vive en 08-gestion.js.
   Depende de App (00-core, 01-ui). Se carga después de 06-parches.js (orden alfabético del build).
   ===================================================================== */
(function (A) {
  'use strict';
  const { Api, html, setHTML, $, fmtN, fmtPct, fmtFecha, isAbort, Modal, DataGrid } = A;

  const CLASIF = {
    nombre_virtual_cluster: 'Nombre virtual de clúster', infraestructura: 'Infraestructura', sistema_legacy: 'Sistema legacy',
    fuera_de_alcance_aprobado: 'Fuera de alcance aprobado', falso_positivo: 'Falso positivo', cuenta_servicio: 'Cuenta de servicio',
    cuenta_tecnica: 'Cuenta técnica', cuenta_compartida: 'Cuenta compartida',
    break_glass: 'Break-glass', otro: 'Otro',
  };
  const ESTADOS = { VIGENTE: 'Vigente', POR_VENCER: 'Por vencer', VENCIDA: 'Vencida', REVOCADA: 'Revocada' };
  const PLURAL = { VIGENTE: 'Vigentes', POR_VENCER: 'Por vencer', VENCIDA: 'Vencidas', REVOCADA: 'Revocadas' };
  const SIMBOLO = { POR_VENCER: '△', VENCIDA: '▲' };                 /* el estado nunca va solo por color */
  const INDICADOR = { compliance: 'Compliance de equipos', parches: 'Parches', mfa: 'MFA' };
  const CORTO = { compliance: 'Compliance', parches: 'Parches', mfa: 'MFA' };
  const clasif = c => CLASIF[c] || c || '—';
  const estado = e => html`${SIMBOLO[e] ? SIMBOLO[e] + ' ' : ''}${ESTADOS[e] || e || '—'}`;
  const hasta = r => r.permanente ? 'Permanente' : fmtFecha(r.hasta_efectiva || r.vigente_hasta, 'media');
  const nombreInd = i => INDICADOR[i.afecta] + (i.tenant_nombre || i.tenant ? ' · ' + (i.tenant_nombre || i.tenant) : '');

  const COLS = [
    { key: 'clave', label: 'Objeto', width: '1.4fr', html: r => html`<span class="mono">${r.clave}</span>`, val: r => r.clave },
    { key: 'afecta', label: 'Indicador', width: '.9fr', val: r => CORTO[r.afecta] + (r.tenant ? ' · ' + r.tenant : '') },
    { key: 'clasificacion', label: 'Clasificación', width: '1.5fr', val: r => clasif(r.clasificacion) },
    { key: 'estado', label: 'Estado', width: '.9fr', html: r => estado(r.estado), val: r => ESTADOS[r.estado] || r.estado },
    { key: 'motivo', label: 'Motivo', width: '2fr', val: r => r.motivo || '' },
    { key: 'vigente_desde', label: 'Desde', width: '.9fr', val: r => r.vigente_desde, html: r => fmtFecha(r.vigente_desde, 'media') },
    { key: 'hasta_efectiva', label: 'Hasta', width: '.9fr', val: r => r.permanente ? 'Permanente' : (r.hasta_efectiva || r.vigente_hasta), html: r => hasta(r) },
    { key: 'creado_por', label: 'Dueño', width: '1.2fr', val: r => r.creado_por || '—' },
  ];
  /* Una VENCIDA sigue ocupando el indice unico (revocado_en IS NULL): sin estos botones no se podria volver a excluir el objeto */
  const activa = r => r.estado !== 'REVOCADA';
  const ACCION = { key: '_gestion', label: 'Acción', width: '170px', export: false, val: () => '',          /* solo Admin (08-gestion.js) */
    html: r => activa(r) ? html`${r.permanente || r.estado === 'VENCIDA' ? '' : html`<button class="boton boton-mini" type="button" data-action="gestion-extender" data-id="${r.id}">Extender</button> `}<button
      class="boton boton-mini" type="button" data-action="gestion-revocar" data-id="${r.id}">Revocar</button>` : '' };
  const COLS_EXCLUIDOS = [
    { key: 'clave', label: 'Objeto', width: '1.4fr', html: r => html`<span class="mono">${r.clave}</span>`, val: r => r.clave },
    { key: 'clasificacion', label: 'Clasificación', width: '1.2fr', val: r => clasif(r.clasificacion) },
    { key: 'motivo', label: 'Motivo', width: '2.2fr', val: r => r.motivo || '' },
    { key: 'hasta_efectiva', label: 'Hasta', width: '.9fr', val: r => r.hasta_efectiva || 'Permanente', html: r => r.hasta_efectiva ? fmtFecha(r.hasta_efectiva, 'media') : 'Permanente' },
    { key: 'creado_por', label: 'Dueño', width: '1.2fr', val: r => r.creado_por || '—' },
  ];

  const Excepciones = {
    id: 'excepciones', token: 0, key: null, grid: null, datos: null,
    async activate(force) {
      const k = A.store.get().snapshot || '';
      if (!force && this.key === k) return;
      $('#exc-nueva').hidden = !A.Gestion.yo.admin;
      if (!this.grid) this.grid = DataGrid($('#grid-excepciones'), { columns: A.Gestion.yo.admin ? COLS.concat(ACCION) : COLS, filename: 'excepciones', noun: 'excepciones', height: 460,
        label: 'Excepciones', emptyText: 'Sin excepciones con este filtro', placeholder: 'Buscar objeto, motivo, dueño…' });
      const t = ++this.token;
      try {
        const d = await Api.get('/api/excepciones', null, { channel: 'excepciones' });
        if (t !== this.token) return;
        this.key = k; this.datos = d; this.render(d);
        setHTML($('#excepciones-error'), '');
      } catch (e) {
        if (isAbort(e)) return;
        setHTML($('#excepciones-error'), html`<div class="error-panel" role="alert">No se pudieron cargar las excepciones: ${e.message}<br>
          <button class="boton" type="button" data-action="exc-retry">Reintentar</button></div>`);
      }
    },
    render(d) {
      setHTML($('#excepciones-indicadores'), d.indicadores.length
        ? html`<div class="grid g3">${d.indicadores.map(i => this.tarjeta(i, d.aviso_pct))}</div>`
        : '<div class="vacio">Sin indicadores con datos</div>');
      const sel = $('#exc-estado'), actual = sel.value;
      const total = Object.values(d.estados).reduce((s, n) => s + n, 0);
      setHTML(sel, html`<option value="">Todas (${fmtN(total)})</option>${Object.keys(PLURAL).map(e =>
        html`<option value="${e}">${PLURAL[e]} (${fmtN(d.estados[e] || 0)})</option>`)}`);
      sel.value = actual;
      this.grid.setRows(d.excepciones);
      this.filtrar();
    },
    tarjeta(i, avisoPct) {
      return html`<section class="tarjeta" aria-label="${nombreInd(i)}">
        <div class="tarjeta-cabecera"><h3>${nombreInd(i)}</h3><span class="contador">${fmtFecha(i.fecha, 'corta')}</span></div>
        <button type="button" class="kpi" data-action="exc-drill" data-afecta="${i.afecta}" data-tenant="${i.tenant || ''}" ${i.excluidos ? '' : 'disabled'}>${fmtN(i.excluidos)}</button>
        <div class="kpi-detalle">excluidos por excepción · ${fmtPct(i.pct)} % del universo (${fmtN(i.en_indicador + i.excluidos)})</div>
        <div class="kpi-delta"><span class="etiqueta ${i.aviso ? 'e-alto' : 'e-ok'}">${i.aviso ? `▲ Supera el ${fmtN(avisoPct)} %` : `Dentro del ${fmtN(avisoPct)} %`}</span></div>
      </section>`;
    },
    filtrar() {
      const e = $('#exc-estado').value;
      this.grid.setFilter('estado', e ? r => r.estado === e : null);
    },
    drill(afecta, tenant) {
      const i = this.datos.indicadores.find(x => x.afecta === afecta && (x.tenant || '') === tenant);
      Modal.open({
        title: `Excluidos por excepción · ${i ? nombreInd(i) : INDICADOR[afecta]}`,
        subtitle: i ? `Snapshot del ${fmtFecha(i.fecha, 'media')} · fuera del indicador, no borrados` : '',
        columns: COLS_EXCLUIDOS, filename: `excluidos_${afecta}`, noun: afecta === 'mfa' ? 'usuarios' : 'equipos', empty: 'Sin objetos excluidos',
        load: async () => (await Api.get('/api/excepciones/excluidos', { afecta, tenant: tenant || null }, { channel: 'excepciones-x' })).filas,
      });
    },
  };

  document.addEventListener('click', e => {
    const b = e.target.closest('[data-action^="exc-"]'); if (!b || b.disabled) return;
    if (b.dataset.action === 'exc-drill') Excepciones.drill(b.dataset.afecta, b.dataset.tenant || '');
    else if (b.dataset.action === 'exc-retry') Excepciones.activate(true);
  });
  document.addEventListener('change', e => { if (e.target.id === 'exc-estado') Excepciones.filtrar(); });

  A.CLASIF = CLASIF;                                               /* 08-gestion.js usa las mismas etiquetas */
  A.Views = A.Views || {};
  A.Views.excepciones = Excepciones;
})(window.App);
