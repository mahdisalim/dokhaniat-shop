import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFile, mkdir } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import { execFileSync } from 'node:child_process';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright-core');
const { AxeBuilder } = require('@axe-core/playwright');
const fixture = JSON.parse(await readFile(process.env.PHASE2C_FIXTURE, 'utf8'));
const creator = process.env.CREATOR_ORIGIN,
  admin = process.env.ADMIN_ORIGIN,
  shop = process.env.SHOP_ORIGIN;
for (const origin of [creator, admin, shop])
  assert.equal(
    new URL(origin).hostname,
    '127.0.0.1',
    'Disposable local stack required',
  );
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const mobile = {
  viewport: { width: 390, height: 844 },
  isMobile: true,
  hasTouch: true,
  colorScheme: 'light',
};
const ctx = await browser.newContext(mobile),
  manager = await browser.newContext(mobile);
const page = await ctx.newPage(),
  adminPage = await manager.newPage();
const tag = randomUUID().slice(0, 8),
  slug = 'qa-' + tag,
  article = 'یادداشت آزمایشی ' + tag,
  video = 'ویدیوی آزمایشی ' + tag;
const button = (p, label) =>
  p.getByRole('button', { name: label, exact: true });
async function result(p, path, click) {
  const [r] = await Promise.all([
    p.waitForResponse(
      (r) =>
        new URL(r.url()).pathname === path && r.request().method() !== 'GET',
    ),
    click(),
  ]);
  assert.ok(r.ok(), path + ' ' + r.status());
  return r.json();
}
async function review(tab, name) {
  await adminPage.goto(admin + '/creators');
  await button(adminPage, tab).click();
  const row = adminPage
    .locator('article')
    .filter({ has: adminPage.getByRole('heading', { name, exact: true }) });
  await button(row, 'پیش‌نمایش و بررسی').click();
  if (tab === 'ویدیوها') {
    const preview = row.locator('video[src^="blob:"]');
    await preview.waitFor();
    await preview.evaluate(async (video) => {
      video.muted = true;
      await video.play();
      video.pause();
    });
  }
  await Promise.all([
    adminPage.waitForResponse(
      (r) =>
        r.request().method() === 'POST' &&
        r.url().endsWith('/approve') &&
        r.ok(),
    ),
    button(row, 'تأیید').click(),
  ]);
}
try {
  await manager.addInitScript(
    (v) => localStorage.setItem('mkt_auth', JSON.stringify(v)),
    fixture.admin,
  );
  await page.goto(creator + '/login');
  await button(page, 'ساخت حساب جدید').click();
  assert.equal(await page.locator('input[type=password]').count(), 0);
  await page
    .getByLabel('شماره موبایل')
    .fill(process.env.CREATOR_TEST_PHONE || '09121230005');
  const sms = await result(page, '/api/auth/creator/register/request', () =>
    button(page, 'ارسال کد پیامکی').click(),
  );
  assert.equal(await page.locator('input[type=password]').count(), 0);
  await page.getByLabel('کد پیامکی').fill(sms.dev_code);
  await button(page, 'تأیید کد').click();
  await page.getByLabel('رمز عبور').fill(randomUUID());
  await button(page, 'ساخت حساب').click();
  await page.waitForURL('**/profile');
  await page.locator('progress[value="50"]').waitFor();
  assert.equal(await button(page, 'ارسال برای بررسی').isEnabled(), false);
  await page
    .getByLabel('ایمیل', { exact: true })
    .fill('qa.creator.' + tag + '@example.com');
  const mail = await result(page, '/api/auth/account/identifiers/request', () =>
    button(page, 'ارسال کد ایمیل').click(),
  );
  await page.getByLabel('کد تأیید ایمیل').fill(mail.dev_code);
  await button(page, 'تأیید ایمیل').click();
  await page.locator('progress[value="100"]').waitFor();
  await page.getByLabel('نام نمایشی').fill('تولیدکننده ' + tag);
  await page.getByLabel('نشانی پروفایل').fill(slug);
  await result(page, '/api/creator/me/submit', () =>
    button(page, 'ارسال برای بررسی').click(),
  );
  console.log('PASS mobile signup, verified email and 50→100% completion');
  await review('پروفایل‌ها', 'تولیدکننده ' + tag);
  await page.goto(creator + '/articles');
  await page.getByLabel('عنوان', { exact: true }).fill(article);
  await page
    .getByRole('button', { name: /^\+ .*(کالا|محصول)/ })
    .first()
    .click();
  await page.getByLabel('جستجوی کالا').fill('QA-RETAIL');
  await page.getByRole('button', { name: /QA-RETAIL/ }).click();
  await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/submit') && r.ok()),
    button(page, 'ارسال برای بررسی').click(),
  ]);
  await review('مقاله‌ها', article);
  await page.goto(creator + '/videos');
  await page.getByLabel('جستجوی کالا').fill('QA-RETAIL');
  await page.getByRole('button', { name: /QA-RETAIL/ }).click();
  await page.getByLabel('عنوان', { exact: true }).fill(video);
  await page.getByLabel('معرفی کوتاه').fill('فیلم توسعه');
  const bytes = execFileSync('ffmpeg', [
    '-v',
    'error',
    '-f',
    'lavfi',
    '-i',
    'testsrc2=size=128x96:rate=12',
    '-t',
    '1',
    '-c:v',
    'libx264',
    '-threads',
    '1',
    '-movflags',
    'frag_keyframe+empty_moov',
    '-f',
    'mp4',
    'pipe:1',
  ]);
  await page
    .locator('input[type=file]')
    .setInputFiles({
      name: 'sample.mp4',
      mimeType: 'video/mp4',
      buffer: bytes,
    });
  await button(page, 'ذخیره و بارگذاری').click();
  await button(page, 'ارسال برای بررسی').waitFor({ timeout: 60000 });
  await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/submit') && r.ok()),
    button(page, 'ارسال برای بررسی').click(),
  ]);
  await review('ویدیوها', video);
  await page.goto(shop + '/creators/' + slug);
  await page.getByRole('link', { name: article }).waitFor();
  await page
    .getByRole('link', { name: new RegExp(video) })
    .first()
    .click();
  await page.locator('video').evaluate((v) => {
    v.muted = true;
    return v.play();
  });
  await page.waitForFunction(
    () => document.querySelector('video')?.currentTime > 0,
  );
  console.log(
    'PASS approved article, product selection, upload, admin preview and mobile video playback',
  );
  const url = page.url(),
    screenshotDir = process.env.CREATOR_EVIDENCE_DIR;
  for (const width of [320, 360, 390, 1280])
    for (const theme of ['light', 'dark']) {
      const b = await browser.newContext({
        viewport: { width, height: 844 },
        hasTouch: width < 500,
        isMobile: width < 500,
        colorScheme: theme,
      });
      const p = await b.newPage();
      await p.addInitScript((t) => localStorage.setItem('mkt_theme', t), theme);
      for (const [name, path] of [
        ['video', url],
        ['creator', shop + '/creators/' + slug],
        ['signup', creator + '/login'],
      ]) {
        await p.goto(path);
        await p.locator('h1:visible').waitFor();
        await p.evaluate(() => document.fonts.ready);
        assert.equal(await p.locator('html').getAttribute('dir'), 'rtl');
        assert.ok(
          await p.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth + 1,
          ),
          name + ' horizontal overflow',
        );
        const audit = await new AxeBuilder({ page: p })
          .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
          .analyze();
        console.log(
          'AXE',
          name,
          width,
          theme,
          audit.violations.map((v) => v.id).join(',') || 'PASS',
        );
        if (audit.violations.length) process.exitCode = 1;
        if (screenshotDir && (width === 390 || width === 1280)) {
          await mkdir(screenshotDir, { recursive: true });
          await p.screenshot({
            path:
              screenshotDir + '/' + name + '-' + width + '-' + theme + '.png',
          });
        }
      }
      await b.close();
    }
} finally {
  await browser.close();
}
