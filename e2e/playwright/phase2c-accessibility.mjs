import assert from 'node:assert/strict';
import { mkdir, readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright-core');
const { AxeBuilder } = require('@axe-core/playwright');
const fixture = JSON.parse(await readFile(process.env.PHASE2C_FIXTURE, 'utf8'));
const origins = { shop: process.env.SHOP_ORIGIN, admin: process.env.ADMIN_ORIGIN, vendor: process.env.VENDOR_ORIGIN };
for (const origin of Object.values(origins)) {
  assert.ok(['127.0.0.1', 'localhost', '[::1]'].includes(new URL(origin).hostname), 'use disposable loopback origins');
}
const pages = {
  shop: ['/', '/shop', '/shop?q=QA', '/cart?channel=retail', '/checkout?channel=retail', '/login', '/register', '/login-required?reason=wishlist', '/account', '/account/profile',
    '/account/business', '/account/wholesale', '/account/orders', '/account/orders/' + fixture.orderId,
    '/account/notifications', '/cart?channel=wholesale', '/checkout?channel=wholesale',
    '/product/' + encodeURIComponent(fixture.productSlug || fixture.wholesale), '/vendors/' + fixture.vendorSlug,
    '/category/' + fixture.categorySlug, '/category/' + fixture.categorySlug + '/' + fixture.subSlug, '/consult'],
  vendor: ['/', '/offers', '/onboarding', '/onboarding/score', '/orders', '/orders/' + fixture.sellerOrderId,
    '/orders/wholesale-buyers', '/returns', '/delivery', '/finance'],
  admin: ['/', '/products', '/wholesale-buyers', '/finance', '/orders', '/reviews', '/settings', '/hub',
    '/alerts', '/audit', '/commission', '/discount-codes', '/finance/payouts', '/finance/refunds',
    '/notifications', '/payments', '/payments/reconciliation', '/quotes', '/quotes/' + fixture.quoteId,
    '/reports', '/stock-alerts', '/tickets', '/users', '/vendor-requests', '/vendors/' + fixture.sellerProfileId],
};
const shots = process.env.AUDIT_SHOTS_DIR;
if (shots) await mkdir(shots, { recursive: true });
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
let failures = 0;
try {
  for (const theme of ['light', 'dark']) {
    for (const width of (process.env.AUDIT_WIDTHS || '320,360,390,768,1280').split(',').map(Number)) {
      for (const [site, origin] of Object.entries(origins)) {
        const mobile = width <= 390;
        const context = await browser.newContext({ viewport: { width, height: 850 }, colorScheme: theme,
          isMobile: mobile, hasTouch: mobile, reducedMotion: 'reduce', deviceScaleFactor: mobile ? 2 : 1 });
        try {
          const key = process.env.BRAND_KEY || 'mkt';
          await context.addInitScript(({ site, theme, key, bundle }) => {
            localStorage.setItem(key + '_theme', theme);
            localStorage.setItem(key + (site === 'vendor' ? '_vendor_auth' : '_auth'), JSON.stringify(bundle));
            localStorage.setItem('buy_mode', 'wholesale');
          }, { site, theme, key, bundle: site === 'shop' ? fixture.bundle : fixture[site === 'vendor' ? 'seller' : 'admin'] });
          await context.addCookies([{ name: 'buy_mode', value: 'wholesale', url: origin }]);
          const page = await context.newPage();
          for (const path of pages[site]) {
            const label = site + path + ' ' + theme + ' ' + width;
            try {
              const response = await page.goto(origin + path);
              assert.ok(response?.ok(), 'HTTP ' + response?.status());
              await page.locator('h1:visible').first().waitFor({ timeout: 10000 });
              await page.evaluate(() => document.fonts.ready);
              await page.waitForLoadState('networkidle', { timeout: 2500 }).catch(() => {});
              const expected = new URL(origin + path).pathname;
              const legacyLogin = site === 'shop' && ['/register', '/login-required'].includes(expected);
              assert.equal(new URL(page.url()).pathname, legacyLogin ? '/login' : expected, 'route redirected');
              if (expected === '/register') assert.equal(new URL(page.url()).searchParams.get('mode'), 'register');
              assert.equal(await page.locator('html').getAttribute('dir'), 'rtl');
              const layout = await page.evaluate(() => {
                const primary = document.querySelectorAll('main .btn:not(.secondary,.ghost,.danger,.outline)');
                const groups = new Map();
                for (const element of primary) {
                  if (!element.getClientRects().length || getComputedStyle(element).visibility === 'hidden') continue;
                  const surface = element.closest('.card,dialog,[role=dialog],article,section') || element.closest('main');
                  if (!surface) continue;
                  const names = groups.get(surface) || [];
                  names.push(element.getAttribute('aria-label') || element.textContent.trim());
                  groups.set(surface, names);
                }
                return { overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                  duplicates: [...groups.values()].filter(names => names.length > 1) };
              });
              if (shots) {
                const slug = path.replace(/[^a-zA-Z0-9]+/g, '-').replace(/^-|-$/g, '') || 'home';
                await page.screenshot({ path: `${shots}/${site}-${slug}-${theme}-${width}.png` });
              }
              const audit = await new AxeBuilder({ page }).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa']).analyze();
              const issues = audit.violations.map(v => ({ id: v.id, nodes: v.nodes.map(n => n.target) }));
              assert.ok(!issues.length && layout.overflow === 0 && !layout.duplicates.length,
                JSON.stringify({ ...layout, issues }));
              console.log('PASS', label);
            } catch (error) {
              failures++;
              console.log('FAIL', label, error.message);
            }
          }
        } finally { await context.close(); }
      }
    }
  }
} finally { await browser.close(); }
assert.equal(failures, 0, 'route/theme/viewport failures');
