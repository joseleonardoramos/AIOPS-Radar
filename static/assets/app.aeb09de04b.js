/* 00-core.js · configuracion, utilidades, store y capa de API. Sin dependencias; todo cuelga de window.App */
(function (A) {
  'use strict';
  const CFG = Object.freeze({ LOCALE: 'es-DO', META_DEFAULT: 98, WARN_FROM: 90, POLL_MS: 5 * 60 * 1000, REQUEST_TIMEOUT_MS: 20000,
    CACHE_TTL_MS: 5 * 60 * 1000, CACHE_MAX: 60, COLA_LIMIT: 5000, HIGIENE_LIMIT: 2000, ROW_H: 38 });

  /* Respaldo para filas sin banderas protegido_epdr / gestionado_parches (la API v2 siempre las envia). Nombres = vw_compliance_detalle */
  const MOTIVOS = Object.freeze({
    'Sin agente de parches': { epdr: true, parches: false }, 'Sin agente EPDR': { epdr: false, parches: true },
    'Sin ningun control': { epdr: false, parches: false }, 'Despliegue de agente fallido': { epdr: true, parches: false },
    'EPDR sin comunicar': { epdr: false, parches: true }, 'Parches sin comunicar': { epdr: true, parches: false } });
  const RANGOS = Object.freeze({ 'Nunca ha cumplido': 'Nunca ha cumplido', 'Mas de 30 dias': 'Más de 30 días',
    '8 a 30 dias': '8 a 30 días', 'Menos de 7 dias': 'Menos de 7 días' });

  function controles(row) {
    if (row.cumple === true) return { epdr: true, parches: true };
    const m = MOTIVOS[row.motivo_incumplimiento] || {};
    return { epdr: typeof row.protegido_epdr === 'boolean' ? row.protegido_epdr : (m.epdr ?? null),
             parches: typeof row.gestionado_parches === 'boolean' ? row.gestionado_parches : (m.parches ?? null) };
  }
  const sinEPDR = r => controles(r).epdr === false;
  const sinParches = r => controles(r).parches === false;

  /* html seguro por defecto: toda interpolacion se escapa salvo html`` / raw() */
  const RAW = Symbol('raw');
  const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ESC[c]);
  const raw = s => ({ [RAW]: String(s) });
  function frag(v) {
    if (v == null || v === false) return '';
    if (Array.isArray(v)) return v.map(frag).join('');
    if (typeof v === 'object' && RAW in v) return v[RAW];
    return esc(v);
  }
  function html(strings, ...vals) {
    let out = '';
    for (let i = 0; i < strings.length; i++) out += strings[i] + (i < vals.length ? frag(vals[i]) : '');
    return raw(out);
  }
  function setHTML(el, h) {          /* escribe en el DOM solo si el contenido cambio */
    if (!el) return false;
    const s = typeof h === 'string' ? h : frag(h);
    if (el.__html === s) return false;
    el.__html = s; el.innerHTML = s; return true;
  }
  const setText = (el, t) => { if (el && el.textContent !== t) el.textContent = t; };
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  const nf = new Intl.NumberFormat(CFG.LOCALE);
  const fmtN = v => (v == null || v === '' || Number.isNaN(Number(v))) ? '—' : nf.format(Number(v));
  const fmtPct = (v, d = 2) => Number(v || 0).toLocaleString(CFG.LOCALE, { minimumFractionDigits: d, maximumFractionDigits: d });
  const pad = n => String(n).padStart(2, '0');
  const isoLocal = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;   /* fecha LOCAL (toISOString usa UTC) */
  const parseISO = s => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(s || '')); return m ? new Date(+m[1], +m[2] - 1, +m[3], 12) : null; };
  const daysAgoISO = n => { const d = new Date(); d.setDate(d.getDate() - Number(n)); return isoLocal(d); };
  const dtf = {};
  function fmtFecha(iso, style = 'corta') {
    const d = parseISO(iso); if (!d) return String(iso || '—');
    const opts = { corta: { day: 'numeric', month: 'short' }, mes: { month: 'short', year: '2-digit' },
      media: { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }, larga: { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' } }[style];
    return (dtf[style] ||= new Intl.DateTimeFormat(CFG.LOCALE, opts)).format(d);
  }
  const collator = new Intl.Collator('es', { numeric: true, sensitivity: 'base' });
  const tone = (pct, meta) => { const v = Number(pct || 0); return v >= (meta ?? CFG.META_DEFAULT) ? 'ok' : v >= CFG.WARN_FROM ? 'warn' : 'bad'; };
  const TONE_VAR = { ok: 'var(--verde)', warn: 'var(--ambar)', bad: 'var(--rojo)' };
  const toneVar = (pct, meta) => TONE_VAR[tone(pct, meta)];
  /* Iconos de linea (estilo lucide, 24x24, trazo 1.5 desde CSS .ico): un solo set, autoalojado en el JS */
  const ICONOS = { 'chevron-left': '<path d="m15 18-6-6 6-6"/>', 'chevron-right': '<path d="m9 18 6-6-6-6"/>', check: '<path d="M20 6 9 17l-5-5"/>',
    refresh: '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>' };
  const ico = n => `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">${ICONOS[n]}</svg>`;

  function debounce(fn, ms) { let t = 0; const d = (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; d.cancel = () => clearTimeout(t); return d; }
  const isAbort = e => e && e.name === 'AbortError';
  const idle = fn => ('requestIdleCallback' in window) ? requestIdleCallback(fn, { timeout: 1500 }) : setTimeout(fn, 200);

  function csvCell(v) {
    if (v == null) return '';
    let s = String(v);
    if (typeof v === 'string' && /^[=+\-@\t\r]/.test(s)) s = "'" + s;      /* anti CSV-injection */
    return /[",;\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  function toCSV(cols, rows) {
    const use = cols.filter(c => c.export !== false), val = (c, r) => c.csv ? c.csv(r) : c.val ? c.val(r) : r[c.key];
    return '\uFEFF' + [use.map(c => csvCell(c.label)).join(','), ...rows.map(r => use.map(c => csvCell(val(c, r))).join(','))].join('\r\n');
  }
  function download(name, text, type = 'text/csv;charset=utf-8') {
    const url = URL.createObjectURL(new Blob([text], { type }));
    const a = Object.assign(document.createElement('a'), { href: url, download: name });
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function createStore(initial) {
    let s = { ...initial }; const subs = new Set();
    return { get: () => s,
      set(patch) { const prev = s; s = { ...s, ...patch }; const changed = Object.keys(patch).filter(k => prev[k] !== s[k]); if (changed.length) subs.forEach(f => f(s, changed, prev)); },
      subscribe(f) { subs.add(f); return () => subs.delete(f); } };
  }
  const store = createStore({ vista: 'panorama', fecha: null, host: null, meta: CFG.META_DEFAULT, snapshot: null, historial: false });

  class ApiError extends Error { constructor(m, status) { super(m); this.status = status; } }

  /* Api: timeout, cancelacion por canal (evita respuestas fuera de orden), deduplicacion y cache TTL/LRU */
  const Api = (() => {
    let transport = (url, opts) => fetch(url, opts), enviadas = 0;
    const cache = new Map(), inflight = new Map(), channels = new Map();
    const touch = (url, entry) => { cache.delete(url); cache.set(url, entry); };
    const trim = () => { while (cache.size > CFG.CACHE_MAX) cache.delete(cache.keys().next().value); };
    function qs(params) {
      const p = new URLSearchParams();
      for (const [k, v] of Object.entries(params || {})) if (v !== null && v !== undefined && v !== '') p.set(k, v);
      const s = p.toString(); return s ? '?' + s : '';
    }
    async function fallo(r) {
      let d = `HTTP ${r.status}`;
      try { const j = (await r.json()).detail; d = Array.isArray(j) ? j.map(x => x.msg).join('; ') : j || d; } catch (_) { /* no JSON */ }
      if (r.status === 401 && !r.url.endsWith('/api/login')) window.App.Login?.vencida(); // login activo y sesion vencida
      throw new ApiError(d, r.status);
    }
    /* Escritura (solo /api/gestion/*): sin cache; la cabecera X-AIOPS-Gestion y el JSON son la defensa CSRF que exige el servidor */
    async function post(path, body) {
      const r = await transport(path, { method: 'POST', credentials: 'same-origin', body: JSON.stringify(body),
        headers: { 'Content-Type': 'application/json', Accept: 'application/json', 'X-AIOPS-Gestion': '1' } });
      if (!r.ok) await fallo(r);
      cache.clear(); return r.json();
    }
    function request(url, { channel, ttl = CFG.CACHE_TTL_MS, force = false } = {}) {
      if (!force) {
        const hit = cache.get(url);
        if (hit && Date.now() - hit.t < ttl) { touch(url, hit); return Promise.resolve(hit.v); }
        if (inflight.has(url) && !channel) return inflight.get(url);
      }
      const ctrl = new AbortController();
      if (channel) { channels.get(channel)?.abort(); channels.set(channel, ctrl); }
      const timer = setTimeout(() => ctrl.abort(new DOMException('Tiempo de espera agotado', 'TimeoutError')), CFG.REQUEST_TIMEOUT_MS);
      const p = (async () => {
        try {
          await null; enviadas++;
          const r = await transport(url, { signal: ctrl.signal, headers: { Accept: 'application/json' } });
          if (!r.ok) await fallo(r);
          const v = await r.json(); touch(url, { t: Date.now(), v }); trim(); return v;
        } finally {
          clearTimeout(timer);
          if (inflight.get(url) === p) inflight.delete(url);
          if (channel && channels.get(channel) === ctrl) channels.delete(channel);
        }
      })();
      inflight.set(url, p); return p;
    }
    return { get: (path, params, opts) => request(path + qs(params), opts), post, qs, invalidate() { cache.clear(); },
      cancelAll() { channels.forEach(c => c.abort()); channels.clear(); }, useTransport(fn) { transport = fn; },
      stats: () => ({ cache: cache.size, inflight: inflight.size, channels: channels.size, requests: enviadas }) };
  })();

  Object.assign(A, { CFG, MOTIVOS, RANGOS, controles, sinEPDR, sinParches, raw, html, frag, esc, setHTML, setText, $, $$, fmtN, fmtPct, isoLocal,
    parseISO, daysAgoISO, fmtFecha, collator, tone, toneVar, TONE_VAR, ico, debounce, isAbort, idle, toCSV, download, createStore, store, ApiError, Api });
})(window.App = window.App || {});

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

/* =====================================================================
   04-mfa.js  ·  Pestaña "MFA": cumplimiento por tenant.
   Alcance: usuarios habilitados que no son invitados. Cada número abre los usuarios.
   Depende de App (00-core, 01-ui). Se carga antes de 05-main.js (orden alfabético del build).
   ===================================================================== */
(function (A) {
  'use strict';
  const { Api, html, raw, setHTML, $, fmtN, fmtPct, fmtFecha, tone, toneVar, ico, isAbort, Modal, LineChart, esc } = A;

  const METODOS = {
    microsoftAuthenticatorPush: 'Authenticator (push)', microsoftAuthenticatorPasswordless: 'Authenticator sin contraseña',
    softwareOneTimePasscode: 'Código de app (TOTP)', hardwareOneTimePasscode: 'Token físico (OTP)', fido2SecurityKey: 'Llave FIDO2',
    passKeyDeviceBound: 'Passkey', passKeyDeviceBoundAuthenticator: 'Passkey (Authenticator)', windowsHelloForBusiness: 'Windows Hello',
    mobilePhone: 'SMS / llamada', alternateMobilePhone: 'Teléfono alterno', officePhone: 'Teléfono de oficina', email: 'Correo',
    securityQuestion: 'Preguntas de seguridad', temporaryAccessPass: 'Acceso temporal (TAP)', macOsSecureEnclaveKey: 'Llave macOS',
  };
  /* Como extractores/fuente_metodos_mfa.py: correo, TAP y preguntas nunca hacen cumplir (CLAUDE §3.2); el telefono cuenta pero es debil.
     shortcut: refleja el MFA_METODOS_VALIDOS por defecto; si el .env lo cambia, estas marcas no lo siguen. */
  const NO_CUENTAN = new Set(['email', 'temporaryAccessPass', 'securityQuestion']);
  const DEBILES = new Set(['mobilePhone', 'alternateMobilePhone', 'officePhone']);
  const marca = m => NO_CUENTAN.has(m) ? ' (no cuenta)' : DEBILES.has(m) ? ' (débil)' : '';
  const nombreMetodo = m => METODOS[m] || m;
  const si = v => v ? raw('<span style="color:var(--verde)">✓</span>') : raw('<span style="color:var(--rojo)">✗</span>');

  // Tiene buzon en Exchange Online: 'sin_buzon' = cuenta sin Exchange; sin dato (o 'desconocido') no se adivina
  const CON_BUZON = new Set(['user', 'linked', 'shared', 'room', 'equipment', 'others']);
  const COL_BUZON = { key: 'tipo_buzon', label: 'Buzón', width: '70px', val: r => CON_BUZON.has(r.tipo_buzon) ? 'Sí' : r.tipo_buzon === 'sin_buzon' ? 'No' : '—' };
  // Sincronizado = tiene cuenta en el AD local y en la nube; En nube = solo en Entra. Mismo cruce que el indicador (alcance_ad);
  // las capturas viejas sin alcance_ad usan la marca de Entra. Las cuentas solo del AD local no aparecen: la lista sale de Entra.
  const origen = r => (r.alcance_ad ? r.alcance_ad !== 'solo_nube' : r.sincronizado_ad) ? 'Sincronizado' : 'En nube';
  const COLS = [
    { key: 'nombre', label: 'Usuario', width: '1.3fr', val: r => r.nombre || r.upn },
    { key: 'upn', label: 'Correo (UPN)', width: '1.6fr', html: r => html`<span class="mono">${r.upn}</span>`, val: r => r.upn },
    // Cargo y departamento vienen de Entra (jobTitle/department); el encabezado ordena la lista por departamento
    { key: 'departamento', label: 'Departamento', width: '1.1fr', val: r => r.departamento || '—' },
    { key: 'cargo', label: 'Cargo', width: '1.1fr', val: r => r.cargo || '—' },
    { key: 'es_admin', label: 'Admin', width: '64px', html: r => r.es_admin ? raw('<span class="etiqueta e-critico">Admin</span>') : '', val: r => r.es_admin ? 'Sí' : '' },
    { key: 'cumple', label: 'MFA', width: '56px', html: r => r.en_alcance ? si(r.cumple) : '—', val: r => !r.en_alcance ? '—' : r.cumple ? 'Sí' : 'No' },
    { key: 'metodos', label: 'Métodos registrados', width: '1.6fr', val: r => (r.metodos || '').split(',').filter(Boolean).map(nombreMetodo).join(', ') || '—' },
    { key: 'sincronizado_ad', label: 'Origen', width: '104px', val: origen },
    { key: 'motivo', label: 'Estado', width: '1.4fr', val: r => r.motivo },
    COL_BUZON,
  ];
  // Solo nube: Entra sin P1 no da el ultimo inicio de sesion; licencia y fecha de creacion son los indicios disponibles
  const COLS_NUBE = [
    COLS[0], COLS[1], COLS[2], COLS[3],
    { key: 'con_licencia', label: 'Licencia', width: '84px', html: r => r.con_licencia ? raw('<span style="color:var(--verde)">✓</span>') : '—', val: r => r.con_licencia ? 'Sí' : 'No' },
    { key: 'creado_en', label: 'Creada', width: '100px', val: r => r.creado_en ? String(r.creado_en).slice(0, 10) : '—' },
    { key: 'mfa_ok', label: 'MFA', width: '56px', html: r => si(r.mfa_ok), val: r => r.mfa_ok ? 'Sí' : 'No' },
    { key: 'sincronizado_ad', label: 'Según Entra', width: '1.2fr', val: r => r.sincronizado_ad ? 'Sincronizado, sin cuenta en AD (revisar)' : 'En nube' },
    COLS[6], COL_BUZON,
  ];
  // Buzones no personales: no son personas, el arreglo es bloquear su inicio de sesion en Entra (CLAUDE §9.3.1 punto 5)
  const BUZONES = { shared: 'Compartido', room: 'Sala', equipment: 'Equipo', others: 'Reservas u otro' };
  const COLS_BUZON = [
    COLS[0], COLS[1],
    { key: 'tipo_buzon', label: 'Tipo de buzón', width: '1fr', val: r => BUZONES[r.tipo_buzon] || r.tipo_buzon || '—' },
    COLS[7], COLS_NUBE[4], COLS_NUBE[5],
  ];
  // P2-22: cuentas deshabilitadas con licencia: alerta de costo, no de MFA
  const COLS_LICENCIA = [COLS[0], COLS[1], COLS[2], COLS[3], COLS[7], COLS_NUBE[5]];
  const CAUSAS = {
    sin_metodo: 'sin método fuerte registrado', sin_registrar: 'habilitados sin completar el registro',
    estado_off: 'con método registrado pero MFA por usuario desactivado',
  };
  const TITULOS = {
    sin_mfa: 'Usuarios sin MFA', cumplen: 'Usuarios con MFA', alcance: 'Usuarios en alcance', admins_sin_mfa: 'Administradores sin MFA',
    registrado_sin_fuerte: 'Registrados sin método fuerte', sin_datos: 'Sin datos en el informe de registro',
    invitados: 'Invitados (excluidos)', deshabilitados: 'Deshabilitados (excluidos)', metodo: 'Usuarios con el método',
    solo_nube: 'Solo en la nube (cuentan en el indicador)', solo_nube_sin_mfa: 'Solo en la nube sin MFA',
    sin_mfa_causa: 'Sin MFA', solo_nube_causa: 'Solo en la nube sin MFA',
    buzones_no_personales: 'Buzones no personales con inicio de sesión habilitado',
    deshabilitados_con_licencia: 'Cuentas deshabilitadas con licencia asignada',
    clase: 'Cuentas no personales', clase_admins_sin_mfa: 'Administradores no personales sin MFA',
  };
  /* [clasificacion de la excepcion, columna de vw_mfa_kpi, texto] */
  const CLASES = [['cuenta_servicio', 'cta_servicio', 'Servicio'], ['cuenta_tecnica', 'cta_tecnica', 'Técnicas'],
    ['cuenta_compartida', 'cta_compartida', 'Compartidas'], ['break_glass', 'cta_break_glass', 'Break-glass'], ['otro', 'cta_otra', 'Otras']];

  const Mfa = {
    id: 'mfa', token: 0, fecha: null, datos: null, key: null,
    async activate(force) {
      const k = String(this.fecha) + '|' + (A.store.get().snapshot || '');
      if (!force && this.key === k) return;
      const t = ++this.token, out = $('#mfa-contenido');
      if (!this.datos) setHTML(out, '<div class="skeleton" style="height:220px" aria-busy="true"></div>');
      try {
        const d = await Api.get('/api/mfa/resumen', { fecha: this.fecha }, { channel: 'mfa' });
        if (t !== this.token) return;
        this.key = k; this.datos = d; this.render(d);
        d.tenants.forEach(x => this.tendencia(x.tenant));
      } catch (e) {
        if (isAbort(e)) return;
        setHTML(out, html`<div class="error-panel" role="alert">${e.status === 404 ? e.message : 'No se pudo cargar MFA: ' + e.message}<br>
          <button class="boton" type="button" data-action="mfa-retry">Reintentar</button></div>`);
      }
    },
    render(d) {
      setHTML($('#mfa-fecha'), d.es_ultimo ? html`Snapshot del <b>${fmtFecha(d.fecha, 'larga')}</b>`
        : html`Viendo el <b>${fmtFecha(d.fecha, 'larga')}</b> <button class="boton" type="button" data-action="mfa-hoy">Ir al último</button>`);
      if (!d.tenants.length) { setHTML($('#mfa-contenido'), html`${this.corrida(d)}<div class="vacio">Sin tenants en este snapshot</div>`); return; }
      setHTML($('#mfa-contenido'), html`${this.corrida(d)}<div class="grid g2">${d.tenants.map(t => this.tarjeta(t))}</div>`);
    },
    /* P2-13: como salio la ultima carga MFA (salida/ultima_corrida_mfa.json). Un tenant que no publico se avisa con su motivo. */
    corrida(d) {
      const c = d.corrida; if (!c) return '';
      const hora = c.fin ? String(c.fin).slice(11, 16) : '', cuando = html`${fmtFecha(c.fecha, 'media')}${hora ? ' ' + hora : ''}`;
      const malos = c.tenants.filter(x => x.estado !== 'OK' && x.estado !== 'DIAGNOSTICO');
      /* Solo trae los tenants de ESA corrida (--tenant carga uno): se nombran, para no dar por recargado a otro */
      const nombres = c.tenants.map(x => x.nombre || x.tenant).join(', ');
      if (!malos.length) return html`<p class="nota-vista">Última carga MFA: ${cuando} · ${c.tenants.length === 1 ? 'publicado' : 'publicados'}: ${nombres}.</p>`;
      return html`${malos.map(x => html`<div class="aviso alerta" role="alert"><span><b>${x.nombre || x.tenant}: la carga MFA del ${cuando} no se publicó (${x.estado}).</b>
        ${x.motivo || 'Sin motivo registrado.'} Sus cifras siguen siendo las del último snapshot publicado. Revisa salida/ultima_corrida_mfa.json y el log del programador.</span></div>`)}`;
    },
    /* En cero el chip dice el hecho en positivo (textoCero): "✓ administradores sin MFA" se leia al reves */
    chip(t, n, filtro, texto, tono, textoCero) {
      if (n == null) return '';
      return html`<button type="button" class="chip ${tono}" data-action="mfa-drill" data-tenant="${t.tenant}" data-filtro="${filtro}"
        ${n ? '' : 'disabled'}>${n ? raw(`<b>${esc(fmtN(n))}</b> ${esc(texto)} ${ico('chevron-right')}`) : raw(`${ico('check')} ${esc(textoCero)}`)}</button>`;
    },
    /* Filas de causa: cada una abre su lista; en cero quedan visibles pero inactivas */
    causas(t, pre, filtro) {
      return html`${['sin_metodo', 'sin_registrar', 'estado_off'].map(c => { const n = t[`${pre}_${c}`] || 0;
        return html`<button type="button" class="mini-fila" data-action="mfa-drill" data-tenant="${t.tenant}" data-filtro="${filtro}" data-valor="${c}" ${n ? '' : 'disabled'}>
          <span>${CAUSAS[c][0].toUpperCase() + CAUSAS[c].slice(1)}</span><b>${fmtN(n)}</b></button>`; })}`;
    },
    tarjeta(t) {
      const p = t.compliance_pct ?? 0, meta = t.meta_pct, est = tone(p, meta), d = t.delta_pct;
      const delta = d == null ? '' : d > 0.004 ? html`<span class="sube">+${fmtPct(d)} pts vs snapshot anterior</span>`
        : d < -0.004 ? html`<span class="baja">${fmtPct(d)} pts vs snapshot anterior</span>` : html`<span class="igual">Sin cambio vs snapshot anterior</span>`;
      const fuertes = t.metodos.filter(m => !marca(m.metodo)), max = Math.max(1, ...t.metodos.map(m => m.usuarios));
      const top = fuertes.length ? fuertes[0].metodo : null;                 /* el metodo fuerte mas usado lidera; debiles en ambar */
      const colMetodo = m => marca(m) ? 'var(--ambar)' : m === top ? 'var(--texto)' : 'rgba(74,79,79,.45)';
      const link = (n, filtro) => html`<button type="button" class="num-btn" data-action="mfa-drill" data-tenant="${t.tenant}" data-filtro="${filtro}" ${n ? '' : 'disabled'}>${fmtN(n)}</button>`;
      return html`<section class="tarjeta" aria-label="${t.tenant_nombre}">
        <div class="tarjeta-cabecera"><h3 class="titulo-tarjeta">${t.tenant_nombre}</h3><span class="contador">Meta ${meta}%</span></div>
        <button type="button" class="kpi" data-action="mfa-drill" data-tenant="${t.tenant}" data-filtro="alcance">${fmtPct(p)}<small>%</small></button>
        <div class="kpi-detalle">${link(t.cumplen, 'cumplen')} de ${link(t.en_alcance, 'alcance')} usuarios habilitados con MFA</div>
        <div class="barra-progreso" style="--meta:${meta}"><span style="width:${Math.min(100, p)}%;background:${toneVar(p, meta)}"></span></div>
        <div class="kpi-delta"><span class="etiqueta ${{ ok: 'e-ok', warn: 'e-alto', bad: 'e-critico' }[est]}">${{ ok: 'En meta', warn: 'Bajo la meta', bad: 'Lejos de la meta' }[est]}</span>${delta}</div>
        <div class="fila-chips">
          ${this.chip(t, t.sin_mfa, 'sin_mfa', 'sin MFA', 'rojo', 'todos con MFA')}
          ${this.chip(t, t.admins_sin_mfa, 'admins_sin_mfa', 'administradores sin MFA', 'rojo', 'ningún administrador sin MFA')}
        </div>
        ${t.brecha_a_meta ? html`<div class="kpi-detalle">Faltan <b>${fmtN(t.brecha_a_meta)}</b> usuarios para la meta</div>` : ''}
        ${t.sin_mfa ? html`<div class="seccion"><h3>Sin MFA, por causa</h3>${this.causas(t, 'sin_mfa', 'sin_mfa_causa')}</div>` : ''}
        <div class="seccion"><h3>Solo en la nube · ya contadas arriba</h3>
          <div class="kpi-detalle" style="margin:0 0 8px">${link(t.solo_nube, 'solo_nube')} activos · ${fmtN(t.solo_nube_con_licencia)} con licencia
          ${t.solo_nube_mfa_pct == null ? '' : html` · <b>${fmtPct(t.solo_nube_mfa_pct)}%</b> con MFA · ${link(t.solo_nube_sin_mfa, 'solo_nube_sin_mfa')} sin MFA`}</div>
          ${t.solo_nube_sin_mfa ? this.causas(t, 'solo_nube', 'solo_nube_causa') : ''}</div>
        ${t.buzones_no_personales == null ? '' : html`<div class="seccion"><h3>Buzones no personales · fuera del indicador</h3>
          <div class="kpi-detalle" style="margin:0">${link(t.buzones_no_personales, 'buzones_no_personales')} compartidos, salas o reservas con inicio de sesión habilitado.
          ${t.buzones_no_personales ? 'No son personas: bloquea su inicio de sesión en Entra.' : ''}</div></div>`}
        <div class="seccion"><h3>Cuentas no personales · fuera del indicador</h3>
          <div class="kpi-detalle" style="margin:0">${CLASES.map(([valor, col, texto], i) => html`${i ? ' · ' : ''}${texto}
            <button type="button" class="num-btn" data-action="mfa-drill" data-tenant="${t.tenant}" data-filtro="clase" data-valor="${valor}" ${t[col] ? '' : 'disabled'}>${fmtN(t[col])}</button>`)}</div>
          ${t.cta_admins_sin_mfa ? html`<div class="kpi-detalle" style="margin:8px 0 0">⚠ ${link(t.cta_admins_sin_mfa, 'clase_admins_sin_mfa')} ${t.cta_admins_sin_mfa === 1 ? 'es administrador sin MFA' : 'son administradores sin MFA'}</div>` : ''}</div>
        ${t.deshabilitados_con_licencia == null ? '' : html`<div class="seccion"><h3>Licencias sin uso · fuera del indicador</h3>
          <div class="kpi-detalle" style="margin:0">${link(t.deshabilitados_con_licencia, 'deshabilitados_con_licencia')} ${t.deshabilitados_con_licencia === 1 ? 'cuenta deshabilitada' : 'cuentas deshabilitadas'} con licencia asignada.
          ${t.deshabilitados_con_licencia ? 'Es una licencia pagada sin uso: quítala en el centro de administración de Microsoft 365.' : ''}</div></div>`}
        <div class="seccion"><h3>Métodos registrados · usuarios en alcance</h3>
        ${t.metodos.length ? t.metodos.map(m => html`<button type="button" class="pareto" data-action="mfa-drill" data-tenant="${t.tenant}" data-filtro="metodo" data-valor="${m.metodo}">
            <div class="pareto-top"><span>${nombreMetodo(m.metodo)}${marca(m.metodo) ? html` <small style="color:var(--gris)">${marca(m.metodo).trim()}</small>` : ''}</span><b>${fmtN(m.usuarios)}</b></div>
            <div class="pareto-bar"><span style="width:${m.usuarios / max * 100}%;background:${colMetodo(m.metodo)}"></span></div></button>`)
          : html`<div class="vacio">Sin métodos registrados</div>`}</div>
        <div class="seccion"><h3>Tendencia</h3>
        <div id="mfa-tend-${t.tenant}"><div class="skeleton" style="height:160px"></div></div></div>
        <p class="nota-vista seccion">Excluidos del indicador: ${link(t.deshabilitados, 'deshabilitados')} deshabilitados · ${link(t.invitados, 'invitados')} invitados
          · ${fmtN(t.registrados)} en alcance con algún método registrado</p>
      </section>`;
    },
    async tendencia(tenant) {
      const el = document.getElementById('mfa-tend-' + tenant); if (!el) return;
      try {
        const serie = await Api.get('/api/mfa/tendencia', { tenant, dias: 90 }, { channel: 'mfa-t-' + tenant });
        LineChart(el, serie, { compacto: true, meta: this.datos.meta_pct, onPick: f => { this.fecha = f; this.activate(true); },
          label: `Tendencia MFA ${tenant}` });
      } catch (e) { if (!isAbort(e)) setHTML(el, html`<div class="vacio">${e.message}</div>`); }
    },
    drill(tenant, filtro, valor) {
      const t = (this.datos?.tenants || []).find(x => x.tenant === tenant);
      Modal.open({
        title: `${TITULOS[filtro] || filtro}${filtro === 'metodo' ? ': ' + nombreMetodo(valor) : filtro.endsWith('_causa') ? ': ' + CAUSAS[valor] : filtro === 'clase' ? ': ' + A.CLASIF[valor] : ''}`,
        subtitle: `${t ? t.tenant_nombre : tenant} · snapshot del ${fmtFecha(this.datos.fecha, 'media')}`,
        columns: filtro.startsWith('solo_nube') ? COLS_NUBE.concat(A.Gestion.columna({ tipo: 'USUARIO', afecta: 'mfa', clave: r => r.upn, tenant: () => tenant }) || [])
          : filtro === 'buzones_no_personales' ? COLS_BUZON
          : filtro === 'deshabilitados_con_licencia' ? COLS_LICENCIA
          : COLS.concat(A.Gestion.columna({ tipo: 'USUARIO', afecta: 'mfa', clave: r => r.upn, tenant: () => tenant }) || []), filename: `mfa_${tenant}_${filtro}`, noun: 'usuarios', empty: 'Sin usuarios',
        load: () => Api.get('/api/mfa/usuarios', { tenant, filtro, valor: valor || null, fecha: this.fecha }, { channel: 'mfa-u' }),
      });
    },
  };

  document.addEventListener('click', e => {
    const b = e.target.closest('[data-action^="mfa-"]'); if (!b || b.disabled) return;
    const d = b.dataset;
    if (d.action === 'mfa-drill') Mfa.drill(d.tenant, d.filtro, d.valor);
    else if (d.action === 'mfa-retry') Mfa.activate(true);
    else if (d.action === 'mfa-hoy') { Mfa.fecha = null; Mfa.activate(true); }
  });

  A.Views = A.Views || {};
  A.Views.mfa = Mfa;
})(window.App);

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

/* =====================================================================
   08-gestion.js  ·  Gestión de excepciones (fase E2): docs/DISENO_EXCEPCIONES.md §5 y §6.
   Formulario "Clasificar / excluir", extender y revocar. Solo lo ve un Admin (GET /api/gestion/yo);
   el servidor repite todas las reglas: aquí son solo ayuda para no enviar algo que va a rechazar.
   Depende de App (00-core, 01-ui, 07-excepciones). Se carga el último (orden alfabético del build).
   ===================================================================== */
(function (A) {
  'use strict';
  const { Api, html, $, Modal, store, isoLocal } = A;

  const SOLO_USUARIO = ['cuenta_servicio', 'cuenta_tecnica', 'cuenta_compartida', 'break_glass'], SOLO_EQUIPO = ['nombre_virtual_cluster'];
  const INDICADORES = { EQUIPO: { compliance: 'Compliance de equipos', parches: 'Parches' }, USUARIO: { mfa: 'MFA' } };
  const CADUCIDAD = { 30: '30 días', 90: '90 días', fecha: 'Hasta una fecha', permanente: 'Permanente' };
  const MIN_MOTIVO = 15;
  const dentroDe = dias => { const d = new Date(); d.setDate(d.getDate() + dias); return isoLocal(d); };
  const opciones = (obj, sel) => Object.entries(obj).map(([v, t]) => html`<option value="${v}" ${v === sel ? 'selected' : ''}>${t}</option>`);
  const clasificaciones = tipo => Object.fromEntries(Object.entries(A.CLASIF)
    .filter(([c]) => !(tipo === 'EQUIPO' ? SOLO_USUARIO : SOLO_EQUIPO).includes(c)));

  const caducidad = permitidas => html`<fieldset class="campo"><legend>Caducidad</legend><div class="radios">
    ${permitidas.map((c, i) => html`<label><input type="radio" name="caducidad" value="${c}" ${i === 0 ? 'checked' : ''}> ${CADUCIDAD[c]}</label>`)}</div>
    <label class="campo" data-solo-fecha hidden>Fecha de fin<input type="date" name="vigente_hasta" min="${dentroDe(0)}" max="${dentroDe(365)}"></label></fieldset>`;
  const motivo = () => html`<label class="campo">Motivo (mínimo ${MIN_MOTIVO} caracteres)
    <textarea name="motivo" rows="3" maxlength="500" required aria-describedby="gx-contador"></textarea>
    <span class="contador" id="gx-contador" aria-live="polite">0 / ${MIN_MOTIVO}</span></label>`;
  const pie = accion => html`<div class="gx-error" role="alert"></div>
    <div class="gx-botones"><button class="boton" type="button" data-action="close-modal">Cancelar</button>
    <button class="boton primario" type="submit" disabled>${accion}</button></div>`;

  function abrir(title, subtitle, envio, cuerpo) {
    Gestion.envio = envio;
    Modal.open({ title, subtitle, load: async () => null, render: () => html`<form id="gestion-form" class="form-gestion" novalidate>${cuerpo}</form>` });
  }

  const Gestion = {
    yo: { habilitada: false, actor: null, admin: false }, envio: null,
    async cargar() {
      try { this.yo = await Api.get('/api/gestion/yo', null, { force: true }); } catch (_) { /* sin gestion: no se muestra ningun boton */ }
    },
    /* Columna "Acción" para un grid de objetos; null si no es Admin (cols.concat(null || []) la omite) */
    columna({ tipo, afecta, clave, tenant }) {
      if (!this.yo.admin) return null;
      return { key: '_gestion', label: 'Acción', width: '150px', export: false, val: () => '',
        html: r => html`<button class="boton boton-mini" type="button" data-action="gestion-nueva" data-tipo="${tipo}" data-afecta="${afecta}"
          data-clave="${clave(r)}" data-tenant="${tenant ? tenant(r) : ''}">Clasificar / excluir</button>` };
    },
    abrirAlta(p = {}) {
      const tipo = p.tipo || 'EQUIPO', fijo = !!p.clave;
      abrir('Clasificar / excluir', fijo ? `${p.clave}${p.tenant ? ' · ' + p.tenant : ''}` : 'Nueva excepción',
        b => Api.post('/api/gestion/excepciones', b), html`
        <div class="gx-fila"><label class="campo">Tipo de objeto<select name="tipo_objeto" ${fijo ? 'disabled' : ''}>${opciones({ EQUIPO: 'Equipo', USUARIO: 'Usuario' }, tipo)}</select></label>
        <label class="campo">Indicador<select name="afecta" ${fijo ? 'disabled' : ''}>${opciones(INDICADORES[tipo], p.afecta)}</select></label></div>
        <div class="gx-fila"><label class="campo"><span data-etiqueta-clave>${tipo === 'EQUIPO' ? 'Equipo' : 'Usuario (UPN)'}</span><input name="clave" value="${p.clave || ''}" ${fijo ? 'readonly' : ''} required maxlength="256"></label>
        <label class="campo" data-solo-usuario ${tipo === 'USUARIO' ? '' : 'hidden'}>Tenant<input name="tenant" value="${p.tenant || ''}" ${fijo ? 'readonly' : ''} maxlength="40"></label></div>
        <label class="campo">Clasificación<select name="clasificacion">${opciones(clasificaciones(tipo))}</select></label>
        ${caducidad(['30', '90', 'fecha', 'permanente'])}${motivo()}${pie('Guardar')}`);
    },
    abrirExtender(fila) {
      abrir('Extender excepción', `${fila.clave} · hasta ${fila.hasta_efectiva || fila.vigente_hasta}`,
        b => Api.post(`/api/gestion/excepciones/${fila.id}/extender`, b), html`${caducidad(['90', '30', 'fecha'])}${motivo()}${pie('Extender')}`);
    },
    abrirRevocar(fila) {
      abrir('Revocar excepción', fila.clave, b => Api.post(`/api/gestion/excepciones/${fila.id}/revocar`, b), html`
        <div class="aviso warn">El objeto vuelve al indicador desde hoy. La excepción no se borra: queda revocada en la bitácora.</div>
        ${motivo()}${pie('Revocar')}`);
    },
    /* Indicador, etiqueta, tenant y clasificaciones dependen del tipo de objeto */
    cambio(form, campo) {
      if (campo === 'tipo_objeto') {
        const tipo = form.tipo_objeto.value;
        form.afecta.innerHTML = A.frag(opciones(INDICADORES[tipo]));
        form.clasificacion.innerHTML = A.frag(opciones(clasificaciones(tipo)));
        form.querySelector('[data-etiqueta-clave]').textContent = tipo === 'EQUIPO' ? 'Equipo' : 'Usuario (UPN)';
        form.querySelector('[data-solo-usuario]').hidden = tipo !== 'USUARIO';
      }
      /* una cuenta no personal no deja de serlo a los 30 dias: se propone Permanente (solo en el alta) */
      if (campo === 'caducidad') form.dataset.caducidadElegida = '1';                   /* lo elegido a mano no se pisa */
      if ((campo === 'clasificacion' || campo === 'tipo_objeto') && form.clasificacion && !form.dataset.caducidadElegida) {
        form.caducidad.value = SOLO_USUARIO.includes(form.clasificacion.value) ? 'permanente' : '30';
      }
      if (form.caducidad) form.querySelector('[data-solo-fecha]').hidden = form.caducidad.value !== 'fecha';
      this.validar(form);
    },
    validar(form) {
      const n = form.motivo.value.trim().length;
      $('#gx-contador').textContent = `${n} / ${MIN_MOTIVO}`;
      const fecha = !form.caducidad || form.caducidad.value !== 'fecha' || form.vigente_hasta.value;
      const clave = !form.clave || form.clave.value.trim();
      form.querySelector('[type=submit]').disabled = n < MIN_MOTIVO || !fecha || !clave;
    },
    async enviar(form) {
      const b = Object.fromEntries([...new FormData(form)].map(([k, v]) => [k, String(v).trim()]));
      for (const k of ['tipo_objeto', 'afecta']) if (form[k]) b[k] = form[k].value;            /* los select desactivados no viajan en FormData */
      if (!b.tenant || b.tipo_objeto !== 'USUARIO') delete b.tenant;
      if (b.caducidad !== 'fecha') delete b.vigente_hasta;
      const btn = form.querySelector('[type=submit]'), err = form.querySelector('.gx-error');
      btn.disabled = true; err.textContent = '';
      try {
        await this.envio(b);
        Modal.close();
        await A.Views[store.get().vista].activate(true);
      } catch (e) {
        err.textContent = e.status === 409 ? `No se guardó: ${e.message}` : e.message || 'No se pudo guardar';
        btn.disabled = false;
      }
    },
  };

  document.addEventListener('click', e => {
    const b = e.target.closest('[data-action^="gestion-"]'); if (!b || b.disabled) return;
    const d = b.dataset, fila = () => (A.Views.excepciones.datos?.excepciones || []).find(x => String(x.id) === d.id);
    if (d.action === 'gestion-nueva') Gestion.abrirAlta({ tipo: d.tipo, afecta: d.afecta, clave: d.clave, tenant: d.tenant });
    else if (d.action === 'gestion-extender') Gestion.abrirExtender(fila());
    else if (d.action === 'gestion-revocar') Gestion.abrirRevocar(fila());
  });
  const delForm = e => e.target.closest && e.target.closest('#gestion-form');
  document.addEventListener('change', e => { const f = delForm(e); if (f) Gestion.cambio(f, e.target.name); });
  document.addEventListener('input', e => { const f = delForm(e); if (f) Gestion.validar(f); });
  document.addEventListener('submit', e => { const f = delForm(e); if (f) { e.preventDefault(); if (!f.querySelector('[type=submit]').disabled) Gestion.enviar(f); } });

  A.Gestion = Gestion;
})(window.App);

/* 09-login.js · login con usuario de AD: dialogo de entrada, usuario visible y cierre de sesion. Solo actua si /api/sesion dice login_habilitado. */
(function (A) {
  'use strict';
  const { Api, $, setText } = A;

  const Login = {
    sesion: { login_habilitado: false, usuario: null, rol: null },
    /* Resuelve cuando hay sesion (o el login esta apagado); si no, muestra el dialogo y espera al acierto. */
    async requerir() {
      try { this.sesion = await Api.get('/api/sesion', null, { force: true }); } catch (_) { return; } // sin API: lo avisa el sondeo
      if (!this.sesion.login_habilitado) return;
      if (!this.sesion.usuario) await this.pedir();
      this.pintar();
    },
    pintar() {
      $('#sesion').hidden = false;
      setText($('#sesion-usuario'), `${this.sesion.usuario} · ${this.sesion.rol === 'admin' ? 'Admin' : 'Solo lectura'}`);
    },
    pedir() {
      const dlg = $('#dialogo-login'), form = $('#login-form'), usuario = $('#login-usuario'), clave = $('#login-clave'),
        error = $('#login-error'), boton = $('#login-entrar');
      return new Promise(resolve => {
        let listo = false;
        // Escape no cierra mientras no haya sesion: Chrome no deja cancelar sin interaccion previa, asi que tambien se reabre.
        dlg.addEventListener('cancel', e => e.preventDefault());
        dlg.addEventListener('keydown', e => { if (e.key === 'Escape') e.preventDefault(); });
        dlg.addEventListener('close', () => { if (!listo) dlg.showModal(); });
        form.addEventListener('submit', async e => {
          e.preventDefault(); setText(error, ''); boton.disabled = true;
          try {
            const r = await Api.post('/api/login', { usuario: usuario.value.trim(), clave: clave.value });
            this.sesion = { login_habilitado: true, usuario: r.usuario, rol: r.rol };
            clave.value = ''; listo = true; dlg.close(); resolve();
          } catch (x) { setText(error, x.message); clave.value = ''; clave.focus(); } finally { boton.disabled = false; }
        });
        dlg.showModal(); usuario.focus();
      });
    },
    async salir() {
      try { await Api.post('/api/logout', {}); } catch (_) { /* 204 sin cuerpo: la cookie ya se borro */ } finally { location.reload(); }
    },
    /* Un 401 con el login activo = sesion vencida: se recarga y init vuelve a pedir la entrada. */
    vencida() { if (this.sesion.login_habilitado) location.reload(); },
  };
  A.Login = Login;
})(window.App);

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
