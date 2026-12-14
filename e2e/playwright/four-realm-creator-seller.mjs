import assert from 'node:assert/strict';
import { lookup, resolve4 } from 'node:dns/promises';
import { readFile } from 'node:fs/promises';
import { chromium } from 'playwright-core';

const origin = {
  shop: process.env.SHOP_ORIGIN,
  admin: process.env.ADMIN_ORIGIN,
  creator: process.env.CREATOR_ORIGIN,
  seller: process.env.SELLER_ORIGIN,
};
const phone = process.env.REALM_BROWSER_PHONE;
const password = process.env.REALM_BROWSER_PASSWORD;
const runTag = process.env.REALM_BROWSER_RUN_TAG || 'local';
const expectedAddress = {
  shop: process.env.CORE_GATEWAY_IP,
  admin: process.env.CORE_GATEWAY_IP,
  creator: process.env.CORE_GATEWAY_IP,
  seller: process.env.SELLER_GATEWAY_IP,
};
for (const [name, value] of Object.entries({ ...origin, ...expectedAddress, phone, password })) {
  assert(value, 'Missing test setting: ' + name);
}

const asciiDigits = (value) => value
  .replace(/[۰-۹]/g, (digit) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(digit)))
  .replace(/[٠-٩]/g, (digit) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(digit)));

function codeFrom(text) {
  const match = asciiDigits(text || '').match(/\b\d{4,8}\b/);
  assert(match, 'The demo OTP was not shown in the UI');
  return match[0];
}

async function stored(page, key) {
  return page.evaluate((name) => Boolean(localStorage.getItem(name)), key);
}

async function logout(page, buttonName) {
  await page.getByRole('button', { name: buttonName, exact: true }).click();
  await page.waitForURL((url) => url.pathname === '/login', { timeout: 20000 });
}

const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
try {
  const resolverConfig = await readFile('/etc/resolv.conf', 'utf8');
  assert.match(resolverConfig, /127\.0\.0\.1/, 'The isolated client DNS upstream must be loopback-only');
  let publicDnsLookupSucceeded = false;
  try {
    await resolve4('example.com');
    publicDnsLookupSucceeded = true;
  } catch {}
  assert.equal(publicDnsLookupSucceeded, false, 'The isolated client unexpectedly resolved a public DNS name');
  console.log('PASS isolated client cannot resolve public DNS; panel names come from static hosts entries');

  const desktop = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: 'fa-IR' });
  const mobile = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, locale: 'fa-IR' });
  const desktopPage = await desktop.newPage();

  // This browser has a separate network namespace and uses /etc/hosts mappings to private
  // gateway-container IPs. CI sets an unavailable DNS resolver, so these routes need no DNS.
  for (const [realm, url] of Object.entries(origin)) {
    const mapped = await lookup(new URL(url).hostname, { family: 4 });
    assert.equal(mapped.address, expectedAddress[realm], realm + ' host did not resolve to its private gateway address');
    assert.notEqual(mapped.address, '127.0.0.1', realm + ' test accidentally used a loopback mapping');
    // The seller dashboard redirects unauthenticated browser sessions to /login on load.
    // Start at its login route so that the browser observes the panel response rather than
    // an expected client-side redirect cancelling the initial navigation.
    const panelUrl = new URL(realm === 'seller' ? '/login' : '/', url).toString();
    if (realm === 'seller') {
      const probe = await fetch(panelUrl, { redirect: 'manual' });
      const location = probe.headers.get('location');
      const redirectPath = location ? new URL(location, panelUrl).pathname : '';
      console.log('SELLER HTTP probe ' + JSON.stringify({
        status: probe.status,
        contentType: probe.headers.get('content-type'),
        contentDisposition: probe.headers.get('content-disposition'),
        redirectPath,
      }));
      await probe.body?.cancel();
    }
    const response = await desktopPage.goto(panelUrl, {
      waitUntil: realm === 'seller' ? 'commit' : 'domcontentloaded',
      timeout: 30000,
    });
    assert(response && response.status() < 500, realm + ' host did not serve its panel');
    assert(new URL(desktopPage.url()).hostname === new URL(url).hostname, realm + ' host routing changed the hostname');
    let panelText = '';
    for (let attempt = 0; attempt < 30 && !panelText.trim(); attempt += 1) {
      panelText = await desktopPage.locator('body').innerText().catch(() => '');
      if (!panelText.trim()) await desktopPage.waitForTimeout(500);
    }
    assert(panelText.trim().length > 0, realm + ' panel rendered an empty page');
    console.log('PASS isolated client reached ' + realm + ' panel by host name');
  }

  // Creator signup on desktop: SMS OTP, password setup, email OTP, profile submission.
  await desktopPage.goto(new URL('/login', origin.creator).toString());
  await desktopPage.getByRole('button', { name: 'ساخت حساب جدید', exact: true }).click();
  await desktopPage.locator('input[type="tel"]').fill(phone);
  await desktopPage.getByRole('button', { name: 'ارسال کد پیامکی', exact: true }).click();
  const creatorSms = await desktopPage.getByRole('status').filter({ hasText: 'کد توسعه' }).first().innerText();
  await desktopPage.getByLabel('کد پیامکی').fill(codeFrom(creatorSms));
  await desktopPage.getByRole('button', { name: 'تأیید کد', exact: true }).click();
  await desktopPage.locator('input[name="password"]').waitFor({ state: 'visible' });
  await desktopPage.locator('input[name="password"]').fill(password);
  await desktopPage.locator('#accept-terms').check();
  await Promise.all([
    desktopPage.waitForURL((url) => url.pathname === '/profile', { timeout: 30000 }),
    desktopPage.getByRole('button', { name: 'ساخت حساب', exact: true }).click(),
  ]);
  assert(await stored(desktopPage, 'mkt_creator_auth'), 'Creator session was not saved in its own browser key');
  assert(!(await stored(desktopPage, 'mkt_vendor_auth')), 'Creator panel unexpectedly stored a seller session');
  await desktopPage.getByRole('heading', { name: 'تأیید حساب', exact: true }).waitFor();
  const emailOtpResponsePromise = desktopPage.waitForResponse(
    (response) => response.url().includes('/auth/account/identifiers/request') && response.request().method() === 'POST',
    { timeout: 15000 },
  );
  // EmailStr rejects the reserved .invalid suffix; this reserved example.com address
  // remains in the devlog-only CI mail path and is never sent to a live mailbox.
  const creatorEmail = 'qa-creator-' + runTag + '@example.com';
  await desktopPage.getByLabel('ایمیل').fill(creatorEmail);
  await desktopPage.getByRole('button', { name: 'ارسال کد ایمیل', exact: true }).click();
  const emailOtpResponse = await emailOtpResponsePromise;
  const emailOtpPayload = await emailOtpResponse.json().catch(() => ({}));
  const emailOtpHasDevCode = typeof emailOtpPayload.dev_code === 'string';
  console.log(`Creator email OTP API status=${emailOtpResponse.status()} has_dev_code=${emailOtpHasDevCode} detail_type=${typeof emailOtpPayload.detail}`);
  assert.equal(emailOtpResponse.status(), 200, `Creator email OTP request failed (HTTP ${emailOtpResponse.status()})`);
  assert(emailOtpHasDevCode, 'Creator email OTP API did not return the configured disposable test code');
  const emailNotice = await desktopPage.getByRole('status').filter({ hasText: 'کد توسعه' }).first().innerText({ timeout: 5000 });
  assert.equal(codeFrom(emailNotice), emailOtpPayload.dev_code, 'Creator email OTP UI did not show the code returned by the test provider');
  await desktopPage.getByLabel('کد تأیید ایمیل').fill(codeFrom(emailNotice));
  await desktopPage.getByRole('button', { name: 'تأیید ایمیل', exact: true }).click();
  await desktopPage.getByText('ایمیل تأیید شد. اکنون می‌توانید درخواست فعالیت بفرستید.', { exact: true }).waitFor();
  await desktopPage.locator('input[name="name"]').fill('QA creator ' + runTag);
  await desktopPage.locator('input[name="slug"]').fill('qa-creator-' + runTag.toLowerCase());
  await desktopPage.locator('input[name="consent"]').check();
  const topics = desktopPage.locator('input[name="topics"]');
  if (await topics.count()) await topics.first().check();
  const article = desktopPage.locator('input[name="kind"][value="article"]');
  if (!(await article.isChecked())) await article.check();
  await desktopPage.locator('button[value="submit"]').click();
  await desktopPage.getByRole('status').filter({ hasText: 'برای بررسی ارسال شد' }).waitFor({ timeout: 20000 });
  await desktopPage.reload({ waitUntil: 'domcontentloaded' });
  assert(await stored(desktopPage, 'mkt_creator_auth'), 'Creator session did not survive reload');
  await desktopPage.getByRole('heading', { name: 'تکمیل حساب تولیدکننده', exact: true }).waitFor();
  await logout(desktopPage, 'خروج');
  assert(!(await stored(desktopPage, 'mkt_creator_auth')), 'Creator logout did not clear the creator session');
  console.log('PASS creator browser signup, SMS OTP, email OTP, profile submission, reload, and logout');

  // Creator password and SMS login on mobile, with the same fixture phone used by seller.
  const mobilePage = await mobile.newPage();
  await mobilePage.goto(new URL('/login', origin.creator).toString());
  await mobilePage.locator('input[type="tel"]').fill(phone);
  await mobilePage.locator('input[name="password"]').fill(password);
  await mobilePage.getByRole('button', { name: 'ورود', exact: true }).click();
  await mobilePage.getByRole('button', { name: 'خروج', exact: true }).waitFor({ timeout: 20000 });
  assert(await stored(mobilePage, 'mkt_creator_auth'), 'Creator password login did not save a session');
  await logout(mobilePage, 'خروج');
  await mobilePage.getByRole('button', { name: 'ورود با کد پیامکی', exact: true }).click();
  await mobilePage.locator('input[type="tel"]').fill(phone);
  await mobilePage.getByRole('button', { name: 'ارسال کد ورود', exact: true }).click();
  const creatorLoginOtp = await mobilePage.getByRole('status').filter({ hasText: 'کد توسعه' }).first().innerText();
  await mobilePage.getByLabel('کد ورود پیامکی').fill(codeFrom(creatorLoginOtp));
  await mobilePage.getByRole('button', { name: 'ورود', exact: true }).click();
  await mobilePage.getByRole('button', { name: 'خروج', exact: true }).waitFor({ timeout: 20000 });
  assert(await stored(mobilePage, 'mkt_creator_auth'), 'Creator SMS login did not save a session');
  console.log('PASS creator password and OTP login on mobile viewport');

  // Seller signup on mobile with the same phone, then create its demo store application.
  await mobilePage.goto(new URL('/signup', origin.seller).toString());
  await mobilePage.locator('#n').fill('QA seller ' + runTag);
  await mobilePage.locator('#m').fill(phone);
  await mobilePage.locator('#p').fill(password);
  await mobilePage.locator('#accept-terms').check();
  const sellerSignupResponsePromise = mobilePage.waitForResponse((response) => response.url().includes('/auth/vendor/register') && response.request().method() === 'POST', { timeout: 15000 });
  await mobilePage.getByRole('button', { name: 'دریافت کد تأیید با پیامک', exact: true }).click();
  await mobilePage.locator('#c').waitFor({ state: 'visible' });
  const sellerSignupResponse = await sellerSignupResponsePromise;
  const sellerSignupPayload = await sellerSignupResponse.json().catch(() => ({}));
  console.log(`Seller signup OTP API status=${sellerSignupResponse.status()} has_dev_code=${typeof sellerSignupPayload.dev_code === 'string'} detail_type=${typeof sellerSignupPayload.detail}`);
  assert.equal(sellerSignupResponse.status(), 200, `Seller signup OTP request failed (HTTP ${sellerSignupResponse.status()})`);
  assert.equal(typeof sellerSignupPayload.dev_code, 'string', 'Seller signup OTP did not use the disposable devlog code');
  await mobilePage.waitForFunction(() => (document.querySelector('#c')?.value || '').length >= 4);
  assert.equal(asciiDigits(await mobilePage.locator('#c').inputValue()), asciiDigits(sellerSignupPayload.dev_code), 'Seller signup form did not use the code returned by the disposable SMS provider');
  const sellerVerifyResponsePromise = mobilePage.waitForResponse((response) => response.url().includes('/auth/vendor/register/verify') && response.request().method() === 'POST', { timeout: 15000 });
  await mobilePage.getByRole('button', { name: 'تأیید و ادامه', exact: true }).click();
  const sellerVerifyResponse = await sellerVerifyResponsePromise;
  const sellerVerifyPayload = await sellerVerifyResponse.json().catch(() => ({}));
  const sellerVerifyHasAccessToken = typeof sellerVerifyPayload.access_token === 'string';
  const sellerVerifyErrorCode = typeof sellerVerifyPayload.detail?.code === 'string' ? sellerVerifyPayload.detail.code : 'none';
  console.log(`Seller OTP verify API status=${sellerVerifyResponse.status()} role=${sellerVerifyPayload.role || 'none'} has_access_token=${sellerVerifyHasAccessToken} error_code=${sellerVerifyErrorCode}`);
  assert.equal(sellerVerifyResponse.status(), 200, `Seller OTP verification failed (HTTP ${sellerVerifyResponse.status()})`);
  assert.equal(sellerVerifyPayload.role, 'vendor', 'Seller OTP returned a token for the wrong realm role');
  assert(sellerVerifyHasAccessToken && typeof sellerVerifyPayload.refresh_token === 'string', 'Seller OTP did not return its session tokens');
  try { await mobilePage.waitForURL((url) => url.pathname === '/apply', { timeout: 15000 }); } catch (error) { console.log(`Seller route after successful OTP: path=${new URL(mobilePage.url()).pathname} saved_session=${await stored(mobilePage, 'mkt_vendor_auth')}`); throw error; }
  await mobilePage.locator('#shop').waitFor({ state: 'visible', timeout: 20000 });
  await mobilePage.locator('#shop').fill('فروشگاه آزمایشی ' + runTag);
  await mobilePage.locator('#slug').fill('qa-seller-' + runTag.toLowerCase());
  const sellerApplicationResponsePromise = mobilePage.waitForResponse((response) => new URL(response.url()).pathname.endsWith('/vendor/applications') && response.request().method() === 'POST', { timeout: 15000 });
  await mobilePage.getByRole('button', { name: 'ادامه', exact: true }).click();
  const sellerApplicationResponse = await sellerApplicationResponsePromise;
  const sellerApplicationPayload = await sellerApplicationResponse.json().catch(() => ({}));
  const sellerApplicationErrorCode = typeof sellerApplicationPayload.detail?.code === 'string' ? sellerApplicationPayload.detail.code : 'none';
  console.log(`Seller application API status=${sellerApplicationResponse.status()} error_code=${sellerApplicationErrorCode} detail_type=${typeof sellerApplicationPayload.detail}`);
  assert.equal(sellerApplicationResponse.status(), 200, `Seller application failed (HTTP ${sellerApplicationResponse.status()}, ${sellerApplicationErrorCode})`);
  try { await mobilePage.waitForURL((url) => url.pathname === '/onboarding', { timeout: 15000 }); } catch (error) { console.log(`Seller onboarding route after application: path=${new URL(mobilePage.url()).pathname} saved_session=${await stored(mobilePage, 'mkt_vendor_auth')}`); throw error; }
  await mobilePage.getByRole('navigation', { name: 'مراحل تکمیل اطلاعات', exact: true }).waitFor({ timeout: 20000 });
  assert(await stored(mobilePage, 'mkt_vendor_auth'), 'Seller session was not saved in its own browser key');
  assert(!(await stored(mobilePage, 'mkt_creator_auth')), 'Seller panel unexpectedly stored a creator session');
  await mobilePage.reload({ waitUntil: 'domcontentloaded' });
  assert(await stored(mobilePage, 'mkt_vendor_auth'), 'Seller session did not survive reload');
  await mobilePage.getByRole('navigation', { name: 'مراحل تکمیل اطلاعات', exact: true }).waitFor();
  await logout(mobilePage, 'خروج از حساب فروشنده');
  assert(!(await stored(mobilePage, 'mkt_vendor_auth')), 'Seller logout did not clear the seller session');
  console.log('PASS seller browser signup, SMS OTP, store application, onboarding, reload, and logout');

  // Seller password and SMS login on desktop, proving shared phone support across realms.
  await desktopPage.goto(new URL('/login', origin.seller).toString());
  await desktopPage.locator('#id').fill(phone);
  await desktopPage.locator('#pw').fill(password);
  await desktopPage.getByRole('button', { name: 'ورود', exact: true }).click();
  await desktopPage.getByRole('button', { name: 'خروج از حساب فروشنده', exact: true }).waitFor({ timeout: 20000 });
  assert(await stored(desktopPage, 'mkt_vendor_auth'), 'Seller password login did not save a session');
  await logout(desktopPage, 'خروج از حساب فروشنده');
  await desktopPage.getByRole('radio', { name: 'کد پیامکی', exact: true }).click();
  await desktopPage.locator('#ph').fill(phone);
  await desktopPage.getByRole('button', { name: 'دریافت کد', exact: true }).click();
  await desktopPage.locator('#code').waitFor({ state: 'visible' });
  await desktopPage.waitForFunction(() => (document.querySelector('#code')?.value || '').length >= 4);
  await desktopPage.getByRole('button', { name: 'ورود', exact: true }).click();
  await desktopPage.getByRole('button', { name: 'خروج از حساب فروشنده', exact: true }).waitFor({ timeout: 20000 });
  assert(await stored(desktopPage, 'mkt_vendor_auth'), 'Seller SMS login did not save a session');
  console.log('PASS seller password and OTP login on desktop; customer/creator/seller share the fixture phone without account collision');
} finally {
  await browser.close();
}
