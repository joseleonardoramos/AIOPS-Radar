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
