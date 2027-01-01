// Local production build only. Every HTTP(S) request is intercepted; never contacts Lexara or providers.
import { chromium } from 'playwright';
import { resolve, extname, sep } from 'node:path';
import { statSync } from 'node:fs';
import assert from 'node:assert/strict';

const dist = resolve('dist');
const origin = 'https://lexara-top.vercel.app';
const browser = await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || undefined,args:['--disable-background-networking']});
let collected = [];
let fetchedAdmin = 0;
async function setup(options={}) {
  const context = await browser.newContext({viewport: options.viewport || {width:1280,height:900}, serviceWorkers:'block'});
  if (options.admin) await context.addInitScript(() => {
    localStorage.setItem('authUser',JSON.stringify({id:'fixture',name:'Synthetic',role:'admin'}));
    localStorage.setItem('access_token','synthetic-test-token');
    localStorage.setItem('lexara_page','admin');
  });
  if (options.gpc) await context.addInitScript(() => Object.defineProperty(navigator,'globalPrivacyControl',{value:true}));
  await context.route('**/*', async route => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.pathname === '/api/visitor-activity' && url.origin === origin) {
      collected.push({body:req.postDataJSON(), headers:await req.allHeaders()});
      return route.fulfill({status:204});
    }
    if (url.origin === 'http://127.0.0.1:65535') {
      if (req.method() === 'OPTIONS') return route.fulfill({status:204,headers:{'access-control-allow-origin':origin,'access-control-allow-headers':'authorization, content-type','access-control-allow-methods':'GET,POST,OPTIONS'}});
      let data=[];
      if (url.pathname === '/admin/visitor-activity') {
        fetchedAdmin++;
        data={collection_configured:true,retention_days:7,total_events:2,latest_recorded_at:'2026-12-29T08:01:00Z',rows:[
          {visited_at:'2026-12-29T08:00:00Z',path:'/',source:'github.com',country:'KR',network:'2001:4860:1234::/48'},
          {visited_at:'2026-12-29T08:01:00Z',path:'/',source:'direct-or-unknown',country:null,network:null}
        ]};
      }
      return route.fulfill({status:200,headers:{'access-control-allow-origin':origin,'access-control-allow-headers':'authorization, content-type','access-control-allow-methods':'GET,POST,OPTIONS'},json:data});
    }
    if (url.origin !== origin || req.method() !== 'GET') return route.abort();
    const path=resolve(dist, '.'+url.pathname);
    if (path.startsWith(dist+sep)) {
      try { if(statSync(path).isFile()) return route.fulfill({path}); } catch {}
    }
    if (extname(url.pathname)) return route.abort();
    return route.fulfill({path:resolve(dist,'index.html')});
  });
  return context;
}
try {
  // Visit synthetic landing; no private data or identity, single event.
  let context=await setup();
  let page=await context.newPage();
  let agreed=page.waitForResponse(r=>r.url()===origin+'/api/visitor-activity' && r.status()===204);
  await page.goto(origin+'/',{referer:'https://github.com/synthetic?private=1'});
  await agreed;
  assert.equal(collected.length,1);
  assert.deepEqual(collected[0].body,{path:'/',source:'github.com'});
  assert.equal(collected[0].headers.origin,origin);
  assert(!collected[0].headers.referer?.includes('?'));
  await context.close();

  for(const options of [{gpc:true},{}]) {
    context=await setup(options);page=await context.newPage();
    await page.goto(origin+(options.gpc?'/':'/?token=synthetic#admin'));
    await page.getByText(/Your documents/).first().waitFor();
    await page.waitForTimeout(200);
    assert.equal(collected.length,1);
    await context.close();
  }
  for(const viewport of [{width:1280,height:900},{width:390,height:844}]) {
    context=await setup({admin:true,viewport});page=await context.newPage();
    await page.goto(origin+'/');
    await page.getByRole('button',{name:'Visitor Activity',exact:true}).click();
    await page.getByText('github.com',{exact:true}).waitFor();
    assert(await page.getByText('2001:4860:1234::/48',{exact:true}).isVisible());
    assert(await page.getByText('Unknown',{exact:true}).count()===2);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
    await context.close();
  }
  // Authenticated root followed by sign-out in the same document must not
  // be reclassified as an anonymous homepage open. Simulate the actual app
  // auth:change event, with all API traffic still intercepted.
  context=await setup({admin:true});page=await context.newPage();
  await page.goto(origin+'/');
  await page.getByRole('button',{name:'Visitor Activity',exact:true}).waitFor();
  await page.evaluate(() => {
    localStorage.removeItem('authUser');
    localStorage.removeItem('access_token');
    window.dispatchEvent(new Event('auth:change'));
  });
  await page.getByText(/Your documents/).first().waitFor();
  await page.waitForTimeout(300);
  assert.equal(collected.length,1);
  await context.close();
  assert.equal(fetchedAdmin,2);
  console.log('PASS: one synthetic anonymous landing event; GPC, private URLs and same-document logout excluded; admin desktop/mobile display verified, no external calls.');
} finally { await browser.close(); }
