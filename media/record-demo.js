const { chromium } = require('playwright');
const fs = require('fs');
const S = '/tmp/claude-0/-home-claude/00c0e598-957b-5bf2-b29f-ace3e5b61498/scratchpad';
const B = 'http://localhost:8092';
const DUR = JSON.parse(fs.readFileSync(S + '/dtts/durs.json'));
const FILES = fs.readdirSync('/home/claude/dirhami/demo/files').sort().map(f => '/home/claude/dirhami/demo/files/' + f);
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const b = await chromium.launch();
  // Setup off camera: an account, the client and an empty engagement.
  const setup = await b.newContext(); const sp = await setup.newPage();
  const call = (m, p, body) => sp.evaluate(async ([m, p, body]) => { const r = await fetch(p, { method: m, headers: { 'X-Dirhami': '1', 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined }); return r.json(); }, [m, p, body]);
  await sp.goto(B + '/');
  await call('POST', '/api/register', { email: 'layla@haddad.example', password: 'Audit-Dubai-2026', name: 'Layla Haddad', org: 'Haddad & Partners Audit', lang: 'en' });
  await call('PUT', '/api/profile', { name: 'Haddad & Partners Audit', signatory: 'Layla Haddad', signatory_title: 'Engagement Partner' });
  const c = await call('POST', '/api/clients', { name: 'Rimal Trading LLC', trn: '100111222300003', address: 'Office 1204, Bay Square, Business Bay, Dubai, UAE', emirate: 'Dubai', email: 'finance@rimal-trading.example' });
  const e = await call('POST', '/api/engagements', { client_id: c.id, name: 'October 2026 close review', period_start: '2026-10-01', period_end: '2026-10-31' });
  const state = await setup.storageState(); await setup.close();

  const ctx = await b.newContext({ viewport: { width: 1280, height: 720 }, storageState: state, recordVideo: { dir: S + '/vid', size: { width: 1280, height: 720 } } });
  await ctx.addInitScript(() => {
    const mk = () => {
      if (document.getElementById('__cur')) return;
      const c = document.createElement('div'); c.id = '__cur';
      c.style.cssText = 'position:fixed;z-index:99999;width:20px;height:20px;border-radius:50%;background:rgba(15,181,160,.30);border:2px solid #0fb5a0;pointer-events:none;transform:translate(-50%,-50%);left:' + (window.__cx || 640) + 'px;top:' + (window.__cy || 360) + 'px;transition:width .12s,height .12s';
      document.body.appendChild(c);
      document.addEventListener('mousemove', ev => { c.style.left = ev.clientX + 'px'; c.style.top = ev.clientY + 'px'; }, true);
      document.addEventListener('mousedown', () => { c.style.width = '30px'; c.style.height = '30px'; }, true);
      document.addEventListener('mouseup', () => { c.style.width = '20px'; c.style.height = '20px'; }, true);
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mk); else mk();
  });
  const p = await ctx.newPage();
  const t0 = Date.now();
  const marks = [];
  let scene = 0, sceneStart = 0;
  const begin = () => { sceneStart = Date.now(); marks.push((sceneStart - t0) / 1000); };
  const finish = async () => { const need = DUR[scene] * 1000 + 700 - (Date.now() - sceneStart); if (need > 0) await sleep(need); scene++; };
  const move = async (sel, steps = 18) => { const bb = await p.locator(sel).first().boundingBox(); if (!bb) return null; const x = bb.x + bb.width / 2, y = bb.y + bb.height / 2; await p.mouse.move(x, y, { steps }); return [x, y]; };
  const click = async (sel) => { await move(sel); await sleep(180); await p.mouse.down(); await sleep(90); await p.mouse.up(); };
  const wheel = async (dy, n = 10, gap = 60) => { for (let i = 0; i < n; i++) { await p.mouse.wheel(0, dy / n); await sleep(gap); } };

  await p.goto(B + '/'); await sleep(900);
  // 1. The website
  begin();
  await p.mouse.move(400, 300, { steps: 10 }); await sleep(2500);
  await move('.proof .claim'); await sleep(2600);
  await move('.thread .ev >> nth=1'); await sleep(2200);
  await wheel(560, 14, 70); await sleep(1600); await wheel(-560, 10, 50); await sleep(600);
  await finish();
  // 2. Upload the records
  begin();
  await click('a:has-text("Open Dirhami")'); await sleep(1400);
  await click('.list .item'); await sleep(1200);
  await click('nav.tabs a[href$="/documents"]'); await sleep(1000);
  const [chooser] = await Promise.all([p.waitForEvent('filechooser'), click('label.btn')]);
  await chooser.setFiles(FILES);
  await sleep(4200);
  await wheel(380, 10, 80); await sleep(1500);
  await finish();
  // 3. Run the agent
  begin();
  await wheel(-800, 6, 30);
  await click('button:has-text("Run analysis")'); await sleep(3400);
  await move('.checks li >> nth=0'); await sleep(1200); await move('.checks li >> nth=5', 25); await sleep(1500);
  await finish();
  // 4. A finding and its evidence
  begin();
  await click('nav.tabs a[href$="/findings"]'); await sleep(1600);
  await click('.frow:has-text("Marina Bay")'); await sleep(1800);
  await move('.fdetail .bigamt'); await sleep(1300);
  await p.locator('.fdetail').evaluate(el => el.scrollTo({ top: 200, behavior: 'smooth' })); await sleep(900);
  await move('.fdetail .thread .ev >> nth=0'); await sleep(1500); await move('.fdetail .thread .ev >> nth=1'); await sleep(1600);
  await finish();
  // 5. VAT
  begin();
  await wheel(-600, 4, 30);
  await click('nav.tabs a[href$="/vat"]'); await sleep(2200);
  await move('.kpi >> nth=2'); await sleep(1500);
  await wheel(900, 18, 90); await sleep(800);
  await move('tr:has-text("INV-7731")'); await sleep(1800);
  await move('tr:has-text("GS-889")'); await sleep(1600);
  await move('tr:has-text("SSR-3302")'); await sleep(1600);
  await finish();
  // 6. Ask for the letter, then the same letter in Arabic
  begin();
  await wheel(-2000, 6, 30);
  await click('nav.tabs a[href$="/ask"]'); await sleep(800);
  await click('.askbox input');
  await p.keyboard.type('Draft a letter to Marina Bay Contracting', { delay: 38 });
  await p.keyboard.press('Enter'); await sleep(1700);
  await click('button:has-text("Open the draft letter")'); await sleep(1700);
  await click('.side-card button[lang=ar]'); await sleep(2300);
  await finish();
  // 7. Close on the Arabic interface
  begin();
  await click('.bar .lang > button'); await sleep(400); await click('.bar .lang li button[lang=ar]'); await sleep(1200);
  await click('nav.tabs a[href$="/overview"]'); await sleep(1500);
  await p.mouse.move(640, 300, { steps: 15 });
  await finish();
  await sleep(600);
  const vpath = await p.video().path();
  await ctx.close(); await b.close();
  fs.writeFileSync(S + '/marks.json', JSON.stringify(marks));
  console.log(vpath, JSON.stringify(marks), (Date.now() - t0) / 1000);
})();
