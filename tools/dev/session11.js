// Session 11 console checks on the fake robot (run after tools/dev/run_fake_robot.sh, without life_scenarios.py at the same time):
//   cd /tmp/brightly_fake && node ~/robotics-Brightly-/tools/dev/session11.js
// 1 no "Checks & help" tab, old links land on Settings > Guides   2 school chatbot card: off / on keeps the address, Test
// 3 the room card   4 crisis: the console asks how to proceed (card + banner buttons), a click decides
// 5 Data tab: tiles, one chart per measure, sensor list, a gas alarm, unplugged sensor, ranges
// 6 Settings: crisis plan, languages, smart behaviour, guides
// Prints one line per check and "FAILED: none" at the end. Screenshots: d_*.png
const { chromium } = require('playwright');
const fs = require('fs');
const U = 'http://localhost:8830/', W = process.env.W || '/tmp/brightly_fake';
const failed = [];
const check = (name, ok, info = '') => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${info ? ' | ' + info : ''}`); if (!ok) failed.push(name); };
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const H = { Authorization: 'Basic ' + Buffer.from('t:pw').toString('base64') };
async function post(path, body) { return (await fetch(U + 'api/' + path, { method: 'POST', headers: { ...H, 'Content-Type': 'application/json', 'X-Brightly': '1' }, body: JSON.stringify(body) })).json(); }
async function get(path) { return (await fetch(U + 'api/' + path, { headers: H })).json(); }
async function until(fn, ms = 8000) { const end = Date.now() + ms; while (Date.now() < end) { try { if (await fn()) return true; } catch {} await wait(300); } return false; }

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ httpCredentials: { username: 'op', password: 'pw' }, viewport: { width: 1440, height: 900 } });
  const errs = [];
  const p = await ctx.newPage(); p.on('pageerror', (e) => errs.push(e.message)); p.on('dialog', (d) => d.accept());
  await post('state', { power: true, mode: 'standby', crisis: { ask_operator: true, wait_s: 45 } });
  fs.rmSync(W + '/sensors.json', { force: true });

  // 1 the Checks & help tab is gone
  await p.goto(U); await p.waitForTimeout(2500);
  const nav = await p.textContent('#side');
  check('nav: no "Checks & help", a "Data" tab', !/Checks/.test(nav) && /Data/.test(nav));
  await p.goto(U + '#help'); await p.waitForTimeout(1200);
  check('old #help link -> Settings', (await p.evaluate(() => location.hash)).startsWith('#settings'), await p.evaluate(() => location.hash));

  // 2 school chatbot: switch off and on, the address stays
  await p.goto(U); await p.waitForTimeout(3000);
  const url0 = await p.inputValue('#bot-url');
  check('chatbot card: address filled in', /^https?:\/\//.test(url0), url0);
  if (!(await p.isChecked('#bot-on'))) { await p.click('#bot-on + span'); await p.waitForTimeout(800); }
  await p.click('#bot-on + span'); await p.waitForTimeout(1000);
  const off = (await get('state')).chatbot || (await get('chatbot'));
  check('chatbot: switched off', (await get('chatbot')).enabled === false, JSON.stringify(off).slice(0, 80));
  await p.click('#bot-on + span'); await p.waitForTimeout(1000);
  const on = await get('chatbot');
  check('chatbot: switched on again, same address (nothing to type again)', on.enabled === true && on.url === url0, `${on.enabled} ${on.url}`);
  await p.click('#bottest');
  check('chatbot: Test it -> working', await until(async () => (await p.textContent('#botres')).startsWith('✓'), 15000), await p.textContent('#botres'));

  // 3 the room card
  check('room card: says what it sees', (await p.textContent('#room-line')).length > 5, await p.textContent('#room-line'));
  check('room card: today line', /Today is/.test(await p.textContent('#room-note')), (await p.textContent('#room-note')).slice(0, 80));
  await p.screenshot({ path: 'd_home.png' });

  // 4 crisis: the console asks the operator
  await post('state', { mode: 'crisis' });
  check('crisis: Dashboard card asks how to proceed', await until(async () => (await p.isVisible('#crisiscard')) && (await p.textContent('#cr-ask')).includes('How should Brightly proceed'), 10000));
  check('crisis: three choices + countdown', (await p.locator('#cr-ask [data-crisis]').count()) === 3 && /within \d+ s/.test(await p.textContent('#cr-ask')), await p.textContent('#cr-ask'));
  await p.screenshot({ path: 'd_crisis.png' });
  await p.goto(U + '#drive'); await p.waitForTimeout(2000);
  check('crisis: banner on other pages has the choices', (await p.locator('#banners [data-crisis]').count()) >= 3);
  await p.click('#banners [data-crisis=stay]'); await p.waitForTimeout(1200);
  const cr = await get('crisis');
  check('crisis: a click decides (stay, by the operator)', cr.decision === 'stay' && cr.by === 'operator', `${cr.decision} ${cr.by}`);
  await p.goto(U); await p.waitForTimeout(2500);
  check('crisis: card shows the choice, can change it', (await p.textContent('#cr-ask')).includes('Stay here') && (await p.locator('#cr-ask [data-crisis]').count()) === 3);
  await post('state', { mode: 'standby' });
  check('crisis over: card hidden', await until(async () => !(await p.isVisible('#crisiscard')), 6000));

  // 5 Data tab
  await p.goto(U + '#data'); await p.waitForTimeout(3500);
  check('data: page title', (await p.textContent('#pagetitle')).includes('Data'), await p.textContent('#pagetitle'));
  const tiles = await p.locator('#datatiles .tile').count();
  check('data: 7 tiles (temperature, humidity, air, battery, tilt, behind, wheels)', tiles === 7, String(tiles));
  check('data: temperature tile has a value', /\d+(\.\d)?\s*°C/.test(await p.textContent('#datatiles .tile:first-child')), await p.textContent('#datatiles .tile:first-child'));
  const charts = await p.locator('#datacharts .chartcard svg').count();
  check('data: one chart per measure (no shared axis)', charts >= 4, String(charts));
  check('data: sensor list says where to plug', (await p.textContent('#datasensors')).includes('D26') && (await p.textContent('#datasensors')).includes('A1'));
  await p.hover('#datacharts .chartcard:first-child svg', { position: { x: 200, y: 50 } }); await p.waitForTimeout(300);
  await p.screenshot({ path: 'd_data.png', fullPage: true });
  fs.writeFileSync(W + '/sensors.json', JSON.stringify({ gas: 720, ax: null, ay: null, az: null, bump: null }));
  check('data: gas 720 -> HIGH tile + alert', await until(async () => (await p.textContent('#datatiles')).includes('HIGH') && (await p.textContent('#dataalerts')).match(/smoke|gas|air/i), 15000),
    (await p.textContent('#dataalerts')).slice(0, 100));
  check('data: motion sensor unplugged -> tile says not plugged in', await until(async () => /not plugged in/.test(await p.textContent('#datatiles')), 20000));
  check('data: tab badge on a fresh alert', await p.isVisible('#databadge'));
  const al = (await get('state')).alerts || [];
  check('data: the operator alert list has it too', al.some((a) => /air|gas|smoke/i.test(a.text || '')), JSON.stringify(al.slice(-2)).slice(0, 120));
  fs.rmSync(W + '/sensors.json', { force: true });
  await p.click('#datarange [data-r="3600"]'); await p.waitForTimeout(1500);
  check('data: 1 h range button', (await p.getAttribute('#datarange [data-r="3600"]', 'class') || '').includes('on'));
  await p.click('#datarange [data-r="600"]');
  await p.click('text=Alarm levels and the battery');
  await p.fill('#sn-gas_alert', '800'); await p.click('#snsave'); await p.waitForTimeout(800);
  check('data: alarm settings save', ((await get('state')).settings?.sensors?.gas_alert ?? (await get('data')).settings?.gas_alert) === 800);
  await p.fill('#sn-gas_alert', '400'); await p.click('#snsave'); await p.waitForTimeout(500);
  await p.click('text=Parts guide'); await p.waitForTimeout(1800);
  check('data: "Parts guide" link opens it on Settings > Guides', (await p.evaluate(() => location.hash)).startsWith('#settings') && (await p.textContent('#docview')).length > 200);

  // 6 Settings cards
  await p.goto(U + '#settings'); await p.waitForTimeout(2500);
  check('settings: crisis plan card', await p.isVisible('#set-crisis') && (await p.inputValue('#cr-wait_s')) === '45');
  const hear = await p.locator('#lg-hear option').count();
  check('settings: languages list (any + many)', hear > 8, String(hear));
  check('settings: language status', (await p.textContent('#langstatus')).length > 10, (await p.textContent('#langstatus')).slice(0, 80));
  check('settings: voice download block checks the file first', /curl -fsI .*VOICE OK/.test(await p.textContent('#langhelp')));
  await p.selectOption('#lg-reply', 'hi'); await p.waitForTimeout(800);
  check('settings: answer language saves', (await get('language')).settings?.reply === 'hi' || ((await get('state')).settings?.language?.reply === 'hi'));
  await p.selectOption('#lg-reply', 'same'); await p.waitForTimeout(500);
  check('settings: smart behaviour card, room photos off by default', await p.isVisible('#set-smart') && (await p.inputValue('#sm-room_ai_min')) === '0');
  await p.screenshot({ path: 'd_settings.png', fullPage: true });

  console.log('page errors:', errs.length ? errs : 'none');
  console.log('FAILED:', failed.length ? failed.join(', ') : 'none');
  await b.close();
})();
