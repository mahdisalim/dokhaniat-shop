// Capture a few live imported-product and section screenshots. No auth, no QA data.
import { chromium } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';

const E2E_BASE_URL = process.env.E2E_BASE_URL || 'http://shop.local';
const SHOP = process.env.SHOP_BASE || E2E_BASE_URL;
const OUT = process.env.SHOT_DIR || '/out';
fs.mkdirSync(OUT, { recursive: true });

const pages = [
  { name: 'pdp-indoor-panel', url: '/product/10-inch-smart-panel-model-tc-u9aizk-20i', want: ['تماس بگیرید', 'پنل هوشمند ۱۰ اینچ'] },
  { name: 'pdp-villa-door', url: '/product/smart-villa-door-panel-model-tc-x6da-z-ps', want: ['تماس بگیرید', 'ویلا'] },
  { name: 'listing-smart-home', url: '/category/smart-building/smart-home', want: ['خانه هوشمند'] },
  { name: 'listing-hotel-grms', url: '/category/smart-building/hotel-grms', want: [] },
];

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: 'fa-IR' });
const page = await ctx.newPage();
const report = [];
for (const item of pages) {
  const resp = await page.goto(SHOP + item.url, { waitUntil: 'networkidle', timeout: 30000 }).catch(() => null);
  await page.waitForTimeout(800);
  const text = await page.locator('main').innerText().catch(() => '');
  const imgOk = (await page.locator('main img').count()) > 0;
  const missing = (item.want || []).filter((w) => !text.includes(w));
  const dest = path.join(OUT, `${item.name}.png`);
  await page.screenshot({ path: dest, fullPage: true });
  const ok = !!resp && resp.status() < 400 && imgOk && missing.length === 0 && fs.existsSync(dest);
  report.push({ name: item.name, url: item.url, status: resp && resp.status(), imgOk, missing, file: dest, bytes: fs.existsSync(dest) ? fs.statSync(dest).size : 0, ok });
  console.log(`${ok ? 'PASS' : 'FAIL'} ${item.name} status=${resp && resp.status()} images=${imgOk} missing=${missing.join(',') || '-'} bytes=${fs.existsSync(dest) ? fs.statSync(dest).size : 0}`);
}
await browser.close();
const bad = report.filter((r) => !r.ok);
console.log(`SHOTS passed=${report.length - bad.length} failed=${bad.length}`);
process.exit(bad.length ? 1 : 0);
