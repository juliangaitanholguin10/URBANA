// Catálogo, búsqueda, detalle y reseñas.
let mode = 'crossfade', category = 'Todo', query = '';
const reviews = {};

const plain = value => value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const findProducts = text => {
  const words = plain(text).split(/\s+/).filter(Boolean);
  return products.filter(product => words.every(word => plain(`${product.name} ${product.category}`).includes(word)));
};
// Resalta la búsqueda conservando las tildes del texto original.
function highlight(value, text) {
  const words = plain(text).split(/\s+/).filter(Boolean), chars = [...value.normalize('NFC')], flat = chars.map(plain);
  const marked = chars.map(() => false), base = flat.join('');
  if (base.length === chars.length) for (const word of words)
    for (let at = base.indexOf(word); at >= 0; at = base.indexOf(word, at + word.length)) marked.fill(true, at, at + word.length);
  return chars.map((char, i) => `${marked[i] && !marked[i - 1] ? '<mark>' : ''}${safe(char)}${marked[i] && !marked[i + 1] ? '</mark>' : ''}`).join('');
}
function availability(stock) {
  if (stock <= 0) return ['out', 'Agotado'];
  if (stock <= 3) return ['low', stock === 1 ? 'Última unidad' : `Últimas ${stock} unidades`];
  return ['in', 'Disponible'];
}

function renderProducts() {
  const grid = $('#product-grid'), shown = new Set($$('#product-grid [data-product]').map(card => card.dataset.product));
  const categories = ['Todo', ...new Set(products.map(product => product.category))];
  if (!categories.includes(category)) category = 'Todo';
  const list = findProducts(query).filter(product => category === 'Todo' || product.category === category);
  $('#result-count').textContent = pieces(list.length);
  $('#filters').innerHTML = categories.map(name => `<button class="filter-btn" data-category="${safe(name)}" aria-pressed="${name === category}">${safe(name)}</button>`).join('');
  let fresh = 0;
  grid.innerHTML = list.map(product => {
    const [level, label] = availability(product.stock), id = safe(product.id);
    const entering = shown.has(product.id) ? '' : ` entering" style="--i:${Math.min(fresh++, 11)}`;
    return `<article class="product-card${entering}" data-product="${id}">
      <div class="product-image-box ${mode === 'magnification' ? 'is-magnified' : ''}">
        <img class="product-image" src="${safe(product.image)}" alt="" loading="lazy">
        <span class="product-badge">${safe(product.badge || product.category)}</span>
        <button class="add-cart" data-cart="${id}" aria-label="Añadir ${safe(product.name)} al carrito" ${level === 'out' ? 'disabled' : ''}>+</button>
      </div>
      <div class="product-info">
        <button class="product-name" data-open="${id}">${highlight(product.name, query)}</button>
        <span class="product-price">${money(product.price)}</span>
        <span class="product-category">${highlight(product.category, query)}</span>
        <span class="stock ${level}">${label}</span>
      </div></article>`;
  }).join('') || `<div class="empty-state wide"><p>${products.length ? 'Ninguna pieza coincide con tu búsqueda.' : 'Aún no hay piezas en el catálogo.'}</p>${products.length ? '<button class="btn btn-glass" id="reset-search">Ver todo el catálogo</button>' : ''}</div>`;
  $$('[data-category]').forEach(button => button.onclick = () => changeCatalog(() => { category = button.dataset.category; }));
  $$('#product-grid [data-cart]').forEach(button => button.onclick = event => { event.stopPropagation(); quickAdd(button.dataset.cart, button); });
  $$('#product-grid [data-product]').forEach(card => card.onclick = () => openDetail(card.dataset.product, card));
  $('#reset-search')?.addEventListener('click', () => changeCatalog(() => { category = 'Todo'; setQuery(''); }));
}
const changeCatalog = change => transition('fade', () => { change(); renderProducts(); });

function setQuery(value) {
  query = value.trim();
  if ($('#catalog-search').value.trim() !== query) $('#catalog-search').value = query;
  $('#catalog-search-clear').hidden = !query;
}
const showCatalog = origin => showSection('catalog', 'reveal', () => { $('#product-grid').innerHTML = ''; renderProducts(); }, origin instanceof Element ? origin : null);

function quickAdd(id, button) {
  const product = products.find(item => item.id === id);
  // Con varias tallas el cliente debe elegir una en el detalle.
  if (product.sizes.length > 1) openDetail(id, button.closest('.product-card'));
  else busy(button, () => addCart(id, product.sizes[0] || 'Única'));
}

function reviewsView(list) {
  if (!list.length) return '<p class="empty-state">Sé la primera persona en compartir su opinión.</p>';
  return list.map(review => `<article class="review-item"><div><strong>${safe(review.name)}</strong><span aria-label="${review.rating} de 5">${'★'.repeat(review.rating)}${'☆'.repeat(5 - review.rating)}</span></div><p>${safe(review.text)}</p></article>`).join('');
}

async function openDetail(id, card) {
  const product = products.find(item => item.id === id);
  if (!product) return;
  try { reviews[id] = await api(`/api/products/${encodeURIComponent(id)}/reviews`); } catch { reviews[id] = []; }
  const images = [product.image, ...product.gallery].filter(Boolean), list = reviews[id], sizes = product.sizes.length ? product.sizes : ['Única'];
  const average = list.reduce((total, review) => total + review.rating, 0) / (list.length || 1), soldOut = product.stock <= 0;
  const content = `<div class="product-detail-layout">
      <div class="detail-gallery">
        <div class="detail-main-wrap"><img id="detail-main-image" class="detail-image" src="${safe(images[0])}" alt="${safe(product.name)}"></div>
        ${images.length > 1 ? `<div class="detail-thumbnails">${images.map((src, index) => `<button class="detail-thumb ${index ? '' : 'selected'}" data-image-index="${index}" aria-label="Ver imagen ${index + 1}"><img src="${safe(src)}" alt=""></button>`).join('')}</div>` : ''}
      </div>
      <div class="detail-copy">
        <h2 id="modal-title">${safe(product.name)}</h2>
        <p class="review-summary">${'★'.repeat(Math.round(list.length ? average : 0))} <span>${list.length ? `${list.length} ${list.length === 1 ? 'reseña' : 'reseñas'}` : 'Aún sin reseñas'}</span></p>
        <p class="detail-price">${money(product.price)}</p>
        <p class="detail-description">${safe(product.description || 'Una pieza seleccionada de URBANA.')}</p>
        <p class="field-title" id="size-label">Talla</p>
        <div class="size-options" role="group" aria-labelledby="size-label">${sizes.map((size, index) => `<button class="size-option" data-size="${safe(size)}" aria-pressed="${!index}">${safe(size)}</button>`).join('')}</div>
        <button class="btn btn-light btn-wide" id="detail-add" ${soldOut ? 'disabled' : ''}>${soldOut ? 'Agotado' : 'Añadir al carrito'}</button>
        <dl class="detail-meta">
          <div><dt>Disponibilidad</dt><dd>${soldOut ? 'Agotado' : `${product.stock} ${product.stock === 1 ? 'unidad' : 'unidades'}`}</dd></div>
          <div><dt>Envíos</dt><dd>${safe(product.shipping || 'Envío nacional disponible.')}</dd></div>
          <div><dt>Pago</dt><dd>${safe(product.payment || 'Consulta las opciones de pago al finalizar.')}</dd></div>
        </dl>
      </div>
    </div>
    <section class="reviews-section">
      <h3>Reseñas</h3>
      <div class="reviews-list">${reviewsView(list)}</div>
      <form class="review-form" id="review-form">
        <label>Tu nombre<input name="name" required maxlength="40" value="${safe(currentUser?.name || '')}" placeholder="Nombre"></label>
        <label>Calificación<select name="rating"><option value="5">★★★★★</option><option value="4">★★★★☆</option><option value="3">★★★☆☆</option><option value="2">★★☆☆☆</option><option value="1">★☆☆☆☆</option></select></label>
        <label class="review-text-label">Reseña<textarea name="text" required maxlength="400" placeholder="¿Qué te pareció esta pieza?"></textarea></label>
        <button class="btn btn-glass" type="submit">Publicar reseña</button>
      </form>
    </section>`;
  // En "Share element" la foto de la tarjeta viaja hasta el detalle.
  const photo = mode === 'share' && card?.querySelector('.product-image');
  if (photo) photo.style.viewTransitionName = 'photo';
  const render = () => {
    if (photo) photo.style.viewTransitionName = '';
    openModal(content, 'detail');
    if (photo) $('#detail-main-image').style.viewTransitionName = 'photo';
    bindDetail(id, images);
  };
  if (photo) transition('share', render).then(() => $('#detail-main-image')?.style.removeProperty('view-transition-name'));
  else render();
}

function bindDetail(id, images) {
  $$('[data-image-index]').forEach(button => button.onclick = () => {
    $('#detail-main-image').src = images[Number(button.dataset.imageIndex)];
    $$('.detail-thumb').forEach(thumb => thumb.classList.toggle('selected', thumb === button));
  });
  $$('[data-size]').forEach(button => button.onclick = () => $$('[data-size]').forEach(option => option.setAttribute('aria-pressed', option === button)));
  $('#detail-add').onclick = event => busy(event.currentTarget, () => addCart(id, $('[data-size][aria-pressed=true]').dataset.size));
  $('#review-form').onsubmit = event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    busy(event.submitter, async () => {
      if (!currentUser) { askLogin('Inicia sesión para publicar una reseña.', () => openDetail(id)); return; }
      await send(`/api/products/${encodeURIComponent(id)}/reviews`, 'POST', data);
      await openDetail(id);
      toast('Gracias por compartir tu reseña');
    });
  };
}

function openSearch() {
  if (!$('#catalog').classList.contains('hidden')) { $('#catalog-search').focus(); return; }
  openModal(`<h2 id="modal-title">Buscar</h2>
    <form class="search-field glass" id="search-form">
      <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 5 5"/></svg>
      <input id="search-input" type="search" placeholder="Prendas, accesorios…" aria-label="Buscar piezas" aria-controls="search-results" autocomplete="off">
      <button class="btn btn-light">Ver en catálogo</button>
    </form>
    <p class="count" id="search-count" role="status"></p>
    <div id="search-results" class="search-results"></div>`, 'search');
  const input = $('#search-input'), results = $('#search-results');
  let previous = '';
  const draw = () => {
    const matches = findProducts(input.value), key = matches.map(product => product.id).join();
    $('#search-count').textContent = input.value.trim() ? `${pieces(matches.length)} para “${input.value.trim()}”` : 'Todas las piezas';
    results.classList.toggle('settled', key === previous);
    previous = key;
    results.innerHTML = matches.slice(0, 7).map((product, index) => `<button class="search-result" style="--i:${index}" data-search-product="${safe(product.id)}"><img src="${safe(product.image)}" alt=""><span><strong>${highlight(product.name, input.value)}</strong><small>${highlight(product.category, input.value)}, ${availability(product.stock)[1].toLowerCase()}</small></span><span>${money(product.price)}</span></button>`).join('') || '<p class="empty-state">No encontramos piezas con ese nombre. Prueba con otra palabra.</p>';
    $$('[data-search-product]').forEach(button => button.onclick = () => openDetail(button.dataset.searchProduct));
  };
  input.oninput = draw;
  // Las flechas recorren los resultados sin soltar el teclado.
  $('#modal-content').onkeydown = event => {
    if (!modalIs('search') || !['ArrowDown', 'ArrowUp'].includes(event.key)) return;
    event.preventDefault();
    const stops = [input, ...$$('.search-result')], next = stops.indexOf(document.activeElement) + (event.key === 'ArrowDown' ? 1 : -1);
    stops[(next + stops.length) % stops.length].focus();
  };
  $('#search-form').onsubmit = event => { event.preventDefault(); category = 'Todo'; setQuery(input.value); closeModal(); showCatalog(event.submitter); };
  draw();
  input.focus();
}
