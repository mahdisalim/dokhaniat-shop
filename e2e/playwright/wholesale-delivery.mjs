import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFile} from 'node:fs/promises';
const {chromium}=createRequire(import.meta.url)('playwright-core');
const fixture=JSON.parse(await readFile(process.env.PHASE2C_FIXTURE,'utf8'));
const shop=process.env.SHOP_ORIGIN;
assert.equal(new URL(shop).hostname,'127.0.0.1');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
 const ctx=await browser.newContext({viewport:{width:360,height:800},isMobile:true,hasTouch:true});
 await ctx.addInitScript(bundle=>{localStorage.setItem('mkt_auth',JSON.stringify(bundle));localStorage.setItem('buy_mode','wholesale')},fixture.bundle);
 await ctx.addCookies([{name:'buy_mode',value:'wholesale',url:shop}]);
 const page=await ctx.newPage();
 for(const example of fixture.shippingExamples){
  await page.goto(shop+'/checkout?channel=wholesale');const addr=page.locator('label').filter({hasText:example.address}).filter({has:page.locator('input[name=addr]')});await addr.click();
  const [response]=await Promise.all([page.waitForResponse(r=>r.url().includes('/delivery-options')&&r.ok()),page.getByRole('button',{name:'ادامه',exact:true}).tap()]);
  const quote=(await response.json()).groups.find(g=>g.vendor_id===fixture.vendorId);
  assert.equal(quote.weight_grams,example.weight);assert.equal(quote.chosen,example.defaultKey);
  for(const [key,fee,min,max] of example.available){
   const o=quote.options.find(o=>o.key===key);assert.equal(o.available,true);assert.equal(o.fee_toman,fee);
   assert.deepEqual([o.eta_days_min,o.eta_days_max],[min,max]);
   const radio=page.getByRole('radio',{name:new RegExp(o.method_name_fa)});
   assert.equal(await radio.isChecked(),key===example.defaultKey);
   console.log('PASS delivery',example.city,key,fee,'toman',min,max,'days',quote.weight_grams,'g');
  }
  for(const key of example.unavailable){const o=quote.options.find(o=>o.key===key);assert.ok(!o.available&&o.reason_fa)}
 }
}finally{await browser.close()}
