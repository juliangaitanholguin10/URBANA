// Carrito, resumen de compra, pago simulado y pedidos. Los precios y totales vienen del servidor.
const STATUS = {
  PENDIENTE: ['Pendiente', 'Pedido sin pagar', 'Este pedido todavía no tiene un pago.'],
  PAGADO: ['Pagado', 'Compra confirmada', 'Tu pedido quedó pagado. Puedes verlo en tu perfil.'],
  RECHAZADO: ['Rechazado', 'El pago fue rechazado', 'No se hizo el cobro. Tus piezas siguen en el carrito para que lo intentes de nuevo.'],
  ANULADO: ['Anulado', 'El pago fue anulado', 'Este pedido no quedó pagado.'],
  ERROR: ['Error', 'No se pudo procesar el pago', 'Tus piezas siguen en el carrito. Inténtalo de nuevo en unos minutos.'],
};

function setCart(data) {
  const grew = data.count > cart.count, badge = $('#cart-count');
  cart = data;
  badge.textContent = cart.count;
  badge.hidden = !cart.count;
  if (grew) { badge.classList.remove('bump'); void badge.offsetWidth; badge.classList.add('bump'); }
}
async function loadCart() { if (currentUser) setCart(await api('/api/cart')); }

// Pasa a la cuenta lo que quedó en el navegador con la versión anterior.
async function recoverLocalCart() {
  let saved = [];
  try { saved = JSON.parse(localStorage.getItem('urbana_cart')) || []; } catch { /* dato ilegible */ }
  localStorage.removeItem('urbana_cart');
  for (const item of saved) await send('/api/cart', 'POST', { productId: item.id, size: item.size, qty: item.qty }).catch(() => {});
}

async function addCart(id, size) {
  if (!currentUser) { askLogin('Inicia sesión para agregar productos al carrito.', () => addCart(id, size)); return; }
  try { setCart(await send('/api/cart', 'POST', { productId: id, size })); }
  catch (error) {
    if (error.status !== 401) throw error;
    setUser(null);
    askLogin('Tu sesión venció. Inicia sesión para agregar el producto.', () => addCart(id, size));
    return;
  }
  openCart();
}

function openCart() {
  if (!currentUser) { askLogin('Inicia sesión para ver tu carrito.', async () => openCart()); return; }
  renderCart();
  loadCart().then(() => { if (modalIs('drawer') && $('#cart-lines')) renderCart(); }).catch(error => toast(error.message));
}

function renderCart() {
  const top = $('#cart-lines')?.scrollTop || 0;
  const lines = cart.items.map((item, index) => `<article class="cart-line">
      <img src="${safe(item.image)}" alt="">
      <div class="cart-copy">
        <strong>${safe(item.name)}</strong>
        <small>Talla ${safe(item.size)}</small>
        <small>${money(item.price)} por unidad</small>
        ${item.available ? '' : `<small class="stock low">${item.stock ? `Solo hay ${item.stock} disponibles` : 'Agotado'}</small>`}
        <div class="qty"><button data-qty="-1" data-index="${index}" aria-label="Quitar una unidad de ${safe(item.name)}" ${item.qty <= 1 ? 'disabled' : ''}>−</button><span>${item.qty}</span><button data-qty="1" data-index="${index}" aria-label="Añadir una unidad de ${safe(item.name)}" ${item.qty >= item.stock ? 'disabled' : ''}>+</button></div>
      </div>
      <div class="cart-end"><button class="cart-remove" data-remove="${index}" aria-label="Eliminar ${safe(item.name)} del carrito">Eliminar</button><strong>${money(item.subtotal)}</strong></div>
    </article>`).join('');
  const blocked = cart.items.some(item => !item.available);
  openModal(`<h2 id="modal-title">Carrito</h2>
    ${lines ? `<div class="drawer-scroll" id="cart-lines">${lines}</div>
      <div class="drawer-foot">${totals()}
      ${blocked ? '<p class="note">Ajusta las piezas sin unidades suficientes para continuar.</p>' : ''}
      <button class="btn btn-light btn-wide" id="checkout" ${blocked ? 'disabled' : ''}>Ir al resumen de compra</button></div>`
    : '<div class="empty-state"><p>Todavía no has agregado piezas.</p><button class="btn btn-glass" id="cart-browse">Ver catálogo</button></div>'}`, 'drawer');
  if ($('#cart-lines')) $('#cart-lines').scrollTop = top;
  $$('[data-qty]').forEach(button => button.onclick = () => {
    const item = cart.items[Number(button.dataset.index)];
    changeCart(button, 'PATCH', { productId: item.productId, size: item.size, qty: item.qty + Number(button.dataset.qty) });
  });
  $$('[data-remove]').forEach(button => button.onclick = () => {
    const item = cart.items[Number(button.dataset.remove)];
    changeCart(button, 'DELETE', { productId: item.productId, size: item.size });
  });
  $('#checkout')?.addEventListener('click', openCheckout);
  $('#cart-browse')?.addEventListener('click', event => { closeModal(); showCatalog(event.currentTarget); });
}
const changeCart = (button, method, data) => busy(button, async () => {
  try { setCart(await send('/api/cart', method, data)); }
  catch (error) { await loadCart(); renderCart(); throw error; }
  renderCart();
});
const totals = () => `<dl class="totals"><div><dt>Subtotal (${pieces(cart.count)})</dt><dd>${money(cart.subtotal)}</dd></div><div class="grand"><dt>Total</dt><dd>${money(cart.total)}</dd></div></dl>`;

function openCheckout() {
  const render = () => {
    openModal(`<button class="back-link" id="back-to-cart">Volver al carrito</button><h2 id="modal-title">Resumen de compra</h2>
      <form id="checkout-form" class="checkout-form">
        <div class="drawer-scroll">
          <ul class="summary">${cart.items.map(item => `<li><span>${item.qty} × ${safe(item.name)}, talla ${safe(item.size)}</span><span>${money(item.subtotal)}</span></li>`).join('')}</ul>
          <h3>Datos de entrega</h3>
          <label>Nombre completo<input name="name" required maxlength="80" autocomplete="name" value="${safe(currentUser.name)}"></label>
          <label>Teléfono<input name="phone" type="tel" required maxlength="20" autocomplete="tel" placeholder="300 000 0000"></label>
          <label>Dirección<input name="address" required maxlength="200" autocomplete="street-address"></label>
          <label>Ciudad<input name="city" required maxlength="80" autocomplete="address-level2"></label>
        </div>
        <div class="drawer-foot">${totals()}
          <p class="note">${shopConfig.payments ? 'El pago es simulado: no se cobra dinero ni se piden datos bancarios.' : 'Los pagos en línea todavía no están disponibles.'}</p>
          <button class="btn btn-light btn-wide" type="submit" ${shopConfig.payments ? '' : 'disabled'}>Continuar al pago</button>
        </div>
      </form>`, 'drawer');
    $('#back-to-cart').onclick = () => transition('sheet-back', renderCart);
    $('#checkout-form').onsubmit = event => {
      event.preventDefault();
      const data = Object.fromEntries(new FormData(event.currentTarget));
      busy(event.submitter, async () => openSimulatedPayment(await send('/api/orders', 'POST', data)));
    };
  };
  transition('sheet-next', render);
}

// El servidor aplica el resultado elegido como lo haría una pasarela: estado, inventario y carrito.
function openSimulatedPayment(order) {
  const outcomes = [['APPROVED', 'Aprobar pago'], ['DECLINED', 'Rechazar pago'], ['VOIDED', 'Anular pago'], ['ERROR', 'Simular un error']];
  transition('sheet-next', () => {
    openModal(`<h2 id="modal-title">Pago simulado</h2>
      <p class="modal-sub">Elige cómo termina el pago de este pedido. No se cobra dinero.</p>
      <div class="drawer-scroll">${orderView(order)}</div>
      <div class="drawer-foot">${outcomes.map(([result, label], index) => `<button class="btn ${index ? 'btn-glass' : 'btn-light'} btn-wide" data-result="${result}">${label}</button>`).join('')}</div>`, 'drawer');
    $$('[data-result]').forEach(button => button.onclick = () => busy(button, async () => {
      showOrderStatus(await send(`/api/orders/${encodeURIComponent(order.reference)}/simulated-payment`, 'POST', { result: button.dataset.result }));
      await Promise.all([loadCart(), loadProducts()]);
    }));
  });
}

function showOrderStatus(order) {
  const [, title, message] = STATUS[order.status];
  openModal(`<div class="order-result ${order.status.toLowerCase()}"><span class="result-mark" aria-hidden="true"></span><h2 id="modal-title">${title}</h2><p class="modal-sub">${message}</p></div>${orderView(order)}<button class="btn btn-light btn-wide" id="status-close">Volver a la tienda</button>`, 'status');
  $('#status-close').onclick = closeModal;
}

function orderView(order) {
  const date = new Date(order.createdAt).toLocaleString('es-CO', { dateStyle: 'medium', timeStyle: 'short' });
  return `<article class="order"><header><div><strong>${money(order.total)}</strong><small>${safe(order.reference)}<br>${date}${order.simulated ? '<br>Pago simulado' : ''}</small></div><span class="order-status ${order.status.toLowerCase()}">${STATUS[order.status][0]}</span></header>
    <ul class="summary">${order.items.map(item => `<li><span>${item.qty} × ${safe(item.name)}, talla ${safe(item.size)}</span><span>${money(item.subtotal)}</span></li>`).join('')}</ul>
    ${order.customer ? `<p class="order-customer">${safe(order.customer.name)}, ${safe(order.customer.phone)}<br>${safe(order.customer.address)}, ${safe(order.customer.city)}<br>${safe(order.customer.email)}</p>` : ''}
    ${order.inventory === 'FALTANTE' ? '<p class="note alert">Pagado sin unidades suficientes. El inventario no se descontó: contacta al cliente para reponer o devolver el dinero.</p>' : ''}</article>`;
}
