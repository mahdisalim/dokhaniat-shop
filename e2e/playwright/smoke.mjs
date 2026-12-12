// Playwright smoke suite (#24) + phase-2 UI checks (#8 CSP, #18 CLS, #22 a11y).
// Run via e2e/server/run-ui.sh smoke.mjs. Prints PASS/FAIL only; never prints tokens.
import { chromium } from 'playwright';
import fs from 'node:fs';

const E2E_BASE_URL = process.env.E2E_BASE_URL || 'http://shop.local';
const SHOP = process.env.SHOP_BASE || E2E_BASE_URL;
const ADMIN = process.env.ADMIN_BASE || 'http://admin.shop.local';
const ADMIN_FILE = process.env.ADMIN_FILE || '/tmp/qa-admin.json';
const ONLY = (process.env.ONLY || '').split(',').filter(Boolean);
const want = (g) => !ONLY.length || ONLY.includes(g);
const results = [];
const rec = (name, ok, note = '') => { results.push([name, !!ok, note]); console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${note ? '  - ' + note : ''}`); };

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });

async function open(width, height = 900, mobile = false) {
  const ctx = await browser.newContext({ viewport: { width, height }, isMobile: mobile, hasTouch: mobile, locale: 'fa-IR' });
  await ctx.addInitScript(() => {
    window.__cls = 0; window.__csp = [];
    try {
      new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__cls += e.value; })
        .observe({ type: 'layout-shift', buffered: true });
    } catch { /* ignore */ }
    document.addEventListener('securitypolicyviolation', (e) => window.__csp.push(`${e.violatedDirective} ${e.blockedURI}`.slice(0, 120)));
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e.message || e).slice(0, 160)));
  page.on('console', (m) => { if (m.type() === 'error' && /Content Security Policy/i.test(m.text())) errors.push('CSP: ' + m.text().slice(0, 140)); });
  return { ctx, page, errors };
}

async function settle(page, ms = 1500) {
  await page.waitForLoadState('networkidle').catch(() => {});
  await page.waitForTimeout(ms);
}

// ---------- storefront smoke: pages load, no JS/CSP errors ----------
if (want('smoke')) {
  const pages = ['/', '/shop', '/solutions', '/projects', '/faq', '/support', '/consult', '/builder', '/login', '/register', '/forgot', '/cart', '/compare'];
  for (const [w, mobile] of [[1366, false], [390, true]]) {
    const { ctx, page, errors } = await open(w, mobile ? 844 : 900, mobile);
    let bad = [];
    for (const p of pages) {
      const res = await page.goto(SHOP + p, { waitUntil: 'domcontentloaded' }).catch(() => null);
      await settle(page, 300);
      if (!res || res.status() >= 400) bad.push(`${p}:${res && res.status()}`);
      if (mobile) {
        const sw = await page.evaluate(() => document.documentElement.scrollWidth);
        if (sw > 392) bad.push(`${p}:overflow ${sw}`);
      }
    }
    const csp = await page.evaluate(() => window.__csp);
    rec(`smoke storefront @${w}: ${pages.length} pages load${mobile ? ', no overflow' : ''}`, bad.length === 0, bad.join(' '));
    rec(`smoke storefront @${w}: no JS errors / CSP violations`, errors.length === 0 && csp.length === 0, [...errors, ...csp].slice(0, 3).join(' | '));
    await ctx.close();
  }
  // product page via a card click
  const { ctx, page, errors } = await open(1366);
  await page.goto(SHOP + '/shop', { waitUntil: 'domcontentloaded' });
  const href = await page.locator('.product-card a.product-card-title').first().getAttribute('href').catch(() => null);
  if (href) {
    const res = await page.goto(SHOP + href, { waitUntil: 'domcontentloaded' });
    await settle(page, 500);
    const h1 = await page.locator('h1').first().textContent().catch(() => '');
    rec('smoke product page from a card renders', res && res.status() === 200 && (h1 || '').trim().length > 1, `${decodeURIComponent(href)}`);
  } else rec('smoke product page from a card renders', false, 'no card link');
  rec('smoke product page no JS errors', errors.length === 0, errors.join(' | '));
  await ctx.close();
}

// ---------- #18 CLS (desktop) ----------
if (want('cls')) {
  for (const p of ['/login', '/register', '/projects', '/cart', '/support', '/', '/shop', '/faq']) {
    const { ctx, page } = await open(1366);
    await page.goto(SHOP + p, { waitUntil: 'domcontentloaded' });
    await settle(page, 2500);
    const cls = await page.evaluate(() => window.__cls);
    rec(`#18 CLS ${p} < 0.1`, cls < 0.1, `cls=${cls.toFixed(3)}`);
    await ctx.close();
  }
}

// ---------- #22 a11y basics ----------
if (want('a11y')) {
  for (const [w, mobile] of [[1366, false], [390, true]]) {
    const { ctx, page } = await open(w, 844, mobile);
    for (const p of ['/', '/shop', '/faq']) {
      await page.goto(SHOP + p, { waitUntil: 'domcontentloaded' });
      await settle(page, 400);
      const r = await page.evaluate(() => {
        const vis = (e) => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0; };
        const btns = [...document.querySelectorAll('button, [role=button], a[href]')].filter(vis);
        const unnamed = btns.filter((b) => !(b.getAttribute('aria-label') || b.getAttribute('title') || (b.textContent || '').trim() || b.querySelector('img[alt]:not([alt=""])')));
        const imgs = [...document.querySelectorAll('img')].filter((i) => !i.closest('[aria-hidden="true"]'));
        const noalt = imgs.filter((i) => !i.hasAttribute('alt') || (i.getAttribute('alt') === '' && !i.closest('a[aria-label], a:has(> :not(img))')));
        return { unnamed: unnamed.map((b) => b.className || b.tagName).slice(0, 4), un: unnamed.length, imgs: imgs.length, noalt: noalt.length };
      });
      rec(`#22 ${p} @${w}: controls have accessible names`, r.un === 0, r.unnamed.join(','));
      rec(`#22 ${p} @${w}: meaningful images have alt`, r.noalt === 0, `imgs=${r.imgs} missing=${r.noalt}`);
    }
    await ctx.close();
  }
}

// ---------- #8 admin under strict CSP ----------
if (want('admin') && fs.existsSync(ADMIN_FILE)) {
  const adm = JSON.parse(fs.readFileSync(ADMIN_FILE, 'utf8'));
  const { ctx, page, errors } = await open(1366);
  await page.goto(ADMIN + '/login', { waitUntil: 'domcontentloaded' });
  await page.evaluate(({ key, bundle }) => localStorage.setItem(key, JSON.stringify(bundle)), {
    key: process.env.QA_AUTH_STORAGE_KEY || 'mkt_auth', bundle: adm,
  });
  const pages = ['/', '/orders', '/products', '/categories', '/quotes', '/consultations', '/reviews', '/users', '/settings', '/site', '/import', '/reports', '/audit', '/discount-codes', '/projects', '/payments', '/alerts', '/builder-rules', '/gateways'];
  const bad = [];
  for (const p of pages) {
    const res = await page.goto(ADMIN + p, { waitUntil: 'domcontentloaded' }).catch(() => null);
    await settle(page, 500);
    if (!res || res.status() >= 400 || page.url().includes('/login')) bad.push(`${p}:${res && res.status()}${page.url().includes('/login') ? ' login' : ''}`);
  }
  // order detail (invoice iframe) if any order exists
  await page.goto(ADMIN + '/orders', { waitUntil: 'domcontentloaded' });
  await settle(page, 800);
  const ord = await page.locator('a[href^="/orders/"]').first().getAttribute('href').catch(() => null);
  if (ord) { await page.goto(ADMIN + ord, { waitUntil: 'domcontentloaded' }); await settle(page, 800); }
  const csp = await page.evaluate(() => window.__csp);
  rec(`#8 admin: ${pages.length + (ord ? 1 : 0)} pages open under strict CSP`, bad.length === 0, bad.join(' '));
  rec('#8 admin: no CSP violations / JS errors', errors.length === 0 && csp.length === 0, [...errors, ...csp].slice(0, 3).join(' | '));
  await ctx.close();
}

await browser.close();
const bad = results.filter((r) => !r[1]);
console.log(`\nUI SUMMARY passed=${results.length - bad.length} failed=${bad.length}`);
process.exit(bad.length ? 1 : 0);
