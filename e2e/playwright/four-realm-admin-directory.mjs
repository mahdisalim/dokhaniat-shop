import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const { chromium } = createRequire(import.meta.url)('playwright-core');
const origin = process.env.ADMIN_ORIGIN;
const email = process.env.ADMIN_E2E_EMAIL;
const password = process.env.ADMIN_E2E_PASSWORD;
const phone = process.env.FOUR_REALM_TEST_PHONE || '+989120001234';

assert.ok(origin, 'ADMIN_ORIGIN is required');
assert.ok(email, 'ADMIN_E2E_EMAIL is required');
assert.ok(password, 'ADMIN_E2E_PASSWORD is required');

const browser = await chromium.launch({ headless: true });
try {
  for (const viewport of [
    { name: 'mobile', width: 375, height: 844, isMobile: true, hasTouch: true },
    { name: 'desktop', width: 1365, height: 900, isMobile: false, hasTouch: false },
  ]) {
    const context = await browser.newContext({
      viewport: { width: viewport.width, height: viewport.height },
      isMobile: viewport.isMobile,
      hasTouch: viewport.hasTouch,
    });
    const page = await context.newPage();
    // Wait for Next's client hydration before filling controlled React inputs. Filling
    // at DOMContentLoaded can race hydration and submit an empty identifier.
    await page.goto(new URL('/login', origin).toString(), { waitUntil: 'networkidle' });
    await page.locator('#email').fill(email);
    await page.locator('#pass').fill(password);
    assert.equal(await page.locator('#email').inputValue(), email, `${viewport.name}: admin email input value`);
    const loginResponsePromise = page.waitForResponse((response) =>
      response.url().includes('/api/auth/admin/login') && response.request().method() === 'POST',
    );
    await page.locator('button[type="submit"]').click();
    const loginResponse = await loginResponsePromise;
    assert.equal(loginResponse.request().postDataJSON()?.email, email, `${viewport.name}: admin login email payload`);
    if (loginResponse.status() !== 200) {
      const detail = (await loginResponse.text()).slice(0, 500);
      throw new Error(`${viewport.name}: admin login through the gateway returned ${loginResponse.status()}: ${detail}`);
    }
    await page.waitForURL((url) => url.pathname === '/', { timeout: 15_000 });
    await page.goto(new URL('/users', origin).toString(), { waitUntil: 'domcontentloaded' });

    const realmSelect = page.locator('select[aria-label]').first();
    const search = page.locator('div.card.row input[aria-label]').first();
    const readRealm = async (realm, query, expectedRole) => {
      await realmSelect.selectOption(realm);
      const responsePromise = page.waitForResponse((candidate) => {
        const url = new URL(candidate.url());
        return url.pathname === '/api/auth/admin/users'
          && url.searchParams.get('realm') === realm
          && url.searchParams.get('q') === query;
      }, { timeout: 15_000 });
      await search.fill(query);
      const response = await responsePromise;
      assert.equal(response.status(), 200, `${viewport.name}: ${realm} directory request`);
      const items = await response.json();
      const row = items.find((user) => user.role === expectedRole
        && (realm === 'admin' ? user.email === query : user.phone === query));
      assert.ok(row, `${viewport.name}: ${realm} directory returned its matching account`);
      assert.equal(row.realm, realm, `${viewport.name}: ${realm} account is realm-tagged`);
      return row;
    };

    const ids = {};
    ids.customer = (await readRealm('customer', phone, 'customer')).id;
    ids.creator = (await readRealm('creator', phone, 'content_creator')).id;
    ids.seller = (await readRealm('seller', phone, 'vendor')).id;
    ids.admin = (await readRealm('admin', email, 'super_admin')).id;
    assert.equal(ids.customer, ids.creator, 'the test accounts should intentionally reuse numeric ids');
    assert.equal(ids.creator, ids.seller, 'the test accounts should intentionally reuse numeric ids');

    console.log(JSON.stringify({ viewport: viewport.name, realms: Object.keys(ids), directory: 'passed' }));
    await context.close();
  }
} finally {
  await browser.close();
}
