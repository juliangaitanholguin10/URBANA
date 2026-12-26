// Panel del dueño: inventario, pedidos, publicación de piezas y cuenta.
function showOrganizer(origin) {
  if (currentUser?.role !== 'organizer') { authModal('login'); return; }
  loadOwnerOrders();
  return showSection('organizer', 'rise', () => { renderInventory(); $('#owner-form').elements.email.value = currentUser.email; }, origin);
}

async function loadOwnerOrders() {
  try {
    const list = await api('/api/owner/orders');
    $('#dash-paid').textContent = list.filter(order => order.status === 'PAGADO').length;
    $('#owner-orders').innerHTML = list.map(orderView).join('') || '<p class="empty-state">Los pedidos de tus clientes aparecerán aquí.</p>';
  } catch (error) { toast(error.message); }
}

function renderInventory() {
  $('#dash-total').textContent = products.length;
  $('#dash-units').textContent = products.reduce((total, product) => total + product.stock, 0);
  $('#inventory-count').textContent = pieces(products.length);
  $('#inventory-list').innerHTML = products.map(product => {
    const id = safe(product.id), [level, label] = availability(product.stock);
    return `<div class="inventory-row"><img src="${safe(product.image)}" alt=""><span class="inv-name">${safe(product.name)}<small>${safe(product.category)}, <span class="stock ${level}">${label.toLowerCase()}</span></small></span><span class="inv-price">${money(product.price)}</span>
      <form class="stock-control" data-stock="${id}"><label for="stock-${id}">Unidades</label><input id="stock-${id}" name="stock" type="number" min="0" required value="${product.stock}"><button class="btn btn-glass btn-small">Guardar</button></form>
      <button class="btn btn-glass btn-small" data-delete="${id}" aria-label="Eliminar ${safe(product.name)}">Eliminar</button></div>`;
  }).join('') || '<p class="empty-state">Aún no hay piezas en el catálogo.</p>';
  $$('[data-delete]').forEach(button => button.onclick = () => confirmDelete(button.dataset.delete));
  $$('[data-stock]').forEach(form => form.onsubmit = event => {
    event.preventDefault();
    busy(event.submitter, async () => {
      const updated = await send(`/api/products/${encodeURIComponent(form.dataset.stock)}`, 'PATCH', { stock: form.elements.stock.value });
      products = products.map(product => product.id === updated.id ? updated : product);
      renderInventory();
      toast('Inventario actualizado');
    });
  });
}

function confirmDelete(id) {
  const product = products.find(item => item.id === id);
  openModal(`<h2 id="modal-title">Eliminar pieza</h2><p class="modal-sub">${safe(product.name)} saldrá del catálogo junto con sus reseñas. Los pedidos ya hechos se conservan.</p>
    <div class="stack"><button class="btn btn-light btn-wide" id="delete-yes">Eliminar</button><button class="btn btn-glass btn-wide" id="delete-no">Cancelar</button></div>`);
  $('#delete-no').onclick = closeModal;
  $('#delete-yes').onclick = event => busy(event.currentTarget, async () => {
    await send(`/api/products/${encodeURIComponent(id)}`, 'DELETE');
    products = products.filter(item => item.id !== id);
    closeModal();
    renderInventory();
    toast('Pieza eliminada');
  });
}

const fileAsDataUrl = file => new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(reader.result);
  reader.onerror = () => reject(new Error(`No se pudo leer ${file.name}.`));
  reader.readAsDataURL(file);
});
const uploadImage = async file => (await send('/api/uploads', 'POST', { dataUrl: await fileAsDataUrl(file), name: file.name })).url;
const splitList = value => value.split(',').map(item => item.trim()).filter(Boolean);
const chosenFiles = form => ({ primary: form.elements.imageFile.files[0], gallery: [...form.elements.galleryFiles.files] });

async function publishProduct(form) {
  const data = Object.fromEntries(new FormData(form)), { primary, gallery } = chosenFiles(form);
  if (!data.image && !primary) throw new Error('Agrega una URL o selecciona una imagen principal.');
  if (gallery.length > 5) throw new Error('Puedes subir hasta cinco imágenes adicionales.');
  if ([primary, ...gallery].filter(Boolean).some(file => !['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 3 * 1024 * 1024)) throw new Error('Usa imágenes JPG, PNG o WebP de máximo 3 MB.');
  const image = primary ? await uploadImage(primary) : data.image.trim(), uploaded = await Promise.all(gallery.map(uploadImage));
  products.unshift(await send('/api/products', 'POST', {
    name: data.name, price: Number(data.price), stock: Number(data.stock), category: data.category, image,
    gallery: [...splitList(data.gallery), ...uploaded], sizes: splitList(data.sizes),
    description: data.description || 'Una pieza seleccionada de URBANA.',
    shipping: data.shipping || 'Envío nacional. Tiempo estimado de 2 a 5 días hábiles.',
    payment: data.payment || 'Tarjeta débito y crédito, PSE y transferencia.', badge: 'NUEVO',
  }));
  form.reset();
  $('#upload-preview').innerHTML = '';
  renderInventory();
  toast('Pieza guardada en el inventario');
}

async function updateUploadPreview() {
  const { primary, gallery } = chosenFiles($('#product-form')), files = [primary, ...gallery].filter(Boolean);
  const sources = await Promise.all(files.map(fileAsDataUrl));
  $('#upload-preview').innerHTML = files.map((file, index) => `<figure><img src="${sources[index]}" alt="Vista previa"><figcaption>${file === primary ? 'Principal' : 'Adicional'}: ${safe(file.name)}</figcaption></figure>`).join('');
}

async function saveOwnerAccount(form) {
  setUser((await send('/api/owner/profile', 'PATCH', Object.fromEntries(new FormData(form)))).user);
  form.elements.currentPassword.value = form.elements.password.value = '';
  toast('Datos de la cuenta actualizados');
}
