import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright-core');
const AxeBuilder = process.env.RUN_AXE === '1' ? require('@axe-core/playwright').AxeBuilder : null;
const axeFailures = [];

async function checkAxe(page, label, width) {
  if (!AxeBuilder) return;
  const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
  for (const issue of violations) {
    const targets = issue.nodes.slice(0, 5).map((node) => `${node.target.join(' ')}: ${node.failureSummary}`);
    axeFailures.push(`${label}: ${issue.id} (${issue.nodes.length}) ${targets.join(', ')}`);
  }
}

const E2E_BASE_URL = process.env.E2E_BASE_URL || 'http://shop.local:8090';
const shop = process.env.SHOP_ORIGIN || process.env.SHOP_BASE || E2E_BASE_URL;
const admin = process.env.ADMIN_ORIGIN || process.env.ADMIN_BASE || 'http://admin.shop.local:8090';
const vendor = process.env.VENDOR_ORIGIN || process.env.VENDOR_BASE || 'http://seller.shop.local:8094';
const brand = process.env.BRAND_KEY || 'mkt';
const resolutions = [320, 360, 390, 1280];
const seller = { id: 1, status: 'draft', status_fa: 'پیش‌نویس' };
const details = {
  profile: seller,
  identity: { entity_type: 'person', first_name: '', last_name: '', company_name: '', company_national_id: '', company_reg_no: '' },
  sections: Object.fromEntries(['identity', 'store', 'licenses', 'finance', 'operations'].map((name) => [
    name, { editable: true, complete: false, missing: [], review: null },
  ])),
};
const orderStats = {
  revenue_by_day: Array.from({ length: 14 }, (_, i) => ({
    day: `2026-11-${String(i + 1).padStart(2, '0')}`,
    total: i * 1000,
  })),
};

const args = process.env.LOCAL_COMPOSE === '1'
  ? ['--no-proxy-server', `--host-resolver-rules=${[shop, admin, vendor].map((url) => `MAP ${new URL(url).hostname} 127.0.0.1`).join(', ')}`]
  : [];
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, args });

async function assertWidth(page, label) {
  const { actual, expected } = await page.evaluate(() => ({
    actual: document.documentElement.scrollWidth,
    expected: document.documentElement.clientWidth,
  }));
  assert.equal(actual, expected, label);
}

try {
  for (const theme of ['light', 'dark']) {
    for (const width of resolutions) {
      const mobile = width <= 600;
      const context = await browser.newContext({
        viewport: { width, height: 850 }, colorScheme: theme, reducedMotion: 'reduce',
        isMobile: mobile, hasTouch: mobile, deviceScaleFactor: mobile ? 2 : 1,
      });
      try {
        await context.addInitScript(({ adminOrigin, vendorOrigin, key, theme }) => {
          localStorage.setItem(`${key}_theme`, theme);
          const adminPage = location.origin === adminOrigin;
          if (adminPage || location.origin === vendorOrigin) {
            const payload = btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 3600 }));
            const fixture = `fixture.${payload}.fixture`;
            localStorage.setItem(`${key}_${adminPage ? '' : 'vendor_'}auth`, JSON.stringify({
              access_token: fixture, refresh_token: fixture, role: adminPage ? 'super_admin' : 'customer', user_id: 1,
            }));
          }
        }, { adminOrigin: admin, vendorOrigin: vendor, key: brand, theme });
        const page = await context.newPage();
        await page.route(`${admin}/api/**`, (route) => {
          const { pathname } = new URL(route.request().url());
          const fixtures = {
            '/api/orders/admin/stats': orderStats,
            '/api/catalog/admin/products': {
              items: [{ id: 1, name_fa: 'کالای آزمون', sku: 'QA-TEST', price_toman: 5000, stock: 2, is_active: true }],
              total: 1, pages: 1, page: 1,
            },
          };
          return route.fulfill({ json: fixtures[pathname] || {} });
        });
        await page.route(`${vendor}/api/vendor/me**`, (route) => route.fulfill({
          json: route.request().url().endsWith('/onboarding') ? details : seller,
        }));

        await page.route(`${shop}/api/catalog/site`, (route) => route.fulfill({ json: { site: {
          name: 'فروشگاه آزمون',
          footer: { columns: [{ title: 'راهنمای خرید', links: [{ label: 'پشتیبانی', href: '/support' }] }] },
        } } }));
        await page.goto(shop);
        await page.getByRole('main').waitFor();
        await assertWidth(page, `storefront ${theme} ${width}`);
        assert.equal(await page.locator('.ft-badges').count(), 0, 'storefront badges require explicit opt-in');
        if (width < 900) {
          const headerFits = await page.locator('.header-actions').evaluate((actions) => {
            const right = actions.getBoundingClientRect().right;
            const left = actions.getBoundingClientRect().left;
            return left >= 0 && right <= document.documentElement.clientWidth && actions.scrollWidth <= actions.clientWidth;
          });
          assert.ok(headerFits, `storefront header ${theme} ${width}`);
          await page.locator('.bottom-nav').getByRole('button', { name: 'جست‌وجو' }).click();
          await page.getByRole('dialog', { name: 'جستجوی کالا' }).waitFor();
          await page.keyboard.press('Escape');
        }

        const footerColumn = page.locator('.footer-disclosure').first();
        await footerColumn.waitFor();
        const header = page.locator('.site-header');
        assert.equal(await header.evaluate((node) => /[🌙☀🔔♡⇄🛒]/u.test(node.textContent || '')), false);
        if (width <= 600) {
          const summary = footerColumn.locator('summary');
          assert.equal(await footerColumn.evaluate((node) => node.open), false);
          await summary.tap();
          assert.equal(await footerColumn.evaluate((node) => node.open), true);
          await summary.focus();
          await summary.press('Enter');
          assert.equal(await footerColumn.evaluate((node) => node.open), false);
          await summary.press('Enter');
          assert.equal(await footerColumn.evaluate((node) => node.open), true);
          await assertWidth(page, `expanded footer ${theme} ${width}`);
        }
        await checkAxe(page, `storefront ${theme}`, width);
        await page.goto(`${shop}/login-required?reason=wishlist&next=%2Fwishlist`);
        await page.getByRole('heading', { name: 'ورود یا ثبت‌نام' }).waitFor();
        await page.getByText('برای ذخیره علاقه‌مندی‌ها باید وارد حساب شوید یا ثبت‌نام کنید.').waitFor();
        await assertWidth(page, `login ${theme} ${width}`);
        await checkAxe(page, `login ${theme}`, width);

        await page.goto(admin);
        await page.locator('.chart-bar').nth(13).waitFor();
        assert.equal(await page.locator('html').getAttribute('data-theme'), theme);
        await assertWidth(page, `admin dashboard ${theme} ${width}`);
        const visibleDays = await page.locator('.chart-labels span:visible').count();
        assert.equal(visibleDays, width < 400 ? 7 : 14, 'chart day labels adapt to the viewport');

        await checkAxe(page, `admin dashboard ${theme}`, width);
        await page.goto(`${admin}/products`);
        await page.getByRole('checkbox', { name: 'انتخاب کالای آزمون' }).waitFor();
        await assertWidth(page, `admin products ${theme} ${width}`);
        const productTable = page.locator('.admin-products-table').first();
        assert.equal(await productTable.evaluate((table) => getComputedStyle(table).display), width < 600 ? 'block' : 'table');
        await checkAxe(page, `admin products ${theme}`, width);
        await page.goto(`${vendor}/onboarding`);
        await page.locator('.ob-steps').waitFor();
        await assertWidth(page, `vendor onboarding ${theme} ${width}`);
        if (width < 900) await page.getByRole('button', { name: 'منو', exact: true }).click();
        await page.getByRole('navigation', { name: 'منوی پنل' }).getByRole('link', { name: 'وضعیت فروشگاه' }).waitFor();
        assert.equal(await page.locator('#vendor-nav a').count(), 1, 'pending seller sees the status link');
        await checkAxe(page, `vendor onboarding ${theme}`, width);
        console.log(`PASS ${theme} ${width}px`);
      } finally {
        await context.close();
      }
    }
  }
} finally {
  await browser.close();
}

assert.equal(axeFailures.length, 0, axeFailures.join('\n'));
