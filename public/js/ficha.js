// Ficha de prenda y look: elegir talla, agregar y consultar la guía de medidas.
import { busy } from './tienda.js';
import { addToCart } from './carrito.js';

for (const form of document.querySelectorAll('[data-comprar]')) {
  const missing = form.querySelector('[data-falta-talla]'), sizes = [...form.querySelectorAll('input[type=radio]:not(:disabled)')];
  form.addEventListener('change', () => { missing.hidden = true; });
  form.addEventListener('submit', event => {
    event.preventDefault();
    const chosen = sizes.find(size => size.checked);
    if (!chosen) {
      missing.hidden = false;
      sizes[0]?.focus();
      form.scrollIntoView({ block: 'center' });
      return;
    }
    busy(event.submitter ?? form.querySelector('.boton'), () => addToCart(chosen.value));
  });
}

const guide = document.querySelector('#guia');
if (guide) {
  document.querySelector('[data-abrir-guia]').addEventListener('click', () => guide.showModal());
  document.querySelector('[data-cerrar-guia]').addEventListener('click', () => guide.close());
  guide.addEventListener('click', event => { if (event.target === guide) guide.close(); });
}
