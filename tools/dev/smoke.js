const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch({ args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--unsafely-treat-insecure-origin-as-secure=http://localhost:8830', '--autoplay-policy=no-user-gesture-required', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const ctx = await b.newContext({ httpCredentials: { username: 'op', password: 'pw' }, viewport: { width: 1360, height: 900 }, permissions: ['microphone'] });
  const p = await ctx.newPage(); const errs = [];
  p.on('pageerror', e => errs.push('PAGEERROR ' + e.message));
  p.on('console', m => { if (m.type() === 'error' && !/40[49]/.test(m.text())) errs.push('CONSOLE ' + m.text()); });
  p.on('dialog', d => d.accept());
  const U = 'http://localhost:8830/';
  await p.goto(U); await p.waitForTimeout(3500);
  console.log('home:', await p.textContent('#pagetitle'), '| chat open:', await p.isVisible('#chat'), '| state:', await p.textContent('#facestate'), '| live:', await p.isVisible('#homelive'),
    '| kpis:', (await p.textContent('#kpis')).replace(/\s+/g, ' ').trim(), '| status rows:', await p.locator('#herofacts li').count(), '| chart:', await p.locator('#actchart svg').count());
  await p.screenshot({ path: 's_home.png' });
  for (const r of ['drive', 'map', 'teach', 'teach/talks', 'teach/people', 'scan', 'health', 'logs', 'settings', 'data', 'help', 'talk', 'personality']) {
    await p.goto(U + '#' + r); await p.waitForTimeout(1300);
    console.log(r.padEnd(13), '->', location = await p.evaluate(() => location.hash), '|', await p.textContent('#pagetitle'), '/', await p.textContent('#pagesub'));
  }
  await p.goto(U + '#drive'); await p.waitForTimeout(1200);
  await p.fill('#ins', 'hello there'); await p.press('#ins', 'Enter'); await p.waitForTimeout(2500);
  console.log('talk:', await p.textContent('#insres'), '| last bubble:', await p.locator('#bubbles .bubble.bot').last().textContent());
  await p.click('#themebtn'); await p.waitForTimeout(300);
  console.log('theme:', await p.evaluate(() => document.documentElement.dataset.theme), '| button:', await p.textContent('#themebtn'));
  await p.click('#themebtn');
  await p.goto(U + '#settings'); await p.waitForTimeout(2000);
  console.log('voice status:', (await p.textContent('#voicestatus')).slice(0, 120));
  console.log('servo status:', await p.textContent('#servostatus'));
  await p.evaluate(() => { document.getElementById('svwizard').open = true; });   // the wizard is folded away once set up
  await p.click('[data-sv=setup_middle]'); await p.waitForTimeout(1500); await p.click('[data-sv=setup_done]'); await p.waitForTimeout(1500);   // servo set-up wizard (fake Mega)
  await p.click('[data-sv=wiggle]'); await p.waitForTimeout(2500); console.log('wiggle:', await p.textContent('#svres'));
  await p.screenshot({ path: 's_settings.png', fullPage: true });
  await p.goto(U + '#scan'); await p.waitForTimeout(1200); await p.click('#scanrun'); await p.waitForTimeout(3000);
  for (let i = 0; i < 40 && (await p.textContent('#scanstate')).startsWith('Working'); i++) await p.waitForTimeout(500);   // wait for the scan to finish
  console.log('scan state:', await p.textContent('#scanstate'), '| photos:', await p.locator('#scanreport .view').count(), '| said:', (await p.textContent('#scanreport .said').catch(() => '-')));
  await p.screenshot({ path: 's_scan.png', fullPage: true });
  const e = await ctx.newPage(); e.on('pageerror', x => errs.push('EARS ' + x.message));
  await e.goto(U + 'ears'); await e.waitForTimeout(6000);
  console.log('ears:', await e.textContent('#state'), '|', await e.textContent('#heard'), '|', await e.textContent('#reply'), '| btn:', await e.textContent('#toggle'));
  await e.screenshot({ path: 's_ears.png' });
  await p.goto(U); await p.waitForTimeout(1500); console.log('home face with ears open:', await p.textContent('#facestate'), '| ears pill:', await p.textContent('#earspill'));
  const m = await b.newContext({ httpCredentials: { username: 'op', password: 'pw' }, viewport: { width: 375, height: 740 }, isMobile: true, hasTouch: true });
  const q = await m.newPage(); q.on('pageerror', x => errs.push('PHONE ' + x.message));
  await q.goto(U); await q.waitForTimeout(2500);
  const w0 = await q.evaluate(() => [innerWidth, document.documentElement.scrollWidth]);
  await q.tap('#chatfab'); await q.waitForTimeout(500); const open1 = await q.isVisible('#chat');
  await q.tap('#chatclose'); await q.waitForTimeout(300); const open2 = await q.isVisible('#chat');
  await q.tap('#menubtn'); await q.waitForTimeout(400); const side = await q.isVisible('#side');
  await q.tap('.crumbs a[data-nav=settings]'); await q.waitForTimeout(800);
  console.log('phone: width', w0.join('/'), '| chat opens:', open1, 'closes:', !open2, '| menu opens:', side, '| menu closes after a tap:', !(await q.isVisible('#side')), '| page:', await q.textContent('#pagetitle'));
  await q.goto(U); await q.waitForTimeout(2500); await q.screenshot({ path: 's_phone.png', fullPage: true });
  await m.close();
  console.log('ERRORS:', errs.length ? errs : 'none');
  await b.close();
})();
