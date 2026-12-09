/* 05-main.js · arranque: router, historial de fechas, estado, eventos. Un unico listener por tipo de evento (delegacion). */
(function (A) {
  'use strict';
  const { CFG, store, Api, Data, Views, Drill, Modal, html, setHTML, setText, esc, $, $$, fmtFecha, fmtPct, isAbort } = A;
  const VISTAS_CON_FECHA = new Set(['panorama', 'cola', 'diferencias', 'higiene']);

  const Dates = {
    list: [],
    async init() {
      try { this.list = await Data.fechas(); } catch (e) { console.warn('Sin capa historica:', e.message); this.list = []; }
      if (!this.list.length) { store.set({ historial: false, fecha: null }); ['evolucion', 'comparar', 'trayectoria'].forEach(v => { const b = $(`nav [data-vista=${v}]`); if (b) b.hidden = true; }); return false; }
      store.set({ historial: true });
      $('#selector-fecha').innerHTML = this.list.map((f, i) => `<option value="${esc(f.snapshot_date)}">${esc(fmtFecha(f.snapshot_date, 'media'))} — ${fmtPct(f.compliance_pct, 1)}%${i === 0 ? ' (último)' : ''}</option>`).join('');
      const plano = this.list.map(f => `<option value="${esc(f.snapshot_date)}">${esc(f.snapshot_date)}</option>`).join('');
      $('#cmp-fecha-a').innerHTML = plano; $('#cmp-fecha-b').innerHTML = plano;
      $('#cmp-fecha-b').value = this.list[0].snapshot_date; $('#cmp-fecha-a').value = this.list[Math.min(7, this.list.length - 1)].snapshot_date;
      setText($('#info-historico'), `${this.list.length} snapshot${this.list.length === 1 ? '' : 's'} disponible${this.list.length === 1 ? '' : 's'}`);
      $('#barra-fecha').hidden = false;
      const f = store.get().fecha; if (f && !this.list.some(x => x.snapshot_date === f)) store.set({ fecha: null });
      this.sync(); return true;
    },
    idx() { const f = store.get().fecha; return f ? Math.max(0, this.list.findIndex(x => x.snapshot_date === f)) : 0; },
    /** Cambia la fecha. Se queda en la vista actual si esta tiene fecha; `panorama=true` fuerza ir al Panorama. */
    go(fecha, panorama) {
      if (!Dates.list.length) return;
      const i = Dates.list.findIndex(x => x.snapshot_date === fecha), quedarse = !panorama && VISTAS_CON_FECHA.has(store.get().vista);
      store.set({ fecha: i <= 0 ? null : fecha, ...(quedarse ? {} : { vista: 'panorama' }) }); Dates.sync();
    },
    step(d) { const n = this.idx() + d; if (n >= 0 && n < this.list.length) this.go(this.list[n].snapshot_date); },
    sync() {
      if (!this.list.length) return;
      const i = this.idx(); $('#selector-fecha').value = this.list[i].snapshot_date;
      $('[data-action=fecha-step][data-step="1"]').disabled = i >= this.list.length - 1; $('[data-action=fecha-step][data-step="-1"]').disabled = i === 0; $('#btn-hoy').hidden = i === 0;
      setHTML($('#aviso-fecha-pasada'), i === 0 ? '' : html`<div class="aviso info"><span>Estás viendo el snapshot del <b>${fmtFecha(this.list[i].snapshot_date, 'larga')}</b>. Todas las vistas con fecha (panorama, cola, diferencias, higiene y los listados de cada número) corresponden a ese día.</span></div>`);
    },
  };
  A.Dates = Dates;

  const Status = {
    render(s) {
      const punto = $('#punto-estado'), aviso = $('#aviso-panorama'), p = s.pipeline, pipelineMal = p && p.estado && !String(p.estado).startsWith('OK');
      const detalle = p ? html`<b>Última corrida del pipeline: ${p.estado}.</b> ${p.mensaje || ''}` : '';
      if (s.modo_demo) {
        punto.className = 'punto demo'; setHTML($('#texto-estado'), '<b>MODO DEMO</b> — datos de ejemplo');
        setHTML(aviso, html`<div class="aviso info"><span>Datos de ejemplo. Para ver cifras reales pon <span class="mono">MODO_DEMO=false</span> en el <span class="mono">.env</span> y reinicia el contenedor</span></div>`);
      } else if (s.fresco && !pipelineMal) {
        punto.className = 'punto ok'; setText($('#texto-estado'), `Snapshot ${s.ultimo_snapshot} · ${s.dias_historico || 0} días de histórico`); setHTML(aviso, '');
      } else if (s.fresco) {        /* datos de ayer pero la ultima corrida fallo: hay que enterarse hoy, no mañana */
        punto.className = 'punto alerta'; setText($('#texto-estado'), `Snapshot ${s.ultimo_snapshot} · la última corrida falló`);
        setHTML(aviso, html`<div class="aviso alerta" role="alert"><span>${detalle}</span></div>`);
      } else {
        punto.className = 'punto alerta'; setText($('#texto-estado'), s.mensaje || 'Datos desactualizados');
        setHTML(aviso, html`<div class="aviso alerta" role="alert"><span><b>Datos desactualizados.</b> ${s.mensaje || ''} ${p ? detalle : 'El job de carga no corrió o falló: revisa el log del servicio programador.'}</span></div>`);
      }
      setText($('#hora-actualizado'), 'Actualizado ' + new Date().toLocaleTimeString(CFG.LOCALE, { hour: '2-digit', minute: '2-digit' }));
    },
    offline(e) {
      if (isAbort(e)) return;
      $('#punto-estado').className = 'punto alerta'; setText($('#texto-estado'), 'Sin conexión');
      setHTML($('#aviso-panorama'), html`<div class="aviso alerta" role="alert"><span><b>No se pudo conectar con la API.</b> ${e.message}</span><button class="boton" type="button" data-action="refresh">Reintentar</button></div>`);
    },
  };
  async function poll() {
    try { const s = await Data.salud(); Status.render(s); const prev = store.get().snapshot, ver = s.version_datos || s.ultimo_snapshot; if (ver !== prev) { if (prev) Api.invalidate(); store.set({ snapshot: ver }); } return s; }
    catch (e) { Status.offline(e); return null; }
  }
  async function refresh() {
    const b = $('#btn-refrescar'); b.disabled = true; b.firstElementChild.classList.add('girando');
    try { Api.invalidate(); await poll(); await Views[store.get().vista].activate(true); } finally { b.disabled = false; b.firstElementChild.classList.remove('girando'); }
  }

  function showView(v) {
    $('#zona-fecha').hidden = !VISTAS_CON_FECHA.has(v);
    $$('.vista').forEach(s => s.classList.toggle('activa', s.id === 'vista-' + v));
    $$('nav [data-vista]').forEach(b => b.setAttribute('aria-selected', String(b.dataset.vista === v)));
    Modal.close(); const view = Views[v]; view && view.activate();
  }
  function parseHash() {
    const [path, qs] = location.hash.slice(1).split('?'), parts = path.split('/').filter(Boolean), p = new URLSearchParams(qs || ''), vista = Views[parts[0]] ? parts[0] : 'panorama';
    return { vista, host: vista === 'trayectoria' && parts[1] ? decodeURIComponent(parts[1]) : null, fecha: p.get('f') || null };
  }
  function writeHash(s) {
    const h = '#/' + s.vista + (s.vista === 'trayectoria' && s.host ? '/' + encodeURIComponent(s.host) : '') + (s.fecha ? '?f=' + s.fecha : '');
    if (location.hash !== h) location.hash = h;
  }
  let booting = true;
  store.subscribe((s, changed, prev) => {
    if (booting) return;
    if (changed.includes('vista')) showView(s.vista);
    else if (changed.includes('fecha')) Views[s.vista].activate();
    else if (changed.includes('host') && s.vista === 'trayectoria') Views.trayectoria.activate();
    if (changed.includes('snapshot') && prev.snapshot) Views[s.vista].activate();
    if (changed.some(k => ['vista', 'host', 'fecha'].includes(k))) writeHash(s);
  });
  window.addEventListener('hashchange', () => store.set(parseHash()));

  document.addEventListener('click', e => {
    if (!e.target.closest('.campo-busqueda')) setHTML($('#sugerencias'), '');
    const t = e.target.closest('[data-action]'); if (!t || t.disabled) return; const d = t.dataset;
    switch (d.action) {
      case 'vista': store.set({ vista: d.vista }); break;
      case 'drill': Drill.open(d.drill, d.arg, { modo: d.modo, titulo: d.titulo }); break;
      case 'host': { Modal.close(); const s = store.get(); if (s.vista === 'trayectoria' && s.host === d.host) Views.trayectoria.show(d.host); else store.set({ vista: 'trayectoria', host: d.host }); break; }
      case 'dia': Views.trayectoria.dia(Number(d.i)); break;
      case 'fecha': Modal.close(); Dates.go(d.fecha, true); break;
      case 'logout': A.Login.salir(); break;
      case 'fecha-step': Dates.step(Number(d.step)); break;
      case 'fecha-hoy': Dates.go(Dates.list[0].snapshot_date); break;
      case 'retry': Views[d.view] && Views[d.view].activate(true); break;
      case 'refresh': refresh(); break;
      case 'reset-cola': Views.cola.reset(); break;
      case 'comparar': Views.comparar.run(); break;
      case 'close-modal': Modal.close(); break;
    }
  });
  document.addEventListener('change', e => {
    const t = e.target;
    if (t.matches('select[data-grid=cola]')) Views.cola.setField(t.dataset.field, t.value);
    else if (t.id === 'dias-tendencia') Views.panorama.tendencia();
    else if (t.id === 'rango-dias' || t.id === 'granularidad') Views.evolucion.grafico();
    else if (t.id === 'selector-fecha') Dates.go(t.value);
    else if (t.id === 'solo-cambios' && Views.trayectoria.host) Views.trayectoria.show(Views.trayectoria.host);
  });
  document.addEventListener('input', e => { if (e.target.id === 'busca-equipo') Views.trayectoria.suggest(); });
  document.addEventListener('keydown', e => {
    const inp = e.target.id === 'busca-equipo', box = $('#sugerencias'), items = $$('.sugerencia', box);
    if (inp && e.key === 'ArrowDown' && items.length) { items[0].focus(); e.preventDefault(); }
    else if (inp && e.key === 'Enter' && items.length) { items[0].click(); e.preventDefault(); }
    else if (e.key === 'Escape' && (box.contains(e.target) || inp)) { setHTML(box, ''); $('#busca-equipo').focus(); }
    else if (e.target.classList && e.target.classList.contains('sugerencia')) {
      const i = items.indexOf(e.target);
      if (e.key === 'ArrowDown') { (items[i + 1] || items[i]).focus(); e.preventDefault(); } else if (e.key === 'ArrowUp') { (i > 0 ? items[i - 1] : $('#busca-equipo')).focus(); e.preventDefault(); }
    }
  });
  let lastPoll = Date.now();      /* sondeo ligero: solo con la pestaña visible; recarga datos unicamente si cambio la version de datos (carga nueva, aunque sea del mismo dia, o excepcion) */
  setInterval(() => { if (!document.hidden) { lastPoll = Date.now(); poll(); } }, CFG.POLL_MS);
  document.addEventListener('visibilitychange', () => { if (!document.hidden && Date.now() - lastPoll > CFG.POLL_MS / 2) { lastPoll = Date.now(); poll(); } });
  window.addEventListener('pagehide', () => Api.cancelAll());

  async function init() {
    await A.Login.requerir(); store.set(parseHash()); await poll(); await Dates.init(); await A.Gestion.cargar(); booting = false; showView(store.get().vista); writeHash(store.get());
  }
  A.start = init; A.debug = { store, Api, Dates };
  document.addEventListener('DOMContentLoaded', init);
})(window.App);
