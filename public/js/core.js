// Estado y utilidades compartidas por las demás secciones.
const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];

let products = [], cart = { items: [], count: 0, subtotal: 0, total: 0 };
let currentUser = null, shopConfig = { whatsapp: null, payments: false, sandbox: true };

const money = value => new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 0 }).format(value);
const safe = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
const pieces = total => `${total} ${total === 1 ? 'pieza' : 'piezas'}`;
const calmMotion = matchMedia('(prefers-reduced-motion: reduce)');

async function api(path, options = {}) {
  let response, data;
  try {
    response = await fetch(path, { credentials: 'same-origin', ...options, headers: { 'Content-Type': 'application/json', ...options.headers } });
    data = await response.json();
  } catch {
    throw new Error('No hay conexión con la tienda. Inténtalo de nuevo.');
  }
  if (!response.ok) throw Object.assign(new Error(data.error || 'No se pudo completar la operación.'), { status: response.status });
  return data;
}
const send = (path, method, data = {}) => api(path, { method, body: JSON.stringify(data) });

function toast(message) {
  const node = $('#toast');
  node.textContent = message;
  node.classList.add('show');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => node.classList.remove('show'), 3200);
}

// Bloquea el botón mientras responde el servidor para no repetir la acción.
async function busy(button, action) {
  if (button?.disabled) return;
  if (button) { button.disabled = true; button.classList.add('is-busy'); }
  try { await action(); } catch (error) { toast(error.message); }
  finally { if (button) { button.disabled = false; button.classList.remove('is-busy'); } }
}

/* Transiciones. El efecto se elige en motion.css con html[data-vt]. */
function transition(effect, update, origin) {
  const root = document.documentElement;
  if (!document.startViewTransition || calmMotion.matches) { update(); return Promise.resolve(); }
  const box = origin?.getBoundingClientRect();
  root.style.setProperty('--vt-x', box ? `${box.left + box.width / 2}px` : '50vw');
  root.style.setProperty('--vt-y', box ? `${box.top + box.height / 2}px` : '50vh');
  root.dataset.vt = effect;
  const running = transition.current = document.startViewTransition(update);
  return running.finished.catch(() => {}).finally(() => { if (transition.current === running) delete root.dataset.vt; });
}

function showSection(id, effect, prepare, origin) {
  return transition(effect, () => {
    for (const section of ['home', 'catalog', 'organizer']) $(`#${section}`).classList.toggle('hidden', section !== id);
    prepare?.();
    window.scrollTo({ top: 0, behavior: 'instant' });
  }, origin);
}
const showHome = () => showSection('home', 'fade');

/* Ventana. kind define su forma: auth, search, drawer, detail o status. */
function openModal(content, kind = 'auth') {
  const backdrop = $('#modal-backdrop'), modal = $('#modal');
  if (backdrop.classList.contains('hidden')) openModal.returnTo = document.activeElement;
  clearTimeout(closeModal.timer);
  backdrop.classList.remove('hidden', 'closing');
  backdrop.dataset.kind = kind;
  $('#modal-content').innerHTML = content;
  $('#page').inert = true;
  modal.focus({ preventScroll: true });
}
function closeModal() {
  const backdrop = $('#modal-backdrop');
  if (backdrop.classList.contains('hidden') || backdrop.classList.contains('closing')) return;
  backdrop.classList.add('closing');
  $('#page').inert = false;
  openModal.returnTo?.focus?.({ preventScroll: true });
  closeModal.timer = setTimeout(() => { backdrop.classList.add('hidden'); backdrop.classList.remove('closing'); $('#modal-content').innerHTML = ''; }, calmMotion.matches ? 0 : 220);
}
const modalIs = kind => !$('#modal-backdrop').matches('.hidden,.closing') && $('#modal-backdrop').dataset.kind === kind;
