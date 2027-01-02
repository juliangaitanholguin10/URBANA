// Carrito: el panel lateral y la página usan las mismas líneas, dibujadas por el servidor.
import { announce, busy, send, showCount } from './tienda.js';

const panel = document.querySelector('#panel-carrito');
const views = document.querySelectorAll('[data-carrito]');
// Un cambio a la vez: el primero de un invitado crea su carrito y los demás deben encontrarlo.
let queue = Promise.resolve();

function request(method, data) {
  const job = queue.then(() => send('/api/cart?html=1', data, method));
  queue = job.catch(() => {});
  return job.then(draw);
}

function draw(cart) {
  showCount(cart.count);
  for (const view of views) {
    const focused = view.contains(document.activeElement) && document.activeElement;
    view.innerHTML = cart.html;
    if (!focused) continue;
    const same = focused.dataset.foco && view.querySelector(`[data-foco="${CSS.escape(focused.dataset.foco)}"]:not(:disabled)`);
    (same || view).focus({ preventScroll: true });
  }
  return cart;
}

// El aviso va junto a las líneas: con el panel abierto, lo demás de la página no se puede tocar.
function note(message, undo) {
  const place = (!panel.open && document.querySelector('main [data-aviso]')) || panel.querySelector('[data-aviso]');
  place.replaceChildren(message);
  if (!undo) return;
  const button = Object.assign(document.createElement('button'), { type: 'button', className: 'enlace', textContent: 'Deshacer' });
  button.addEventListener('click', () => busy(button, undo));
  place.append(' ', button);
}

const inCart = () => panel.open || document.querySelector('main [data-carrito]');

async function change(method, data, message = '', undo) {
  try {
    await request(method, data);
    note(message, undo);
    return true;
  } catch (error) {
    // Las líneas vuelven a lo que hay de verdad antes de explicar qué pasó.
    await request('GET').catch(() => {});
    if (inCart()) note(error.message); else announce(error.message);
    return false;
  }
}

export async function addToCart(variantId) {
  if (await change('POST', { variantId })) {
    if (!inCart()) panel.showModal();
    note('Agregada al carrito.');
  }
}

document.addEventListener('click', event => {
  const quick = event.target.closest('[data-variante]');
  if (quick) busy(quick, () => addToCart(quick.dataset.variante));

  const line = event.target.closest('[data-linea]'), button = event.target.closest('button');
  if (!line || !button) return;
  const { linea: variantId, unidades, nombre } = line.dataset;
  if (button.dataset.cantidad) busy(line, () => change('PATCH', { variantId, qty: Number(button.dataset.cantidad) }));
  if ('eliminar' in button.dataset) {
    busy(line, () => change('DELETE', { variantId }, `Eliminaste ${nombre}.`, () => change('POST', { variantId, qty: Number(unidades) }, 'Volvió a tu carrito.')));
  }
});

document.addEventListener('change', event => {
  const size = event.target.closest('[data-talla]'), line = size?.closest('[data-linea]');
  if (line) busy(line, () => change('PATCH', { variantId: line.dataset.linea, newVariantId: size.value }, 'Talla cambiada.'));
});

document.querySelector('[data-abrir-carrito]').addEventListener('click', async event => {
  // En la página del carrito el enlace sigue siendo un enlace, igual que al abrir en otra pestaña.
  if (event.ctrlKey || event.metaKey || event.shiftKey || document.querySelector('main [data-carrito]')) return;
  event.preventDefault();
  const link = event.currentTarget;
  await busy(link, async () => {
    try { await request('GET'); } catch { location.assign(link.href); return; }
    panel.showModal();
    note('');
  });
});
document.querySelector('[data-cerrar-carrito]').addEventListener('click', () => panel.close());
panel.addEventListener('click', event => { if (event.target === panel) panel.close(); });
