// Runs only against loopback services and synthetic data created by shop_both_modes_smoke.py.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, readFile } from 'node:fs/promises';
import { createServer, request } from 'node:http';
import { execFile, spawn } from 'node:child_process';
import { promisify } from 'node:util';
import path from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const fixture = JSON.parse(await readFile(process.env.SHOP_E2E_FIXTURE, 'utf8'));
for (const origin of Object.values(fixture.origins)) assert.equal(new URL(origin).hostname, '127.0.0.1');
const { chromium } = createRequire(path.join(process.env.SHOP_PLAYWRIGHT_DIR, 'package.json'))('playwright');
const frontPort = 3178;
const front = spawn('node', ['node_modules/next/dist/bin/next', 'start', '-H', '127.0.0.1', '-p', String(frontPort)], {
  cwd: path.join(process.cwd(), 'frontend'), stdio: 'inherit',
  env: { ...process.env, CATALOG_INTERNAL_URL: fixture.origins.catalog, NEXT_PUBLIC_FEATURE_WHOLESALE: 'true' },
});
const proxy = createServer((req, res) => {
  const parsed = new URL(req.url, 'http://127.0.0.1');
  const match = parsed.pathname.match(/^\/api\/(auth|catalog|orders|vendor|payments|notifications)(\/.*)?$/);
  const dest = match ? new URL((match[2] || '/') + parsed.search, fixture.origins[match[1]])
                     : new URL(req.url, `http://127.0.0.1:${frontPort}`);
  const up = request(dest, { method: req.method, headers: { ...req.headers, host: dest.host } }, reply => {
    res.writeHead(reply.statusCode, reply.headers); reply.pipe(res);
  });
  up.on('error', () => { if (!res.headersSent) res.writeHead(502); res.end(); });
  req.pipe(up);
});
let browser;
try {
  await new Promise(resolve => proxy.listen(0, '127.0.0.1', resolve));
  const shop = `http://127.0.0.1:${proxy.address().port}`;
  for (let attempt = 0; attempt < 120; attempt++) {
    if (front.exitCode !== null) throw new Error('frontend exited before becoming ready');
    try { if ((await fetch(`http://127.0.0.1:${frontPort}/shop`)).ok) break; } catch {}
    if (attempt === 119) throw new Error('frontend startup timed out');
    await delay(1000);
  }
  browser = await chromium.launch({ headless: true });
  for (const width of [375, 1280]) {
    for (const channel of ['retail', 'wholesale']) {
      const response = await fetch(`${fixture.origins.orders}/cart/items/${fixture.product_id}?channel=${channel}`, {
        method: 'DELETE', headers: { Authorization: fixture.authorization },
      });
      assert.equal(response.status, 200);
    }
    const context = await browser.newContext({ viewport: { width, height: 844 }, isMobile: width < 600, hasTouch: width < 600 });
    const token = fixture.authorization.replace(/^Bearer /, '');
    await context.addInitScript(value => {
      localStorage.setItem('mkt_auth', JSON.stringify({ access_token: value, refresh_token: '', role: 'customer', user_id: 1, full_name: 'آزمایش' }));
      // Seed the initial mode once. This script runs on every navigation, so
      // overwriting it would reset a wholesale selection before the next page.
      if (localStorage.getItem('buy_mode') == null) localStorage.setItem('buy_mode', 'retail');
    }, token);
    const page = await context.newPage();
    await page.goto(`${shop}/shop?mode=retail`, { waitUntil: 'domcontentloaded' });
    const card = page.locator('.product-card').filter({ hasText: 'کالای آزمون' });
    await card.waitFor();
    await card.getByRole('link', { name: 'کالای آزمون', exact: true }).click();
    const [retailResponse] = await Promise.all([
      page.waitForResponse(r => r.url().includes('/orders/cart/items') && r.request().method() === 'POST'),
      page.locator('.buybox article').filter({ hasText: 'فروشگاه آزمون' }).getByRole('button', { name: 'افزودن', exact: true }).click(),
    ]);
    assert.equal(retailResponse.status(), 200);
    assert.equal((await retailResponse.json()).total_toman, 2000);
    await page.goto(`${shop}/shop?mode=retail`, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => {
      const el = document.querySelector('.shop-filters-mobile-trigger');
      return el && Object.keys(el).some(key => key.startsWith('__reactProps$'));
    });
    if (width < 600) {
      await page.getByRole('button', { name: /فیلترها/ }).click();
      const sheet = page.getByRole('dialog', { name: 'فیلترها' });
      try {
        await sheet.getByRole('button', { name: 'عمده', exact: true }).click({ timeout: 8000 });
      } catch (error) {
        console.log('FILTER_DIAGNOSTIC', JSON.stringify({ url: page.url(), sheetCount: await page.locator('.filter-sheet').count(), sheetText: await page.locator('.filter-sheet').allTextContents(), bodyText: (await page.locator('body').innerText()).slice(0, 3000) }));
        throw error;
      }
      await sheet.getByRole('button', { name: /نمایش .* نتیجه/ }).click();
    } else {
      await page.locator('aside.shop-filters-desktop').getByRole('button', { name: 'عمده', exact: true }).click();
    }
    await page.waitForURL(/mode=wholesale/);
    assert.match(await page.evaluate(() => document.cookie), /(?:^|;\s*)buy_mode=wholesale(?:;|$)/,
      'buy mode selection must persist in the browser cookie');
    await page.goto(`${shop}/shop`, { waitUntil: 'domcontentloaded' });
    const restoredCard = page.locator('.product-card').filter({ hasText: 'کالای آزمون' });
    await restoredCard.waitFor();
    await restoredCard.getByRole('link', { name: 'کالای آزمون', exact: true }).click();
    await page.getByRole('button', { name: 'افزودن به سبد عمده', exact: true }).waitFor();
    const [wholeResponse] = await Promise.all([
      page.waitForResponse(r => r.url().includes('/orders/cart/items?channel=wholesale') && r.request().method() === 'POST'),
      page.getByRole('button', { name: 'افزودن به سبد عمده', exact: true }).click(),
    ]);
    assert.equal(wholeResponse.status(), 200);
    assert.equal((await wholeResponse.json()).total_toman, 6000);
    for (const route of ['/become-vendor', '/guides', '/']) {
      await page.goto(`${shop}${route}`, { waitUntil: 'domcontentloaded' });
      assert.equal(await page.locator('.wholesale-mode').count(), 0,
        `shared header must not show a buy-mode row on ${route} at ${width}px`);
      assert.equal(await page.getByRole('group', { name: 'حالت خرید' }).count(), 0,
        `shared header must not expose a buy-mode control on ${route} at ${width}px`);
    }
    await page.goto(`${shop}/shop`, { waitUntil: 'domcontentloaded' });
    assert.equal(await page.evaluate(() => localStorage.getItem('buy_mode')), 'wholesale',
      `shop navigation must preserve the selected mode at ${width}px`);
    assert.match(await page.evaluate(() => document.cookie), /(?:^|;\s*)buy_mode=wholesale(?:;|$)/,
      `shop navigation must preserve the selected mode cookie at ${width}px`);
    let filterModeOptions;
    if (width < 600) {
      await page.locator('.shop-filters-mobile-trigger').click();
      filterModeOptions = page.locator('.filter-sheet .shop-filters .filter-group .filter-options').first();
    } else {
      filterModeOptions = page.locator('.shop-filters-desktop .shop-filters .filter-group .filter-options').first();
    }
    await filterModeOptions.waitFor();
    assert.equal(await filterModeOptions.getByRole('button', { name: 'عمده', exact: true }).getAttribute('aria-pressed'), 'true',
      `shop must retain the selected buy-mode filter at ${width}px`);
    if (width < 600) await page.locator('.filter-sheet .btn.sm.secondary').click();
    if (width < 600) {
      await page.locator('nav.bottom-nav').getByRole('link', { name: 'سبد خرید' }).click();
    } else {
      await page.getByRole('button', { name: 'سبد خرید', exact: true }).click();
    }
    await page.waitForURL(/\/cart\?channel=wholesale/);
    await page.getByText('کالای آزمون').first().waitFor();
    const retail = await fetch(`${fixture.origins.orders}/cart?channel=retail`, { headers: { Authorization: fixture.authorization } });
    assert.equal((await retail.json()).total_toman, 2000);
    console.log(`PASS real services: ${width}px shop filters, product and separate carts`);
    await context.close();
  }
  // Exercise actual filter controls under both built-in brands and both color
  // modes. Override --primary as well, as white-label installations may use
  // an exceptionally light or dark brand color. No customer data is used.
  for (const width of [320, 375, 414, 1280]) {
    const context = await browser.newContext({ viewport: { width, height: 844 }, isMobile: width < 600, hasTouch: width < 600 });
    const page = await context.newPage();
    await page.goto(`${shop}/shop?mode=retail`, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => {
      const el = document.querySelector('.shop-filters-mobile-trigger');
      return el && Object.keys(el).some(key => key.startsWith('__reactProps$'));
    });
    if (width < 600) await page.locator('.shop-filters-mobile-trigger').click();
    const filters = width < 600 ? page.locator('.filter-sheet .shop-filters') : page.locator('.shop-filters-desktop .shop-filters');
    const active = filters.locator('.chip.active');
    assert.ok(await active.count() >= 2, `expected active mode and category at ${width}px`);
    for (const brand of ['default', 'tobacco-lounge']) {
      for (const theme of ['light', 'dark']) {
        for (const primary of ['', '#ffff00', '#111111']) {
          await page.evaluate(({ brand, theme, primary }) => {
            document.documentElement.dataset.brandTheme = brand;
            document.documentElement.dataset.theme = theme;
            if (primary) document.documentElement.style.setProperty('--primary', primary);
            else document.documentElement.style.removeProperty('--primary');
          }, { brand, theme, primary });
          // CSS transitions must finish before sampling the actual color.
          await delay(350);
          const colors = await active.evaluateAll(elements => elements.map(el => {
            const style = getComputedStyle(el);
            const rgb = value => value.match(/[\d.]+/g).slice(0, 3).map(Number);
            const luminance = value => rgb(value).map(v => v / 255).map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
              .reduce((sum, value, i) => sum + value * [0.2126, 0.7152, 0.0722][i], 0);
            const a = luminance(style.color), b = luminance(style.backgroundColor);
            return { text: el.textContent.trim(), ratio: (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) };
          }));
          for (const color of colors) assert.ok(color.ratio >= 4.5,
            `${width}px ${brand} ${theme} ${primary || 'default'}: ${color.text} contrast ${color.ratio}`);
        }
      }
    }
    if (width >= 600) {
      const inactive = filters.locator('.chip:not(.active)').first();
      await inactive.hover();
      await delay(350);
      assert.equal(await inactive.evaluate(el => getComputedStyle(el).color), 'rgb(26, 18, 12)');
    }
    console.log(`PASS filter contrast: ${width}px, light/dark, default/lounge, custom primary`);
    await context.close();
  }
  // Measure the production build against synthetic loopback services. The
  // unauthenticated reports contain no fixture token or live customer data.
  const reportDir = path.join(process.env.RUNNER_TEMP, 'shop-lighthouse');
  await mkdir(reportDir, { recursive: true });
  const cli = path.join(process.env.SHOP_PLAYWRIGHT_DIR, 'node_modules/lighthouse/cli/index.js');
  for (const profile of ['mobile', 'desktop']) {
    const report = path.join(reportDir, `${profile}.json`);
    const args = [cli, `${shop}/shop?mode=retail`, '--output=json', `--output-path=${report}`,
      '--only-categories=performance,accessibility,best-practices,seo',
      '--chrome-flags=--headless --no-sandbox --disable-dev-shm-usage', '--quiet'];
    if (profile === 'desktop') args.push('--preset=desktop');
    // Keep the event loop free: the local reverse proxy above must serve
    // Lighthouse requests while the child process runs.
    const audit = await promisify(execFile)(process.execPath, args, { timeout: 180000,
      env: { ...process.env, CHROME_PATH: chromium.executablePath() } });
    if (audit.stderr) console.log(audit.stderr);
    const result = JSON.parse(await readFile(report, 'utf8'));
    if (result.runtimeError) throw new Error(`Lighthouse ${profile}: ${result.runtimeError.message}`);
    console.log(`LIGHTHOUSE ${profile}`, JSON.stringify(Object.fromEntries(
      Object.entries(result.categories).map(([name, value]) => [name, value.score]))));
  }
} finally {
  if (browser) await browser.close();
  await new Promise(resolve => proxy.close(resolve));
  front.kill('SIGTERM');
}
