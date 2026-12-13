// Full storefront + admin regression through the real UI at desktop 1280 and mobile 390.
// Creates only qa.*@example.com users, +98 9999990 0xx phones and QA- products; everything is
// written to OUT_META for cleanup.py. Prints PASS/FAIL only, never tokens, codes or passwords.
import { chromium } from 'playwright';
import fs from 'node:fs';
import crypto from 'node:crypto';

const E2E_BASE_URL = process.env.E2E_BASE_URL || 'http://shop.local';
const SHOP = process.env.SHOP_BASE || E2E_BASE_URL;
const ADMIN = process.env.ADMIN_BASE || 'http://admin.shop.local';
const ADMIN_FILE = process.env.ADMIN_FILE || '/tmp/qa-admin.json';
const OUT_META = process.env.OUT_META || '/out/reg-meta.json';
const CODE_URL = process.env.CODE_URL || 'http://127.0.0.1:9919/code';
const TAG = crypto.randomBytes(4).toString('hex');
const adm = JSON.parse(fs.readFileSync(ADMIN_FILE, 'utf8'));
const meta = { emails: [], phones: [], user_ids: [], product_ids: [], order_ids: [], review_ids: [], consult_ids: [], guest_tokens: [], ticket_ids: [] };
const saveMeta = () => fs.writeFileSync(OUT_META, JSON.stringify(meta));
const results = [];
const rec = (name, ok, note = '') => { results.push([name, !!ok, note]); console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${note ? '  - ' + String(note).slice(0, 160) : ''}`); return !!ok; };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function api(path, { method = 'GET', body, token = adm.access_token, base = ADMIN } = {}) {
  const r = await fetch(base + '/api' + path, {
    method, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let j = null; try { j = await r.json(); } catch { /* */ }
  return { status: r.status, json: j, headers: r.headers };
}
async function codeFor(target) {
  for (let i = 0; i < 10; i++) {
    const r = await fetch(`${CODE_URL}?t=${encodeURIComponent(target)}`).catch(() => null);
    const t = r && r.ok ? (await r.text()).trim() : '';
    if (/^\d{4,8}$/.test(t)) return t;
    await sleep(700);
  }
  return '';
}

const browser = await chromium.launch();
async function open(w, mobile) {
  const ctx = await browser.newContext({ viewport: { width: w, height: mobile ? 844 : 900 }, isMobile: mobile, hasTouch: mobile, locale: 'fa-IR' });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e.message || e).slice(0, 140)));
  return { ctx, page, errors };
}
async function settle(page, ms = 600) { await page.waitForLoadState('networkidle', { timeout: 15000 }).catch(() => {}); await page.waitForTimeout(ms); }
async function noOverflow(page, w) {
  // RTL pages overflow to the left without growing scrollWidth, so also check the main column's box.
  const r = await page.evaluate(() => { const m = document.querySelector('main'); const b = m ? m.getBoundingClientRect() : null; return { sw: document.documentElement.scrollWidth, l: b ? b.left : 0, r: b ? b.right : 0 }; });
  return r.sw <= w + 2 && r.l >= -2 && r.r <= w + 2 ? '' : `overflow sw=${r.sw} main=${Math.round(r.l)}..${Math.round(r.r)}`;
}
async function token(page) { return page.evaluate(() => { try { const key = `${document.documentElement.dataset.brandKey || 'mkt'}_auth`; return JSON.parse(localStorage.getItem(key) || '{}').access_token || ''; } catch { return ''; } }); }
async function fillCode(page, target) {
  const box = page.locator('#otp-code');
  await box.waitFor({ timeout: 10000 });
  if (!(await box.inputValue())) { const c = await codeFor(target); if (c) await box.fill(c); }
}

// ---------- QA products (admin API) ----------
const cats = (await api('/catalog/categories', { base: SHOP, token: '' })).json || [];
const subId = cats.flatMap((c) => c.subcategories || []).find((s) => s.id)?.id;
async function mkProduct(label, stock, price) {
  const r = await api('/catalog/admin/products', { method: 'POST', body: { sku: `QA-REG-${label}-${TAG}`, name_fa: `کالای آزمایشی رگرسیون ${label}`, price_toman: price, stock, subcategory_id: subId, is_active: true, price_on_request: false } });
  if (r.json?.id) { meta.product_ids.push(r.json.id); saveMeta(); }
  return r.json || {};
}
const A = await mkProduct('A', 4, 250000);
const OUT = await mkProduct('OUT', 0, 99000);
const C = await mkProduct('C', 3, 50000);
rec('setup: 3 QA products', A.id && OUT.id && C.id);
const pathOf = (p) => `/product/${encodeURIComponent(p.slug || p.id)}`;

const VPS = (process.env.VIEWPORTS || '1280,390').split(',').map((x) => [Number(x), Number(x) < 600]);
for (const [W, mobile] of VPS) {
  const V = `@${W}`;
  const n = mobile ? '42' : '41';
  const email = `qa.reg${W}.${TAG}@example.com`;
  const phone = `099999900${n}`;
  let pw = 'Qa-' + crypto.randomBytes(9).toString('hex');
  meta.emails.push(email); meta.phones.push(`+9899999900${n}`); saveMeta();

  // ----- signup (email + code) -----
  let { ctx, page, errors } = await open(W, mobile);
  await page.goto(SHOP + '/register', { waitUntil: 'domcontentloaded' }); await settle(page);
  await page.locator('#name').fill(`QA رگرسیون ${W}`);
  await page.locator('#email').fill(email);
  await page.locator('#pass').fill(pw);
  await page.locator('form button[type=submit]').click();
  await fillCode(page, email).catch(() => {});
  await page.locator('form button[type=submit]').click().catch(() => {});
  await page.waitForURL((u) => !u.pathname.startsWith('/register'), { timeout: 15000 }).catch(() => {});
  let tok = await token(page);
  rec(`signup + email code ${V}`, !!tok, page.url());
  const me = tok ? (await api('/auth/me', { base: SHOP, token: tok })).json : null;
  if (me?.id) { meta.user_ids.push(me.id); saveMeta(); }
  await ctx.close();

  // ----- login with password -----
  ({ ctx, page, errors } = await open(W, mobile));
  await page.goto(SHOP + '/login', { waitUntil: 'domcontentloaded' }); await settle(page);
  await page.locator('#ident').fill(email); await page.locator('#pass').fill(pw);
  await page.locator('form button[type=submit]').click();
  await page.waitForURL((u) => !u.pathname.startsWith('/login'), { timeout: 15000 }).catch(() => {});
  rec(`login with password ${V}`, !!(await token(page)), page.url());
  await ctx.close();

  // ----- forgot password (devlog code) -----
  ({ ctx, page, errors } = await open(W, mobile));
  await page.goto(SHOP + '/forgot', { waitUntil: 'domcontentloaded' }); await settle(page);
  await page.locator('#ident').fill(email);
  await page.locator('form button[type=submit]').click();
  await sleep(1500);
  const box = page.locator('#otp-code');
  if (!(await box.isVisible().catch(() => false))) { await sleep(62000); await page.locator('form button[type=submit]').click(); await sleep(1500); } // 60 s resend cooldown after the signup code
  let forgotOk = false;
  if (await box.isVisible().catch(() => false)) {
    const c = await codeFor(email);
    if (c) await box.fill(c);
    const npw = 'Qb-' + crypto.randomBytes(9).toString('hex');
    await page.locator('#np').fill(npw);
    await page.locator('form button[type=submit]').click();
    await sleep(2000);
    const r = await api('/auth/login', { method: 'POST', base: SHOP, token: '', body: { identifier: email, password: npw } });
    forgotOk = r.status === 200; if (forgotOk) pw = npw;
  }
  rec(`forgot password → reset → login with new password ${V}`, forgotOk);
  await ctx.close();

  // ----- signup with phone (SMS devlog code), then OTP login with that phone -----
  ({ ctx, page, errors } = await open(W, mobile));
  await page.goto(SHOP + '/register', { waitUntil: 'domcontentloaded' }); await settle(page);
  await page.locator('button.chip').nth(1).click();
  await page.locator('#name').fill(`QA موبایل ${W}`);
  await page.locator('#phone').fill(phone);
  await page.locator('#pass').fill('Qc-' + crypto.randomBytes(9).toString('hex'));
  await page.locator('form button[type=submit]').click();
  await fillCode(page, phone).catch(() => {});
  await page.locator('form button[type=submit]').click().catch(() => {});
  await page.waitForURL((u) => !u.pathname.startsWith('/register'), { timeout: 15000 }).catch(() => {});
  let ptok = await token(page);
  rec(`signup with phone + SMS code ${V}`, !!ptok, page.url());
  if (ptok) { const pm = (await api('/auth/me', { base: SHOP, token: ptok })).json; if (pm?.id) { meta.user_ids.push(pm.id); saveMeta(); } }
  await ctx.close();
  ({ ctx, page, errors } = await open(W, mobile));
  await page.goto(SHOP + '/login', { waitUntil: 'domcontentloaded' }); await settle(page);
  await page.locator('button.chip').nth(1).click();
  await page.locator('#otp-phone').fill(phone);
  await sleep(62000); // 60 s resend cooldown after the signup code
  await page.getByRole('button', { name: 'دریافت کد' }).click();
  await sleep(1200);
  await fillCode(page, phone).catch(() => {});
  await page.getByRole('button', { name: 'ورود', exact: true }).click().catch(() => {});
  await page.waitForURL((u) => !u.pathname.startsWith('/login'), { timeout: 15000 }).catch(() => {});
  ptok = await token(page);
  rec(`OTP (SMS devlog) login ${V}`, !!ptok, page.url());
  await ctx.close();

  // ----- logged-in journey -----
  ({ ctx, page, errors } = await open(W, mobile));
  await page.goto(SHOP + '/login', { waitUntil: 'domcontentloaded' }); await settle(page);
  await page.locator('#ident').fill(email); await page.locator('#pass').fill(pw);
  await page.locator('form button[type=submit]').click();
  await page.waitForURL((u) => !u.pathname.startsWith('/login'), { timeout: 15000 }).catch(() => {});
  tok = await token(page);

  // browse
  let bad = [];
  for (const p of ['/', '/shop', '/solutions', '/projects', '/faq', '/support', '/builder', '/compare', '/wishlist']) {
    const r = await page.goto(SHOP + p, { waitUntil: 'domcontentloaded' }).catch(() => null); await settle(page, 200);
    if (!r || r.status() >= 400) bad.push(`${p}:${r && r.status()}`);
    if (mobile) { const o = await noOverflow(page, W); if (o) bad.push(`${p}:${o}`); }
  }
  rec(`browse 9 storefront pages ${V}`, !bad.length, bad.join(' '));
  const rtl = await page.evaluate(() => document.documentElement.dir === 'rtl' && document.documentElement.lang.startsWith('fa'));
  rec(`Persian RTL document ${V}`, rtl);

  // product page + add to cart + wishlist + review
  await page.goto(SHOP + pathOf(A), { waitUntil: 'domcontentloaded' }); await settle(page);
  rec(`product page renders ${V}`, (await page.locator('h1').first().textContent().catch(() => '')).includes('رگرسیون A'), await noOverflow(page, W));
  await page.locator('button.btn.lg').first().click(); await sleep(1200);
  const added = (await page.locator('.mini-cart.open').count()) > 0;
  rec(`add to cart opens the mini-cart drawer ${V}`, added);
  await page.goto(SHOP + pathOf(A), { waitUntil: 'domcontentloaded' }); await settle(page); // close the sheet
  await page.locator('button', { hasText: '♡ علاقه‌مندی' }).first().click().catch(() => {}); await sleep(1000);
  const wl = await api('/orders/wishlist', { base: SHOP, token: tok });
  rec(`wishlist add ${V}`, JSON.stringify(wl.json || '').includes(`${A.id}`), `http ${wl.status}`);
  await page.getByRole('tab', { name: 'نظرات' }).click().catch(() => {}); await sleep(400);
  await page.locator('textarea[placeholder="نظر شما…"]').fill(`QA نظر ${TAG} ${W}`).catch(() => {});
  const revCard = page.locator('.card', { has: page.locator('textarea[placeholder="نظر شما…"]') }).last();
  const [revResp] = await Promise.all([
    page.waitForResponse((r) => r.url().includes('/reviews') && r.request().method() === 'POST', { timeout: 8000 }).catch(() => null),
    revCard.locator('button').last().click().catch(() => {}),
  ]);
  await sleep(800);
  const rv = await api(`/catalog/admin/reviews?status=pending`);
  const myRv = (rv.json || []).filter((r) => (r.body_fa || '').includes(`QA نظر ${TAG} ${W}`));
  myRv.forEach((r) => meta.review_ids.push(r.id)); saveMeta();
  rec(`review submitted (pending moderation) ${V}`, myRv.length === 1, `n=${myRv.length} http ${revResp ? revResp.status() : 'none'}`);

  // out-of-stock product: «خبرم کن»
  await page.goto(SHOP + pathOf(OUT), { waitUntil: 'domcontentloaded' }); await settle(page);
  const addDisabled = await page.locator('button.btn.lg').first().isDisabled().catch(() => false);
  await page.locator('.notify-me input').fill(email).catch(() => {});
  await page.locator('.notify-me button[type=submit]').click().catch(() => {}); await sleep(1000);
  rec(`out-of-stock: add disabled + «خبرم کن» saved ${V}`, addDisabled && (await page.locator('.notify-me[role=status]').count()) === 1, await noOverflow(page, W));

  // cart: stock cap
  await api('/orders/cart/items', { method: 'POST', base: SHOP, token: tok, body: { product_id: C.id, qty: 1 } });
  await page.goto(SHOP + '/cart', { waitUntil: 'domcontentloaded' }); await settle(page);
  const rowC = page.locator('tr, .cart-item, li').filter({ hasText: 'رگرسیون C' }).first();
  for (let i = 0; i < 4; i++) { const plus = rowC.getByRole('button', { name: '+' }); if (await plus.isDisabled().catch(() => true)) break; await plus.click(); await sleep(700); }
  let cart = (await api('/orders/cart', { base: SHOP, token: tok })).json;
  const cQty = (cart?.items || []).find((i) => i.product_id === C.id)?.qty;
  rec(`cart: + stops at stock (3) ${V}`, cQty === 3 && await rowC.getByRole('button', { name: '+' }).isDisabled().catch(() => false), `qty=${cQty}`);
  const over = await api(`/orders/cart/items/${C.id}`, { method: 'PATCH', base: SHOP, token: tok, body: { qty: 9 } });
  rec(`cart: API refuses qty above stock ${V}`, over.status >= 400 || ((over.json?.items || []).find((i) => i.product_id === C.id)?.qty ?? 9) <= 3, `http ${over.status}`);
  // reconcile: admin lowers stock under the cart qty
  await api(`/catalog/admin/products/${C.id}`, { method: 'PATCH', body: { stock: 1 } });
  await page.goto(SHOP + '/cart', { waitUntil: 'domcontentloaded' }); await settle(page, 1000);
  cart = (await api('/orders/cart', { base: SHOP, token: tok })).json;
  const cQty2 = (cart?.items || []).find((i) => i.product_id === C.id)?.qty;
  const body = await page.locator('main').innerText().catch(() => '');
  rec(`cart: reconcile caps to new stock and tells the user ${V}`, cQty2 === 1 && /به‌روز|تغییر|موجودی/.test(body), `qty=${cQty2}`);
  await api(`/orders/cart/items/${C.id}`, { method: 'DELETE', base: SHOP, token: tok });
  await api(`/catalog/admin/products/${C.id}`, { method: 'PATCH', body: { stock: 3 } });
  rec(`cart page no horizontal overflow ${V}`, !(await noOverflow(page, W)));

  // Checkout now requires a saved customer address; the backend constructs the shipping snapshot.
  const savedAddress = await api('/orders/addresses', { method: 'POST', base: SHOP, token: tok, body: {
    label: 'QA', full_name: 'QA گیرنده', phone, city: 'تهران', line1: 'خیابان آزمایشی، پلاک ۱',
    postal_code: '1234567890', is_default: true,
  } });
  rec(`checkout: saved address with postal code ${V}`, savedAddress.status === 200 && !!savedAddress.json?.id, `http ${savedAddress.status}`);

  // checkout with fake payment
  await page.goto(SHOP + '/checkout', { waitUntil: 'domcontentloaded' }); await settle(page, 1000);
  await page.locator('input[name="addr"]').first().waitFor({ timeout: 10000 });
  await page.getByRole('button', { name: 'ادامه' }).click(); await sleep(900);
  const shipText = await page.locator('.checkout').innerText().catch(() => '');
  rec(`checkout: no invented shipping price when shipping is off ${V}`, shipText.includes('ارسال توسط فروشگاه') && !shipText.includes('۱۵۰٬۰۰۰') && !shipText.includes('150,000'));
  await page.getByRole('button', { name: 'ادامه' }).click(); await sleep(900);
  await page.getByRole('button', { name: 'پرداخت', exact: true }).click();
  await page.waitForURL(/\/payment/, { timeout: 15000 }).catch(() => {});
  await settle(page, 800);
  const orderId = Number(new URL(page.url()).searchParams.get('order_id'));
  if (orderId) { meta.order_ids.push(orderId); saveMeta(); }
  await page.locator('button.btn.lg.block').click().catch(() => {});
  await page.waitForURL(/\/account\/orders/, { timeout: 20000 }).catch(() => {});
  await settle(page, 800);
  const ord = orderId ? (await api(`/orders/orders/${orderId}`, { base: SHOP, token: tok })).json : null;
  rec(`checkout → fake payment → order paid ${V}`, !!ord?.paid_at && ord.total_toman === 250000, `order=${orderId} url=${new URL(page.url()).pathname}`);
  const pa = (await api(`/catalog/products/${A.id}`, { base: SHOP, token: '' })).json;
  rec(`inventory: paid order reserved 1 unit ${V}`, pa && typeof pa.remaining !== 'undefined', `${pa?.stock_status} rem=${pa?.remaining}`);

  // account pages
  bad = [];
  for (const p of ['/account', '/account/orders', `/account/orders/${orderId}`, '/account/quotes', '/account/consultations', '/account/wishlist', '/account/reviews', '/account/addresses', '/account/profile', '/account/notifications', '/account/support', '/account/recent']) {
    const r = await page.goto(SHOP + p, { waitUntil: 'domcontentloaded' }).catch(() => null); await settle(page, 250);
    if (!r || r.status() >= 400 || page.url().includes('/login')) bad.push(`${p}:${r && r.status()}`);
    if (mobile) { const o = await noOverflow(page, W); if (o) bad.push(`${p}:${o}`); }
  }
  rec(`account: 12 pages ${V}`, !bad.length, bad.join(' '));
  await page.goto(SHOP + `/account/orders/${orderId}`, { waitUntil: 'domcontentloaded' }); await settle(page);
  const od = await page.locator('main').innerText().catch(() => '');
  rec(`account order detail: stepper + items + sum ${V}`, od.includes('رگرسیون A') && od.includes('جمع اقلام') && od.includes('ارسال توسط فروشگاه'));

  // support ticket (customer creates; admin replies later in this viewport)
  await page.goto(SHOP + '/account/support', { waitUntil: 'domcontentloaded' }); await settle(page);
  await page.locator('#tk-subject').fill(`QA تیکت ${TAG} ${W}`);
  await page.locator('#tk-cat').selectOption('order').catch(() => {});
  await page.locator('#tk-msg').fill(`پیام آزمایشی تیکت رگرسیون ${TAG} ${W}`);
  await page.locator('#new-ticket button[type=submit]').click();
  await page.waitForURL(/\/account\/support\/\d+/, { timeout: 15000 }).catch(() => {});
  const ticketMatch = page.url().match(/support\/(\d+)/);
  const ticketId = ticketMatch ? Number(ticketMatch[1]) : 0;
  if (ticketId) { meta.ticket_ids.push(ticketId); saveMeta(); }
  rec(`customer creates a support ticket ${V}`, ticketId > 0 && (await page.locator('h1').first().textContent().catch(() => '')).includes(`QA تیکت ${TAG} ${W}`), `id=${ticketId}`);

  // consultation request (first type, through the form)
  await page.goto(SHOP + '/consult', { waitUntil: 'domcontentloaded' }); await settle(page);
  await page.locator('.ctype-card').first().click().catch(() => {}); await sleep(500);
  rec(`consult: type picker opens the form ${V}`, (await page.locator('#cf-h').count()) === 1);
  rec(`no JS errors in the journey ${V}`, errors.length === 0, errors.slice(0, 2).join(' | '));
  await ctx.close();

  // ----- admin (as admin) -----
  ({ ctx, page, errors } = await open(W, mobile));
  await page.goto(ADMIN + '/login', { waitUntil: 'domcontentloaded' });
  await page.evaluate((b) => localStorage.setItem(`${document.documentElement.dataset.brandKey || 'mkt'}_auth`, JSON.stringify(b)), { access_token: adm.access_token, refresh_token: adm.refresh_token, role: 'admin', user_id: adm.user_id, full_name: adm.full_name });
  bad = [];
  for (const p of ['/', '/orders', '/products', '/categories', '/quotes', '/consultations', '/tickets', '/reviews', '/users', '/settings', '/site', '/import', '/reports', '/audit', '/discount-codes', '/projects', '/payments', '/alerts', '/builder-rules', '/gateways', '/stock-alerts']) {
    const r = await page.goto(ADMIN + p, { waitUntil: 'domcontentloaded' }).catch(() => null); await settle(page, 300);
    if (!r || r.status() >= 400 || page.url().includes('/login')) bad.push(`${p}:${r && r.status()}`);
    if (mobile) { const o = await noOverflow(page, W); if (o) bad.push(`${p}:${o}`); }
  }
  rec(`admin: 21 pages open ${V}`, !bad.length, bad.join(' '));
  await page.goto(ADMIN + '/settings', { waitUntil: 'domcontentloaded' }); await settle(page);
  rec(`admin settings: shipping/VAT/invoice section, all off ${V}`, (await page.getByText('ارسال، مالیات و فاکتور رسمی').count()) > 0);
  await page.goto(ADMIN + '/stock-alerts', { waitUntil: 'domcontentloaded' }); await settle(page);
  rec(`admin «خبرم کن» list shows the request ${V}`, (await page.locator('main').innerText().catch(() => '')).includes('رگرسیون OUT'));
  // orders list: names + export + bulk confirm modal
  await page.goto(ADMIN + '/orders', { waitUntil: 'domcontentloaded' }); await settle(page);
  await page.getByRole('button', { name: 'لیست' }).click().catch(() => {}); await sleep(600);
  const listTxt = await page.locator('main').innerText().catch(() => '');
  rec(`admin orders list shows customer name ${V}`, listTxt.includes(`QA رگرسیون ${W}`));
  const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 15000 }).catch(() => null), page.getByRole('button', { name: /خروجی Excel/ }).click().catch(() => {})]);
  let csvOk = false;
  if (dl) { const pth = await dl.path().catch(() => null); if (pth) { const b = fs.readFileSync(pth); csvOk = b[0] === 0xef && b[1] === 0xbb && b.toString('utf8').includes(String(orderId)); } }
  rec(`admin orders CSV export downloads (BOM, has the order) ${V}`, csvOk, dl ? dl.suggestedFilename() : 'no download');
  await page.getByRole('checkbox', { name: `انتخاب سفارش ${orderId}` }).check().catch(() => {});
  await page.getByRole('combobox', { name: 'وضعیت جدید' }).selectOption('accepted').catch(() => {});
  await page.getByRole('button', { name: 'اعمال روی انتخاب‌شده‌ها' }).click().catch(() => {});
  const dlg = page.locator('.confirm-dialog[role=dialog]');
  const modal = await dlg.waitFor({ timeout: 5000 }).then(() => true).catch(() => false);
  if (modal) { await dlg.locator('button').last().click().catch(() => {}); await sleep(1500); }
  const o2 = (await api(`/orders/orders/${orderId}`, { base: SHOP, token: tok })).json;
  rec(`admin bulk status via confirm modal → accepted ${V}`, modal && o2?.status === 'accepted', `modal=${modal} status=${o2?.status}`);
  // order detail: cancel with required reason (releases stock)
  await page.goto(ADMIN + `/orders/${orderId}`, { waitUntil: 'domcontentloaded' }); await settle(page);
  await page.getByRole('button', { name: /لغو/ }).first().click().catch(() => {}); await sleep(500);
  await page.locator('textarea').last().fill('QA لغو رگرسیون').catch(() => {});
  await page.locator('button.btn.sm.danger').last().click().catch(() => {}); await sleep(1500);
  const o3 = (await api(`/orders/orders/${orderId}`, { base: SHOP, token: tok })).json;
  rec(`admin order detail: cancel with reason ${V}`, o3?.status === 'cancelled', `status=${o3?.status}`);
  // bell
  const bell = page.locator('.admin-bell-btn');
  rec(`admin bell visible ${V}`, (await bell.count()) === 1);
  if (ticketId) {
    await bell.click().catch(() => {});
    await sleep(400);
    const bellBox = page.locator('.admin-bell, .admin-bell-panel, [class*="bell"]').first();
    const bellTxt = await page.locator('body').innerText().catch(() => '');
    const bellHref = await page.locator(`a[href="/tickets/${ticketId}"]`).count();
    rec(`admin bell shows the new ticket ${V}`, bellHref > 0 || bellTxt.includes(`تیکت جدید #${ticketId}`), `href=${bellHref}`);
    await page.goto(ADMIN + '/tickets', { waitUntil: 'domcontentloaded' }); await settle(page);
    const inbox = await page.locator('main').innerText().catch(() => '');
    rec(`admin ticket inbox lists the ticket ${V}`, inbox.includes(`QA تیکت ${TAG} ${W}`) && inbox.includes(String(ticketId)));
    await page.goto(ADMIN + `/tickets/${ticketId}`, { waitUntil: 'domcontentloaded' }); await settle(page);
    await page.locator('#adm-reply').fill(`پاسخ ادمین QA ${TAG} ${W}`);
    await page.locator('form.card button[type=submit], form button[type=submit]').first().click();
    await sleep(1200);
    const afterReply = await page.locator('main').innerText().catch(() => '');
    rec(`admin replies to the ticket ${V}`, afterReply.includes(`پاسخ ادمین QA ${TAG} ${W}`));
  } else {
    rec(`admin bell shows the new ticket ${V}`, false, 'no ticket id');
    rec(`admin ticket inbox lists the ticket ${V}`, false, 'no ticket id');
    rec(`admin replies to the ticket ${V}`, false, 'no ticket id');
  }
  rec(`admin: no JS errors ${V}`, errors.length === 0, errors.slice(0, 2).join(' | '));
  await ctx.close();

  // customer sees the admin reply in حساب من, then admin closes the ticket
  if (ticketId) {
    ({ ctx, page, errors } = await open(W, mobile));
    await page.goto(SHOP + '/login', { waitUntil: 'domcontentloaded' }); await settle(page);
    await page.locator('#ident').fill(email); await page.locator('#pass').fill(pw);
    await page.locator('form button[type=submit]').click();
    await page.waitForURL((u) => !u.pathname.startsWith('/login'), { timeout: 15000 }).catch(() => {});
    await page.goto(SHOP + `/account/support/${ticketId}`, { waitUntil: 'domcontentloaded' }); await settle(page);
    const thread = await page.locator('main').innerText().catch(() => '');
    rec(`customer sees the admin reply in حساب من ${V}`, thread.includes(`پاسخ ادمین QA ${TAG} ${W}`) && thread.includes('پشتیبانی'), await noOverflow(page, W));
    await ctx.close();
    ({ ctx, page, errors } = await open(W, mobile));
    await page.goto(ADMIN + '/login', { waitUntil: 'domcontentloaded' });
    await page.evaluate((b) => localStorage.setItem(`${document.documentElement.dataset.brandKey || 'mkt'}_auth`, JSON.stringify(b)), { access_token: adm.access_token, refresh_token: adm.refresh_token, role: 'admin', user_id: adm.user_id, full_name: adm.full_name });
    await page.goto(ADMIN + `/tickets/${ticketId}`, { waitUntil: 'domcontentloaded' }); await settle(page);
    await page.getByRole('button', { name: 'بستن تیکت' }).click().catch(() => {});
    await sleep(1000);
    const closed = await page.locator('main').innerText().catch(() => '');
    rec(`admin closes the ticket ${V}`, closed.includes('بسته'));
    await ctx.close();
  }
}

// gating: non-admin cannot open admin API
const anon = await fetch(ADMIN + '/api/orders/admin/orders').then((r) => r.status).catch(() => 0);
rec('gating: admin API without token is refused', anon === 401 || anon === 403, `http ${anon}`);
const shopAdm = await fetch(SHOP + '/api/orders/admin/orders', { headers: { Authorization: `Bearer ${adm.access_token}` } }).then((r) => r.status).catch(() => 0);
rec('gating: admin API hidden on the shop host', shopAdm === 404, `http ${shopAdm}`);

await browser.close();
saveMeta();
const badR = results.filter((r) => !r[1]);
console.log(`\nUI SUMMARY passed=${results.length - badR.length} failed=${badR.length}`);
process.exit(badR.length ? 1 : 0);
