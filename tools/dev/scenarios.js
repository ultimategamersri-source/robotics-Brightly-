// Scenario checks for the fake robot (run after tools/dev/run_fake_robot.sh):
//   cd /tmp/brightly_fake && cp ~/robotics-Brightly-/tools/dev/scenarios.js . && FACE_JPG=/path/face.jpg node scenarios.js
// 1 crisis colours (navy + night look)  2 add a person in the browser, "who am I?", forget
// 3 tablet ears Stop / Start <-> Settings  4 power OFF on the ears page and the chat avatar  5 offline banner
// 6 supervisor call  7 conversations page + who-said-what in the AI prompt  8 chat mic tap/tap
// 9 Drive -> Speak exactly  10 touch driving (tap to go / hold)  11 natural voice fails, then comes back
// 12 moves only when asked (stories don't move it)
// 13 session 10: held arrow goes on after an obstacle, range check, tablet hears fast (words first, answer
//    later), customer questions on the tablet / commands in the console, Health: heat, processor, OLED, AI
// (start the fake robot with BRIGHTLY_VOICE_RETRY_S=8 so check 11 doesn't wait 2 minutes)
// Prints one line per check and "FAILED: none" at the end when everything worked. Screenshots: c_*.png
const { chromium } = require('playwright');
const { execSync, spawn } = require('child_process');
const fs = require('fs');
const U = 'http://localhost:8830/', W = process.env.W || '/tmp/brightly_fake', REPO = process.env.REPO || [require('path').resolve(__dirname, '../..'), require('os').homedir() + '/robotics-Brightly-', '/home/user/robotics-Brightly-'].find((d) => fs.existsSync(d + '/tools/dev/fake_llama.py'));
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

  await e.close();
  const turns = async () => (await get('session')).turns || [];

  // 6 supervisor call
  await p.goto(U + '#home'); await p.waitForTimeout(1500);
  check('supervisor: not called for directions', !/called my supervisor/.test((await post('instruct', { text: "where is the manager's office?", source: 'tablet' })).reply || ''));
  const sv = await post('instruct', { text: 'I want to see the supervisor please', source: 'tablet' });
  check('supervisor: robot answers politely', /called my supervisor/.test(sv.reply || ''), sv.reply);
  check('supervisor: banner on the console', await until(async () => (await p.textContent('#banners')).includes('asks for the supervisor')));
  check('supervisor: tab title + badge', (await p.title()).includes('asks for you') && await p.isVisible('#helpbadge'), await p.title());
  await p.screenshot({ path: 'c_supervisor.png' });
  await p.click('[data-act=helpanswer]');
  check('supervisor: Answer switches the chat to Say exactly', await until(async () => ((await p.getAttribute('#talkmode [data-tm=say]', 'class')) || '').includes('on')));
  check('supervisor: robot says the operator is listening', await until(async () => (await turns()).some((t) => /listening now/.test(t.bot))));
  await p.fill('#ins', 'Hello, I am the supervisor. How can I help?'); await p.press('#ins', 'Enter');
  check('supervisor: your words are spoken and noted', await until(async () => (await turns()).some((t) => t.kind === 'say' && /I am the supervisor/.test(t.bot))));
  check('supervisor: chat shows the visitor', (await p.textContent('#bubbles')).includes('Customer'));
  await p.click('[data-act=helpdone]');
  check('supervisor: Done closes it', await until(async () => !(await get('help')).open));

  // 6b the "Call a person" button on the tablet, and "I need assistance"
  const ce = await page('ears'); await ce.waitForTimeout(1500);
  await ce.click('#callbtn');
  check('call button: console rings', await until(async () => (await p.textContent('#banners')).includes('asks for the supervisor')));
  check('call button: tablet shows calling', await until(async () => (await ce.textContent('#callbtn')).includes('Calling')));
  await p.click('[data-act=helpanswer]');
  check('call button: operator gets a Speak button', await until(async () => p.isVisible('[data-act=helpmic]')));
  check('call button: tablet shows a person is listening', await until(async () => (await ce.textContent('#callbtn')).includes('listening')));
  await p.click('[data-act=helpdone]'); await ce.close();
  check('assistance: "I need assistance" calls too', /calling|called my supervisor/.test((await post('instruct', { text: 'I need assistance', source: 'tablet' })).reply || ''));
  await post('help', { action: 'done' });

  // 6c handover: while the call is open the AI stays out; visitors' words go to the operator
  check('handover: operator typing it does not call', !(await post('instruct', { text: 'I want to see the supervisor', source: 'portal text' })).reply.includes('called my supervisor'));
  await post('instruct', { text: 'I want to see the supervisor', source: 'tablet' });
  const q1 = await post('instruct', { text: 'my order is late, what do I do?', source: 'tablet' });
  check('handover: AI does not answer the visitor while calling', /passed that to my supervisor/.test(q1.reply || ''), q1.reply);
  await post('help', { action: 'answer' });
  const q2 = await post('instruct', { text: 'it is order 42', source: 'tablet' });
  check('handover: silent while the operator answers', q2.ok && !q2.reply);
  check('handover: visitor words shown to the operator', (await turns()).some((t) => t.to_operator && /order 42/.test(t.user)));
  await post('help', { action: 'done' });
  check('handover: after Done the robot answers again', !!(await post('instruct', { text: 'tell me a joke', source: 'tablet' })).reply);

  // 7 conversations + who said what for the AI
  // session 11 (KK): the customer and the operator are on separate tracks
  const lastPrompt = () => (fs.existsSync(W + '/last_prompt.txt') ? fs.readFileSync(W + '/last_prompt.txt', 'utf8') : '');
  await post('instruct', { text: 'please greet the visitor', source: 'portal text' });
  await post('instruct', { text: 'tell me a joke', source: 'tablet' });
  let prompt = lastPrompt();
  check('AI context (customer): only their own conversation, no operator lines', prompt.includes('ONLY between you and this customer') && prompt.includes('[Customer] tell me a joke') && !prompt.includes('please greet the visitor'));
  await post('instruct', { text: 'what did the customer want?', source: 'portal text' });
  prompt = lastPrompt();
  check('AI context (operator): rules about who is talking', prompt.includes('Who is talking'));
  check('AI context (operator): sees both, labelled', prompt.includes('[Operator] please greet the visitor') && prompt.includes('[Customer] tell me a joke'));
  await p.goto(U + '#conversations'); await p.waitForTimeout(2500);
  const ct = await p.textContent('#convlist');
  check('conversations: visitor, operator and robot lines', ct.includes('Customer') && ct.includes('Operator') && ct.includes('Brightly') && ct.includes('I want to see the supervisor'));
  check('conversations: exact words noted', ct.includes('exact words from the operator'));
  await p.check('#chelp'); await p.waitForTimeout(300);
  check('conversations: "asked for the supervisor" filter', (await p.locator('#convlist details').count()) >= 1 && (await p.textContent('#convlist')).includes('supervisor'));
  await p.screenshot({ path: 'c_conversations.png', fullPage: true });

  // 8 chat mic: tap to start, tap again to stop (Chromium's fake mic; the fake whisper "hears" say.txt)
  fs.writeFileSync(W + '/say.txt', 'what is your name');
  await p.goto(U + '#home'); await p.waitForTimeout(1500);
  await p.click('#mic'); await p.waitForTimeout(1800);
  check('mic: first tap starts listening', ((await p.getAttribute('#mic', 'class')) || '').includes('rec') && (await p.textContent('#insres')).includes('Listening'));
  await p.click('#mic');
  check('mic: second tap stops and sends', await until(async () => (await turns()).some((t) => t.source === 'portal voice' && /what is your name/.test(t.user)), 10000), await p.textContent('#insres'));

  // 9 Drive -> Speak exactly
  await p.goto(U + '#drive'); await p.waitForTimeout(1500);
  await p.fill('#saytext', 'Excuse me, coming through.'); await p.press('#saytext', 'Enter');
  check('speak exactly: typed words spoken + noted', await until(async () => (await p.textContent('#sayres')).includes('Speaking') && (await turns()).some((t) => t.kind === 'say' && /coming through/.test(t.bot))));
  await p.click('#saychips .chip >> nth=0');
  check('speak exactly: phrase buttons', await until(async () => (await p.textContent('#sayres')).includes('Hello! Welcome.')));
  await p.click('#saymic'); await p.waitForTimeout(1800); await p.click('#saymic');
  check('speak exactly: mic tap/tap says it', await until(async () => (await p.textContent('#sayres')).includes('what is your name'), 10000), await p.textContent('#sayres'));

  // 10 touch driving on a phone-sized touch screen
  const tctx = await b.newContext({ httpCredentials: { username: 'op', password: 'pw' }, viewport: { width: 400, height: 860 }, isMobile: true, hasTouch: true });
  const tp = await tctx.newPage(); tp.on('pageerror', (x) => errs.push('TOUCH ' + x.message));
  await tp.goto(U + '#drive'); await tp.waitForTimeout(2500);
  check('touch: "Tap to go" is the default on touch screens', ((await tp.getAttribute('#movemode [data-mm=tap]', 'class')) || '').includes('on'));
  let mark = 0;                                   // only what the Arduino got since mark
  const ard = () => fs.readFileSync(W + '/ard.log', 'utf8').replace(/\0/g, '').slice(mark);
  const since = () => { mark = fs.readFileSync(W + '/ard.log', 'utf8').replace(/\0/g, '').length; };
  await tp.locator('#pad [data-d=F]').scrollIntoViewIfNeeded();
  let bx = await tp.locator('#pad [data-d=F]').boundingBox(); since();
  await tp.touchscreen.tap(bx.x + bx.width / 2, bx.y + bx.height / 2); await wait(1500);
  check('touch: tap = keeps going', (await tp.textContent('#driveres')).includes('Moving forward') && / F\n/.test(ard()) && !/ S\n/.test(ard()), ard().replace(/\n/g, ' ').slice(0, 100));
  await tp.touchscreen.tap(bx.x + bx.width / 2, bx.y + bx.height / 2); await wait(600);
  check('touch: tap again = stop', (await tp.textContent('#driveres')).includes('Stopped') && / S\n/.test(ard()));
  await tp.click('#movemode [data-mm=hold]');
  bx = await tp.locator('#pad [data-d=L]').boundingBox(); since();
  const cdp = await tctx.newCDPSession(tp), cx = bx.x + bx.width / 2, cy = bx.y + bx.height / 2;
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: cx, y: cy }] }); await wait(1200);
  const holding = (await tp.textContent('#driveres')).includes('turning left');
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] }); await wait(600);
  check('touch: hold = moves while held, stops on release', holding && / L\n/.test(ard()) && / S\n/.test(ard()) && (await tp.textContent('#driveres')).includes('Stopped'), ard().replace(/\n/g, ' ').slice(-80));
  await tp.screenshot({ path: 'c_touch_drive.png' });
  await tctx.close();

  // 11 natural voice fails, the robot voice stands in, then it comes back by itself
  fs.writeFileSync(W + '/fake_mode', 'broken');
  await post('state', { voice_model: 'en_US-ryan-low.onnx' });
  check('voice: failure shows FAILED + what to do', await until(async () => { const v = (await get('voices')).status || {}; return v.mode === 'robot-fallback' && !!v.hint; }, 20000),
    JSON.stringify((await get('voices')).status || {}).slice(0, 200));
  await p.goto(U + '#settings'); await p.waitForTimeout(2500);
  check('voice: Settings shows the reason', (await p.textContent('#voicestatus')).includes('What to do'));
  await p.screenshot({ path: 'c_voice_failed.png' });
  fs.writeFileSync(W + '/fake_mode', 'ok');
  check('voice: comes back by itself', await until(async () => ['loaded', 'per-reply'].includes(((await get('voices')).status || {}).mode), 40000));
  await post('state', { voice_model: 'en_US-ryan-medium.onnx' });

  // 12 moves only when asked: stories don't drive the robot, commands do
  const moves = () => fs.readFileSync(W + '/brain.log', 'utf8').split('\n').filter((l) => /\[motor: \w+ (?!S )|\[nav\] guiding/.test(l)).length;
  for (const t of ['I went to the library yesterday and spun around', 'I saw a dog turn left at the corner', 'my friend came here yesterday']) {
    const n = moves(); await post('instruct', { text: t, source: 'tablet' }); await wait(400);
    check(`only when asked: "${t}" does not move`, moves() === n);
  }
  for (const t of ['turn left', 'can you spin?', 'take me to the library']) {
    const n = moves(); await post('instruct', { text: t, source: 'tablet' }); await wait(400);
    check(`only when asked: "${t}" moves`, moves() > n);
  }
  await post('nav', { action: 'stop' });

  // 13 session 10
  // a held arrow: the Arduino refuses forward (something close); when it is gone the robot goes on by itself
  fs.writeFileSync(W + '/dist.txt', '18 80 -1\n'); await wait(700);
  const a0 = fs.readFileSync(W + '/ard.log', 'utf8').length;
  let cleared = 0;
  for (let i = 0; i < 20; i++) { if (i === 8) { fs.writeFileSync(W + '/dist.txt', '-1 -1 -1\n'); cleared = fs.readFileSync(W + '/ard.log', 'utf8').length; } await post('drive', { dir: 'F', speed: 5 }); await wait(200); }
  const after = fs.readFileSync(W + '/ard.log', 'utf8').slice(cleared);
  await post('drive', { dir: 'S' });
  check('drive: held arrow goes on after the obstacle is gone (F sent again, not only K)', / F\n/.test(after), after.replace(/\n/g, ' ').slice(0, 90));
  check('drive: "BLOCKED" printed once, not again and again', (fs.readFileSync(W + '/brain.log', 'utf8').slice(-4000).match(/\[arduino\] BLOCKED/g) || []).length <= 2);
  const sens = await get('sensors');
  check('drive: fast sensor feed', sens.distances !== undefined && 'late' in sens, JSON.stringify(sens).slice(0, 90));
  const coll = (await post('state', { collision: { front: 5, side: 5, range: 1 } })).collision || {};
  check('collision: a range shorter than the stop distance is refused (raised)', coll.range > 5, JSON.stringify(coll));
  await post('state', { collision: { front: 25, side: 15, range: 400 } });
  // tablet: the words come back right after speech-to-text; the answer follows on /api/busy
  fs.writeFileSync(W + '/say.txt', 'what is your name');
  const pcm = Buffer.alloc(32000 * 2); for (let i = 0; i < 32000; i++) pcm.writeInt16LE(Math.round(8000 * Math.sin(i / 9)), i * 2);
  const hdr = Buffer.alloc(44); hdr.write('RIFF', 0); hdr.writeUInt32LE(36 + pcm.length, 4); hdr.write('WAVEfmt ', 8); hdr.writeUInt32LE(16, 16); hdr.writeUInt16LE(1, 20); hdr.writeUInt16LE(1, 22);
  hdr.writeUInt32LE(16000, 24); hdr.writeUInt32LE(32000, 28); hdr.writeUInt16LE(2, 32); hdr.writeUInt16LE(16, 34); hdr.write('data', 36); hdr.writeUInt32LE(pcm.length, 40);
  await until(async () => { const b2 = await get('busy'); return !b2.busy && !b2.thinking; }, 15000);
  const h = await (await fetch(U + 'api/hear', { method: 'POST', headers: { Authorization: 'Basic ' + Buffer.from('t:pw').toString('base64'), 'Content-Type': 'audio/wav', 'X-Brightly': '1' }, body: Buffer.concat([hdr, pcm]) })).json();
  check('tablet: heard words come back before the answer', h.answering === true && /your name/.test(h.heard || ''), JSON.stringify(h).slice(0, 120));
  let rep = null;
  await until(async () => { const b2 = await (await fetch(U + 'api/busy?ears=1&state=thinking', { headers: { Authorization: 'Basic ' + Buffer.from('t:pw').toString('base64') } })).json(); rep = b2.reply; return rep && rep.for_t === h.for_t; }, 15000);
  check('tablet: the answer arrives on /api/busy', !!(rep && rep.for_t === h.for_t && rep.text), JSON.stringify(rep || {}).slice(0, 100));
  check('whisper: fast options used', /--audio-ctx \d+ --beam-size 1 --best-of 1 --no-fallback/.test(fs.readFileSync(W + '/whisper_args.txt', 'utf8')));
  // suggestions: customers on the tablet, commands in the console
  await p.goto(U + '#drive'); await p.waitForTimeout(1500);
  const cmds = await p.$$eval('#trychips .chip', (x) => x.map((e) => e.textContent));
  check('console chat: operator commands only', cmds.includes('look around') && !cmds.some((t) => /washroom|who am i|fun fact/i.test(t)), cmds.join(', '));
  const ep = await page('ears');
  const asks = await ep.$$eval('#asks button', (x) => x.map((e) => e.textContent));
  check('tablet: customer questions to tap', asks.some((t) => /washroom/i.test(t)) && asks.some((t) => /^Take me to/.test(t)), asks.join(', '));
  await ep.click('#asks button >> nth=0');
  check('tablet: tapping a question asks the robot', await until(async () => (await ep.textContent('#reply')).length > 3 && (await ep.textContent('#reply')) !== '…', 10000));
  await ep.close();
  // Health: temperature (75/80), what uses the processor, OLED, AI cards
  fs.writeFileSync(W + '/temp.txt', '77000');
  await p.goto(U + '#health'); await p.waitForTimeout(3500);
  const ht = await p.textContent('#health');
  check('health: temperature card says warm at 77 °C (not "too hot")', /77(\.0)? °C/.test(ht) && /warm/.test(ht) && !/add a fan\b(?! )/.test(ht.split('WHAT USES')[0] || ''), '');
  check('health: what uses the processor', /What uses the processor/i.test(ht));
  check('health: OLED face card', /OLED face/i.test(ht));
  await p.click('#aitest'); await p.waitForTimeout(2500);
  check('health: Test the AI now answers', /Offline brain/.test(await p.textContent('#aitestres')), await p.textContent('#aitestres'));
  await p.screenshot({ path: 'c_health.png', fullPage: true });
  fs.writeFileSync(W + '/temp.txt', '55000');

  check('no script errors', !errs.length, errs.join(' | '));
  console.log('FAILED:', failed.length ? failed.join(', ') : 'none');
  await b.close();
})();
