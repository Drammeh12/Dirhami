// Records the product demo in the real app, in English or Arabic, timed to the narration clips.
// Usage: DH_LANG=en|ar DH_BASE=http://localhost:8093 DH_DURS=durs.json DH_OUT=dir node media/record-demo.js
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const LANG = process.env.DH_LANG || 'en';
const B = process.env.DH_BASE || 'http://localhost:8093';
const OUT = process.env.DH_OUT || '.';
const DUR = JSON.parse(fs.readFileSync(process.env.DH_DURS));
const FILES = fs.readdirSync(path.join(__dirname, '..', 'demo', 'files')).sort().map(f => path.join(__dirname, '..', 'demo', 'files', f));
const AR = LANG === 'ar';
const T = AR
  ? { app: 'افتح درهمي', open: 'افتح مسودة الخطاب', ask: 'اكتب خطاباً إلى Marina Bay Contracting', other: 'en' }
  : { app: 'Open Dirhami', open: 'Open the draft letter', ask: 'Draft a letter to Marina Bay Contracting', other: 'ar' };
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const b = await chromium.launch();
  // Off camera: an account, the client and an empty period.
  const setup = await b.newContext(); const sp = await setup.newPage();
  const call = (m, p, body) => sp.evaluate(async ([m, p, body]) => { const r = await fetch(p, { method: m, headers: { 'X-Dirhami': '1', 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined }); return r.json(); }, [m, p, body]);
  await sp.goto(B + '/');
  await call('POST', '/api/register', { email: 'layla@haddad.example', password: 'Audit-Dubai-2026', name: AR ? 'ليلى حداد' : 'Layla Haddad', org: 'Haddad & Partners Audit', lang: LANG });
  await call('PUT', '/api/profile', { name: 'Haddad & Partners Audit', signatory: 'Layla Haddad', signatory_title: 'Engagement Partner' });
  const c = await call('POST', '/api/clients', { name: 'Rimal Trading LLC', trn: '100111222300003', address: 'Office 1204, Bay Square, Business Bay, Dubai, UAE', emirate: 'Dubai', email: 'finance@rimal-trading.example' });
  await call('POST', '/api/engagements', { client_id: c.id, name: AR ? 'مراجعة إقفال أكتوبر 2026' : 'October 2026 close review', period_start: '2026-10-01', period_end: '2026-10-31' });
  const state = await setup.storageState(); await setup.close();

  const ctx = await b.newContext({ viewport: { width: 1280, height: 720 }, locale: AR ? 'ar-AE' : 'en-US', storageState: state, recordVideo: { dir: OUT, size: { width: 1280, height: 720 } } });
  await ctx.addInitScript((lang) => {
    try { localStorage.setItem('dh_lang', lang); } catch (e) { /* */ }
    const mk = () => {
      if (document.getElementById('__cur')) return;
      const c = document.createElement('div'); c.id = '__cur';
      c.style.cssText = 'position:fixed;z-index:99999;width:20px;height:20px;border-radius:50%;background:rgba(15,181,160,.30);border:2px solid #0fb5a0;pointer-events:none;transform:translate(-50%,-50%);left:640px;top:360px;transition:width .12s,height .12s';
      document.body.appendChild(c);
      document.addEventListener('mousemove', ev => { c.style.left = ev.clientX + 'px'; c.style.top = ev.clientY + 'px'; }, true);
      document.addEventListener('mousedown', () => { c.style.width = '30px'; c.style.height = '30px'; }, true);
      document.addEventListener('mouseup', () => { c.style.width = '20px'; c.style.height = '20px'; }, true);
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mk); else mk();
  }, LANG);
  const p = await ctx.newPage();
  const t0 = Date.now();
  const marks = [];
  let scene = 0, sceneStart = 0;
  const begin = () => { sceneStart = Date.now(); marks.push((sceneStart - t0) / 1000); };
  const finish = async () => { const need = DUR[scene] * 1000 + 700 - (Date.now() - sceneStart); if (need > 0) await sleep(need); scene++; };
  const move = async (sel, steps = 18) => { const l = p.locator(sel).first(); await l.scrollIntoViewIfNeeded().catch(() => {}); const bb = await l.boundingBox(); if (!bb) return null; await p.mouse.move(bb.x + bb.width / 2, bb.y + bb.height / 2, { steps }); return bb; };
  const click = async (sel) => { await move(sel); await sleep(180); await p.mouse.down(); await sleep(90); await p.mouse.up(); };
  const wheel = async (dy, n = 10, gap = 60) => { for (let i = 0; i < n; i++) { await p.mouse.wheel(0, dy / n); await sleep(gap); } };

  await p.goto(B + '/'); await sleep(900);
  // 1. The website
  begin();
  await p.mouse.move(400, 300, { steps: 10 }); await sleep(2200);
  await move('.proof .claim'); await sleep(2400);
  await move('.thread .ev >> nth=1'); await sleep(2000);
  await wheel(560, 14, 70); await sleep(1400); await wheel(-560, 10, 50); await sleep(500);
  await finish();
  // 2. Upload the records
  begin();
  await click(`a.btn:has-text("${T.app}")`); await sleep(1800);
  await click('.side nav a[href$="/documents"]'); await sleep(1200);
  const [chooser] = await Promise.all([p.waitForEvent('filechooser'), click('label.btn')]);
  await chooser.setFiles(FILES);
  await sleep(4500);
  await move('.tasks .task >> nth=0'); await sleep(900); await move('.tasks .task >> nth=1'); await sleep(900);
  await finish();
  // 3. The person chooses the task; the agent works
  begin();
  await move('.tasks .task >> nth=2'); await sleep(700); await move('.tasks .task >> nth=3'); await sleep(700);
  await click('.tasks-head .btn.teal'); await sleep(2600);
  await wheel(1500, 16, 70); await sleep(1000);
  await move('.checks li >> nth=0'); await sleep(900); await move('.checks li >> nth=5', 25); await sleep(1200);
  await finish();
  // 4. A finding and its evidence
  begin();
  await click('.side nav a[href$="/findings"]'); await sleep(1600);
  await click('.frow:has-text("Marina Bay")'); await sleep(1800);
  await move('.fdetail .bigamt'); await sleep(1300);
  await p.locator('.fdetail').evaluate(el => el.scrollTo({ top: 200, behavior: 'smooth' })); await sleep(900);
  await move('.fdetail .thread .ev >> nth=0'); await sleep(1500); await move('.fdetail .thread .ev >> nth=1'); await sleep(1600);
  await finish();
  // 5. VAT
  begin();
  await click('.side nav a[href$="/vat"]'); await sleep(2000);
  await move('.kpi >> nth=2'); await sleep(1500);
  await wheel(900, 18, 90); await sleep(800);
  await move('tr:has-text("INV-7731")'); await sleep(1800);
  await move('tr:has-text("GS-889")'); await sleep(1600);
  await move('tr:has-text("SSR-3302")'); await sleep(1600);
  await finish();
  // 6. Ask for the letter, then the same letter in the other language
  begin();
  await click('.side nav a[href$="/ask"]'); await sleep(900);
  await click('.askbox input');
  await p.keyboard.type(T.ask, { delay: 38 });
  await p.keyboard.press('Enter'); await sleep(1800);
  await click(`button:has-text("${T.open}")`); await sleep(1700);
  await click(`.side-card button[lang=${T.other}]`); await sleep(2300);
  await finish();
  // 7. Close on the dashboard
  begin();
  if (!AR) { await click('.topbar .lang > button'); await sleep(400); await click('.topbar .lang li button[lang=ar]'); await sleep(1000); }
  await click('.side nav a[href$="/overview"]'); await sleep(1200);
  // The agent in the corner: tap it, it greets and offers the next step.
  const bb = await p.locator('.bot-btn').boundingBox();
  await p.mouse.move(bb.x + bb.width / 2, bb.y + bb.height / 2, { steps: 18 }); await sleep(250);
  await p.locator('.bot-btn').click({ force: true }); await sleep(1800);
  await move('.bot-chip >> nth=0'); await sleep(600);
  await finish();
  await sleep(600);
  const vpath = await p.video().path();
  await ctx.close(); await b.close();
  fs.writeFileSync(path.join(OUT, 'marks.json'), JSON.stringify(marks));
  console.log(vpath, JSON.stringify(marks), (Date.now() - t0) / 1000);
})();
