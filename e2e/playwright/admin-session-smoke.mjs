import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { chromium } from 'playwright';

const origin = process.env.ADMIN_ORIGIN;
const email = process.env.ADMIN_E2E_EMAIL;
const password = process.env.ADMIN_E2E_PASSWORD;
const screenshotDir = process.env.ADMIN_SCREENSHOT_DIR;

assert.ok(origin, 'ADMIN_ORIGIN is required');
assert.ok(email, 'ADMIN_E2E_EMAIL is required');
assert.ok(password, 'ADMIN_E2E_PASSWORD is required');

if (screenshotDir) fs.mkdirSync(screenshotDir, { recursive: true });

const viewports = [
  { name: 'mobile', width: 375, height: 844, isMobile: true, hasTouch: true },
  { name: 'desktop', width: 1365, height: 900, isMobile: false, hasTouch: false },
];

const browser = await chromium.launch({ headless: true });
try {
  for (const viewport of viewports) {
    const context = await browser.newContext({
      viewport: { width: viewport.width, height: viewport.height },
      isMobile: viewport.isMobile,
      hasTouch: viewport.hasTouch,
    });
    const page = await context.newPage();
    const base = new URL(origin);

    await page.goto(new URL('/', origin).toString(), { waitUntil: 'domcontentloaded' });
    await page.waitForURL((url) => url.pathname === '/login', { timeout: 15_000 });
    assert.equal(new URL(page.url()).origin, base.origin, 'login redirect must stay on the admin origin');

    await page.locator('#email').fill(email);
    await page.locator('#pass').fill(password);
    const loginResponsePromise = page.waitForResponse((response) =>
      response.url().includes('/api/auth/admin/login') && response.request().method() === 'POST',
    );
    const catalogStatsPromise = page.waitForResponse((response) =>
      response.url().includes('/api/catalog/admin/stats'),
    );
    const ordersStatsPromise = page.waitForResponse((response) =>
      response.url().includes('/api/orders/admin/stats'),
    );
    await page.locator('button[type="submit"]').click();

    const loginResponse = await loginResponsePromise;
    assert.equal(loginResponse.status(), 200, 'admin login through the gateway should succeed');
    const loginBody = await loginResponse.json();
    assert.ok(['super_admin', 'admin'].includes(loginBody.role), 'server must return an admin role');
    assert.ok(loginBody.access_token, 'server must issue an access token');
    assert.ok(loginBody.refresh_token, 'server must issue a refresh token');

    await page.waitForURL((url) => url.pathname === '/', { timeout: 15_000 });
    const [catalogStats, ordersStats] = await Promise.all([catalogStatsPromise, ordersStatsPromise]);
    assert.equal(catalogStats.status(), 200, 'authenticated catalog stats should load');
    assert.equal(ordersStats.status(), 200, 'authenticated order stats should load');

    const session = await page.evaluate(() => {
      const raw = localStorage.getItem('mkt_auth');
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return {
        hasAccessToken: typeof parsed.access_token === 'string' && parsed.access_token.length > 0,
        hasRefreshToken: typeof parsed.refresh_token === 'string' && parsed.refresh_token.length > 0,
        role: parsed.role,
      };
    });
    assert.deepEqual(session, {
      hasAccessToken: true,
      hasRefreshToken: true,
      role: loginBody.role,
    }, 'the existing namespaced browser session should be saved without exposing its tokens');

    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForURL((url) => url.pathname === '/', { timeout: 15_000 });
    assert.equal(
      await page.evaluate(() => Boolean(localStorage.getItem('mkt_auth'))),
      true,
      'the signed-in admin session should survive a page reload',
    );
    const dimensions = await page.evaluate(() => ({
      viewport: document.documentElement.clientWidth,
      content: document.documentElement.scrollWidth,
    }));
    assert.ok(dimensions.content <= dimensions.viewport + 1, `${viewport.name} dashboard should not overflow horizontally`);

    if (screenshotDir) {
      await page.screenshot({ path: path.join(screenshotDir, `admin-dashboard-${viewport.name}.png`), fullPage: true });
    }

    await page.evaluate(() => localStorage.removeItem('mkt_auth'));
    await page.goto(new URL('/', origin).toString(), { waitUntil: 'domcontentloaded' });
    await page.waitForURL((url) => url.pathname === '/login', { timeout: 15_000 });

    console.log(JSON.stringify({
      viewport: viewport.name,
      dimensions,
      login: 'passed',
      adminApiStats: 'passed',
      reloadSession: 'passed',
      clearedSessionGuard: 'passed',
    }));
    await context.close();
  }
} finally {
  await browser.close();
}
