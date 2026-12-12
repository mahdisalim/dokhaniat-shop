// Live UI checks (Playwright). Run via e2e/server/run-ui.sh. Prints PASS/FAIL lines only; never prints tokens.
import { chromium } from 'playwright';
import fs from 'node:fs';

const E2E_BASE_URL = process.env.E2E_BASE_URL || 'http://shop.local';
const SHOP = process.env.SHOP_BASE || E2E_BASE_URL;
const ADMIN = process.env.ADMIN_BASE || 'http://admin.shop.local';
const ADMIN_FILE = process.env.ADMIN_FILE || '/tmp/qa-admin.json';
const ONLY = (process.env.ONLY || '').split(',').filter(Boolean);
const results = [];
const rec = (name, ok, note = '') => { results.push([name, !!ok, note]); console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${note ? '  - ' + note : ''}`); };
const want = (g) => !ONLY.length || ONLY.includes(g);

function fakeJwt(payload) {
  const b = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
  return `${b({ alg: 'HS256', typ: 'JWT' })}.${b(payload)}.invalidsig`;
}

const browser = await chromium.launch();

async function pageAt(width, height = 900, mobile = false) {
  const ctx = await browser.newContext({ viewport: { width, height }, isMobile: mobile, hasTouch: mobile, locale: 'fa-IR' });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e.message || e).slice(0, 160)));
  return { ctx, page, errors };
}

// ---------- #17 header ----------
if (want('header')) {
  for (const w of [1280, 1366, 1440, 1600, 1920]) {
    const { ctx, page, errors } = await pageAt(w);
    await page.goto(SHOP + '/', { waitUntil: 'networkidle' });
    const r = await page.evaluate(() => {
      const brand = document.querySelector('.site-header .brand');
      const items = [...document.querySelectorAll('.nav-desktop > *')].filter((e) => e.getBoundingClientRect().width > 0);
      const b = brand.getBoundingClientRect();
      const hits = items.filter((e) => { const x = e.getBoundingClientRect(); return x.left < b.right && x.right > b.left; }).length;
      const acts = document.querySelector('.header-actions').getBoundingClientRect();
      const hitActs = items.filter((e) => { const x = e.getBoundingClientRect(); return x.left < acts.right && x.right > acts.left; }).length;
      return { hits, hitActs, visible: items.length, overflowX: document.documentElement.scrollWidth > window.innerWidth };
    });
    rec(`#17 header ${w}px brand not overlapped`, r.hits === 0 && r.hitActs === 0 && !r.overflowX, `nav items=${r.visible} overlapBrand=${r.hits} overlapActions=${r.hitActs}`);
    if (w === 1280) {
      await page.click('.more-btn');
      const opt = await page.locator('.more-panel .more-opt:visible').count();
      rec('#17 links hidden at 1280 are in «بیشتر»', opt >= 1, `more-opt=${opt}`);
    }
    rec(`no JS errors on home ${w}px`, errors.length === 0, errors.join(' | '));
    await ctx.close();
  }
  const { ctx, page, errors } = await pageAt(390, 844, true);
  await page.goto(SHOP + '/', { waitUntil: 'networkidle' });
  const ow = await page.evaluate(() => document.documentElement.scrollWidth);
  rec('mobile 390 home no horizontal overflow', ow <= 390, `scrollWidth=${ow}`);
  rec('no JS errors on mobile home', errors.length === 0, errors.join(' | '));
  await ctx.close();
}

// ---------- #14 admin refresh ----------
if (want('admin') && fs.existsSync(ADMIN_FILE)) {
  const adm = JSON.parse(fs.readFileSync(ADMIN_FILE, 'utf8'));
  const expiredAccess = fakeJwt({ sub: String(adm.user_id), role: 'admin', type: 'access', exp: Math.floor(Date.now() / 1000) - 120 });
  {
    const { ctx, page, errors } = await pageAt(1366);
    let refreshed = 0;
    page.on('request', (rq) => { if (rq.url().includes('/api/auth/refresh')) refreshed++; });
    await page.goto(ADMIN + '/login', { waitUntil: 'domcontentloaded' });
    await page.evaluate(([b]) => localStorage.setItem(`${document.documentElement.dataset.brandKey || 'mkt'}_auth`, JSON.stringify(b)),
      [{ access_token: expiredAccess, refresh_token: adm.refresh_token, role: 'admin', user_id: adm.user_id, full_name: adm.full_name }]);
    await page.goto(ADMIN + '/orders', { waitUntil: 'networkidle' });
    await page.waitForTimeout(1200);
    const url = page.url();
    const stored = await page.evaluate(() => JSON.parse(localStorage.getItem(`${document.documentElement.dataset.brandKey || 'mkt'}_auth`) || 'null'));
    const fresh = stored && stored.access_token && stored.access_token !== expiredAccess;
    rec('#14 admin: expired access token is refreshed silently', refreshed >= 1 && fresh && !url.includes('/login'), `refresh calls=${refreshed} url=${new URL(url).pathname}`);
    rec('#14 admin orders page has no JS errors', errors.length === 0, errors.join(' | '));
    await ctx.close();
  }
  {
    const { ctx, page } = await pageAt(1366);
    const deadAccess = fakeJwt({ sub: String(adm.user_id), role: 'admin', type: 'access', exp: Math.floor(Date.now() / 1000) + 3000 });
    const deadRefresh = fakeJwt({ sub: String(adm.user_id), role: 'admin', type: 'refresh', exp: Math.floor(Date.now() / 1000) + 3000 });
    await page.goto(ADMIN + '/login', { waitUntil: 'domcontentloaded' });
    await page.evaluate(([b]) => localStorage.setItem(`${document.documentElement.dataset.brandKey || 'mkt'}_auth`, JSON.stringify(b)),
      [{ access_token: deadAccess, refresh_token: deadRefresh, role: 'admin', user_id: adm.user_id, full_name: 'x' }]);
    await page.goto(ADMIN + '/products', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForURL(/\/login\?next=/, { timeout: 15000 }).catch(() => {});
    const u = new URL(page.url());
    rec('#14 admin: rejected session signs out to /login?next=', u.pathname === '/login' && (u.searchParams.get('next') || '').startsWith('/products'), u.pathname + u.search);
    const msg = await page.locator('text=نشست شما منقضی شده است').count();
    rec('#14 admin login shows the expired notice', msg > 0);
    await ctx.close();
  }
}

// ---------- auth pages render ----------
if (want('auth')) {
  for (const [w, mobile] of [[1366, false], [390, true]]) {
    const { ctx, page, errors } = await pageAt(w, 844, mobile);
    for (const p of ['/login', '/register', '/forgot']) {
      const res = await page.goto(SHOP + p, { waitUntil: 'networkidle' });
      rec(`page ${p} @${w} loads`, res && res.status() < 400, `http ${res && res.status()}`);
    }
    rec(`auth pages @${w} no JS errors`, errors.length === 0, errors.join(' | '));
    await ctx.close();
  }
}

await browser.close();
const bad = results.filter((r) => !r[1]);
console.log(`\nUI SUMMARY passed=${results.length - bad.length} failed=${bad.length}`);
process.exit(bad.length ? 1 : 0);
