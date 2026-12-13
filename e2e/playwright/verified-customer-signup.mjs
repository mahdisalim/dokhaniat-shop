import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { randomInt, randomUUID } from 'node:crypto';
import { mkdir } from 'node:fs/promises';
import path from 'node:path';

// Run against a disposable dev auth database with OTP echo allowlisted for QA and no resend cooldown.
const { chromium } = createRequire(import.meta.url)('playwright-core');
const shop = process.env.SHOP_ORIGIN || 'http://127.0.0.1:3100';
const auth = process.env.AUTH_ORIGIN || (process.env.AUTH_VIA_GATEWAY === '1'
  ? new URL('/api/auth', shop).toString().replace(/\/$/, '')
  : 'http://127.0.0.1:3110');
const width = Number(process.env.SIGNUP_VIEWPORT || 390);
const mobile = width < 600;
const phone = process.env.SIGNUP_TEST_PHONE || `0912123${String(randomInt(10000)).padStart(4, '0')}`;
const email = `qa.signup.${randomUUID()}@example.com`;
const password = randomUUID();
const screenshotDir = process.env.SIGNUP_SCREENSHOT_DIR;
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
const context = await browser.newContext({
  viewport: { width, height: mobile ? 844 : 900 }, deviceScaleFactor: mobile ? 2 : 1, isMobile: mobile, hasTouch: mobile,
});
const page = await context.newPage();
const activate = (locator) => mobile ? locator.tap() : locator.click();

if (process.env.AUTH_VIA_GATEWAY !== '1') await context.route(`${shop}/api/auth/**`, async (route) => {
  const requestUrl = new URL(route.request().url());
  const path = requestUrl.pathname.slice('/api/auth'.length) + requestUrl.search;
  await route.fulfill({ response: await route.fetch({ url: auth + path }) });
});

async function submit(path, locator) {
  const [response] = await Promise.all([
    page.waitForResponse((response) => new URL(response.url()).pathname === `/api/auth${path}`),
    activate(locator),
  ]);
  assert.equal(response.status(), 200, path);
  return response.json();
}

async function signUp(identifier, input) {
  await page.locator(input).fill(identifier);
  assert.equal(await page.locator('input[type=password]').count(), 0);
  const issued = await submit('/register/verified/request', page.getByRole('button', { name: 'دریافت کد' }));
  assert.match(issued.dev_code ?? '', /^\d{6}$/, 'Configure dev OTP echo for the test identifiers');
  await page.locator('#otp-code').waitFor();
  await page.locator('#otp-code').fill(issued.dev_code);
  assert.equal(await page.locator('input[type=password]').count(), 0);
  const proof = await submit('/register/verified/verify', page.getByRole('button', { name: 'تأیید کد' }));
  assert.ok(proof.ticket);
  assert.equal(proof.access_token, undefined);
  await page.locator('#pass').fill(password);
  assert.equal(await page.locator('button[type=submit]').isDisabled(), true, 'terms checkbox is required');
  assert.equal(await page.locator('a[href="/terms"][target="_blank"]').count(), 1);
  await page.locator('#accept-terms').check();
  assert.equal(await page.locator('button[type=submit]').isDisabled(), false);
  const account = await submit('/register/verified/complete', page.getByRole('button', { name: 'ساخت حساب' }));
  assert.ok(account.user_id);
  return account;
}

try {
  await page.goto(`${shop}/login?mode=register&next=%2Faccount%2Fprofile`);
  const account = await signUp(phone, '#phone');
  await page.waitForURL('**/account/profile');
  await page.getByRole('button', { name: /افزودن ایمیل/ }).click();
  await page.locator('#add-id').fill(email);
      const emailCode = await submit('/account/identifiers/request', page.locator('form:has(#add-id) button[type=submit]'));
  assert.match(emailCode.dev_code ?? '', /^\d{6}$/, 'Configure dev OTP echo for the test identifiers');
  await page.locator('form:has(input[autocomplete="one-time-code"]) input[autocomplete="one-time-code"]').fill(emailCode.dev_code);
  const added = await submit('/account/identifiers/verify', page.locator('form:has(input[autocomplete="one-time-code"]) button[type=submit]'));
  assert.equal(added.id, account.user_id);
  assert.equal(added.email_verified, true);
  console.log('PASS phone verification before password; email linked and verified');

  for (const [label, identifier] of [['phone', phone], ['email', email]]) {
    for (const method of ['password', 'otp']) {
      await page.evaluate(() => localStorage.clear());
      const inline = label === 'email';
      const target = inline ? '/consult?topic=qa' : '/login';
      await page.goto(shop + target);
      let tokens;
      if (method === 'password') {
        await page.locator('#ident').fill(identifier);
        await page.locator('#pass').fill(password);
        tokens = await submit('/login', page.locator('form:has(#ident) button[type=submit]'));
      } else {
        await page.getByRole('button', { name: 'کد یک‌بارمصرف', exact: true }).click();
        await page.locator('#otp-identifier').fill(identifier);
        const issued = await submit('/otp/request', page.getByRole('button', { name: 'دریافت کد' }));
        assert.match(issued.dev_code ?? '', /^\d{6}$/, 'Configure dev OTP echo for the test identifiers');
        await page.locator('#otp-code').fill(issued.dev_code);
        tokens = await submit('/otp/verify', page.locator('form:has(#otp-code) button[type=submit]'));
      }
      assert.equal(tokens.user_id, account.user_id);
      if (inline) {
        await page.locator('#gate-title').waitFor({ state: 'hidden' });
        assert.equal(page.url(), shop + target, 'Inline email login must preserve the page and query');
      } else {
        await page.waitForURL('**/account');
      }
      const authKey = (process.env.BRAND_KEY || 'mkt') + '_auth';
      const persisted = await page.evaluate((key) => JSON.parse(localStorage.getItem(key)), authKey);
      assert.equal(persisted?.user_id, account.user_id, 'browser session must belong to the verified customer');
      assert.ok(persisted?.access_token, 'browser session token must be present');
      if (!inline) {
        await page.reload();
        await page.waitForURL('**/account');
        const afterReload = await page.evaluate((key) => JSON.parse(localStorage.getItem(key)), authKey);
        assert.equal(afterReload?.user_id, account.user_id, 'customer session survives page reload');
      }
      console.log(`PASS ${label} + ${method}`);
    }
  }

  for (const [channel, identifier] of [['phone', phone], ['email', email]]) {
    const passwordLogin = await context.request.post(auth + '/login', { data: { identifier, password } });
    assert.equal(passwordLogin.status(), 200);
    assert.equal((await passwordLogin.json()).user_id, account.user_id);
    const requested = await context.request.post(auth + '/otp/request', { data: { identifier, purpose: 'login' } });
    assert.equal(requested.status(), 200);
    const code = (await requested.json()).dev_code;
    assert.match(code, /^\d{6}$/);
    const verified = await context.request.post(auth + '/otp/verify', { data: { identifier, purpose: 'login', code } });
    assert.equal(verified.status(), 200);
    assert.equal((await verified.json()).user_id, account.user_id);
    console.log(`PASS direct API ${channel} plus password and OTP return the same customer`);
  }

  // The integration job supplies a stocked retail SKU from its disposable catalog.
  const retailProduct = Number(process.env.SIGNUP_CHECKOUT_PRODUCT_ID);
  if (retailProduct) {
    const authKey = (process.env.BRAND_KEY || 'mkt') + '_auth';
    const bundle = await page.evaluate((key) => JSON.parse(localStorage.getItem(key)), authKey);
    assert.equal(bundle.user_id, account.user_id);
    const headers = { Authorization: 'Bearer ' + bundle.access_token };
    const slug = process.env.SIGNUP_CHECKOUT_PRODUCT_SLUG;
    if (slug) {
      await page.goto(`${shop}/product/${encodeURIComponent(slug)}`);
      const [added] = await Promise.all([
        page.waitForResponse((response) => response.url().includes('/orders/cart/items') && response.request().method() === 'POST'),
        activate(page.locator('button.btn.lg').first()),
      ]);
      assert.equal(added.status(), 200, 'UI add-to-cart ' + added.status());
      await page.locator('.mini-cart.open').waitFor();
    } else {
      const cart = await context.request.post(shop + '/api/orders/cart/items', {
        headers, data: { product_id: retailProduct, qty: 1 },
      });
      assert.ok(cart.ok(), 'retail cart ' + cart.status());
    }
    const persistedCart = await context.request.get(shop + '/api/orders/cart', { headers });
    assert.ok(persistedCart.ok(), 'read retail cart ' + persistedCart.status());
    assert.ok((await persistedCart.json()).items.some((item) => item.product_id === retailProduct), 'retail product persisted in the customer cart');
    if (screenshotDir) {
      await mkdir(screenshotDir, { recursive: true });
      await page.goto(shop + '/cart?channel=retail');
      await page.screenshot({ path: path.join(screenshotDir, `retail-cart-${width}.png`), fullPage: true });
    }
    const address = await context.request.post(shop + '/api/orders/addresses', {
      headers, data: { full_name: 'مشتری آزمون', phone, city: 'تهران', line1: 'نشانی آزمایشی خرید', postal_code: '1234567890', is_default: true },
    });
    assert.ok(address.ok(), 'shipping address ' + address.status());
    await page.goto(shop + '/checkout');
    await page.getByText('مشتری آزمون', { exact: false }).first().waitFor();
    await Promise.all([page.waitForResponse(r => r.url().includes('/orders/checkout/delivery-options') && r.ok()),
      activate(page.getByRole('button', { name: 'ادامه' }))]);
    await activate(page.getByRole('button', { name: 'ادامه' }));
    const age = page.locator('input[type=checkbox]');
    if (await age.count()) await age.first().check();
    const orderResponse = page.waitForResponse(r => new URL(r.url()).pathname === '/api/orders/checkout');
    await activate(page.getByRole('button', { name: 'پرداخت', exact: true }));
    const order = await orderResponse;
    assert.ok(order.ok(), 'checkout ' + order.status());
    const orderId = (await order.json()).id;
    await page.waitForURL('**/payment?order_id=' + orderId);
    await page.locator('#gw').selectOption('fake');
    await activate(page.locator('button.btn.lg.block'));
    await page.waitForURL(url => url.origin === new URL(shop).origin && url.searchParams.has('paid'));
    const paid = await context.request.get(shop + '/api/orders/orders/' + orderId, { headers });
    assert.ok(paid.ok() && (await paid.json()).paid_at);
    console.log(`PASS ${width}px same verified customer added retail product and completed fake checkout`);
  }

  await page.evaluate(() => localStorage.clear());
  await page.goto(`${shop}/login?mode=register`);
  await page.getByRole('group', { name: 'روش ثبت‌نام' }).getByRole('button', { name: /ایمیل/ }).click();
  const emailAccount = await signUp(`qa.signup.${randomUUID()}@example.com`, '#email');
  assert.notEqual(emailAccount.user_id, account.user_id);
  await page.waitForURL('**/account');
  console.log('PASS email verification before password');

  const direct = await context.request.post(auth + '/register', {
    data: { email: `qa.signup.legacy.${randomUUID()}@example.com`, password },
  });
  assert.equal(direct.status(), 422);
  assert.equal((await direct.json()).detail.code, 'verified_signup_required');
  console.log('PASS the retired registration route cannot create a fresh account');

  const legacyEmail = process.env.LEGACY_CUSTOMER_EMAIL;
  const legacyPassword = process.env.LEGACY_CUSTOMER_PASSWORD;
  if (legacyEmail && legacyPassword) {
    await page.evaluate(() => localStorage.clear());
    await page.goto(`${shop}/login`);
    await page.locator('#ident').fill(legacyEmail);
    await page.locator('#pass').fill(legacyPassword);
    const denied = page.waitForResponse((response) => new URL(response.url()).pathname === '/api/auth/login');
    const resent = page.waitForResponse((response) => new URL(response.url()).pathname === '/api/auth/register/resend');
    await page.locator('form:has(#ident) button[type=submit]').click();
    assert.equal((await denied).status(), 403);
    const resendResponse = await resent;
    assert.equal(resendResponse.status(), 200);
    const code = (await resendResponse.json()).dev_code;
    assert.match(code ?? '', /^\d{6}$/);
    await page.locator('#otp-code').fill(code);
    const legacyAccount = await submit('/register/verify', page.locator('form:has(#otp-code) button[type=submit]').first());
    await page.waitForURL('**/account');

    await page.evaluate(() => localStorage.clear());
    await page.goto(`${shop}/login`);
    await page.locator('#ident').fill(legacyEmail);
    await page.locator('#pass').fill(legacyPassword);
    const legacyLogin = await submit('/login', page.locator('form:has(#ident) button[type=submit]'));
    assert.equal(legacyLogin.user_id, legacyAccount.user_id);
    await page.waitForURL('**/account');
    console.log('PASS pending legacy email verification and subsequent password login');
  } else {
    console.log('SKIP legacy account browser case: provide an unverified legacy email account in the disposable auth database');
  }
} finally {
  await context.unrouteAll({ behavior: 'wait' });
  await browser.close();
}
