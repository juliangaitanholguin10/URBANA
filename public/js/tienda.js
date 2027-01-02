// Acciones que comparten las páginas de la tienda.
const announcement = document.querySelector('#anuncio');

export function announce(message, link, time = 6000) {
  announcement.replaceChildren(message);
  if (link) {
    const anchor = Object.assign(document.createElement('a'), { href: link.href, textContent: link.text });
    announcement.append(' ', anchor);
  }
  announcement.classList.add('visible');
  clearTimeout(announce.timer);
  announce.timer = setTimeout(() => announcement.classList.remove('visible'), time);
}

export async function send(path, data, method = 'POST') {
  let response, body;
  try {
    response = await fetch(path, { method, headers: { 'Content-Type': 'application/json' }, body: data && JSON.stringify(data) });
    body = await response.json();
  } catch {
    throw new Error('No hay conexión con la tienda. Inténtalo de nuevo.');
  }
  if (!response.ok) throw Object.assign(new Error(body.error || 'No se pudo completar. Inténtalo de nuevo.'), { status: response.status });
  return body;
}

// aria-disabled conserva el foco en el botón; el atributo evita un segundo envío.
export async function busy(button, action) {
  if (button.getAttribute('aria-disabled') === 'true') return;
  button.setAttribute('aria-disabled', 'true');
  try { await action(); } finally { button.removeAttribute('aria-disabled'); }
}

export function showCount(count) {
  const badge = document.querySelector('[data-cuenta]');
  badge.textContent = count;
  badge.hidden = !count;
  badge.closest('a').setAttribute('aria-label', `Carrito, ${count} ${count === 1 ? 'unidad' : 'unidades'}`);
}

document.addEventListener('click', event => {
  // La foto elegida viaja hasta la ficha.
  const card = event.target.closest('.tarjeta');
  if (card && event.target.closest('a')) {
    for (const photo of document.querySelectorAll('[style*="view-transition-name"]')) photo.style.viewTransitionName = '';
    card.querySelector('img').style.viewTransitionName = 'foto';
  }
});

// Formularios que guardan por la API y luego recargan o van a otra página.
for (const form of document.querySelectorAll('form[data-api]')) {
  form.addEventListener('submit', event => {
    event.preventDefault();
    const message = form.querySelector('[role=alert]');
    // Una sola solicitud por formulario, aunque tenga varios botones.
    busy(form, async () => {
      message.hidden = true;
      try {
        const answer = await send(form.dataset.api, Object.fromEntries(new FormData(form, event.submitter)), form.dataset.metodo);
        if (answer.notices?.length) sessionStorage.setItem('avisos', answer.notices.join(' '));
        if (answer.url) location.assign(answer.url);
        else if (form.dataset.listo) location.assign(form.dataset.listo);
        else location.reload();
      } catch (error) {
        message.textContent = error.message;
        message.hidden = false;
      }
    });
  });
}

// Lo que cambió al unir el carrito de invitado se cuenta en la página siguiente.
const notices = sessionStorage.getItem('avisos');
if (notices) {
  sessionStorage.removeItem('avisos');
  announce(notices, { href: '/carrito', text: 'Ver carrito' }, 15000);
}

// Al volver con Atrás el navegador puede mostrar la página como quedó: se pide de nuevo lo que pudo cambiar.
addEventListener('pageshow', async event => {
  if (!event.persisted) return;
  if (document.querySelector('[data-al-dia]')) { location.reload(); return; }
  try { showCount((await send('/api/cart', undefined, 'GET')).count); } catch { /* el número se corrige en la próxima página */ }
});

document.querySelector('[data-copiar]')?.addEventListener('click', async event => {
  try {
    await navigator.clipboard.writeText(event.currentTarget.dataset.copiar);
    announce('Enlace copiado.');
  } catch { announce('No se pudo copiar. Copia la dirección de esta página.'); }
});

// Mientras se confirma un pago, la página pregunta y se recarga cuando hay resultado.
const waiting = document.querySelector('[data-estado]');
if (waiting) {
  const { estado, clave, antes } = waiting.dataset, start = Date.now();
  const ask = async () => {
    if (!document.hidden) {
      try {
        const { status, paying } = await send(estado, clave ? { key: clave } : {});
        if (`${status}${paying ? 'True' : 'False'}` !== antes) { location.reload(); return; }
      } catch { /* se pregunta de nuevo en la próxima vuelta */ }
    }
    setTimeout(ask, Date.now() - start < 120000 ? 5000 : 20000);
  };
  setTimeout(ask, 3000);
}

// Los filtros se aplican al elegir. Sin JavaScript queda el botón Aplicar.
const filters = document.querySelector('[data-filtros]');
if (filters) {
  filters.querySelector('button').hidden = true;
  filters.addEventListener('change', () => {
    const query = new URLSearchParams([...new FormData(filters)].filter(([, value]) => value));
    location.assign(filters.action + (query.size ? `?${query}` : ''));
  });
  // Al volver con Atrás el navegador puede restaurar una opción que ya no corresponde a la lista.
  addEventListener('pageshow', () => filters.reset());
}

// Cuenta regresiva con la hora del servidor; el reloj del celular puede estar mal.
// Date.now sigue avanzando con el celular bloqueado; performance.now puede detenerse.
for (const clock of document.querySelectorAll('[data-abre]')) {
  const start = Date.now(), wait = new Date(clock.dataset.abre) - new Date(clock.dataset.ahora);
  const draw = () => {
    const left = Math.ceil((wait - (Date.now() - start)) / 1000);
    if (left <= -1) { clearInterval(timer); location.reload(); return; }
    const days = Math.floor(left / 86400), time = [Math.floor(left / 3600) % 24, Math.floor(left / 60) % 60, left % 60];
    clock.textContent = `Faltan ${days ? `${days} ${days === 1 ? 'día' : 'días'} y ` : ''}${time.map(part => String(Math.max(0, part)).padStart(2, '0')).join(':')}.`;
  };
  const timer = setInterval(draw, 1000);
  draw();
}
