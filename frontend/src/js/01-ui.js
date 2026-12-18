/* 01-ui.js · VTable (tabla virtualizada) · DataGrid (buscar+filtrar+exportar) · LineChart (SVG accesible) · Modal (accesible) */
(function (A) {
  'use strict';
  const { CFG, esc, frag, setHTML, setText, collator, toCSV, download, isoLocal, debounce, fmtFecha, fmtPct, toneVar } = A;

  function VTable(el, opt) {
    const rowH = opt.rowHeight || CFG.ROW_H, maxH = opt.height || 520, buf = 6, cols = opt.columns;
    // Cada 1fr pide al menos FR_MIN px y la tabla suma esos minimos: si no cabe en pantalla, la tabla se desplaza en vez de cortar valores
    const FR_MIN = 150, anchos = cols.map(c => { const w = c.width || '1fr', m = /^([\d.]+)fr$/.exec(w); return m ? { css: `minmax(${Math.round(m[1] * FR_MIN)}px,${w})`, px: m[1] * FR_MIN } : { css: w, px: parseFloat(w) || FR_MIN }; });
    const grid = anchos.map(a => a.css).join(' '), minW = Math.round(anchos.reduce((s, a) => s + a.px, 0) + (cols.length - 1) * 8 + 24);
    let rows = [], view = [], sort = opt.sort || null, raf = 0, dead = false, lastKey = '';
    el.innerHTML = `<div class="vt-wrap"><div class="vt" role="table" aria-label="${esc(opt.label || 'Tabla')}" style="min-width:${minW}px">
      <div class="vt-head" role="row" style="grid-template-columns:${grid}"></div>
      <div class="vt-scroll" tabindex="0"><div class="vt-spacer"><div class="vt-rows"></div></div></div><div class="vt-empty" hidden></div></div></div>`;
    const head = el.querySelector('.vt-head'), scroller = el.querySelector('.vt-scroll'), spacer = el.querySelector('.vt-spacer'),
          rowsEl = el.querySelector('.vt-rows'), emptyEl = el.querySelector('.vt-empty');
    const sortVal = (c, r) => c.val ? c.val(r) : r[c.key];
    function applySort() {
      const c = sort && cols.find(x => x.key === sort.key);
      if (!c) { view = rows; return; }
      const dir = sort.asc ? 1 : -1;
      view = [...rows].sort((a, b) => {
        const x = sortVal(c, a), y = sortVal(c, b);
        if (x == null && y == null) return 0; if (x == null) return 1; if (y == null) return -1;
        return (typeof x === 'number' && typeof y === 'number' ? x - y : collator.compare(String(x), String(y))) * dir;
      });
    }
    function drawHead() {
      head.innerHTML = cols.map(c => {
        const on = sort && sort.key === c.key, aria = on ? (sort.asc ? 'ascending' : 'descending') : 'none';
        const label = c.sortable === false ? esc(c.label) : `<button type="button" class="vt-sort" data-sort="${esc(c.key)}">${esc(c.label)}<i>${on ? (sort.asc ? '↑' : '↓') : ''}</i></button>`;
        return `<div role="columnheader" aria-sort="${aria}" class="${c.align === 'right' ? 'num' : ''}">${label}</div>`;
      }).join('');
    }
    const rowHtml = (r, i) => `<div class="vt-row" role="row" data-i="${i}" style="grid-template-columns:${grid};height:${rowH}px">` +
      cols.map(c => `<div role="cell" class="${c.align === 'right' ? 'num' : ''}">${c.html ? frag(c.html(r)) : esc(sortVal(c, r) ?? '—')}</div>`).join('') + '</div>';
    function draw() {
      raf = 0; if (dead) return;
      const n = view.length; spacer.style.height = n * rowH + 'px';
      const vh = scroller.clientHeight || maxH, top = scroller.scrollTop, start = Math.max(0, Math.floor(top / rowH) - buf), end = Math.min(n, Math.ceil((top + vh) / rowH) + buf);
      rowsEl.style.transform = `translateY(${start * rowH}px)`;
      const key = `${start}:${end}:${n}:${sort ? sort.key + sort.asc : ''}`;
      if (key === lastKey && rowsEl.__rows === view) return;
      lastKey = key; rowsEl.__rows = view;
      let out = ''; for (let i = start; i < end; i++) out += rowHtml(view[i], i);
      rowsEl.innerHTML = out;
      for (const c of rowsEl.querySelectorAll('[role=cell]')) c.title = c.textContent;   // valor completo al pasar el raton
    }
    const schedule = () => { if (!raf && !dead) raf = requestAnimationFrame(draw); };
    function layout() {
      const n = view.length;
      scroller.style.height = Math.min(maxH, Math.max(n, 1) * rowH + 2) + 'px'; scroller.style.display = n ? '' : 'none';
      emptyEl.hidden = n > 0; if (!n) emptyEl.textContent = opt.emptyText || 'Sin resultados';
    }
    scroller.addEventListener('scroll', schedule, { passive: true });
    head.addEventListener('click', e => {
      const b = e.target.closest('[data-sort]'); if (!b) return;
      sort = { key: b.dataset.sort, asc: sort && sort.key === b.dataset.sort ? !sort.asc : true };
      drawHead(); applySort(); lastKey = ''; scroller.scrollTop = 0; draw(); opt.onSort && opt.onSort(sort);
    });
    const ro = ('ResizeObserver' in window) ? new ResizeObserver(schedule) : null; ro && ro.observe(scroller);
    drawHead();
    return { setRows(r) { rows = r || []; applySort(); lastKey = ''; layout(); scroller.scrollTop = 0; draw(); }, rows: () => view,
      get sort() { return sort; },
      destroy() { dead = true; cancelAnimationFrame(raf); ro && ro.disconnect(); scroller.removeEventListener('scroll', schedule); el.innerHTML = ''; rows = view = []; } };
  }

  function DataGrid(el, opt) {
    let all = [], q = ''; const filters = new Map(), qcache = new WeakMap();
    el.innerHTML = `<div class="dg-bar">${opt.bar || ''}<input type="search" placeholder="${esc(opt.placeholder || 'Buscar…')}" aria-label="Buscar" autocomplete="off">
      <span class="contador" aria-live="polite"></span><button class="boton" type="button" data-dg="export">↓ CSV</button></div><div class="dg-table"></div>`;
    const input = el.querySelector('input[type=search]'), counter = el.querySelector('.contador'), btn = el.querySelector('[data-dg=export]');
    const vt = VTable(el.querySelector('.dg-table'), opt), noun = opt.noun || 'filas';
    const text = r => { let t = qcache.get(r); if (t === undefined) { t = (opt.searchText ? opt.searchText(r) : opt.columns.map(c => (c.val ? c.val(r) : r[c.key]) ?? '').join(' ')).toLowerCase(); qcache.set(r, t); } return t; };
    function apply() {
      const preds = [...filters.values()], tokens = q.split(/\s+/).filter(Boolean);
      const out = all.filter(r => preds.every(p => p(r)) && tokens.every(t => text(r).includes(t)));
      vt.setRows(out); setText(counter, `${A.fmtN(out.length)} de ${A.fmtN(all.length)} ${noun}`); btn.disabled = !out.length; opt.onChange && opt.onChange(out);
    }
    const onInput = debounce(() => { q = input.value.trim().toLowerCase(); apply(); }, 150);
    input.addEventListener('input', onInput);
    btn.addEventListener('click', () => download(`${opt.filename || 'datos'}_${isoLocal(new Date())}.csv`, toCSV(opt.columns, vt.rows())));
    return { setRows(r) { all = r || []; apply(); }, setFilter(key, pred) { pred ? filters.set(key, pred) : filters.delete(key); apply(); },
      reset() { filters.clear(); input.value = ''; q = ''; apply(); }, rows: () => vt.rows(), total: () => all.length,
      destroy() { onInput.cancel(); vt.destroy(); el.innerHTML = ''; all = []; } };
  }

  /* LineChart: serie temporal SVG. Un listener por contenedor, tooltip unico, flechas + Enter para teclado. serie: [{periodo|snapshot_date, compliance_pct, compliance_min, compliance_max}] */
  function LineChart(el, serie, o = {}) {
    if (!el.__chart) {
      el.innerHTML = `<div class="chart"><div class="chart-svg" tabindex="0" role="img"></div><div class="chart-tip" hidden></div><div class="nota-vista" style="margin:8px 0 0"></div></div>`;
      const st = el.__chart = { host: el.querySelector('.chart-svg'), tip: el.querySelector('.chart-tip'), note: el.querySelector('.nota-vista'), idx: -1, m: null };
      const show = i => {
        const m = st.m; if (!m || i < 0 || i >= m.pts.length) return;
        st.idx = i; const p = m.pts[i], xh = st.host.querySelector('.xhair'), dot = st.host.querySelector('.xdot');
        if (xh) { xh.setAttribute('x1', m.x(i)); xh.setAttribute('x2', m.x(i)); xh.style.display = ''; }
        if (dot) { dot.setAttribute('cx', m.x(i)); dot.setAttribute('cy', m.y(p.valor)); dot.style.display = ''; }
        st.tip.hidden = false; st.tip.style.left = (m.x(i) / m.W * 100) + '%'; st.tip.style.top = (m.y(p.valor) / m.H * 100) + '%';
        st.tip.textContent = `${fmtFecha(p.fecha, 'media')} — ${fmtPct(p.valor)}%`;
      };
      const hide = () => { st.tip.hidden = true; st.idx = -1; st.host.querySelectorAll('.xhair,.xdot').forEach(n => n.style.display = 'none'); };
      st.host.addEventListener('pointermove', e => {
        const m = st.m; if (!m) return; const r = st.host.getBoundingClientRect(), xv = (e.clientX - r.left) / r.width * m.W;
        show(Math.min(m.pts.length - 1, Math.max(0, Math.round((xv - m.ML) / m.ancho * (m.pts.length - 1)))));
      });
      st.host.addEventListener('pointerleave', hide); st.host.addEventListener('blur', hide);
      st.host.addEventListener('click', () => { const m = st.m; if (m && m.onPick && st.idx >= 0) m.onPick(m.pts[st.idx].fecha); });
      st.host.addEventListener('keydown', e => {
        const m = st.m; if (!m) return;
        if (e.key === 'ArrowLeft') { show(Math.max(0, (st.idx < 0 ? m.pts.length : st.idx) - 1)); e.preventDefault(); }
        else if (e.key === 'ArrowRight') { show(Math.min(m.pts.length - 1, st.idx + 1)); e.preventDefault(); }
        else if (e.key === 'Enter' && m.onPick && st.idx >= 0) m.onPick(m.pts[st.idx].fecha);
      });
    }
    const st = el.__chart;
    st.last = [serie, o];
    if (!st.ro && window.ResizeObserver) {        /* el SVG se dibuja al ancho real de su caja: los textos se ven a su tamano y no escalados */
      st.ro = new ResizeObserver(debounce(() => { if (st.last && Math.abs(st.host.clientWidth - st.w) > 24) LineChart(el, ...st.last); }, 150));
      st.ro.observe(st.host);
    }
    if (!serie || !serie.length) { st.m = null; setHTML(st.host, '<div class="vacio">Sin datos en este rango</div>'); setText(st.note, ''); return; }
    const meta = o.meta ?? CFG.META_DEFAULT, compacto = !!o.compacto, gran = o.granularidad || 'dia';
    st.w = st.host.clientWidth;
    const W = Math.max(320, st.w || (compacto ? 660 : 1100)), H = o.alto || (compacto ? 200 : 280), ML = compacto ? 42 : 46, MR = 16, MT = 18, MB = compacto ? 28 : 34;
    const ancho = W - ML - MR, alto = H - MT - MB;
    const pts = serie.map(s => ({ fecha: String(s.periodo || s.snapshot_date || '').slice(0, 10), valor: Number(s.compliance_pct || 0),
      min: s.compliance_min != null ? Number(s.compliance_min) : null, max: s.compliance_max != null ? Number(s.compliance_max) : null }));
    const vals = pts.map(p => p.valor), lo = Math.max(0, Math.floor((Math.min(...vals, meta) - 5) / 5) * 5), hi = Math.min(100, Math.ceil((Math.max(...vals, meta) + 3) / 5) * 5);
    const x = i => ML + (pts.length === 1 ? ancho / 2 : i * ancho / (pts.length - 1)), y = v => MT + alto - ((v - lo) / ((hi - lo) || 1)) * alto;
    const ult = pts[pts.length - 1], col = o.color || '#262727', n = compacto ? 4 : 5, clickable = !!o.onPick && gran === 'dia';
    let grid = '';
    for (let i = 0; i <= n; i++) { const v = lo + (hi - lo) / n * i; grid += `<line x1="${ML}" y1="${y(v)}" x2="${W - MR}" y2="${y(v)}" stroke="rgba(38,39,39,.08)"/><text x="${ML - 8}" y="${y(v) + 4}" font-size="12" fill="#4a4f4f" text-anchor="end">${v.toFixed(0)}%</text>`; }
    let banda = '';
    if (gran !== 'dia' && pts[0].min !== null) banda = `<polygon points="${pts.map((p, i) => `${x(i)},${y(p.max)}`).join(' ')} ${pts.map((p, i) => `${x(i)},${y(p.min)}`).reverse().join(' ')}" fill="var(--azul)" opacity=".12"/>`;
    const line = pts.map((p, i) => `${x(i)},${y(p.valor)}`).join(' '), area = `${ML},${MT + alto} ${line} ${x(pts.length - 1)},${MT + alto}`, paso = Math.max(1, Math.ceil(pts.length / (compacto ? 3 : 10)));
    let ejeX = ''; for (let i = 0; i < pts.length; i += paso) ejeX += `<text x="${x(i)}" y="${H - 8}" font-size="12" fill="#4a4f4f" text-anchor="middle">${esc(fmtFecha(pts[i].fecha, gran === 'mes' ? 'mes' : 'corta'))}</text>`;
    const svg = `<svg viewBox="0 0 ${W} ${H}" style="height:${H}px;cursor:${clickable ? 'pointer' : 'default'}" aria-hidden="true">${grid}
      <line x1="${ML}" y1="${y(meta)}" x2="${W - MR}" y2="${y(meta)}" stroke="#4a4f4f" stroke-dasharray="5,4" opacity=".65"/><text x="${W - MR}" y="${y(meta) - 8}" font-size="12" fill="#4a4f4f" text-anchor="end">meta ${meta}%</text>
      ${banda}${gran === 'dia' ? `<polygon points="${area}" fill="${o.area || '#d6cda5'}" fill-opacity=".55"/>` : ''}<polyline points="${line}" fill="none" stroke="${col}" stroke-width="2" stroke-linejoin="round"/>
      <circle cx="${x(pts.length - 1)}" cy="${y(ult.valor)}" r="4.5" fill="${col}"/><text x="${x(pts.length - 1) - 8}" y="${y(ult.valor) - 9}" font-size="14" font-weight="500" fill="${col}" text-anchor="end">${fmtPct(ult.valor)}%</text>${ejeX}
      <line class="xhair" y1="${MT}" y2="${MT + alto}" stroke="#4a4f4f" stroke-dasharray="3,3" style="display:none"/><circle class="xdot" r="5" fill="#f6f4ee" stroke="${col}" stroke-width="2.5" style="display:none"/></svg>`;
    st.m = { pts, x, y, W, H, ML, ancho, onPick: clickable ? o.onPick : null };
    st.host.setAttribute('aria-label', o.label || `Evolución del compliance, ${pts.length} puntos. Use las flechas para recorrerlos.`);
    if (setHTML(st.host, svg)) st.idx = -1;
    st.tip.hidden = true;
    setText(st.note, compacto ? '' : `${pts.length} ${gran === 'dia' ? 'días' : gran === 'semana' ? 'semanas' : 'meses'}` + (gran !== 'dia' ? ' · la banda muestra el rango mín-máx del periodo' : (clickable ? ' · haz clic en un punto (o usa ← → y Enter) para ver ese día' : '')));
  }

  /* Modal accesible (un solo nodo): foco atrapado, Esc, restaura foco. open({title,subtitle,columns,load(),filename,noun,note,empty,render}) */
  const Modal = (() => {
    let root, grid, token = 0, lastFocus = null;
    function ensure() {
      if (root) return;
      root = document.createElement('div'); root.className = 'modal-root'; root.hidden = true;
      root.innerHTML = `<div class="modal-backdrop" data-action="close-modal"></div><div class="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title">
        <header><div><h2 id="modal-title"></h2><div class="sub" id="modal-sub"></div></div><button class="modal-x" type="button" data-action="close-modal" aria-label="Cerrar">×</button></header><div class="modal-body"></div></div>`;
      document.body.appendChild(root);
      document.addEventListener('keydown', e => {
        if (root.hidden) return;
        if (e.key === 'Escape') { close(); return; }
        if (e.key !== 'Tab') return;
        const f = [...root.querySelectorAll('button,input,select,textarea,[tabindex]:not([tabindex="-1"])')].filter(n => !n.disabled && n.offsetParent !== null);
        if (!f.length) return; const a = f[0], z = f[f.length - 1];
        if (e.shiftKey && document.activeElement === a) { z.focus(); e.preventDefault(); } else if (!e.shiftKey && document.activeElement === z) { a.focus(); e.preventDefault(); }
      });
    }
    const teardown = () => { if (grid) { grid.destroy(); grid = null; } };
    async function open(spec) {
      ensure(); const my = ++token; if (root.hidden) lastFocus = document.activeElement; teardown();
      root.hidden = false; document.body.classList.add('modal-open');
      root.querySelector('#modal-title').textContent = spec.title; root.querySelector('#modal-sub').textContent = spec.subtitle || '';
      const body = root.querySelector('.modal-body'); body.innerHTML = '<div class="skeleton" style="height:180px" aria-busy="true"></div>'; root.querySelector('.modal-x').focus();
      try {
        const rows = await spec.load(); if (my !== token) return;
        if (spec.render) { body.innerHTML = frag(spec.render(rows)); return; }
        body.innerHTML = (spec.note ? `<div class="aviso warn">${esc(spec.note)}</div>` : '') + '<div class="mg"></div>';
        grid = DataGrid(body.querySelector('.mg'), { columns: spec.columns, filename: spec.filename, noun: spec.noun || 'equipos', height: 460, emptyText: spec.empty || 'Sin equipos', label: spec.title, placeholder: 'Buscar en esta lista…' });
        grid.setRows(rows); const first = body.querySelector('input[type=search]'); first && first.focus();
      } catch (e) { if (my !== token || A.isAbort(e)) return; body.innerHTML = `<div class="error-panel">${esc(e.message || 'No se pudo cargar la lista')}</div>`; }
    }
    function close() {
      if (!root || root.hidden) return;
      token++; teardown(); root.hidden = true; document.body.classList.remove('modal-open'); root.querySelector('.modal-body').innerHTML = '';
      if (lastFocus && document.contains(lastFocus)) lastFocus.focus(); lastFocus = null;
    }
    return { open, close, isOpen: () => !!root && !root.hidden };
  })();

  Object.assign(A, { VTable, DataGrid, LineChart, Modal });
})(window.App);
