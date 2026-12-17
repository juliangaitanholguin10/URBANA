import { createServer } from 'node:http';
import { readFileSync, existsSync, statSync, mkdirSync, writeFileSync } from 'node:fs';
import { resolve, extname, sep } from 'node:path';
import { randomBytes, createHash, pbkdf2Sync, timingSafeEqual, randomUUID } from 'node:crypto';
import { DatabaseSync } from 'node:sqlite';

const root = process.cwd();
const uploadRoot = resolve(root,'uploads');
mkdirSync(uploadRoot,{recursive:true});
const db = new DatabaseSync(resolve(root, 'urbana.sqlite'));
db.exec(`PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  salt TEXT NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'customer'
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS products (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL, price INTEGER NOT NULL,
  image TEXT NOT NULL, gallery TEXT NOT NULL DEFAULT '[]', sizes TEXT NOT NULL DEFAULT '[]', stock INTEGER NOT NULL DEFAULT 0,
  description TEXT NOT NULL DEFAULT '', shipping TEXT NOT NULL DEFAULT '',
  payment TEXT NOT NULL DEFAULT '', badge TEXT NOT NULL DEFAULT 'NUEVO',
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS reviews (
  id TEXT PRIMARY KEY, product_id TEXT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, name TEXT NOT NULL,
  rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5), text TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(product_id,user_id)
);`);

const hashPassword = (password, salt = randomBytes(16).toString('hex')) => ({
  salt,
  hash: pbkdf2Sync(password, salt, 260000, 32, 'sha256').toString('hex')
});
const publicUser = user => ({ id: user.id, name: user.name, email: user.email, role: user.role });
const seedOwner = db.prepare('SELECT id FROM users WHERE role = ?').get('organizer');
if (!seedOwner) {
  const email = process.env.URBANA_OWNER_EMAIL || 'organizador@urbana.co';
  const password = process.env.URBANA_OWNER_PASSWORD || randomBytes(18).toString('base64url');
  const name = process.env.URBANA_OWNER_NAME || 'Dueño URBANA';
  const { salt, hash } = hashPassword(password);
  db.prepare('INSERT INTO users (id,name,email,salt,password_hash,role) VALUES (?,?,?,?,?,?)')
    .run(randomUUID(), name, email, salt, hash, 'organizer');
  if (!process.env.URBANA_OWNER_EMAIL) console.log(`Correo inicial del dueño: ${email}`);
  if (!process.env.URBANA_OWNER_PASSWORD) console.log(`Contraseña inicial del dueño (guárdala ahora): ${password}`);
}

const initialProducts = [
  { id:'p1', name:'Silueta de lana', category:'Prendas', price:329000, image:'https://images.unsplash.com/photo-1591047139829-d91aecb6caea?auto=format&fit=crop&w=900&q=85', badge:'ESENCIAL' },
  { id:'p2', name:'Camisa estructura', category:'Prendas', price:189000, image:'https://images.unsplash.com/photo-1596755094514-f87e34085b2c?auto=format&fit=crop&w=900&q=85', badge:'NUEVO' },
  { id:'p3', name:'Bolso forma', category:'Accesorios', price:245000, image:'https://images.unsplash.com/photo-1584917865442-de89df76afd3?auto=format&fit=crop&w=900&q=85', badge:'EDICIÓN' },
  { id:'p4', name:'Abrigo esencial', category:'Prendas', price:459000, image:'https://images.unsplash.com/photo-1539533018447-63fcce2678e3?auto=format&fit=crop&w=900&q=85', badge:'ESENCIAL' }
];
if (db.prepare('SELECT COUNT(*) AS count FROM products').get().count === 0) {
  const insert = db.prepare(`INSERT INTO products (id,name,category,price,image,gallery,sizes,stock,description,shipping,payment,badge)
    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)`);
  for (const p of initialProducts) insert.run(p.id,p.name,p.category,p.price,p.image,'[]',JSON.stringify(['S','M','L','XL']),10,
    'Silueta contemporánea, seleccionada para acompañarte todos los días.',
    'Envío nacional. Tiempo estimado de 2 a 5 días hábiles.',
    'Tarjeta débito y crédito, PSE y transferencia.',p.badge);
}

const statements = {
  userByEmail: db.prepare('SELECT * FROM users WHERE email = ?'),
  userById: db.prepare('SELECT * FROM users WHERE id = ?'),
  products: db.prepare('SELECT * FROM products ORDER BY created_at DESC, rowid DESC'),
  product: db.prepare('SELECT * FROM products WHERE id = ?'),
  reviews: db.prepare('SELECT r.id,r.name,r.rating,r.text,r.created_at AS date FROM reviews r WHERE r.product_id = ? ORDER BY r.created_at DESC'),
  insertProduct: db.prepare(`INSERT INTO products (id,name,category,price,image,gallery,sizes,stock,description,shipping,payment,badge)
    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)`)
};
function productRow(row) {
  return { ...row, gallery: JSON.parse(row.gallery), sizes: JSON.parse(row.sizes) };
}
function send(res, status, data, headers = {}) {
  res.writeHead(status, { 'Content-Type':'application/json; charset=utf-8', 'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff', ...headers });
  res.end(JSON.stringify(data));
}
function cookie(req, key) {
  const raw = req.headers.cookie || '';
  return raw.split(';').map(x => x.trim()).find(x => x.startsWith(`${key}=`))?.slice(key.length + 1);
}
function sessionUser(req) {
  const token = cookie(req, 'urbana_session');
  if (!token) return null;
  const session = db.prepare('SELECT user_id,expires_at FROM sessions WHERE token_hash = ?').get(createHash('sha256').update(token).digest('hex'));
  if (!session || session.expires_at < Date.now()) return null;
  const user = statements.userById.get(session.user_id);
  return user ? publicUser(user) : null;
}
async function body(req,maxBytes=1_000_000) {
  let raw = '';
  for await (const chunk of req) {
    raw += chunk;
    if (Buffer.byteLength(raw) > maxBytes) throw new Error('La solicitud supera el límite permitido.');
  }
  return raw ? JSON.parse(raw) : {};
}
function login(res, user) {
  const token = randomBytes(32).toString('base64url');
  db.prepare('INSERT INTO sessions (token_hash,user_id,expires_at) VALUES (?,?,?)')
    .run(createHash('sha256').update(token).digest('hex'),user.id,Date.now()+7*24*60*60*1000);
  const secure=process.env.NODE_ENV==='production'?'; Secure':'';
  return send(res,200,{user:publicUser(user)},{'Set-Cookie':`urbana_session=${token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=604800${secure}`});
}
const equalHex = (a,b) => { const aa=Buffer.from(a,'hex'),bb=Buffer.from(b,'hex');return aa.length===bb.length&&timingSafeEqual(aa,bb); };
function ownerOnly(user,res) { if (!user || user.role !== 'organizer') { send(res,403,{error:'Solo el dueño puede gestionar el inventario.'}); return false; } return true; }
const text = (value,max=500) => String(value??'').trim().slice(0,max);
const mime = {'.html':'text/html; charset=utf-8','.css':'text/css; charset=utf-8','.js':'text/javascript; charset=utf-8','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp','.svg':'image/svg+xml','.ico':'image/x-icon'};

const server = createServer(async (req,res) => {
  try {
    const url = new URL(req.url,'http://localhost');
    const user = sessionUser(req);
    if (req.method === 'GET' && url.pathname === '/api/session') return send(res,200,{user});
    if (req.method === 'POST' && url.pathname === '/api/auth/register') {
      const d=await body(req),name=text(d.name,80),email=text(d.email,254).toLowerCase(),password=String(d.password||'');
      if (!name || !/^\S+@\S+\.\S+$/.test(email) || password.length<8) return send(res,400,{error:'Ingresa un nombre, correo válido y contraseña de al menos 8 caracteres.'});
      if (statements.userByEmail.get(email)) return send(res,409,{error:'Ese correo ya está registrado.'});
      const {salt,hash}=hashPassword(password),id=randomUUID();
      db.prepare('INSERT INTO users (id,name,email,salt,password_hash,role) VALUES (?,?,?,?,?,?)').run(id,name,email,salt,hash,'customer');
      return login(res,statements.userById.get(id));
    }
    if (req.method === 'POST' && url.pathname === '/api/auth/login') {
      const d=await body(req),account=statements.userByEmail.get(text(d.email,254).toLowerCase());
      if (!account || !equalHex(hashPassword(String(d.password||''),account.salt).hash,account.password_hash)) return send(res,401,{error:'Correo o contraseña incorrectos.'});
      return login(res,account);
    }
    if (req.method === 'POST' && url.pathname === '/api/auth/logout') {
      const token=cookie(req,'urbana_session');if(token)db.prepare('DELETE FROM sessions WHERE token_hash=?').run(createHash('sha256').update(token).digest('hex'));
      return send(res,200,{ok:true},{'Set-Cookie':'urbana_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0'});
    }
    if(req.method==='POST'&&url.pathname==='/api/uploads'){
      if(!ownerOnly(user,res))return;
      const d=await body(req,4_500_000),match=String(d.dataUrl||'').match(/^data:image\/(jpeg|png|webp);base64,([A-Za-z0-9+/=]+)$/);
      if(!match)return send(res,400,{error:'Elige una imagen JPG, PNG o WebP válida.'});
      const bytes=Buffer.from(match[2],'base64');if(!bytes.length||bytes.length>3*1024*1024)return send(res,413,{error:'Cada imagen debe pesar menos de 3 MB.'});
      const extension={jpeg:'jpg',png:'png',webp:'webp'}[match[1]],filename=`${randomUUID()}.${extension}`;
      writeFileSync(resolve(uploadRoot,filename),bytes,{flag:'wx'});
      return send(res,201,{url:`/uploads/${filename}`});
    }
    if (req.method === 'GET' && url.pathname === '/api/products') return send(res,200,statements.products.all().map(productRow));
    const reviewsMatch=url.pathname.match(/^\/api\/products\/([^/]+)\/reviews$/);
    if (reviewsMatch && req.method === 'GET') return send(res,200,statements.reviews.all(decodeURIComponent(reviewsMatch[1])));
    if (reviewsMatch && req.method === 'POST') {
      if (!user) return send(res,401,{error:'Inicia sesión para publicar una reseña.'});
      const productId=decodeURIComponent(reviewsMatch[1]);if(!statements.product.get(productId))return send(res,404,{error:'No encontramos esta pieza.'});
      const d=await body(req),rating=Number(d.rating),review=text(d.text,400);
      if(!review||!Number.isInteger(rating)||rating<1||rating>5)return send(res,400,{error:'Completa la reseña y selecciona una calificación.'});
      db.prepare(`INSERT INTO reviews (id,product_id,user_id,name,rating,text) VALUES (?,?,?,?,?,?)
        ON CONFLICT(product_id,user_id) DO UPDATE SET name=excluded.name,rating=excluded.rating,text=excluded.text,created_at=CURRENT_TIMESTAMP`)
        .run(randomUUID(),productId,user.id,text(d.name||user.name,80),rating,review);
      return send(res,201,statements.reviews.all(productId));
    }
    if (req.method === 'POST' && url.pathname === '/api/products') {
      if(!ownerOnly(user,res))return;
      const d=await body(req),name=text(d.name,80),image=text(d.image,2000),price=Number(d.price);
      const imageUrl=value=>{if(/^\/uploads\/[a-f0-9-]+\.(jpg|png|webp)$/i.test(value))return true;try{return ['http:','https:'].includes(new URL(value).protocol)}catch{return false}};
      const stock=Number(d.stock);
      if(!name||!imageUrl(image)||!Number.isSafeInteger(price)||price<1||!Number.isSafeInteger(stock)||stock<0)return send(res,400,{error:'Revisa el nombre, la imagen, el precio y las unidades disponibles.'});
      const id=randomUUID(),gallery=Array.isArray(d.gallery)?d.gallery.map(x=>text(x,2000)).filter(imageUrl).slice(0,12):[],sizes=Array.isArray(d.sizes)?d.sizes.map(x=>text(x,12)).filter(Boolean).slice(0,12):[];
      statements.insertProduct.run(id,name,text(d.category,40)||'Prendas',price,image,JSON.stringify(gallery),JSON.stringify(sizes),stock,text(d.description,1000),text(d.shipping,400),text(d.payment,400),text(d.badge,30)||'NUEVO');
      return send(res,201,productRow(statements.product.get(id)));
    }
    const productMatch=url.pathname.match(/^\/api\/products\/([^/]+)$/);
    if(productMatch&&req.method==='DELETE'){
      if(!ownerOnly(user,res))return;
      db.prepare('DELETE FROM products WHERE id=?').run(decodeURIComponent(productMatch[1]));return send(res,200,{ok:true});
    }
    if(productMatch&&req.method==='PATCH'){
      if(!ownerOnly(user,res))return;
      const d=await body(req),stock=Number(d.stock),id=decodeURIComponent(productMatch[1]);
      if(!Number.isSafeInteger(stock)||stock<0)return send(res,400,{error:'Las unidades deben ser un número igual o mayor que cero.'});
      db.prepare('UPDATE products SET stock=? WHERE id=?').run(stock,id);
      const updated=statements.product.get(id);return updated?send(res,200,productRow(updated)):send(res,404,{error:'No encontramos esta pieza.'});
    }
    if(req.method==='PATCH'&&url.pathname==='/api/owner/profile'){
      if(!ownerOnly(user,res))return;
      const d=await body(req),account=statements.userById.get(user.id),email=text(d.email,254).toLowerCase(),currentPassword=String(d.currentPassword||''),newPassword=String(d.password||'');
      if(!/^\S+@\S+\.\S+$/.test(email))return send(res,400,{error:'Ingresa un correo válido.'});
      if(!equalHex(hashPassword(currentPassword,account.salt).hash,account.password_hash))return send(res,401,{error:'La contraseña actual no coincide.'});
      if(newPassword&&newPassword.length<8)return send(res,400,{error:'La nueva contraseña debe tener al menos 8 caracteres.'});
      try{if(newPassword){const {salt,hash}=hashPassword(newPassword);db.prepare('UPDATE users SET email=?,salt=?,password_hash=? WHERE id=?').run(email,salt,hash,user.id)}else db.prepare('UPDATE users SET email=? WHERE id=?').run(email,user.id)}catch(e){if(String(e).includes('UNIQUE'))return send(res,409,{error:'Ese correo ya está en uso.'});throw e}
      return send(res,200,{user:publicUser(statements.userById.get(user.id))});
    }
    if(url.pathname.startsWith('/api/'))return send(res,404,{error:'Ruta no encontrada.'});
    const requested=decodeURIComponent(url.pathname==='/'?'/index.html':url.pathname);
    const file=resolve(root,`.${requested}`);
    if(file!==root&&!file.startsWith(root+sep))return send(res,403,{error:'Acceso denegado.'});
    if(!existsSync(file)||!statSync(file).isFile())return send(res,404,{error:'No encontramos esta página.'});
    res.writeHead(200,{'Content-Type':mime[extname(file).toLowerCase()]||'application/octet-stream','X-Content-Type-Options':'nosniff'});res.end(readFileSync(file));
  } catch(error) {
    if(!res.headersSent)send(res,400,{error:error instanceof SyntaxError?'La solicitud no tiene un formato válido.':error.message||'No se pudo completar la solicitud.'});
  }
});
const port=Number(process.env.PORT||4173);
server.listen(port,'0.0.0.0',()=>console.log(`URBANA disponible en http://localhost:${port}`));

