import { chromium } from 'playwright';
const B = process.env.SHOP_BASE;
const browser = await chromium.launch();
for (const p of (process.env.P || '/cart /support /faq /projects /').split(' ')) {
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 }, locale: 'fa-IR' });
  await ctx.addInitScript(() => { window.__s = []; new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__s.push({ v: e.value, t: Math.round(e.startTime), src: (e.sources || []).map((s) => { const n = s.node; return n ? (n.nodeName + '.' + (n.className && n.className.baseVal === undefined ? String(n.className).slice(0, 60) : '') + ' ' + JSON.stringify(s.previousRect) + '->' + JSON.stringify(s.currentRect)) : '?'; }) }); }).observe({ type: 'layout-shift', buffered: true }); });
  const page = await ctx.newPage();
  if (process.env.SLOW) await page.route(/\.(woff2?|ttf)$|\/api\//, async (r) => { await new Promise((z) => setTimeout(z, 900)); r.continue(); });
  await page.goto(B + p, { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(3000);
  const s = await page.evaluate(() => window.__s);
  console.log(p, 'CLS', s.reduce((a, b) => a + b.v, 0).toFixed(3));
  for (const e of s) console.log('  ', e.v.toFixed(3), e.t, e.src.join(' | ').slice(0, 400));
  if (p === '/') {
    const na = await page.evaluate(() => [...document.querySelectorAll('img')].filter((i) => !i.closest('[aria-hidden="true"]')).filter((i) => !i.hasAttribute('alt') || (i.getAttribute('alt') === '' && !i.closest('a[aria-label], a:has(> :not(img))'))).map((i) => i.outerHTML.slice(0, 200) + ' IN ' + i.parentElement.outerHTML.slice(0, 200)));
    console.log('noalt', na);
  }
  await ctx.close();
}
await browser.close();
