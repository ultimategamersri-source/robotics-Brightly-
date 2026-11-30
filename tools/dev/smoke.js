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
  console.log('home:', await p.textContent('#herotitle'), '| face svg:', await p.locator('#heroface svg').count(), '| state:', await p.textContent('#facestate'), '| live:', await p.isVisible('#homelive'), '| stats:', (await p.textContent('#pstats')).replace(/\s+/g,' '));
  await p.screenshot({ path: 's_home.png' });
  for (const r of ['drive', 'map', 'teach', 'teach/talks', 'teach/people', 'scan', 'health', 'logs', 'settings', 'help', 'talk', 'personality']) {
    await p.goto(U + '#' + r); await p.waitForTimeout(1300);
    console.log(r.padEnd(13), '->', location = await p.evaluate(() => location.hash), '|', await p.textContent('#pagetitle'), '/', await p.textContent('#pagesub'));
  }
  await p.goto(U + '#drive'); await p.waitForTimeout(1200);
  await p.fill('#ins', 'hello there'); await p.press('#ins', 'Enter'); await p.waitForTimeout(2500);
  console.log('talk:', await p.textContent('#insres'));
  await p.goto(U + '#settings'); await p.waitForTimeout(2000);
  console.log('voice status:', (await p.textContent('#voicestatus')).slice(0, 120));
  console.log('servo status:', await p.textContent('#servostatus'));
  await p.fill('#sv-turn_s', '0.5'); await p.click('#svsave'); await p.waitForTimeout(800);
  await p.click('[data-sv=wiggle]'); await p.waitForTimeout(2500); console.log('wiggle:', await p.textContent('#svres'));
  await p.screenshot({ path: 's_settings.png', fullPage: true });
  await p.goto(U + '#scan'); await p.waitForTimeout(1200); await p.click('#scanrun'); await p.waitForTimeout(9000);
  console.log('scan state:', await p.textContent('#scanstate'), '| photos:', await p.locator('#scanreport .view').count(), '| said:', (await p.textContent('#scanreport .said').catch(() => '-')));
  await p.screenshot({ path: 's_scan.png', fullPage: true });
  const e = await ctx.newPage(); e.on('pageerror', x => errs.push('EARS ' + x.message));
  await e.goto(U + 'ears'); await e.waitForTimeout(6000);
  console.log('ears:', await e.textContent('#state'), '|', await e.textContent('#heard'), '|', await e.textContent('#reply'), '| btn:', await e.textContent('#toggle'));
  await e.screenshot({ path: 's_ears.png' });
  await p.goto(U); await p.waitForTimeout(1500); console.log('home face with ears open:', await p.textContent('#facestate'), '| ears pill:', await p.textContent('#earspill'));
  console.log('ERRORS:', errs.length ? errs : 'none');
  await b.close();
})();
