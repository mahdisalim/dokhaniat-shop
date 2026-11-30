import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';

const { chromium } = createRequire(import.meta.url)('playwright-core');
const fixture = JSON.parse(await readFile(process.env.PHASE2C_FIXTURE, 'utf8'));
const shop = process.env.SHOP_ORIGIN;
assert.ok(['localhost','127.0.0.1'].includes(new URL(shop).hostname));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
try {
  for (const theme of ['light', 'dark']) {
    const context = await browser.newContext({ viewport: { width: 360, height: 800 }, isMobile: true, hasTouch: true, colorScheme: theme });
    await context.addInitScript(({ bundle, theme }) => {
      localStorage.setItem('mkt_auth', JSON.stringify(bundle));
      localStorage.setItem('mkt_theme', theme);
    }, { bundle: fixture.bundle, theme });
    const page = await context.newPage();
    await page.goto(shop + '/account/business?vendor=' + fixture.vendorId);
    await page.locator('summary').filter({ hasText: 'هویت و مجوز' }).tap();
    const national = page.getByLabel('کد ملی', { exact: true });
    await national.fill('۱۱۱۱۱۱۱۱۱۱');
    await page.getByText('کد ملی یا شناسهٔ ملی معتبر نیست').waitFor();
    assert.ok(await page.getByRole('button', { name: 'ذخیره و ادامهٔ درخواست' }).isDisabled());
    await national.fill('');
    await page.locator('#license-expiry-y').selectOption('1406');
    await page.locator('#license-expiry-m').selectOption('1');
    await page.locator('#license-expiry-d').selectOption('3');
    const changed = page.waitForResponse(r => r.url().endsWith('/orders/b2b/me') && r.request().method() === 'PUT' && r.ok());
    await page.getByLabel('شهر', { exact: true }).fill('شهر آزمون ' + (theme === 'light' ? 'الف' : 'ب'));
    const saved = await (await changed).json();
    assert.equal(saved.license_expires_at, '2027-03-23');
    assert.match(saved.city, /شهر آزمون/);
    await page.reload();
    await page.locator('summary').filter({ hasText: 'هویت و مجوز' }).tap();
    assert.equal(await page.locator('#license-expiry-y').inputValue(), '1406');
    await page.getByRole('button', { name: 'ذخیره و ادامهٔ درخواست' }).tap();
    const dialog = page.getByRole('dialog');
    await dialog.waitFor();
    await dialog.getByRole('button', { name: 'پیش‌نمایش مدرک' }).tap();
    await dialog.locator('iframe[title="پیش‌نمایش مدرک"],img[alt="پیش‌نمایش مدرک"]').waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 360);
    console.log('PASS invalid ID, serialized autosave, Jalali date persisted after reload and private document preview', theme);
    await context.close();
  }
} finally { await browser.close(); }
