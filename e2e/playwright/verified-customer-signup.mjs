import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { randomInt, randomUUID } from 'node:crypto';

const { chromium } = createRequire(import.meta.url)('playwright-core');
const shop = process.env.SHOP_ORIGIN || 'http://127.0.0.1:3100';
const auth = process.env.AUTH_ORIGIN || 'http://127.0.0.1:3110';
const phone = process.env.SIGNUP_TEST_PHONE || `091212300${String(randomInt(100)).padStart(2, '0')}`;
const email = `qa.signup.${randomUUID()}@example.com`;
const password = randomUUID();
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
const context = await browser.newContext();
const page = await context.newPage();

await context.route(`${shop}/api/auth/**`, async (route) => {
  const path = new URL(route.request().url()).pathname.slice('/api/auth'.length);
  await route.fulfill({ response: await route.fetch({ url: auth + path }) });
});

async function submit(path, locator) {
  const [response] = await Promise.all([
    page.waitForResponse((response) => new URL(response.url()).pathname === `/api/auth${path}`),
    locator.click(),
  ]);
  assert.equal(response.status(), 200, path);
  return response.json();
}

async function signUp(identifier, input) {
  await page.locator(input).fill(identifier);
  assert.equal(await page.locator('input[type=password]').count(), 0);
  await submit('/register/verified/request', page.getByRole('button', { name: 'دریافت کد' }));
  await page.locator('#otp-code').waitFor();
  assert.equal(await page.locator('input[type=password]').count(), 0);
  const proof = await submit('/register/verified/verify', page.getByRole('button', { name: 'تأیید کد' }));
  assert.ok(proof.ticket);
  assert.equal(proof.access_token, undefined);
  await page.locator('#pass').fill(password);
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
  await submit('/account/identifiers/request', page.locator('form:has(#add-id) button[type=submit]'));
  const added = await submit('/account/identifiers/verify', page.locator('form:has(input[autocomplete="one-time-code"]) button[type=submit]'));
  assert.equal(added.id, account.user_id);
  assert.equal(added.email_verified, true);
  console.log('PASS phone verification before password; email linked and verified');

  for (const [label, identifier] of [['phone', phone], ['email', email]]) {
    for (const method of ['password', 'otp']) {
      await page.evaluate(() => localStorage.clear());
      await page.goto(`${shop}/login`);
      let tokens;
      if (method === 'password') {
        await page.locator('#ident').fill(identifier);
        await page.locator('#pass').fill(password);
        tokens = await submit('/login', page.locator('form:has(#ident) button[type=submit]'));
      } else {
        await page.getByRole('button', { name: 'کد یک‌بارمصرف', exact: true }).click();
        await page.locator('#otp-identifier').fill(identifier);
        await submit('/otp/request', page.getByRole('button', { name: 'دریافت کد' }));
        tokens = await submit('/otp/verify', page.locator('form:has(#otp-code) button[type=submit]'));
      }
      assert.equal(tokens.user_id, account.user_id);
      await page.waitForURL('**/account');
      console.log(`PASS ${label} + ${method}`);
    }
  }

  await page.evaluate(() => localStorage.clear());
  await page.goto(`${shop}/login?mode=register`);
  await page.getByRole('group', { name: 'روش ثبت‌نام' }).getByRole('button', { name: /ایمیل/ }).click();
  const emailAccount = await signUp(`qa.signup.${randomUUID()}@example.com`, '#email');
  assert.notEqual(emailAccount.user_id, account.user_id);
  await page.waitForURL('**/account');
  console.log('PASS email verification before password');
} finally {
  await browser.close();
}
