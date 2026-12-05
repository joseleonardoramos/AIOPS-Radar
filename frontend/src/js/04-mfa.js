/* =====================================================================
   04-mfa.js  ·  Pestaña "MFA": cumplimiento por tenant.
   Alcance: usuarios habilitados que no son invitados. Cada número abre los usuarios.
   Depende de App (00-core, 01-ui). Se carga antes de 05-main.js (orden alfabético del build).
   ===================================================================== */
(function (A) {
  'use strict';
  const { Api, html, raw, setHTML, $, fmtN, fmtPct, fmtFecha, toneVar, isAbort, Modal, LineChart, esc } = A;

  const METODOS = {
    microsoftAuthenticatorPush: 'Authenticator (push)', microsoftAuthenticatorPasswordless: 'Authenticator sin contraseña',
    softwareOneTimePasscode: 'Código de app (TOTP)', hardwareOneTimePasscode: 'Token físico (OTP)', fido2SecurityKey: 'Llave FIDO2',
    passKeyDeviceBound: 'Passkey', passKeyDeviceBoundAuthenticator: 'Passkey (Authenticator)', windowsHelloForBusiness: 'Windows Hello',
    mobilePhone: 'SMS / llamada', alternateMobilePhone: 'Teléfono alterno', officePhone: 'Teléfono de oficina', email: 'Correo',
    securityQuestion: 'Preguntas de seguridad', temporaryAccessPass: 'Acceso temporal (TAP)', macOsSecureEnclaveKey: 'Llave macOS',
  };
  const DEBILES = new Set(['mobilePhone', 'alternateMobilePhone', 'officePhone', 'email', 'securityQuestion']);
  const nombreMetodo = m => METODOS[m] || m;
  const si = v => v ? raw('<span style="color:var(--verde)">✓</span>') : raw('<span style="color:var(--rojo)">✗</span>');

  const COLS = [
    { key: 'nombre', label: 'Usuario', width: '1.3fr', val: r => r.nombre || r.upn },
    { key: 'upn', label: 'Correo (UPN)', width: '1.6fr', html: r => html`<span class="mono">${r.upn}</span>`, val: r => r.upn },
    // Cargo y departamento vienen de Entra (jobTitle/department); el encabezado ordena la lista por departamento
    { key: 'departamento', label: 'Departamento', width: '1.1fr', val: r => r.departamento || '—' },
    { key: 'cargo', label: 'Cargo', width: '1.1fr', val: r => r.cargo || '—' },
    { key: 'es_admin', label: 'Admin', width: '64px', html: r => r.es_admin ? raw('<span class="etiqueta e-critico">Admin</span>') : '', val: r => r.es_admin ? 'Sí' : '' },
    { key: 'cumple', label: 'MFA', width: '56px', html: r => r.en_alcance ? si(r.cumple) : '—', val: r => !r.en_alcance ? '—' : r.cumple ? 'Sí' : 'No' },
    { key: 'metodos', label: 'Métodos registrados', width: '1.6fr', val: r => (r.metodos || '').split(',').filter(Boolean).map(nombreMetodo).join(', ') || '—' },
    { key: 'sincronizado_ad', label: 'Origen', width: '86px', val: r => r.sincronizado_ad ? 'AD local' : 'Nube' },
    { key: 'motivo', label: 'Estado', width: '1.4fr', val: r => r.motivo },
  ];
  // Solo nube: Entra sin P1 no da el ultimo inicio de sesion; licencia y fecha de creacion son los indicios disponibles
  const COLS_NUBE = [
    COLS[0], COLS[1], COLS[2], COLS[3],
    { key: 'con_licencia', label: 'Licencia', width: '84px', html: r => r.con_licencia ? raw('<span style="color:var(--verde)">✓</span>') : '—', val: r => r.con_licencia ? 'Sí' : 'No' },
    { key: 'creado_en', label: 'Creada', width: '100px', val: r => r.creado_en ? String(r.creado_en).slice(0, 10) : '—' },
    { key: 'mfa_ok', label: 'MFA', width: '56px', html: r => si(r.mfa_ok), val: r => r.mfa_ok ? 'Sí' : 'No' },
    { key: 'sincronizado_ad', label: 'Según Entra', width: '1.2fr', val: r => r.sincronizado_ad ? 'Sincronizada con AD (revisar cruce)' : 'Solo nube' },
    COLS[6],
  ];
  const CAUSAS = {
    sin_metodo: 'sin método fuerte registrado', sin_registrar: 'habilitados sin completar el registro',
    estado_off: 'con método registrado pero MFA por usuario desactivado',
  };
  const TITULOS = {
    sin_mfa: 'Usuarios sin MFA', cumplen: 'Usuarios con MFA', alcance: 'Usuarios en alcance', admins_sin_mfa: 'Administradores sin MFA',
    registrado_sin_fuerte: 'Registrados sin método fuerte', sin_datos: 'Sin datos en el informe de registro',
    invitados: 'Invitados (excluidos)', deshabilitados: 'Deshabilitados (excluidos)', metodo: 'Usuarios con el método',
    solo_nube: 'Solo en la nube (fuera del indicador, por revisar)', solo_nube_sin_mfa: 'Solo en la nube sin MFA',
    sin_mfa_causa: 'Sin MFA', solo_nube_causa: 'Solo en la nube sin MFA',
  };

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
      if (!d.tenants.length) { setHTML($('#mfa-contenido'), '<div class="vacio">Sin tenants en este snapshot</div>'); return; }
      setHTML($('#mfa-contenido'), html`<div class="grid g2">${d.tenants.map(t => this.tarjeta(t))}</div>`);
    },
    chip(t, n, filtro, texto, tono) {
      if (n == null) return '';
      return html`<button type="button" class="chip ${tono}" data-action="mfa-drill" data-tenant="${t.tenant}" data-filtro="${filtro}"
        ${n ? '' : 'disabled'}>${n ? raw(`<b>${esc(fmtN(n))}</b> ${esc(texto)} <span aria-hidden="true">›</span>`) : '✓ ' + texto.replace(/^sin /, 'todos con ')}</button>`;
    },
    tarjeta(t) {
      const p = t.compliance_pct ?? 0, col = toneVar(p, t.meta_pct), d = t.delta_pct;
      const delta = d == null ? '' : d > 0.004 ? html`<span class="sube">▲ +${fmtPct(d)} pts</span>` : d < -0.004 ? html`<span class="baja">▼ ${fmtPct(d)} pts</span>` : html`<span class="igual">= sin cambio</span>`;
      const max = Math.max(1, ...t.metodos.map(m => m.usuarios));
      const link = (n, filtro, valor = '') => html`<button type="button" class="num-btn" data-action="mfa-drill" data-tenant="${t.tenant}" data-filtro="${filtro}" data-valor="${valor}" ${n ? '' : 'disabled'}>${fmtN(n)}</button>`;
      const causas = (pre, filtro) => ['sin_metodo', 'sin_registrar', 'estado_off']
        .map(c => html`${link(t[`${pre}_${c}`], filtro, c)} ${CAUSAS[c]}`).reduce((a, b) => html`${a} · ${b}`);
      return html`<section class="tarjeta" aria-label="${t.tenant_nombre}">
        <div class="tarjeta-cabecera"><h3 style="font-size:14px;color:var(--texto);text-transform:none;letter-spacing:0">${t.tenant_nombre}</h3>
          <span class="contador">Meta ${t.meta_pct}%</span></div>
        <button type="button" class="kpi" style="color:${col}" data-action="mfa-drill" data-tenant="${t.tenant}" data-filtro="alcance">${fmtPct(p)}<small>%</small></button>
        <div class="kpi-detalle">${link(t.cumplen, 'cumplen')} de ${link(t.en_alcance, 'alcance')} usuarios habilitados con MFA</div>
        <div class="barra-progreso"><span style="width:${Math.min(100, p)}%;background:${col}"></span></div>
        <div class="kpi-delta">${delta}</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          ${this.chip(t, t.sin_mfa, 'sin_mfa', 'sin MFA', 'rojo')}
          ${this.chip(t, t.admins_sin_mfa, 'admins_sin_mfa', 'administradores sin MFA', 'rojo')}
        </div>
        ${t.sin_mfa ? html`<div class="nota-vista" style="margin:10px 0 0">Los sin MFA, por causa: ${causas('sin_mfa', 'sin_mfa_causa')}</div>` : ''}
        ${t.brecha_a_meta ? html`<div class="kpi-detalle" style="margin-top:10px">Faltan <b>${fmtN(t.brecha_a_meta)}</b> usuarios para la meta</div>` : ''}
        <div class="nota-vista" style="margin:12px 0 6px">Excluidos del indicador:
          ${link(t.deshabilitados, 'deshabilitados')} deshabilitados · ${link(t.invitados, 'invitados')} invitados
          · ${fmtN(t.registrados)} con algún método registrado</div>
        <div class="nota-vista" style="margin:6px 0">Solo en la nube, fuera del indicador y por revisar:
          ${link(t.solo_nube, 'solo_nube')} activos · ${fmtN(t.solo_nube_con_licencia)} con licencia
          ${t.solo_nube_mfa_pct == null ? '' : html` · <b>${fmtPct(t.solo_nube_mfa_pct)}%</b> con MFA (${link(t.solo_nube_sin_mfa, 'solo_nube_sin_mfa')} sin MFA)`}</div>
        ${t.solo_nube_sin_mfa ? html`<div class="nota-vista" style="margin:0 0 6px">Los solo nube sin MFA, por causa: ${causas('solo_nube', 'solo_nube_causa')}</div>` : ''}
        <h3 style="margin-top:14px">Métodos registrados (usuarios en alcance)</h3>
        ${t.metodos.length ? t.metodos.map(m => html`<button type="button" class="pareto" data-action="mfa-drill" data-tenant="${t.tenant}" data-filtro="metodo" data-valor="${m.metodo}">
            <div class="pareto-top"><span>${nombreMetodo(m.metodo)}${DEBILES.has(m.metodo) ? raw(' <small style="color:var(--gris)">(débil)</small>') : ''}</span><b>${fmtN(m.usuarios)}</b></div>
            <div class="pareto-bar"><span style="width:${m.usuarios / max * 100}%;background:${DEBILES.has(m.metodo) ? 'var(--ambar)' : 'var(--azul)'}"></span></div></button>`)
          : html`<div class="vacio" style="padding:12px">Sin métodos registrados</div>`}
        <h3 style="margin-top:14px">Tendencia</h3>
        <div id="mfa-tend-${t.tenant}"><div class="skeleton" style="height:160px"></div></div>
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
        title: `${TITULOS[filtro] || filtro}${filtro === 'metodo' ? ': ' + nombreMetodo(valor) : filtro.endsWith('_causa') ? ': ' + CAUSAS[valor] : ''}`,
        subtitle: `${t ? t.tenant_nombre : tenant} · snapshot del ${fmtFecha(this.datos.fecha, 'media')}`,
        columns: filtro.startsWith('solo_nube') ? COLS_NUBE : COLS, filename: `mfa_${tenant}_${filtro}`, noun: 'usuarios', empty: 'Sin usuarios',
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
