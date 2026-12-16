/* =====================================================================
   10-riesgo.js  ·  Pestaña "Riesgo": docs/superpowers/specs/2026-12-14-tablero-riesgo-design.md.
   Dos vistas: Hoy (los problemas abiertos, uno por línea, con sus casos en un modal) y Trimestre (indicadores contra la meta y qué cambió).
   Las cifras salen de /api/riesgo, que usa las mismas marcas que las demás pestañas. Un Admin anota responsable, estado y fecha
   de cada problema o caso (entrega 2); anotar o aceptar no cambia ninguna cifra.
   ===================================================================== */
(function (A) {
  'use strict';
  const { Api, html, raw, setHTML, $, $$, fmtN, fmtPct, fmtFecha, isoLocal, isAbort, Modal, toCSV, download } = A;

  const ORDEN = { 'Crítico': 0, 'Alto': 1, 'Medio': 2 };
  const GRAV = { 'Crítico': 'g-critico', 'Alto': 'g-alto', 'Medio': 'g-medio' };   /* nunca solo color: siempre con la palabra */
  const FUENTE = { equipos: 'equipos', parches: 'parches', mfa: 'MFA' };
  const EMPRESAS = { catador: 'El Catador', bona: 'Bona' };
  const fecha = f => f ? fmtFecha(f, 'media') : '—';
  const etiqueta = g => html`<span class="riesgo-grav"><i class="riesgo-punto ${GRAV[g]}"></i>${g}</span>`;

  const nombreTrimestre = t => t ? `${t.slice(-1)}.º trimestre de ${t.slice(0, 4)}` : '';
  const pct = v => v == null ? '—' : `${fmtPct(v)} %`;
  const cambio = i => {   /* solo la flecha lleva color; el signo del número lo dice también sin color */
    if (i.inicio == null || i.fin == null) return '—';
    const d = i.fin - i.inicio;
    return html`${d ? html`<span class="${d > 0 ? 'riesgo-sube' : 'riesgo-baja'}">${d > 0 ? '▲' : '▼'}</span>` : '='} ${d > 0 ? '+' : ''}${fmtPct(d)}`;
  };
  const lineas = (filas, vacio) => filas.length
    ? html`<ul class="riesgo-lista">${filas.map(f => html`<li><span>${etiqueta(f.gravedad)} ${f.titulo}</span><b>${fmtN(f.casos)}</b></li>`)}</ul>`
    : html`<p class="nota-vista">${vacio}</p>`;

  /* ---- seguimiento ---- */
  const ESTADOS = ['Pendiente', 'En curso', 'Aceptado'];
  const compromiso = s => !s || !s.fecha ? '—' : `${s.estado === 'Aceptado' ? 'revisar ' : ''}${fecha(s.fecha)}${s.vencida ? ' · vencida' : s.revision_vencida ? ' · revisión vencida' : ''}`;
  const resumenSeg = p => {
    const s = p.seguimiento, propios = p.propios ? `${p.propios} ${p.propios === 1 ? 'caso' : 'casos'} con seguimiento propio` : '';
    const partes = s ? [s.responsable || 'Sin asignar', s.estado, s.fecha ? compromiso(s) : ''] : [];
    return [...partes, propios].filter(Boolean).join(' · ');
  };
  const puedeAnotar = d => d.seguimiento_disponible && A.Gestion.yo.habilitada && A.Gestion.yo.admin;
  const aceptado = a => `${a.titulo}${a.caso ? ` · ${a.caso}` : ''}: ${a.motivo} (revisar ${fecha(a.fecha)})`;

  /* ---- gráficos: SVG y CSS propios; el estado final es el dibujado, la animación solo lo trae hasta ahí ---- */
  function curva(serie) {
    if (serie.length < 2) return '';
    const W = 320, H = 72, dia = f => Date.parse(f), x0 = dia(serie[0].fecha), ancho = dia(serie[serie.length - 1].fecha) - x0;
    const tope = Math.max(1, ...serie.map(p => p.casos));
    const pts = serie.map(p => [4 + (dia(p.fecha) - x0) / ancho * (W - 8), 6 + (1 - p.casos / tope) * (H - 6), p]);   /* base en cero */
    const linea = pts.map(([x, y], i) => {
      if (!i) return `M${x.toFixed(1)} ${y.toFixed(1)}`;
      const [ax, ay] = pts[i - 1], m = ((ax + x) / 2).toFixed(1);   /* suave y sin pasarse de los valores */
      return `C${m} ${ay.toFixed(1)} ${m} ${y.toFixed(1)} ${x.toFixed(1)} ${y.toFixed(1)}`;
    }).join(' ');
    const [fx, fy] = pts[pts.length - 1], uno = serie[0], ult = serie[serie.length - 1];
    return html`<figure class="riesgo-curva"><svg viewBox="0 0 ${W} ${H + 8}" role="img"
        aria-label="Casos abiertos: ${uno.casos} el ${fecha(uno.fecha)}, ${ult.casos} el ${fecha(ult.fecha)}">
      <path class="area" d="${linea} L${fx.toFixed(1)} ${H} L4 ${H} Z"></path>
      <path class="trazo" d="${linea}" pathLength="1"></path>
      <circle class="fin" cx="${fx.toFixed(1)}" cy="${fy.toFixed(1)}" r="4"></circle>
      ${pts.map(([x, y, p]) => html`<circle class="toque" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="7"><title>${fecha(p.fecha)}: ${p.casos} casos</title></circle>`)}
    </svg><figcaption><span>${fmtFecha(uno.fecha, 'corta')}</span><span>${fmtFecha(ult.fecha, 'corta')}</span></figcaption></figure>`;
  }
  const variacion = (serie, f = fecha) => {
    if (serie.length < 2) return '';
    const d = serie[serie.length - 1].casos - serie[0].casos;
    return `${d ? `${fmtN(Math.abs(d))} ${d < 0 ? 'menos' : 'más'} que` : 'Igual que'} el ${f(serie[0].fecha)}`
      + (d < 0 ? ' (incluye los que salieron del alcance)' : '');   /* excluir o deshabilitar no es arreglar */
  };
  function dona(porGravedad, total) {
    const partes = Object.keys(ORDEN).filter(g => porGravedad[g]);
    let pos = 0;
    const arcos = partes.map(g => {
      const largo = porGravedad[g] / total * 100, hueco = partes.length > 1 ? 4 : 0, trazo = Math.max(largo - hueco, .1);
      const c = `<circle class="${GRAV[g]}" cx="60" cy="60" r="50" pathLength="100" stroke-dasharray="${trazo.toFixed(2)} ${(100 - trazo).toFixed(2)}" stroke-dashoffset="${(-pos - hueco / 2).toFixed(2)}"></circle>`;
      pos += largo;
      return c;
    }).join('');
    return html`<svg class="riesgo-dona" viewBox="0 0 120 120" role="img" aria-label="Casos por gravedad: ${partes.map(g => `${porGravedad[g]} ${g}`).join(', ')}">
        <g transform="rotate(-90 60 60)">${raw(arcos)}</g>
        <text x="60" y="64" class="cifra">${fmtN(total)}</text><text x="60" y="80">casos abiertos</text></svg>
      <ul class="riesgo-leyenda">${Object.keys(ORDEN).map(g => html`<li><span><i class="riesgo-punto ${GRAV[g]}"></i>${g}</span><b>${fmtN(porGravedad[g] || 0)}</b></li>`)}</ul>`;
  }
  function panel(d) {
    if (!Object.values(d.fuentes).some(Boolean))   /* sin datos no es "cero riesgos" */
      return html`<div class="tarjeta"><div class="nota-vista">Casos abiertos</div><div class="riesgo-total">—</div><div class="vacio">Sin datos</div></div>`;
    const total = d.problemas.reduce((n, p) => n + p.casos, 0), tope = Math.max(1, ...d.problemas.map(p => p.casos));
    if (!total) return html`<div class="tarjeta"><div class="nota-vista">Casos abiertos</div><div class="riesgo-total">0</div><div class="vacio">Sin problemas abiertos</div></div>`;
    const porGravedad = {};
    d.problemas.forEach(p => { porGravedad[p.gravedad] = (porGravedad[p.gravedad] || 0) + p.casos; });
    return html`<div class="tarjeta riesgo-lado">${dona(porGravedad, total)}
        <p class="nota-vista">${variacion(d.serie)}</p>${curva(d.serie)}</div>
      <div class="tarjeta"><p class="nota-vista">Pulsa un problema para ver quién, desde cuándo y qué hacer</p>
        <ul class="riesgo-barras">${d.problemas.map((p, i) => html`<li>
          <button class="riesgo-barra-problema" type="button" data-action="riesgo-casos" data-problema="${p.codigo}" title="${p.accion} · desde ${fecha(p.desde)}">
            <span class="nombre"><i class="riesgo-punto ${GRAV[p.gravedad]}"></i><span class="solo-lector">${p.gravedad}: </span>${p.titulo}${resumenSeg(p)
              ? html`<small class="riesgo-seg${p.seguimiento?.vencida || p.seguimiento?.revision_vencida ? ' vencido' : ''}">${resumenSeg(p)}</small>` : ''}</span>
            <span class="pista"><i class="${GRAV[p.gravedad]}" style="width:${Math.max(2, p.casos / tope * 100).toFixed(1)}%;animation-delay:${i * 40}ms"></i></span>
            <b>${fmtN(p.casos)}</b></button>${puedeAnotar(d) ? html`<button class="boton boton-mini" type="button" data-action="riesgo-anotar" data-problema="${p.codigo}"
              aria-label="Anotar seguimiento de ${p.titulo}">Anotar</button>` : ''}</li>`)}</ul></div>`;
  }
  const avance = i => {
    const hay = i.desde < i.hasta, ancho = v => Math.min(100, Math.max(0, v || 0)).toFixed(1);
    return html`<li class="tarjeta"><span class="nombre">${i.nombre}</span>
      <span class="valor"><b>${pct(i.fin)}</b> ${hay ? cambio(i) : ''}</span>
      <span class="pista">${i.fin == null ? '' : html`<i class="g-serie" style="width:${ancho(i.fin)}%"></i>`}<em style="left:${ancho(i.meta)}%"></em></span>
      <span class="detalle">${hay ? `${pct(i.inicio)} el ${fmtFecha(i.desde, 'corta')}` : `un solo día de datos (${fmtFecha(i.desde, 'corta')})`} · meta ${pct(i.meta)}</span></li>`;
  };
  const suma = filas => filas.reduce((n, f) => n + f.casos, 0);
  const legado = d => d.legacy == null ? '— (sin datos de parches)' : d.legacy ? `${fmtN(d.legacy)} ${d.legacy === 1 ? 'equipo legacy' : 'equipos legacy'} fuera del indicador de parches.` : 'Ninguno registrado.';
  const SIN_COMPARAR = 'Todavía no hay con qué comparar: este trimestre tiene un solo día de datos.';
  const cifra = (n, titulo, nota) => html`<div><div class="riesgo-cifra">${fmtN(n)}</div><div>${titulo}</div><div class="nota-vista">${nota}</div></div>`;

  const COLS = [{ key: 'gravedad', label: 'Gravedad' }, { key: 'titulo', label: 'Problema' }, { key: 'casos', label: 'Casos' },
    { key: 'desde', label: 'Desde' }, { key: 'accion', label: 'Qué hacer' },
    { key: 'responsable', label: 'Responsable', val: p => p.seguimiento?.responsable || '' },
    { key: 'estado', label: 'Estado', val: p => p.seguimiento?.estado || 'Pendiente' },
    { key: 'compromiso', label: 'Compromiso', val: p => p.seguimiento?.fecha || '' }];

  const Riesgo = {
    id: 'riesgo', token: 0, key: null, datos: null, vista: 'hoy',
    empresa: () => $('#riesgo-empresa').value,
    de() { return this.empresa() ? ` de ${EMPRESAS[this.empresa()]}` : ''; },
    async activate(force) {
      const k = `${A.store.get().snapshot || ''}|${this.empresa()}`;
      if (!force && this.key === k) return;
      const t = ++this.token;
      this.sinReporte();
      try {
        const d = await Api.get('/api/riesgo', { empresa: this.empresa() || null }, { channel: 'riesgo' });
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
      setHTML($('#riesgo-fuentes'), html`${sin.length ? html`<div class="aviso warn" role="status">Sin datos de ${sin.map(([n]) => FUENTE[n]).join(', ')}${this.de()}: sus problemas no aparecen en la lista.</div>` : ''}
        ${con.length ? html`<div class="nota-vista"><b>${fmtN(d.equipos_distintos)}</b> equipos distintos con algún problema.
          ${con.map(([n, f]) => ` ${FUENTE[n]}: al ${fecha(f.fecha)}, datos desde el ${fecha(f.desde_datos)}.`)}</div>` : ''}`);
      $('#riesgo-acc-hoy').disabled = !con.length;
      setHTML($('#riesgo-panel'), panel(d));
    },
    ver(v) {
      this.vista = v;
      $$('[data-action=riesgo-vista]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === v)));
      $('#riesgo-hoy').hidden = v !== 'hoy'; $('#riesgo-acc-hoy').hidden = v !== 'hoy';
      $('#riesgo-trimestre').hidden = v !== 'trimestre'; $('#riesgo-acc-tri').hidden = v !== 'trimestre';
    },
    async trimestre() {
      const sel = $('#riesgo-t');
      this.sinReporte();   /* mientras carga o si falla, el papel no lleva el reporte anterior (quizá de otra empresa) */
      try {
        const d = await Api.get('/api/riesgo/trimestre', { t: sel.value || null, empresa: this.empresa() || null }, { channel: 'riesgo-t' });
        setHTML(sel, html`${d.disponibles.map(t => html`<option value="${t}">${nombreTrimestre(t)}</option>`)}`);
        sel.value = d.t || '';
        this.resumen(d);
      } catch (e) {
        if (!isAbort(e)) setHTML($('#riesgo-resumen'), html`<div class="error-panel" role="alert">No se pudo cargar el resumen: ${e.message}</div>`);
      }
    },
    resumen(d) {
      this.reporte(d);
      if (!d.t) { setHTML($('#riesgo-resumen'), '<div class="vacio">Sin datos</div>'); return; }
      const faltan = Object.entries(d.fuentes).filter(([, hay]) => !hay).map(([n]) => FUENTE[n]);   /* va dentro: se imprime */
      setHTML($('#riesgo-resumen'), html`
        <h2 class="riesgo-titulo">Riesgo TI · ${nombreTrimestre(d.t)}</h2>
        <p class="nota-vista">Hasta el ${fecha(d.fin)}. Cada indicador compara desde su primer día con datos en el trimestre. Barra: al final · línea discontinua: meta.</p>
        ${faltan.length ? html`<div class="aviso warn" role="status">Sin datos de ${faltan.join(', ')}${this.de()}: este resumen está incompleto.</div>` : ''}
        <ul class="riesgo-avance">${d.indicadores.map(avance)}</ul>
        <div class="riesgo-fila">
          ${d.serie.length < 2 ? '' : html`<div class="tarjeta"><h4>Casos abiertos en el trimestre</h4>
            <p class="nota-vista">${fmtN(d.serie[d.serie.length - 1].casos)} al final. ${variacion(d.serie)}.</p>${curva(d.serie)}</div>`}
          <div class="tarjeta"><h4>Qué cambió</h4>
            ${d.comparable ? html`<div class="riesgo-cifras">${cifra(suma(d.resueltos), 'Resueltos', 'arreglados')}${cifra(suma(d.nuevos), 'Nuevos', 'aparecieron')}
              ${cifra(suma(d.salidos), 'Salidos', 'deshabilitados o excluidos: no son un logro')}</div>` : html`<p class="nota-vista">${SIN_COMPARAR}</p>`}
            <h4>Riesgos aceptados</h4>
            ${d.aceptados.length ? html`<ul class="riesgo-aceptados">${d.aceptados.map(a => html`<li>${aceptado(a)}</li>`)}</ul>` : ''}
            <p>${legado(d)}</p></div></div>
        <details class="tarjeta" id="riesgo-detalle"><summary>Ver el detalle por problema</summary>
          <h4>Lo más grave que sigue abierto</h4>${lineas(d.graves, 'Sin problemas críticos ni altos.')}
          ${d.comparable ? html`<div class="grid g3 riesgo-cambios">
            <div><h5>Resueltos</h5>${lineas(d.resueltos, 'Ninguno.')}</div>
            <div><h5>Salidos del alcance</h5>${lineas(d.salidos, 'Ninguno.')}</div>
            <div><h5>Nuevos</h5>${lineas(d.nuevos, 'Ninguno.')}</div></div>` : ''}</details>`);
    },
    /* Reporte ejecutivo: una hoja A4 dibujada para papel con los mismos datos del resumen. En pantalla no se ve (display:none). */
    sinReporte(texto = 'Sin reporte: el resumen no se cargó. Recarga la página antes de imprimir.') {
      setHTML($('#riesgo-reporte'), html`<div class="rp-mast"><span>${EMPRESAS[this.empresa()] || 'El Catador, S.A. y Bona'} · Infraestructura TI</span><span>Reporte de riesgo</span></div>
        <p class="rp-baja">${texto}</p>`);
    },
    reporte(d) {
      const el = $('#riesgo-reporte'), emp = EMPRESAS[this.empresa()], dia = f => `${fmtFecha(f, 'corta')} ${f.slice(0, 4)}`;   /* sin día de la semana: es papel */
      if (!d.t || !Object.values(d.fuentes).some(Boolean)) { this.sinReporte(`Sin datos${this.de()} para este reporte.`); return; }
      const total = Object.values(d.abiertos).reduce((n, v) => n + v, 0), crit = d.abiertos['Crítico'] || 0, medios = d.abiertos['Medio'] || 0;
      const cambioTotal = d.serie.length > 1 ? d.serie[d.serie.length - 1].casos - d.serie[0].casos : null;
      const titular = cambioTotal == null ? `${emp ? `En ${emp} hay` : 'Hay'} ${fmtN(total)} casos de riesgo abiertos.`
        : `${emp ? `En ${emp} el riesgo abierto` : 'El riesgo abierto'} ${cambioTotal < 0 ? 'bajó' : cambioTotal > 0 ? 'subió' : 'se mantuvo'}`
          + (crit ? `${cambioTotal <= 0 ? ', pero' : ' y'} ${crit === 1 ? 'sigue 1 caso crítico que pide' : `siguen ${fmtN(crit)} casos críticos que piden`} acción.` : ', y no quedan casos críticos.');
      const fila = i => {
        const hay = i.desde < i.hasta, ancho = v => Math.min(100, Math.max(0, v || 0)).toFixed(1);
        return html`<div class="rp-fila"><span>${i.nombre}</span><div class="rp-via"><b style="width:${ancho(i.fin)}%"></b><u style="left:${ancho(i.meta)}%"></u></div>
          <span class="rp-pct">${pct(i.fin)}</span><span class="rp-dif">${hay ? cambio(i) : ''}</span></div>`;
      };
      const resto = d.graves.slice(6), mas = [];
      if (resto.length) mas.push(`${resto.length} ${resto.length === 1 ? 'problema crítico o alto más' : 'problemas críticos o altos más'} (${fmtN(suma(resto))} casos)`);
      if (medios) mas.push(`${fmtN(medios)} casos medios`);
      const faltan = Object.entries(d.fuentes).filter(([, hay]) => !hay).map(([n]) => FUENTE[n]);
      setHTML(el, html`
        <div class="rp-mast"><span>${emp || 'El Catador, S.A. y Bona'} · Infraestructura TI</span>
          <span>Reporte de riesgo${emp ? ` de ${emp}` : ''} · ${nombreTrimestre(d.t)} · datos al ${dia(d.fin)}</span></div>
        <h1 class="rp-titular">${titular}</h1>
        <p class="rp-baja">${fmtN(total)} casos abiertos${cambioTotal == null ? '' : `, ${variacion(d.serie, dia)}`}.
          ${faltan.length ? `Sin datos de ${faltan.join(', ')}${this.de()}: el reporte está incompleto.` : ''}</p>
        <div class="rp-dos"><div><div class="rp-sec">Cumplimiento contra la meta · cambio desde el inicio del trimestre</div>
            ${d.indicadores.map(fila)}
            <p class="rp-tenue">Línea vertical: meta. Cada indicador compara desde su primer día con datos.</p></div>
          <div><div class="rp-sec">Casos abiertos</div><div class="rp-gran">${fmtN(total)}</div>
            <div class="rp-gravedad">${Object.keys(ORDEN).filter(g => d.abiertos[g]).map(g => html`<i class="${GRAV[g]}" style="flex:${d.abiertos[g]}"></i>`)}</div>
            <div class="rp-leyenda">${Object.keys(ORDEN).map(g => html`<span><i class="riesgo-punto ${GRAV[g]}"></i>${fmtN(d.abiertos[g] || 0)} ${{ 'Crítico': 'crítico', 'Alto': 'alto', 'Medio': 'medio' }[g]}${d.abiertos[g] === 1 ? '' : 's'}</span>`)}</div>
            ${curva(d.serie)}</div></div>
        <div class="rp-dos rp-abajo"><div><div class="rp-sec">Lo que pide acción primero</div>
            ${d.graves.length ? d.graves.slice(0, 6).map(g => html`<div class="rp-grave"><div><i class="riesgo-punto ${GRAV[g.gravedad]}"></i>${g.titulo}
              <div class="rp-tenue rp-sangria">${g.accion}</div></div><b>${fmtN(g.casos)}</b></div>`) : html`<p>Sin problemas críticos ni altos.</p>`}
            ${mas.length ? html`<p class="rp-tenue">Y ${mas.join(' y ')}. El detalle está en el tablero.</p>` : ''}</div>
          <div><div class="rp-sec">Movimiento del trimestre</div>
            ${d.comparable ? html`<div class="rp-mov"><div><span class="n">${fmtN(suma(d.resueltos))}</span>resueltos</div><div><span class="n">${fmtN(suma(d.nuevos))}</span>nuevos</div>
              <div><span class="n">${fmtN(suma(d.salidos))}</span>salidos</div></div>
              <p class="rp-tenue">Salidos: equipos deshabilitados o con excepción. No cuentan como un logro.</p>` : html`<p class="rp-tenue">${SIN_COMPARAR}</p>`}
            <div class="rp-sec rp-aparte">Riesgos aceptados</div>${d.aceptados.slice(0, 3).map(a => html`<p>${aceptado(a)}</p>`)}
            ${d.aceptados.length > 3 ? html`<p class="rp-tenue">Y ${d.aceptados.length - 3} más. El detalle está en el tablero.</p>` : ''}<p>${legado(d)}</p></div></div>
        <div class="rp-pie"><span>Generado el ${dia(isoLocal(new Date()))} · AIOPS-Radar · vistas de detalle de compliance, parches y MFA</span><span>Confidencial · uso interno</span></div>`);
    },
    casos(codigo) {
      const p = this.datos.problemas.find(x => x.codigo === codigo), mfa = codigo.startsWith('mfa_');
      Modal.open({
        title: p.titulo, subtitle: `${p.gravedad} · ${p.accion} · desde ${fecha(p.desde)}`, filename: `riesgo_${codigo}`,
        noun: mfa ? 'usuarios' : 'equipos', empty: 'Sin casos',
        columns: [
          { key: 'caso', label: mfa ? 'Usuario' : 'Equipo', width: '1.6fr', val: r => r.caso, html: r => html`<span class="mono">${r.caso}</span>` },
          ...(mfa ? [{ key: 'tenant', label: 'Empresa', width: '.8fr', val: r => r.tenant }] : []),
          { key: 'de_quien', label: 'De quién', width: '1.6fr', val: r => r.de_quien || '—' },
          { key: 'desde', label: 'Desde', width: '1fr', val: r => r.desde, html: r => fecha(r.desde) },
          { key: 'accion', label: 'Qué hacer', width: '1.8fr', val: () => p.accion },
          { key: 'responsable', label: 'Responsable', width: '1.2fr', val: r => r.seguimiento?.responsable || '—' },
          { key: 'estado', label: 'Estado', width: '1fr', val: r => (r.seguimiento?.estado || 'Pendiente') + (r.propio ? ' · propio' : '') },
          { key: 'compromiso', label: 'Compromiso', width: '1.2fr', val: r => compromiso(r.seguimiento) },
          ...(puedeAnotar(this.datos) ? [{ key: '_anotar', label: 'Acción', width: '100px', export: false, val: () => '',
            html: r => html`<button class="boton boton-mini" type="button" data-action="riesgo-anotar" data-problema="${codigo}" data-caso="${r.caso}" data-tenant="${r.tenant}">Anotar</button>` }] : []),
        ],
        load: async () => (this.filas = await Api.get('/api/riesgo/casos', { problema: codigo, empresa: this.empresa() || null }, { channel: 'riesgo-x' })),
      });
    },
    anotar(codigo, caso, tenant) {
      const p = this.datos.problemas.find(x => x.codigo === codigo), fila = caso && this.filas.find(r => r.caso === caso && r.tenant === tenant);
      const s = (fila ? fila.seguimiento : p.seguimiento) || { responsable: '', estado: 'Pendiente', fecha: '', nota: '' };
      this.destino = { problema: codigo, caso: caso || '', tenant: tenant || '' };
      Modal.open({
        title: 'Seguimiento', subtitle: caso ? `${p.titulo} · ${caso}` : `${p.titulo} · vale para sus casos y para todas las empresas`, load: async () => null,
        render: () => html`<form id="seguimiento-form" class="form-gestion" novalidate>
          <div class="gx-fila"><label class="campo">Responsable<input name="responsable" maxlength="100" list="riesgo-responsables" value="${s.responsable}" autocomplete="off"></label>
            <datalist id="riesgo-responsables">${this.datos.responsables.map(r => html`<option value="${r}"></option>`)}</datalist>
            <label class="campo">Estado<select name="estado">${ESTADOS.map(e => html`<option ${e === s.estado ? 'selected' : ''}>${e}</option>`)}</select></label>
            <label class="campo">Fecha comprometida o de revisión<input type="date" name="fecha" value="${s.fecha || ''}"></label></div>
          <label class="campo">Nota (para aceptar un riesgo: el motivo, 15 caracteres o más, y la fecha de revisión)<textarea name="nota" rows="3" maxlength="500">${s.nota}</textarea></label>
          <div class="gx-error" role="alert"></div>
          <div class="gx-botones">${fila && fila.propio ? html`<button class="boton" type="button" data-action="riesgo-quitar">Volver al del problema</button>` : ''}
            <button class="boton" type="button" data-action="close-modal">Cancelar</button><button class="boton primario" type="submit">Guardar</button></div></form>`,
      });
    },
    async guardar(form, extra) {
      const b = { ...this.destino, ...(extra || Object.fromEntries(new FormData(form))) }, err = form.querySelector('.gx-error'), btns = $$('button', form);
      if (!b.fecha) delete b.fecha;
      btns.forEach(x => { x.disabled = true; }); err.textContent = '';
      try {
        await Api.post('/api/riesgo/seguimiento', b);
        Modal.close(); Api.invalidate();
        await this.activate(true);
        if (b.caso) this.casos(b.problema);
      } catch (e) {
        err.textContent = e.message || 'No se pudo guardar';
        btns.forEach(x => { x.disabled = false; });
      }
    },
  };

  document.addEventListener('click', e => {
    const b = e.target.closest('[data-action^="riesgo-"]'); if (!b || b.disabled) return;
    if (b.dataset.action === 'riesgo-casos') Riesgo.casos(b.dataset.problema);
    else if (b.dataset.action === 'riesgo-anotar') Riesgo.anotar(b.dataset.problema, b.dataset.caso, b.dataset.tenant);
    else if (b.dataset.action === 'riesgo-quitar') Riesgo.guardar(b.form, { quitar: true });
    else if (b.dataset.action === 'riesgo-vista') Riesgo.ver(b.dataset.v);
    else if (b.dataset.action === 'riesgo-csv') { if (Riesgo.datos) download(`riesgo_${Riesgo.empresa() ? `${Riesgo.empresa()}_` : ''}${isoLocal(new Date())}.csv`, toCSV(COLS, Riesgo.datos.problemas)); }
    else if (b.dataset.action === 'riesgo-retry') Riesgo.activate(true);
    else if (b.dataset.action === 'riesgo-imprimir') window.print();
  });
  document.addEventListener('change', e => {
    if (e.target.id === 'riesgo-t') Riesgo.trimestre(); else if (e.target.id === 'riesgo-empresa') { $('#riesgo-t').value = ''; Riesgo.activate(true); }   /* cada empresa tiene sus trimestres */
  });
  document.addEventListener('submit', e => { if (e.target.id === 'seguimiento-form') { e.preventDefault(); Riesgo.guardar(e.target); } });
  /* la hoja de impresión solo aplica con la pestaña Riesgo a la vista */
  window.addEventListener('beforeprint', () => {
    document.body.classList.toggle('imprime-riesgo', $('#vista-riesgo').classList.contains('activa') && !$('#riesgo-trimestre').hidden);
  });
  window.addEventListener('afterprint', () => document.body.classList.remove('imprime-riesgo'));

  A.Views = A.Views || {};
  A.Views.riesgo = Riesgo;
})(window.App);
