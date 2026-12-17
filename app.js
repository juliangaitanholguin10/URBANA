const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];

const initialProducts = [
  { id:'p1',name:'Silueta de lana',category:'Prendas',price:329000,stock:10,image:'https://images.unsplash.com/photo-1591047139829-d91aecb6caea?auto=format&fit=crop&w=900&q=85',badge:'ESENCIAL',sizes:['S','M','L','XL'],description:'Silueta contemporánea, seleccionada para acompañarte todos los días.',shipping:'Envío nacional. Tiempo estimado de 2 a 5 días hábiles.',payment:'Tarjeta débito y crédito, PSE y transferencia.',gallery:[] },
  { id:'p2',name:'Camisa estructura',category:'Prendas',price:189000,stock:10,image:'https://images.unsplash.com/photo-1596755094514-f87e34085b2c?auto=format&fit=crop&w=900&q=85',badge:'NUEVO',sizes:['S','M','L','XL'],description:'Una esencial de corte limpio y textura suave.',shipping:'Envío nacional. Tiempo estimado de 2 a 5 días hábiles.',payment:'Tarjeta débito y crédito, PSE y transferencia.',gallery:[] },
  { id:'p3',name:'Bolso forma',category:'Accesorios',price:245000,stock:10,image:'https://images.unsplash.com/photo-1584917865442-de89df76afd3?auto=format&fit=crop&w=900&q=85',badge:'EDICIÓN',sizes:['Única'],description:'Un accesorio versátil de líneas definidas.',shipping:'Envío nacional. Tiempo estimado de 2 a 5 días hábiles.',payment:'Tarjeta débito y crédito, PSE y transferencia.',gallery:[] },
  { id:'p4',name:'Abrigo esencial',category:'Prendas',price:459000,stock:10,image:'https://images.unsplash.com/photo-1539533018447-63fcce2678e3?auto=format&fit=crop&w=900&q=85',badge:'ESENCIAL',sizes:['S','M','L'],description:'Abrigo de silueta amplia, pensado para superponer.',shipping:'Envío nacional. Tiempo estimado de 2 a 5 días hábiles.',payment:'Tarjeta débito y crédito, PSE y transferencia.',gallery:[] }
];

function read(key,fallback){try{return JSON.parse(localStorage.getItem(key))??fallback}catch{return fallback}}
let products=read('urbana_products',initialProducts);
let cart=read('urbana_cart',[]);
let currentUser=null,databaseReady=false,mode='crossfade',category='Todo',query='';
const reviews={};
const money=value=>new Intl.NumberFormat('es-CO',{style:'currency',currency:'COP',maximumFractionDigits:0}).format(value);
const safe=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
function saveCart(){localStorage.setItem('urbana_cart',JSON.stringify(cart))}
async function api(path,options={}){
  const response=await fetch(path,{credentials:'same-origin',...options,headers:{'Content-Type':'application/json',...(options.headers||{})}});
  const data=await response.json();
  if(!response.ok)throw new Error(data.error||'No se pudo completar la operación.');
  return data;
}
function fileAsDataUrl(file){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(new Error(`No se pudo leer ${file.name}.`));reader.readAsDataURL(file)})}
async function uploadImage(file){const dataUrl=await fileAsDataUrl(file);const result=await api('/api/uploads',{method:'POST',body:JSON.stringify({dataUrl,name:file.name})});return result.url}
function toast(message){const node=$('#toast');node.textContent=message;node.classList.add('show');clearTimeout(toast.timer);toast.timer=setTimeout(()=>node.classList.remove('show'),2800)}
function transition(action){if(document.startViewTransition){document.documentElement.classList.toggle('view-transition-active',mode==='crossfade');const effect=document.startViewTransition(action);effect.finished.finally(()=>document.documentElement.classList.remove('view-transition-active'))}else action()}
async function connectDatabase(){
  try{
    const [session,storedProducts]=await Promise.all([api('/api/session'),api('/api/products')]);
    products=storedProducts;currentUser=session.user;databaseReady=true;renderProducts();
    if(!$('#organizer').classList.contains('hidden'))renderInventory();
  }catch{databaseReady=false;toast('Inicia el servidor para guardar el inventario en la base de datos.')}
}
function showCatalog(){transition(()=>{$('#home').classList.add('hidden');$('#organizer').classList.add('hidden');$('#catalog').classList.remove('hidden');renderProducts();window.scrollTo({top:0,behavior:'smooth'})})}
function showHome(){transition(()=>{$('#catalog').classList.add('hidden');$('#organizer').classList.add('hidden');$('#home').classList.remove('hidden');window.scrollTo({top:0,behavior:'smooth'})})}
function renderProducts(){
  const list=products.filter(product=>(category==='Todo'||product.category===category)&&(`${product.name} ${product.category}`).toLowerCase().includes(query.toLowerCase()));
  $('#result-count').textContent=`${String(list.length).padStart(2,'0')} PIEZAS`;
  $('#product-grid').innerHTML=list.map((product,index)=>`<article class="product-card" style="animation-delay:${index*60}ms"><div class="product-image-box ${mode==='magnification'?'is-magnified':''}" data-open="${safe(product.id)}"><img class="product-image" style="view-transition-name:photo-${safe(product.id)}" src="${safe(product.image)}" alt="${safe(product.name)}" loading="lazy"><span class="product-badge">${safe(product.badge||product.category.toUpperCase())}</span><button class="add-cart" data-cart="${safe(product.id)}" aria-label="Añadir ${safe(product.name)} al carrito">+</button></div><div class="product-info" data-open="${safe(product.id)}"><div><p class="product-name">${safe(product.name)}</p><span class="product-category">${safe(product.category)}</span></div><span class="product-price">${money(product.price)}</span></div></article>`).join('');
  $$('[data-cart]').forEach(button=>button.onclick=event=>{event.stopPropagation();addCart(button.dataset.cart)});
  $$('[data-open]').forEach(element=>element.onclick=event=>{if(!event.target.closest('[data-cart]'))openDetail(element.dataset.open)});
}
function updateCartBadge(){saveCart();$('#cart-count').textContent=cart.reduce((total,item)=>total+item.qty,0)}
function addCart(id,size='Única'){const product=products.find(entry=>entry.id===id);if(product&&Number(product.stock)===0){toast('Esta pieza está agotada');return}const item=cart.find(entry=>entry.id===id&&entry.size===size);if(product&&item&&item.qty>=Number(product.stock)){toast('No hay más unidades disponibles');return}item?item.qty++:cart.push({id,size,qty:1});updateCartBadge();toast('Añadido al carrito')}
function openModal(content){$('#modal-content').innerHTML=content;$('#modal-backdrop').classList.remove('hidden')}
function closeModal(){$('#modal-backdrop').classList.add('hidden')}

async function openDetail(id){
  const product=products.find(item=>item.id===id);if(!product)return;
  if(databaseReady){try{reviews[id]=await api(`/api/products/${encodeURIComponent(id)}/reviews`)}catch{reviews[id]=[]}}
  const images=[product.image,...(product.gallery||[])].filter(Boolean),list=reviews[id]||[];
  const content=`<p class="eyebrow">${safe(product.category.toUpperCase())} · URBANA</p><div class="product-detail-layout"><div class="detail-gallery"><div class="detail-main-wrap is-magnified"><img id="detail-main-image" class="detail-image" style="view-transition-name:photo-${safe(product.id)}" src="${safe(images[0])}" alt="${safe(product.name)}"></div><div class="detail-thumbnails">${images.map((src,index)=>`<button class="detail-thumb ${index===0?'selected':''}" data-image-index="${index}" aria-label="Ver imagen ${index+1}"><img src="${safe(src)}" alt=""></button>`).join('')}</div></div><div class="detail-copy"><h2 id="modal-title">${safe(product.name)}<span class="muted">.</span></h2><p class="review-summary">${'★'.repeat(Math.round(list.reduce((total,review)=>total+review.rating,0)/(list.length||1))||0)} <span>${list.length?`${list.length} reseñas`:'Aún sin reseñas'}</span></p><p class="detail-price">${money(product.price)}</p><p class="detail-description">${safe(product.description||'Una pieza seleccionada de URBANA.')}</p><label class="size-label">TALLA</label><div class="size-options">${(product.sizes?.length?product.sizes:['Única']).map((size,index)=>`<button class="size-option ${index===0?'selected':''}" data-size="${safe(size)}">${safe(size)}</button>`).join('')}</div><div class="detail-meta"><p><strong>Disponibilidad</strong><span>${Number(product.stock)>0?`${Number(product.stock)} unidades`:'Agotado'}</span></p><p><strong>Envíos</strong><span>${safe(product.shipping||'Envío nacional disponible.')}</span></p><p><strong>Pago seguro</strong><span>${safe(product.payment||'Consulta las opciones de pago al finalizar.')}</span></p></div><button class="btn btn-light detail-add" id="detail-add" ${Number(product.stock)===0?'disabled':''}>${Number(product.stock)>0?'Añadir al carrito':'Agotado'} <span>↗</span></button></div></div><section class="reviews-section"><div class="reviews-heading"><h3>Reseñas</h3><span>${list.length} opiniones</span></div><div class="reviews-list">${list.length?list.map(review=>`<article class="review-item"><div><strong>${safe(review.name)}</strong><span>${'★'.repeat(review.rating)}${'☆'.repeat(5-review.rating)}</span></div><p>${safe(review.text)}</p></article>`).join(''):'<p class="empty-state">Sé la primera persona en compartir su opinión.</p>'}</div><form class="review-form" id="review-form"><label>Tu nombre<input name="name" required maxlength="40" value="${safe(currentUser?.name||'')}" placeholder="Nombre"></label><label>Calificación<select name="rating"><option value="5">★★★★★</option><option value="4">★★★★☆</option><option value="3">★★★☆☆</option><option value="2">★★☆☆☆</option><option value="1">★☆☆☆☆</option></select></label><label class="review-text-label">Reseña<textarea name="text" required maxlength="400" placeholder="¿Qué te pareció esta pieza?"></textarea></label><button class="btn btn-glass" type="submit">Publicar reseña ↗</button></form></section>`;
  const render=()=>openModal(content);
  if(mode==='share'&&document.startViewTransition)document.startViewTransition(render);else render();
  $$('[data-image-index]').forEach(button=>button.onclick=()=>{$('#detail-main-image').src=images[Number(button.dataset.imageIndex)];$$('.detail-thumb').forEach(thumb=>thumb.classList.toggle('selected',thumb===button))});
  $$('[data-size]').forEach(button=>button.onclick=()=>$$('.size-option').forEach(option=>option.classList.toggle('selected',option===button)));
  $('#detail-add').onclick=()=>{addCart(id,$('.size-option.selected')?.dataset.size||'Única');closeModal()};
  $('#review-form').onsubmit=async event=>{
    event.preventDefault();const data=Object.fromEntries(new FormData(event.currentTarget));
    if(!databaseReady){toast('Inicia sesión con el servidor para publicar una reseña.');return}
    try{reviews[id]=await api(`/api/products/${encodeURIComponent(id)}/reviews`,{method:'POST',body:JSON.stringify(data)});await openDetail(id);toast('Gracias por compartir tu reseña')}
    catch(error){toast(error.message)}
  };
}

function authModal(kind='login'){
  const register=kind==='register';
  openModal(`<p class="eyebrow">URBANA · CUENTA</p><h2 id="modal-title">${register?'Crear cuenta':'Bienvenido'}<span class="muted">.</span></h2><p class="modal-sub">${register?'Una experiencia más personal.':'Accede a tu espacio.'}</p>${!register?'<div class="demo-note">La cuenta inicial del dueño se configura en el servidor.</div>':''}<form class="auth-form" id="auth-form">${register?'<label>Nombre<input name="name" required autocomplete="name" placeholder="Tu nombre"></label>':''}<label>Correo electrónico<input name="email" type="email" required autocomplete="email" placeholder="nombre@correo.com"></label><label>Contraseña<input name="password" type="password" required minlength="8" autocomplete="${register?'new-password':'current-password'}" placeholder="Mínimo 8 caracteres"></label><button class="btn btn-light" type="submit">${register?'Crear cuenta':'Iniciar sesión'} <span>↗</span></button></form><button class="auth-switch" id="auth-switch">${register?'¿Ya tienes cuenta?':'¿Primera vez en URBANA?'} <span>${register?'Inicia sesión':'Crear cuenta'}</span></button>`);
  $('#auth-switch').onclick=()=>authModal(register?'login':'register');
  $('#auth-form').onsubmit=async event=>{
    event.preventDefault();const data=Object.fromEntries(new FormData(event.currentTarget));
    try{const result=await api(`/api/auth/${register?'register':'login'}`,{method:'POST',body:JSON.stringify(data)});currentUser=result.user;closeModal();if(currentUser.role==='organizer')showOrganizer();else{toast(register?'Cuenta creada. Bienvenido a URBANA':`Hola, ${currentUser.name}`);showCatalog()}}
    catch(error){toast(databaseReady?error.message:'Inicia el servidor para acceder a las cuentas.');}
  };
}
function showOrganizer(){if(currentUser?.role!=='organizer'){authModal('login');return}transition(()=>{$('#home').classList.add('hidden');$('#catalog').classList.add('hidden');$('#organizer').classList.remove('hidden');renderInventory();$('#owner-form').elements.email.value=currentUser.email;window.scrollTo({top:0,behavior:'smooth'})})}
function renderInventory(){
  $('#dash-total').textContent=String(products.length).padStart(2,'0');$('#inventory-count').textContent=`${String(products.length).padStart(2,'0')} PIEZAS`;
  $('#inventory-list').innerHTML=products.length?products.map(product=>`<div class="inventory-row"><img src="${safe(product.image)}" alt=""><span>${safe(product.name)}<small>${safe(product.category)}</small></span><span class="inv-price">${money(product.price)}</span><div class="stock-control"><label for="stock-${safe(product.id)}">Unidades</label><input id="stock-${safe(product.id)}" type="number" min="0" value="${Number(product.stock)||0}" data-stock-input="${safe(product.id)}"><button class="delete-product" data-stock-save="${safe(product.id)}">Guardar</button></div><button class="delete-product" data-delete="${safe(product.id)}">Eliminar</button></div>`).join(''):'<div class="empty-inventory">Aún no hay piezas en el catálogo.</div>';
  $$('[data-delete]').forEach(button=>button.onclick=async()=>{try{if(databaseReady)await api(`/api/products/${encodeURIComponent(button.dataset.delete)}`,{method:'DELETE'});products=products.filter(product=>product.id!==button.dataset.delete);renderInventory();toast('Pieza eliminada')}catch(error){toast(error.message)}});
  $$('[data-stock-save]').forEach(button=>button.onclick=async()=>{const input=$(`[data-stock-input="${button.dataset.stockSave}"]`),stock=Number(input.value);try{if(!Number.isSafeInteger(stock)||stock<0)throw new Error('Ingresa una cantidad válida.');const product=products.find(item=>item.id===button.dataset.stockSave);if(databaseReady)await api(`/api/products/${encodeURIComponent(product.id)}`,{method:'PATCH',body:JSON.stringify({stock})});product.stock=stock;renderInventory();toast('Inventario actualizado')}catch(error){toast(error.message)}});
}
function openSearch(){
  openModal(`<p class="eyebrow">ENCUENTRA TU PIEZA</p><h2 id="modal-title">Buscar<span class="muted">.</span></h2><form class="search-box" id="search-form"><input id="search-input" name="q" placeholder="Prendas, accesorios…" value="${safe(query)}" autocomplete="off"><button class="btn btn-light">Ver catálogo ↗</button></form><div id="search-results" class="search-results"></div>`);
  const input=$('#search-input'),results=$('#search-results');
  const draw=()=>{query=input.value.trim();const matches=products.filter(product=>`${product.name} ${product.category}`.toLowerCase().includes(query.toLowerCase())).slice(0,7);results.innerHTML=matches.length?matches.map(product=>`<button class="search-result" data-search-product="${safe(product.id)}"><img src="${safe(product.image)}" alt=""><span>${safe(product.name)}<small>${safe(product.category)}</small></span><strong>${money(product.price)}</strong></button>`).join(''):'<p class="empty-state">No encontramos prendas con ese nombre.</p>';$$('[data-search-product]').forEach(button=>button.onclick=()=>openDetail(button.dataset.searchProduct))};
  input.oninput=draw;$('#search-form').onsubmit=event=>{event.preventDefault();draw();closeModal();showCatalog()};draw();input.focus();
}
function openCart(){
  const lines=cart.map((item,index)=>{const product=products.find(entry=>entry.id===item.id);return product?`<article class="cart-line"><img class="cart-product-image" src="${safe(product.image)}" alt="${safe(product.name)}"><div class="cart-product-copy"><strong>${safe(product.name)}</strong><small>Talla ${safe(item.size||'Única')} · ${money(product.price)}</small><div class="cart-qty-controls"><button data-qty="-1" data-index="${index}" aria-label="Quitar una unidad">−</button><span>${item.qty}</span><button data-qty="1" data-index="${index}" aria-label="Añadir una unidad">+</button></div></div><div class="cart-line-end"><strong>${money(product.price*item.qty)}</strong><button class="cart-remove" data-remove-index="${index}" aria-label="Eliminar del carrito">×</button></div></article>`:''}).join('');
  const total=cart.reduce((sum,item)=>sum+(products.find(product=>product.id===item.id)?.price||0)*item.qty,0);
  openModal(`<p class="eyebrow">TU SELECCIÓN</p><h2 id="modal-title">Carrito<span class="muted">.</span></h2>${lines||'<p class="empty-state">Todavía no has agregado piezas.</p>'}${lines?`<div class="cart-total"><span>Total</span><strong>${money(total)}</strong></div><button class="btn btn-light" id="checkout" style="width:100%">Continuar <span>↗</span></button>`:''}`);
  $$('[data-remove-index]').forEach(button=>button.onclick=()=>{cart.splice(Number(button.dataset.removeIndex),1);updateCartBadge();openCart()});
  $$('[data-qty]').forEach(button=>button.onclick=()=>{const index=Number(button.dataset.index),item=cart[index],product=products.find(entry=>entry.id===item?.id);if(!item||!product)return;const next=item.qty+Number(button.dataset.qty);if(next<=0)cart.splice(index,1);else if(next>Number(product.stock)){toast('No hay más unidades disponibles');return}else item.qty=next;updateCartBadge();openCart()});
  $('#checkout')?.addEventListener('click',()=>{closeModal();toast('Próximamente: finaliza tu compra')});
}

$$('.wordmark').forEach(link=>link.onclick=event=>{event.preventDefault();showHome()});
$('#browse-btn').onclick=showCatalog;$('#login-btn').onclick=()=>authModal('login');$('#register-btn').onclick=()=>authModal('register');
$('#profile-toggle').onclick=()=>{
  if(!currentUser){authModal('login');return}
  if(currentUser.role==='organizer'){showOrganizer();return}
  openModal(`<p class="eyebrow">TU ESPACIO URBANA</p><h2 id="modal-title">Hola, ${safe(currentUser.name.split(' ')[0])}<span class="muted">.</span></h2><p class="modal-sub">${safe(currentUser.email)}</p><button class="btn btn-glass" id="profile-logout">Cerrar sesión ↗</button>`);
  $('#profile-logout').onclick=async()=>{try{await api('/api/auth/logout',{method:'POST'})}catch{}currentUser=null;closeModal();showHome()};
};
$('#cart-toggle').onclick=openCart;$('#search-toggle').onclick=openSearch;$('#modal-close').onclick=closeModal;
$('#modal-backdrop').onclick=event=>{if(event.target.id==='modal-backdrop')closeModal()};document.addEventListener('keydown',event=>{if(event.key==='Escape')closeModal()});
$('#filter-btn').onclick=()=>{const categories=['Todo',...new Set(products.map(product=>product.category))];category=categories[(categories.indexOf(category)+1)%categories.length];$('#filter-btn').innerHTML=`${safe(category)} <span>⌄</span>`;renderProducts()};
$('#transition-mode').onchange=event=>{mode=event.target.value;renderProducts();toast({crossfade:'Transición Crossfade activa',share:'Transición Share element activa',magnification:'Transición Magnification activa'}[mode])};
$('#product-form').onsubmit=async event=>{
  event.preventDefault();const form=event.currentTarget,data=Object.fromEntries(new FormData(form)),primaryFile=form.elements.imageFile.files[0],galleryFiles=[...form.elements.galleryFiles.files];
  if(!databaseReady){toast('Inicia el servidor para publicar prendas e imágenes.');return}
  if(!data.image&&!primaryFile){toast('Agrega una URL o selecciona una imagen principal.');return}
  if(galleryFiles.length>5){toast('Puedes subir hasta cinco imágenes adicionales.');return}
  const files=[primaryFile,...galleryFiles].filter(Boolean);
  if(files.some(file=>!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>3*1024*1024)){toast('Usa imágenes JPG, PNG o WebP de máximo 3 MB.');return}
  try{
    const image=primaryFile?await uploadImage(primaryFile):data.image.trim();
    const uploadedGallery=await Promise.all(galleryFiles.map(uploadImage));
    const product={name:data.name,price:Number(data.price),stock:Number(data.stock),category:data.category,image,gallery:[...data.gallery.split(',').map(item=>item.trim()).filter(Boolean),...uploadedGallery],sizes:data.sizes.split(',').map(item=>item.trim()).filter(Boolean),description:data.description||'Una pieza seleccionada de URBANA.',shipping:data.shipping||'Envío nacional. Tiempo estimado de 2 a 5 días hábiles.',payment:data.payment||'Tarjeta débito y crédito, PSE y transferencia.',badge:'NUEVO'};
    const saved=await api('/api/products',{method:'POST',body:JSON.stringify(product)});products.unshift(saved);form.reset();$('#upload-preview').innerHTML='';renderInventory();renderProducts();toast('Pieza guardada en el inventario')}
  catch(error){toast(error.message)}
};
const updateUploadPreview=async()=>{const form=$('#product-form'),files=[form.elements.imageFile.files[0],...form.elements.galleryFiles.files].filter(Boolean);$('#upload-preview').innerHTML=files.map((file,index)=>`<div class="upload-preview-item"><img data-preview-index="${index}" alt="Vista previa"><span>${index===0?'Principal':`Vista ${index}`} · ${safe(file.name)}</span></div>`).join('');for(let index=0;index<files.length;index++)$(`[data-preview-index="${index}"]`).src=await fileAsDataUrl(files[index])};
$('#product-form').elements.imageFile.onchange=updateUploadPreview;$('#product-form').elements.galleryFiles.onchange=updateUploadPreview;
$('#owner-form').onsubmit=async event=>{
  event.preventDefault();const data=Object.fromEntries(new FormData(event.currentTarget));
  try{if(!databaseReady)throw new Error('Inicia el servidor antes de cambiar la cuenta.');const result=await api('/api/owner/profile',{method:'PATCH',body:JSON.stringify(data)});currentUser=result.user;event.currentTarget.elements.currentPassword.value='';event.currentTarget.elements.password.value='';toast('Datos de la cuenta actualizados')}
  catch(error){toast(error.message)}
};
$('#logout-btn').onclick=async()=>{try{await api('/api/auth/logout',{method:'POST'})}catch{}currentUser=null;showHome();toast('Sesión cerrada')};
document.addEventListener('pointermove',event=>{$('.starfield').classList.add('active');$('.starfield').style.setProperty('--mx',`${event.clientX}px`);$('.starfield').style.setProperty('--my',`${event.clientY}px`)});
updateCartBadge();connectDatabase();

