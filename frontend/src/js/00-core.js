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
