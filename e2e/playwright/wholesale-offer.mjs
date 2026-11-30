import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const { chromium } = createRequire(import.meta.url)('playwright-core');
const vendor = process.env.VENDOR_ORIGIN || 'http://127.0.0.1:3102';
const brand = process.env.BRAND_KEY || 'mkt';
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
const seller = {
  status: 'approved', status_fa: 'تأیید شده', can_sell: true, sales_mode: 'wholesale_only',
  wholesale_enabled: true, delivery_modes: ['vendor_direct'],
};
const product = { id: 1, name_fa: 'کالای آزمایشی', sku: 'QA-OFFER', price_toman: 2000 };

try {
  for (const theme of ['light', 'dark']) {
    const context = await browser.newContext({ viewport: { width: 360, height: 850 }, colorScheme: theme });
    await context.addInitScript(({ brand, theme }) => {
      const fixture = `fixture.${btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 3600 }))}.fixture`;
      localStorage.setItem(`${brand}_vendor_auth`, JSON.stringify({
        access_token: fixture, refresh_token: fixture, role: 'vendor', user_id: 1,
      }));
      localStorage.setItem(`${brand}_theme`, theme);
    }, { brand, theme });
    const page = await context.newPage();
    let payload;
    await page.route(`${vendor}/api/vendor/**`, (route) => {
      const request = route.request();
      const path = new URL(request.url()).pathname.replace('/api/vendor', '');
      if (path === '/offers' && request.method() === 'POST') {
        payload = request.postDataJSON();
        return route.fulfill({ json: { ...payload, id: 1 } });
      }
      const fixtures = {
        '/me': seller,
        '/me/wholesale': { default_pack_unit: 'carton', default_units_per_pack: 10 },
        '/products/search': [product],
        '/offers': [],
      };
      return route.fulfill({ json: fixtures[path] || {} });
    });
    await page.goto(`${vendor}/offers`);
    await page.getByRole('textbox', { name: 'جست‌وجوی کالا' }).fill(product.sku);
    await page.getByRole('button', { name: new RegExp(product.name_fa) }).click();
    assert.equal(await page.getByText('قیمت خرده (تومان)', { exact: true }).count(), 0);
    const form = page.getByRole('group', { name: 'فروش عمده' });
    await form.getByLabel('تعداد در کارتن').fill('10');
    await form.getByLabel('حداقل کارتن').fill('5');
    await form.getByLabel('قیمت هر کارتن (تومان)').fill('1200');
    await page.getByLabel('موجودی شما').fill('240');
    await form.getByRole('button', { name: 'قیمت پله‌ای برای تعداد بیشتر' }).click();
    await form.getByLabel('از کارتن').fill('10');
    await form.getByLabel('قیمت هر کارتن (تومان)').last().fill('1100');
    assert.ok(await form.getByText(/۲۴ کارتن/).isVisible());
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 360);
    const [saved] = await Promise.all([
      page.waitForResponse((response) => response.url().endsWith('/api/vendor/offers') && response.request().method() === 'POST'),
      page.getByRole('button', { name: 'ثبت پیشنهاد' }).click(),
    ]);
    assert.equal(saved.status(), 200);
    assert.equal(payload.sale_mode, 'wholesale');
    assert.equal(payload.price_toman, undefined);
    assert.deepEqual(payload.tiers, [{ min_qty: 5, price_toman: 1200 }, { min_qty: 10, price_toman: 1100 }]);
    console.log(`PASS wholesale-only offer, pack tiers and 360px ${theme} viewport`);
    await context.close();
  }
} finally {
  await browser.close();
}
