// Scenario checks for the fake robot (run after tools/dev/run_fake_robot.sh):
//   cd /tmp/brightly_fake && cp ~/robotics-Brightly-/tools/dev/scenarios.js . && FACE_JPG=/path/face.jpg node scenarios.js
// 1 crisis colours (navy + night look)  2 add a person in the browser, "who am I?", forget
// 3 tablet ears Stop / Start <-> Settings  4 power OFF on the ears page and the chat avatar  5 offline banner
// Prints one line per check and "FAILED: none" at the end when everything worked. Screenshots: c_*.png
const { chromium } = require('playwright');
const { execSync, spawn } = require('child_process');
const fs = require('fs');
const U = 'http://localhost:8830/', W = process.env.W || '/tmp/brightly_fake', REPO = process.env.REPO || require('path').resolve(__dirname, '../..');
const failed = [];
const check = (name, ok, info = '') => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${info ? ' | ' + info : ''}`); if (!ok) failed.push(name); };
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
async function post(path, body) {
  const r = await fetch(U + 'api/' + path, { method: 'POST', headers: { Authorization: 'Basic ' + Buffer.from('t:pw').toString('base64'), 'Content-Type': 'application/json', 'X-Brightly': '1' }, body: JSON.stringify(body) });
  return r.json();
}
async function get(path) { return (await fetch(U + 'api/' + path, { headers: { Authorization: 'Basic ' + Buffer.from('t:pw').toString('base64') } })).json(); }
async function until(fn, ms = 8000) { const end = Date.now() + ms; while (Date.now() < end) { try { if (await fn()) return true; } catch {} await wait(300); } return false; }

(async () => {
  const b = await chromium.launch({ args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--unsafely-treat-insecure-origin-as-secure=http://localhost:8830', '--autoplay-policy=no-user-gesture-required'] });
  const ctx = await b.newContext({ httpCredentials: { username: 'op', password: 'pw' }, viewport: { width: 1440, height: 900 }, permissions: ['microphone'] });
  const errs = [];
  const page = async (path = '') => { const p = await ctx.newPage(); p.on('pageerror', (e) => errs.push(e.message)); p.on('dialog', (d) => d.accept()); await p.goto(U + path); await p.waitForTimeout(2500); return p; };
  await post('state', { power: true, mode: 'standby', tablet_listen: true });

  // 1 crisis colours
  const p = await page();
  await post('state', { mode: 'crisis' });
  await until(async () => (await p.evaluate(() => document.body.dataset.mode)) === 'crisis');
  const acc = await p.evaluate(() => getComputedStyle(document.body).getPropertyValue('--accent').trim());
  check('crisis: console turns red', /^#(d61f4b|f43f5e)$/i.test(acc), 'accent ' + acc);
  check('crisis: banner shown', (await p.textContent('#banners')).includes('CRISIS MODE'));
  await p.screenshot({ path: 'c_crisis_navy.png' });
  await p.evaluate(() => { localStorage.setItem('brightly.theme', 'night'); }); await p.reload(); await p.waitForTimeout(2500);
  check('crisis: night look keeps red', /^#f43f5e$/i.test(await p.evaluate(() => getComputedStyle(document.body).getPropertyValue('--accent').trim())));
  await p.screenshot({ path: 'c_crisis_night.png' });
  await p.evaluate(() => { localStorage.setItem('brightly.theme', 'navy'); }); await p.reload(); await p.waitForTimeout(1500);
  await post('state', { mode: 'standby' });
  check('crisis: back to standby', await until(async () => (await p.evaluate(() => document.body.dataset.mode)) === 'standby'));

  // 2 people: add in the browser, who am I, dashboard card, forget
  if (process.env.FACE_JPG && fs.existsSync(process.env.FACE_JPG)) {
    fs.writeFileSync(W + '/camsrc', process.env.FACE_JPG);
    await p.goto(U + '#teach/people');
    await until(async () => !(await p.isVisible('#peoplecammsg')), 15000); await p.waitForTimeout(1500);   // camera picture is on
    for (const x of (await get('people')).people || []) if (x.name === 'Tess') await post('people', { action: 'delete', id: x.id });
    await p.fill('#enrollname', 'Tess'); await p.click('#enrollbtn'); await p.waitForTimeout(400);
    check('people: refuses without the consent tick', (await p.textContent('#enrollres')).includes('Tick the box'));
    await p.check('#enrollok'); await p.click('#enrollbtn');
    await until(async () => /Remembered|✗/.test(await p.textContent('#enrollres')), 25000);
    check('people: added in the browser', (await p.textContent('#enrollres')).includes('Remembered Tess'), await p.textContent('#enrollres'));
    check('people: listed with a thumbnail', await until(async () => (await p.locator('#peoplelist .person img').count()) > 0));
    const r = await post('instruct', { text: 'who am I?', source: 'portal text' });
    check('people: "who am I?" answers the name', /Tess/.test(r.reply || ''), r.reply);
    await p.goto(U + '#home'); await p.waitForTimeout(3000);
    check('people: dashboard card shows Tess', (await p.textContent('#homepeople')).includes('Tess'), (await p.textContent('#homepeople')).replace(/\s+/g, ' ').trim());
    await p.goto(U + '#teach/people'); await p.waitForTimeout(2000);
    if (await p.locator('#peoplelist .person [data-pact=del]').count()) { await p.click('#peoplelist .person [data-pact=del]'); await p.waitForTimeout(1500); }
    check('people: forget removes them', !((await get('people')).people || []).some((x) => x.name === 'Tess'));
    fs.writeFileSync(W + '/camsrc', '');
  } else console.log('skip people (set FACE_JPG to a photo with one face)');

  // 3 tablet ears Stop / Start <-> Settings
  const e = await page('ears'); await e.waitForTimeout(3000);
  check('ears: listening at start', (await e.textContent('#toggle')).includes('Stop'), await e.textContent('#state'));
  await e.click('#toggle'); await e.waitForTimeout(1500);
  check('ears: Stop is saved on the robot', (await get('state')).tablet_listen === false);
  await p.goto(U + '#settings'); await p.waitForTimeout(2500);
  check('ears: Settings shows it switched off', !(await p.isChecked('#tlisten')));
  await p.check('#tlisten'); await p.waitForTimeout(500);
  check('ears: Settings switch starts the tablet again', await until(async () => (await e.textContent('#toggle')).includes('Stop'), 8000), await e.textContent('#state'));
  await e.reload(); await e.waitForTimeout(3500);
  check('ears: still listening after a reload', (await e.textContent('#toggle')).includes('Stop'));

  // 4 power OFF
  await p.goto(U + '#home'); await p.waitForTimeout(1500);
  await post('state', { power: false });
  check('power off: chat avatar says switched off', await until(async () => (await p.textContent('#facestate')) === 'Switched off'), await p.textContent('#facestate'));
  check('power off: ears page shows it', await until(async () => /switched off/i.test(await e.textContent('#state'))), await e.textContent('#state'));
  check('power off: OFF banner', await until(async () => (await p.textContent('#banners')).includes('switched OFF')));
  const refused = await post('instruct', { text: 'take me to the library', source: 'portal text' });
  check('power off: instructions refused', refused.ok === false || /off|sleep/i.test(refused.reply || refused.error || ''), JSON.stringify(refused).slice(0, 120));
  await p.screenshot({ path: 'c_power_off.png' });
  await post('state', { power: true });
  check('power on again', await until(async () => (await p.textContent('#facestate')) !== 'Switched off'));

  // 5 offline banner (stops the fake llama-server = the internet check host, then starts it again)
  execSync('pkill -f "[f]ake_llama.py" || true');            // [f] so pkill does not match its own shell
  check('offline: NO INTERNET banner', await until(async () => (await p.textContent('#banners')).includes('NO INTERNET'), 20000));
  check('offline: status row says offline brain', (await p.textContent('#herofacts')).includes('offline brain'));
  await p.screenshot({ path: 'c_offline.png' });
  spawn('python3', [REPO + '/tools/dev/fake_llama.py'], { detached: true, stdio: 'ignore' }).unref();
  check('online again: banner goes away', await until(async () => !(await p.textContent('#banners')).includes('NO INTERNET'), 20000));

  check('no script errors', !errs.length, errs.join(' | '));
  console.log('FAILED:', failed.length ? failed.join(', ') : 'none');
  await b.close();
})();
