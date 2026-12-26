// Conecta los controles de la página y carga los datos iniciales.
const loadProducts = async () => { products = await api('/api/products'); if (!$('#catalog').classList.contains('hidden')) renderProducts(); };

async function connect() {
  try {
    const [session, config] = await Promise.all([api('/api/session'), api('/api/config'), loadProducts()]);
    shopConfig = config;
    if (config.whatsapp) { $('#whatsapp').href = config.whatsapp; $('#whatsapp').classList.remove('hidden'); }
    setUser(session.user);
    if (currentUser) { await recoverLocalCart(); await loadCart(); }
  } catch (error) { toast(error.message); return; }
  // Regreso desde Wompi: ?pedido=<referencia>&id=<transacción>.
  const back = new URLSearchParams(location.search);
  if (back.get('pedido')) {
    history.replaceState(null, '', location.pathname);
    if (currentUser) showOrderStatus(back.get('pedido'), back.get('id'));
  }
}

$$('.wordmark').forEach(link => link.onclick = event => { event.preventDefault(); showHome(); });
$('#browse-btn').onclick = event => showCatalog(event.currentTarget);
$('#login-btn').onclick = openProfile;
$('#register-btn').onclick = () => { afterLogin = null; authModal('register'); };
$('#profile-toggle').onclick = openProfile;
$('#cart-toggle').onclick = openCart;
$('#search-toggle').onclick = openSearch;
$('#logout-btn').onclick = event => busy(event.currentTarget, logout);

$('#modal-close').onclick = closeModal;
$('#modal-backdrop').onclick = event => { if (event.target.id === 'modal-backdrop') closeModal(); };
document.addEventListener('keydown', event => { if (event.key === 'Escape') closeModal(); });

$('#catalog-search').oninput = event => {
  setQuery(event.target.value);
  $('#catalog-search-field').classList.toggle('searching', Boolean(query));
  renderProducts();
};
$('#catalog-search-clear').onclick = () => { setQuery(''); $('#catalog-search-field').classList.remove('searching'); renderProducts(); $('#catalog-search').focus(); };
$('#transition-mode').onchange = event => { mode = event.target.value; renderProducts(); toast(`Transición ${event.target.selectedOptions[0].text} activa`); };

$('#product-form').onsubmit = event => { event.preventDefault(); const form = event.currentTarget; busy(event.submitter, () => publishProduct(form)); };
$('#product-form').elements.imageFile.onchange = $('#product-form').elements.galleryFiles.onchange = updateUploadPreview;
$('#owner-form').onsubmit = event => { event.preventDefault(); const form = event.currentTarget; busy(event.submitter, () => saveOwnerAccount(form)); };

// Una foto que no carga se reemplaza por el emblema.
document.addEventListener('error', event => {
  const image = event.target;
  if (image.tagName !== 'IMG' || image.classList.contains('missing')) return;
  image.classList.add('missing');
  image.src = 'assets/emblema.webp';
}, true);

let glowFrame = 0;
document.addEventListener('pointermove', event => {
  if (glowFrame) return;
  glowFrame = requestAnimationFrame(() => {
    glowFrame = 0;
    $('.fabric').style.setProperty('--mx', `${event.clientX}px`);
    $('.fabric').style.setProperty('--my', `${event.clientY}px`);
  });
}, { passive: true });

connect();
