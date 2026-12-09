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
