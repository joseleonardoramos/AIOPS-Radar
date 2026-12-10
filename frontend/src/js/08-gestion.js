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
