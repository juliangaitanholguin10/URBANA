// Inicio de sesión, registro y perfil del cliente.
let afterLogin = null;

function askLogin(message, action) {
  afterLogin = action;
  openModal(`<h2 id="modal-title">Inicia sesión</h2><p class="modal-sub">${safe(message)}</p>
    <div class="stack"><button class="btn btn-light btn-wide" id="ask-login">Iniciar sesión</button><button class="btn btn-glass btn-wide" id="ask-register">Crear cuenta</button></div>`);
  $('#ask-login').onclick = () => authModal('login', true);
  $('#ask-register').onclick = () => authModal('register', true);
}

function authModal(kind = 'login', swap = false) {
  const register = kind === 'register';
  const render = () => {
    openModal(`<h2 id="modal-title">${register ? 'Crear cuenta' : 'Iniciar sesión'}</h2>
      <p class="modal-sub">${register ? 'Guarda tu carrito, compra y revisa tus pedidos.' : 'Entra con tu correo para comprar y ver tus pedidos.'}</p>
      <form class="auth-form" id="auth-form">
        ${register ? '<label>Nombre<input name="name" required maxlength="80" autocomplete="name" placeholder="Tu nombre"></label>' : ''}
        <label>Correo electrónico<input name="email" type="email" required autocomplete="email" placeholder="nombre@correo.com"></label>
        <label>Contraseña<input name="password" type="password" required minlength="8" autocomplete="${register ? 'new-password' : 'current-password'}" placeholder="Mínimo 8 caracteres"></label>
        <button class="btn btn-light btn-wide" type="submit">${register ? 'Crear cuenta' : 'Iniciar sesión'}</button>
      </form>
      <button class="auth-switch" id="auth-switch">${register ? '¿Ya tienes cuenta?' : '¿Primera vez en URBANA?'} <span>${register ? 'Inicia sesión' : 'Crear cuenta'}</span></button>`);
    $('#auth-switch').onclick = () => authModal(register ? 'login' : 'register', true);
    $('#auth-form').onsubmit = event => {
      event.preventDefault();
      const data = Object.fromEntries(new FormData(event.currentTarget));
      busy(event.submitter, () => signIn(register, data));
    };
  };
  if (swap) transition(register ? 'sheet-next' : 'sheet-back', render).then(() => $('#auth-form input')?.focus());
  else { render(); $('#auth-form input').focus(); }
}

async function signIn(register, data) {
  const pending = afterLogin;
  setUser((await send(`/api/auth/${register ? 'register' : 'login'}`, 'POST', data)).user);
  await recoverLocalCart();
  await loadCart();
  if (pending) { afterLogin = null; await pending(); return; }
  closeModal();
  if (currentUser.role === 'organizer') { showOrganizer(); return; }
  toast(register ? 'Cuenta creada. Bienvenido a URBANA' : `Hola, ${currentUser.name}`);
  showCatalog();
}

function setUser(user) {
  currentUser = user;
  $('#register-btn').hidden = Boolean(user);
  $('#login-btn').textContent = !user ? 'Iniciar sesión' : user.role === 'organizer' ? 'Stock y pedidos' : 'Mi cuenta';
}

function openProfile() {
  if (!currentUser) { afterLogin = null; authModal('login'); return; }
  if (currentUser.role === 'organizer') { showOrganizer(); return; }
  openModal(`<h2 id="modal-title">Hola, ${safe(currentUser.name.split(' ')[0])}</h2><p class="modal-sub">${safe(currentUser.email)}</p>
    <h3>Tus pedidos</h3><div id="my-orders"><p class="empty-state">Cargando…</p></div>
    <button class="btn btn-glass" id="profile-logout">Cerrar sesión</button>`, 'search');
  $('#profile-logout').onclick = event => busy(event.currentTarget, logout);
  api('/api/orders').then(list => { if ($('#my-orders')) $('#my-orders').innerHTML = list.map(orderView).join('') || '<p class="empty-state">Cuando compres, verás tus pedidos aquí.</p>'; })
    .catch(error => toast(error.message));
}

async function logout() {
  await send('/api/auth/logout', 'POST');
  setUser(null);
  setCart({ items: [], count: 0, subtotal: 0, total: 0 });
  closeModal();
  await showHome();
  toast('Sesión cerrada');
}
