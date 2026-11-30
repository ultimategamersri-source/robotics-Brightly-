// Brightly robot console: home (face, profile, live camera) + one page per job. The map lives in map.js.
import { initMap } from '/static/map.js';
import { createFace, FACE_WORDS } from '/static/face.js';

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const store = { get(k, d) { try { return localStorage.getItem(k) ?? d; } catch { return d; } },
                set(k, v) { try { localStorage.setItem(k, v); } catch {} } };
async function api(path, body) {
  const opt = body === undefined ? { cache: 'no-store' }
    : { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Brightly': '1' }, body: JSON.stringify(body) };
  let r, j = {};
  try { r = await fetch('/api/' + path, opt); } catch { return { ok: false, error: 'no connection to the robot' }; }
  try { j = await r.json(); } catch {}
  if (!r.ok && j.ok === undefined) j.ok = false;
  if (!r.ok && !j.error) j.error = `the robot answered ${r.status}`;
  return j;
}
let toastTimer;
function toast(msg, bad = false) {
  const t = $('toast'); t.textContent = msg; t.className = 'on' + (bad ? ' bad' : '');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.className = ''), 3800);
}
function dur(s) { if (s == null) return '–'; s = Math.round(s); const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : m ? `${m}m ${s % 60}s` : `${s}s`; }
const ago = (t) => dur(Date.now() / 1000 - t) + ' ago';
const when = (t) => new Date(t * 1000).toLocaleString([], { weekday: 'short', hour: '2-digit', minute: '2-digit' });

// ═════════ icons (drawn here, no downloads) ═════════
const ICONS = {
  home: '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>',
  drive: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5"/><path d="M3.5 10.5h6M14.5 10.5h6M12 14.5V21"/>',
  map: '<path d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2z"/><path d="M9 4v14M15 6v14"/>',
  teach: '<path d="M2 5c3-1 7-1 10 1 3-2 7-2 10-1v14c-3-1-7-1-10 1-3-2-7-2-10-1z"/><path d="M12 6v14"/>',
  scan: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><path d="M12 12l6-6"/><circle cx="12" cy="12" r="1"/>',
  health: '<path d="M3 12h4l2-5 4 10 2-5h6"/>',
  logs: '<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="4" cy="6" r="1"/><circle cx="4" cy="12" r="1"/><circle cx="4" cy="18" r="1"/>',
  settings: '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M8 12l3 3 5-6"/>',
  ear: '<path d="M7 9a5 5 0 0 1 10 0c0 3-3 4-3 7a3 3 0 0 1-6 0"/><path d="M10 9a2 2 0 0 1 4 0"/>',
  people: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><circle cx="17" cy="9" r="2.5"/><path d="M16 14.5a5 5 0 0 1 5.5 5.5"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  send: '<path d="M4 12l16-8-6 16-3-7z"/>',
  speaker: '<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M16 9a4 4 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11"/>',
  alert: '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.5"/>',
};
const icon = (n) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n] || ''}</svg>`;
function paintIcons(root = document) { root.querySelectorAll('i[data-icon]').forEach((el) => { el.outerHTML = el.className ? `<span class="${el.className}">${icon(el.dataset.icon)}</span>` : icon(el.dataset.icon); }); }
paintIcons();
$('logoface').innerHTML = `<svg viewBox="0 0 40 34"><rect x="2" y="4" width="36" height="28" rx="10" fill="var(--bg2)" stroke="var(--accent)" stroke-width="2.5"/>
  <rect x="10" y="12" width="7" height="10" rx="3.5" fill="var(--accent)"><animate attributeName="height" values="10;10;1.5;10;10" keyTimes="0;.9;.94;.98;1" dur="5s" repeatCount="indefinite"/><animate attributeName="y" values="12;12;16.2;12;12" keyTimes="0;.9;.94;.98;1" dur="5s" repeatCount="indefinite"/></rect>
  <rect x="23" y="12" width="7" height="10" rx="3.5" fill="var(--accent)"><animate attributeName="height" values="10;10;1.5;10;10" keyTimes="0;.9;.94;.98;1" dur="5s" repeatCount="indefinite"/><animate attributeName="y" values="12;12;16.2;12;12" keyTimes="0;.9;.94;.98;1" dur="5s" repeatCount="indefinite"/></rect>
  <line x1="20" y1="4" x2="20" y2="0.5" stroke="var(--accent)" stroke-width="2.5" stroke-linecap="round"/></svg>`;

// ═════════ pages ═════════
const PAGES = {
  home: ['Brightly', 'robot console'], drive: ['Drive & talk', 'camera · move · tell it what to do'],
  map: ['Map & guide', 'where it is · take people to rooms'], teach: ['Teach', 'what it knows · how it talks · people'],
  scan: ['Look around', 'scan the surroundings with the camera servos'], health: ['Health', 'is everything OK?'],
  logs: ['Logs', 'everything it heard, said, saw and did'], settings: ['Settings', 'voice, tablet ears, people, servos'],
  help: ['Checks & help', 'test list and guides'],
};
const ALIASES = { talk: 'drive', personality: 'teach/talks', people: 'teach/people', memory: 'teach', servos: 'settings/servos' };
let page = 'home', sub = '', mapApi = null;
function route() {
  let want = (location.hash || '#home').slice(1);
  if (ALIASES[want]) { history.replaceState(null, '', '#' + ALIASES[want]); want = ALIASES[want]; }
  const [p0, s0 = ''] = want.split('/');
  const p = PAGES[p0] ? p0 : 'home';
  const prev = page; page = p; sub = s0;
  document.querySelectorAll('.page').forEach((s) => (s.hidden = s.dataset.page !== p));
  document.querySelectorAll('.crumbs a').forEach((a) => a.classList.toggle('on', a.dataset.nav === p));
  document.body.classList.toggle('at-home', p === 'home');
  $('pagetitle').textContent = PAGES[p][0]; $('pagesub').textContent = PAGES[p][1];
  if (prev === 'map' && p !== 'map' && mapApi) mapApi.hide();
  if (p === 'map') { if (!mapApi) mapApi = initMap({ api, toast, esc, $, dur }); mapApi.show(); }
  if (p === 'home') { loadProfile(); pollBusy(); }
  if (p === 'drive') loadSession();
  if (p === 'teach') showTeach(['knows', 'talks', 'people'].includes(sub) ? sub : 'knows');
  if (p === 'scan') loadScan();
  if (p === 'logs') { unread = 0; badge(); renderLogs(); }
  if (p === 'settings') { loadSettings().then(() => { if (sub) $('set-' + sub)?.scrollIntoView({ behavior: 'smooth', block: 'start' }); }); }
  if (p === 'help') loadChecks();
  syncCam();
  if (ST) renderStatus(ST);
  if (p !== 'settings' || !sub) window.scrollTo(0, 0);
}
window.addEventListener('hashchange', route);

// ═════════ camera (one live picture at a time, only while you look) ═════════
const CAMS = { home: ['homecam', 'homecammsg', 'homelive'], drive: ['cam', 'cammsg', 'drivelive'], people: ['peoplecam', 'peoplecammsg', null] };
let camOn = null, camRetry = null;
const homePaused = () => store.get('brightly.homecam', 'on') === 'off';
function wantedCam() {
  if (document.hidden) return null;
  if (page === 'home') return homePaused() ? null : 'home';
  if (page === 'drive') return 'drive';
  if (page === 'teach' && sub === 'people') return 'people';
  return null;
}
function syncCam() {
  const want = wantedCam();
  if (want === camOn) return;
  clearTimeout(camRetry);
  if (camOn) { const [img, msg, live] = CAMS[camOn].map((id) => id && $(id)); img.removeAttribute('src'); msg.hidden = false; msg.textContent = 'Camera paused'; if (live) live.hidden = true; }
  camOn = want;
  if (want) startCam(want);
  $('homecampause').textContent = homePaused() ? 'Show camera' : 'Pause';
  if (homePaused()) $('homecammsg').textContent = 'Camera paused on this screen. Press "Show camera".';
}
function startCam(which) {
  const [img, msg] = CAMS[which].map((id) => id && $(id));
  msg.hidden = false; msg.textContent = 'Starting the camera…';
  img.src = '/stream.mjpg?' + Date.now();
}
for (const [which, [imgId, msgId, liveId]] of Object.entries(CAMS)) {
  const img = $(imgId);
  img.onload = () => { if (camOn !== which) return; $(msgId).hidden = true; if (liveId) $(liveId).hidden = false; };
  img.onerror = () => {
    if (camOn !== which || !img.getAttribute('src')) return;
    $(msgId).hidden = false; $(msgId).textContent = 'Camera not available yet, retrying…'; if (liveId) $(liveId).hidden = true;
    clearTimeout(camRetry); camRetry = setTimeout(() => camOn === which && startCam(which), 3000);
  };
}
$('homecampause').onclick = () => { store.set('brightly.homecam', homePaused() ? 'on' : 'off'); syncCam(); };
document.addEventListener('visibilitychange', syncCam);

// ═════════ power + modes ═════════
let ST = null;
function applyState(state) {
  if (!state) return;
  document.body.dataset.mode = state.mode;
  document.querySelector('meta[name=theme-color]').content = state.mode === 'crisis' ? '#100509' : '#060b17';
  document.querySelectorAll('#modes button').forEach((b) => b.classList.toggle('on', b.dataset.mode === state.mode));
  $('power').classList.toggle('off', !state.power); $('powertext').textContent = state.power ? 'ON' : 'OFF';
  document.querySelectorAll('.prompt').forEach((c) => { const live = c.dataset.mode === state.mode; c.classList.toggle('active', live); c.querySelector('.tag.live').hidden = !live; });
}
$('power').onclick = async () => {
  const on = !(ST?.state?.power ?? true);
  if (!on && !confirm('Switch the robot OFF?\n\nIt will stop, stay quiet and ignore instructions until you switch it back on.')) return;
  const r = await api('state', { power: on }); if (r.ok === false) return toast(r.error, true);
  applyState(r); toast(on ? 'Robot switched ON' : 'Robot switched OFF');
};
document.querySelectorAll('#modes button').forEach((b) => (b.onclick = async () => {
  const m = b.dataset.mode;
  if (m === 'crisis' && ST?.state?.mode !== 'crisis' && !confirm('Start CRISIS mode (rescue operations)?\n\nThe robot changes how it talks and starts looking for people.')) return;
  const r = await api('state', { mode: m }); if (r.ok === false) return toast(r.error, true);
  applyState(r); toast(m === 'crisis' ? 'Crisis mode: rescue operations' : 'Standby mode: helps and guides');
}));

// ═════════ banners ═════════
let lostAt = null, lostSeq = null, reconnect = null;
function banners(s) {
  const out = [];
  if (reconnect) out.push(`<div class="banner info">${esc(reconnect)} <button data-act="showlogs">Show in Logs</button><button data-act="hidere" aria-label="Hide">✕</button></div>`);
  if (!s) out.push('<div class="banner bad">Can\'t reach the robot. Check the Wi-Fi. The robot keeps logging everything meanwhile.</div>');
  else {
    const st = s.state || {};
    if (st.power === false) out.push('<div class="banner warn">The robot is switched OFF. Press the OFF button at the top to switch it on.</div>');
    if (st.mode === 'crisis') { const g = s.gps || {}; out.push(`<div class="banner crisis">CRISIS MODE: rescue operations${g.state === 'fix' ? ` · GPS ${g.lat.toFixed(5)}, ${g.lon.toFixed(5)}` : ''}</div>`); }
    if (s.net && !s.net.online) out.push(`<div class="banner bad">NO INTERNET for ${dur(s.net.for_s)}: the robot uses its offline brain.</div>`);
    const now = Date.now() / 1000;
    const newest = {}; for (const a of st.alerts || []) newest[a.kind] = a;     // one (the newest) per kind
    for (const a of Object.values(newest)) if (now - a.t < 60) out.push(`<div class="banner ${a.kind === 'problem' ? 'bad' : a.kind === 'person' && st.mode !== 'crisis' ? 'info' : 'warn'}">${esc(a.text)} <small>(${ago(a.t)})</small></div>`);
  }
  const html = out.join('');
  if ($('banners').dataset.html !== html) { $('banners').innerHTML = html; $('banners').dataset.html = html; }
}
$('banners').onclick = (e) => { const a = e.target.dataset?.act; if (a === 'showlogs') { reconnect = null; location.hash = '#logs'; } if (a === 'hidere') { reconnect = null; banners(ST); } };

// ═════════ status (every second) ═════════
function pill(el, text, cls) { el.textContent = text; el.className = 'pill ' + (cls || ''); }
function sonarState(a) {
  const d = a?.distances;
  if (!d) return { text: a?.firmware?.includes('v3') ? 'sensors: no data' : 'no obstacle sensors', cls: '' };
  const near = Object.entries(d).filter(([k, v]) => v != null && v < (a.limits?.[k] ?? 20));
  if (near.length) return { text: `obstacle ${near.map(([k, v]) => `${k} ${v} cm`).join(', ')}`, cls: 'bad' };
  return { text: 'sensors: clear', cls: 'ok' };
}
async function poll() {
  let s = null;
  try { const r = await fetch('/api/status', { cache: 'no-store' }); if (r.ok) s = await r.json(); } catch {}
  if (!s) { ST = null; pill($('link'), "can't reach robot", 'bad'); if (lostAt === null) { lostAt = new Date(); lostSeq = L.last; } banners(null); hero(null); setFace(); return; }
  ST = s;
  if (lostAt !== null) { const since = lostAt; lostAt = null; await fetchLogs(); const n = L.all.filter((e) => e.seq > lostSeq).length; L.missedFrom = lostSeq;
    reconnect = `Back online. ${n} thing${n === 1 ? '' : 's'} happened while you were away (since ${since.toLocaleTimeString()}).`; renderLogs(); }
  applyState(s.state); banners(s); renderStatus(s);
}
function renderStatus(s) {
  pill($('link'), 'robot online', 'ok');
  pill($('netpill'), s.net ? (s.net.online ? 'internet ok' : 'NO INTERNET') : 'internet ?', s.net ? (s.net.online ? 'ok' : 'bad') : '');
  const g = s.gps;
  pill($('gpspill'), !g ? 'GPS off' : g.state === 'fix' ? `GPS ${g.sats} sats` : g.state === 'no fix' ? 'GPS no fix' : 'no GPS', !g ? '' : g.state === 'fix' ? 'ok' : g.state === 'no fix' ? 'warn' : '');
  const so = sonarState(s.arduino); pill($('sonarpill'), so.text, so.cls);
  const t = s.tablet;
  pill($('earspill'), t?.online ? (t.state === 'off' ? 'tablet ears paused' : 'tablet ears on') : 'tablet ears closed', t?.online ? (t.state === 'off' ? 'warn' : 'ok') : '');
  hero(s);
  if (page === 'drive') renderDrive(s);
  if (page === 'health') renderHealth(s);
}

// ═════════ home: face, profile, camera ═════════
const face = createFace($('heroface'));
let BUSY = null, busyTimer = null;
async function pollBusy() {
  clearTimeout(busyTimer);
  if (page !== 'home' || document.hidden) return;
  try { const r = await fetch('/api/busy', { cache: 'no-store' }); BUSY = r.ok ? await r.json() : null; } catch { BUSY = null; }
  setFace();
  busyTimer = setTimeout(pollBusy, 450);
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) pollBusy(); });
function setFace() {
  const b = BUSY;
  let st = 'idle';
  if (!ST || !b) st = 'offline';
  else if (b.power === false) st = 'off';
  else if (b.busy) st = 'talking';
  else if (b.thinking) st = 'thinking';
  else if (b.ears === 'hearing' || b.ears === 'thinking') st = 'hearing';
  else if (b.ears === 'listening') st = 'listening';
  face.set({ state: st, mode: b?.mode || ST?.state?.mode || 'standby' });
  const el = $('facestate');
  el.parentElement.className = 'facestate ' + st;
  el.textContent = st === 'listening' ? 'Listening through the tablet' : st === 'idle' && b && !b.ears ? 'Ready · tablet ears closed' : FACE_WORDS[st];
}
let PROFILE = null;
async function loadProfile() {
  const p = await api('profile'); if (p.ok === false) return;
  PROFILE = p;
  $('pmodel').textContent = p.model || 'ROVER-1';
  $('herotitle').textContent = `Hello, I am ${p.name || 'Brightly'}`;
  $('herotext').textContent = p.about || '';
  const stat = (v, l) => `<div class="stat"><b>${esc(v)}</b><span>${esc(l)}</span></div>`;
  $('pstats').innerHTML = [stat(p.facts ?? 0, 'facts known'), stat(p.people ?? 0, p.people === 1 ? 'person known' : 'people known'),
    stat(p.places ?? 0, 'places on map'), stat(p.heard_today ?? 0, 'heard today'), stat(dur(p.uptime_s), 'running')].join('');
}
setInterval(() => { if (page === 'home' && !document.hidden) loadProfile(); }, 15000);
function hero(s) {
  if (!s) { $('herotext').textContent = "Can't reach Brightly. Check that the robot is running and on the same Wi-Fi."; $('herofacts').innerHTML = ''; return; }
  const st = s.state || { power: true, mode: 'standby' };
  if (PROFILE) $('herotext').textContent = !st.power ? 'Switched off: not moving, talking or listening.' : (PROFILE.about || '');
  const a = s.arduino, p = s.pi, v = s.voice;
  const fact = (ok, t) => `<span class="pill ${ok === true ? 'ok' : ok === false ? 'bad' : 'warn'}">${ok === true ? '✓' : ok === false ? '✗' : '!'} ${esc(t)}</span>`;
  const vOk = !v ? null : v.mode === 'broken' ? false : v.mode === 'robot-fallback' ? null : true;
  $('herofacts').innerHTML = [
    fact(st.mode === 'crisis' ? null : true, st.mode === 'crisis' ? 'crisis mode' : 'standby mode'),
    fact(a.connected && !a.error, a.connected ? (a.error ? 'Arduino problem' : 'Arduino') : 'no Arduino (simulation)'),
    fact(s.camera.ok || s.camera.idle ? true : null, 'camera'),
    fact(vOk, !v ? 'voice ?' : v.engine === 'espeak' ? 'robot voice' : v.mode === 'robot-fallback' ? 'natural voice failed: robot voice' : v.mode === 'broken' ? 'no voice' : 'natural voice'),
    fact(s.net ? s.net.online : null, s.net?.online ? 'internet' : 'no internet'),
    fact(p.undervoltage_now ? false : p.undervoltage_since_boot ? null : true, p.undervoltage_now ? 'power too low' : p.undervoltage_since_boot ? 'power dipped' : 'power ok'),
    fact(a.distances ? true : null, a.distances ? 'obstacle sensors' : 'no obstacle sensors'),
  ].join('');
  const who = s.people?.in_view || [];
  $('camwho').hidden = !(who.length || s.people?.unknown_in_view);
  if (who.length || s.people?.unknown_in_view) $('camwho').textContent = 'Brightly sees: ' + [...who, ...(s.people.unknown_in_view ? [`${s.people.unknown_in_view} new face${s.people.unknown_in_view > 1 ? 's' : ''}`] : [])].join(', ');
}

// ═════════ drive ═════════
$('look').onclick = async () => {
  $('lookres').textContent = 'looking…';
  const r = await api('look', {});
  const o = (r.objects || []).map((x) => `${x.label} ${Math.round(x.score * 100)}%`).join(', ');
  $('lookres').textContent = o ? 'I see: ' + o : 'Nothing recognised. ' + (r.note || r.error || '');
};
const DIRS = { F: 'forward', B: 'backward', L: 'turning left', R: 'turning right' };
let held = null, holdTimer = null, pressT = 0, tapTimer = null, tapping = false;
const speed = () => +$('speed').value;
$('speed').oninput = () => ($('speedv').textContent = speed());
function sendHold() {
  if (!held) return;
  api('drive', { dir: held, speed: speed() }).then((r) => { if (r.ok === false) { $('driveres').textContent = '✗ ' + r.error; toast(r.error, true); stopNow(); } });
}
function press(d) {
  clearTimeout(tapTimer); tapping = false;
  if (held === d) return;
  held = d; pressT = Date.now(); mark(); sendHold();
  clearInterval(holdTimer); holdTimer = setInterval(sendHold, 200);
  $('driveres').textContent = `Moving ${DIRS[d]}…`;
}
function release() {                       // a quick tap keeps going a little (a small step)
  if (!held || tapping) return;
  const dt = Date.now() - pressT;
  if (dt < 350) { tapping = true; tapTimer = setTimeout(stopNow, 650 - dt); } else stopNow();
}
function stopNow() {
  clearTimeout(tapTimer); tapping = false; clearInterval(holdTimer); holdTimer = null;
  if (held) { held = null; mark(); api('drive', { dir: 'S' }); $('driveres').textContent = 'Stopped.'; }
}
function mark() { document.querySelectorAll('#pad [data-d]').forEach((b) => b.classList.toggle('held', b.dataset.d === held)); }
document.querySelectorAll('#pad [data-d]').forEach((b) => {
  b.addEventListener('pointerdown', (e) => { e.preventDefault(); try { b.setPointerCapture(e.pointerId); } catch {} press(b.dataset.d); });
  ['pointerup', 'pointercancel'].forEach((ev) => b.addEventListener(ev, release));
  b.addEventListener('contextmenu', (e) => e.preventDefault());
});
$('stop').addEventListener('pointerdown', (e) => { e.preventDefault(); stopNow(); api('drive', { dir: 'S' }); api('nav', { action: 'stop' }); $('driveres').textContent = 'Stopped.'; });
const keys = { w: 'F', arrowup: 'F', s: 'B', arrowdown: 'B', a: 'L', arrowleft: 'L', d: 'R', arrowright: 'R' };
const typing = (e) => ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName);
document.addEventListener('keydown', (e) => {
  if (typing(e) || page !== 'drive' || e.repeat || e.ctrlKey || e.metaKey || e.altKey) return;
  const k = e.key.toLowerCase();
  if (k === ' ') { e.preventDefault(); stopNow(); api('drive', { dir: 'S' }); return; }
  if (keys[k]) { e.preventDefault(); press(keys[k]); }
});
document.addEventListener('keyup', (e) => { const k = e.key.toLowerCase(); if (keys[k] && held === keys[k]) { pressT = 0; release(); } });
window.addEventListener('blur', stopNow);
document.addEventListener('visibilitychange', () => { if (document.hidden) stopNow(); });
function renderDrive(s) {
  const a = s.arduino;
  $('replies').innerHTML = (a.replies || []).slice().reverse().map((l) => `<li class="${/OBSTACLE|BLOCKED/.test(l) ? 'stop' : ''}">${esc(l)}</li>`).join('')
    || `<li>${a.connected ? (a.link_ok === undefined ? 'Replies show here with the new brain.' : 'Nothing yet. Press an arrow.') : 'No Arduino: driving only moves the map (simulation).'}</li>`;
  if (a.last_stop && Date.now() / 1000 - a.last_stop.t < 6) $('driveres').textContent = a.last_stop.text.replace('OBSTACLE stopped:', 'Stopped for an obstacle:').replace('BLOCKED forward:', "Won't go forward, something is close:");
  if (a.error && held) $('driveres').textContent = '✗ ' + a.error;
  drawRadar(a);
}
function drawRadar(a) {
  const c = $('radar'), dpr = Math.min(2, devicePixelRatio || 1), W = c.clientWidth || 320, H = Math.round(W * 170 / 320);
  if (c.width !== W * dpr) { c.width = W * dpr; c.height = H * dpr; }
  const g = c.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  const cx = W / 2, cy = H - 26, R = H - 44, maxCm = 200, d = a?.distances, lim = a?.limits || { front: 25, left: 15, right: 15 };
  const css = getComputedStyle(document.body);
  for (const [name, ang] of [['left', -38], ['front', 0], ['right', 38]]) {
    const v = d ? d[name] : undefined, rad = (ang - 90) * Math.PI / 180;
    const len = v == null ? R : Math.max(8, Math.min(1, v / maxCm) * R);
    const col = !d ? '#3a4a6b' : v == null ? '#34d399' : v < lim[name] ? '#f87171' : v < 60 ? '#fbbf24' : '#34d399';
    g.fillStyle = col + (v == null ? '33' : '55'); g.beginPath(); g.moveTo(cx, cy); g.arc(cx, cy, len, rad - 0.22, rad + 0.22); g.closePath(); g.fill();
    g.fillStyle = css.getPropertyValue('--text'); g.font = '600 13px system-ui'; g.textAlign = 'center';
    const tx = cx + Math.cos(rad) * (R * 0.62), ty = cy + Math.sin(rad) * (R * 0.62);
    g.fillText(!d ? '–' : v == null ? 'clear' : v + ' cm', tx, ty);
  }
  g.fillStyle = css.getPropertyValue('--accent'); g.beginPath(); g.roundRect ? g.roundRect(cx - 22, cy - 10, 44, 30, 7) : g.rect(cx - 22, cy - 10, 44, 30); g.fill();
  $('sonartext').textContent = !d ? (a?.firmware?.includes('v3') ? 'Sketch v3 is running but no distances yet: check the sensor wires.' : 'No distances: flash the Arduino sketch v3 and connect the 3 sensors (see Checks & help → Parts guide).')
    : 'Green = clear, yellow = getting close, red = too close (it won\'t drive forward). "clear" = nothing within 4 m.';
}

// ═════════ talk ═════════
const TRY = ['take me to the library', 'where is the washroom?', 'what do you see?', 'look around', 'who am I?',
  'remember my face, my name is …', 'tell me a fun fact', 'remember that the canteen opens at 1 pm', 'what do you remember?',
  'move forward', 'turn left', 'stop', 'crisis mode', 'standby mode', 'go to sleep', 'wake up'];
$('trychips').innerHTML = TRY.map((t) => `<button class="chip" type="button">${esc(t)}</button>`).join('');
$('trychips').onclick = (e) => {
  if (!e.target.classList.contains('chip')) return;
  const t = e.target.textContent;
  if (t.includes('…')) { $('ins').value = t.replace('…', ''); $('ins').focus(); setTalkMode('ask'); return; }
  instruct(t, 'portal text');
};
let talkMode = 'ask';
function setTalkMode(m) {
  talkMode = m; document.querySelectorAll('#talkmode button').forEach((b) => b.classList.toggle('on', b.dataset.tm === m));
  $('ins').placeholder = m === 'ask' ? 'Ask or tell it something…' : 'The robot says these exact words…';
  $('insres').textContent = m === 'ask' ? "It goes to the robot's brain, as if you said it to the robot." : 'The robot says your words exactly (no AI).';
}
document.querySelectorAll('#talkmode button').forEach((b) => (b.onclick = () => setTalkMode(b.dataset.tm)));
async function instruct(text, source, out = $('insres')) {
  out.textContent = `You: "${text}"   …thinking`;
  const r = await api('instruct', { text, source });
  out.textContent = r.ok ? `Brightly: ${r.reply || '(done)'}  (${r.took_s}s)` : `Not sent: ${r.error || 'error'}`;
  loadSession();
}
async function sayExact(text) {
  const r = await api('say', { text }); if (r.ok === false) return toast(r.error, true);
  $('insres').textContent = `Speaking: "${text}"`;
}
$('insf').onsubmit = (e) => { e.preventDefault(); const t = $('ins').value.trim(); if (!t) return; $('ins').value = ''; talkMode === 'say' ? sayExact(t) : instruct(t, 'portal text'); };
function bubbles(el, sess) {
  const turns = sess?.turns || [];
  el.innerHTML = turns.map((t) => `<div class="bubble you">${esc(t.user)}</div><div class="bubble bot">${esc(t.bot)}</div>`).join('')
    || `<p class="empty">${sess?.note ? esc(sess.note) : 'Nothing said yet in this conversation.'}</p>`;
  el.scrollTop = el.scrollHeight;
}
async function loadSession() {
  const s = await api('session');
  bubbles($('bubbles'), s); bubbles($('teachbubbles'), s);
  const mins = Math.round((s.timeout_s || 300) / 60);
  $('teachtimeout').textContent = `${mins} minute${mins === 1 ? '' : 's'}`;
  $('sessinfo').textContent = s.turns?.length ? `Forgotten after ${mins} min of quiet${s.idle_s != null ? ` (quiet for ${dur(s.idle_s)})` : ''}. Long-term facts stay.` : '';
}
setInterval(() => { if (!document.hidden && (page === 'drive' || (page === 'teach' && sub !== 'people' && sub !== 'talks'))) loadSession(); }, 3000);
for (const id of ['sessclear', 'teachclear']) $(id).onclick = async () => { await api('session', { action: 'clear' }); loadSession(); toast('Conversation forgotten (long-term facts are kept)'); };

// microphone (record while held → 16 kHz WAV → the Pi's whisper → instruct)
function encodeWav(chunks, len, rate) {
  const all = new Float32Array(len); let o = 0; for (const c of chunks) { all.set(c, o); o += c.length; }
  const ratio = rate / 16000, n = Math.floor(all.length / ratio), pcm = new Int16Array(n);
  for (let i = 0; i < n; i++) { let a = 0; const s = Math.floor(i * ratio), e = Math.min(all.length, Math.floor((i + 1) * ratio));
    for (let j = s; j < e; j++) a += all[j]; pcm[i] = Math.max(-1, Math.min(1, a / Math.max(1, e - s))) * 32767; }
  const b = new ArrayBuffer(44 + pcm.length * 2), v = new DataView(b), w = (p, t) => { for (let i = 0; i < t.length; i++) v.setUint8(p + i, t.charCodeAt(i)); };
  w(0, 'RIFF'); v.setUint32(4, 36 + pcm.length * 2, true); w(8, 'WAVE'); w(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, 16000, true); v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, 'data'); v.setUint32(40, pcm.length * 2, true);
  new Int16Array(b, 44).set(pcm); return b;
}
async function openMic(onLevel) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  if (ctx.state === 'suspended') { try { await ctx.resume(); } catch {} }
  const node = ctx.createScriptProcessor(4096, 1, 1), rec = { stream, ctx, node, chunks: [], len: 0 };
  node.onaudioprocess = (e) => { const d = new Float32Array(e.inputBuffer.getChannelData(0)); if (rec.len < ctx.sampleRate * 20) { rec.chunks.push(d); rec.len += d.length; }
    if (onLevel) { let s = 0; for (const x of d) s += x * x; onLevel(Math.sqrt(s / d.length)); } };
  ctx.createMediaStreamSource(stream).connect(node); node.connect(ctx.destination);
  return rec;
}
function closeMic(rec) { rec.node.disconnect(); rec.stream.getTracks().forEach((t) => t.stop()); const rate = rec.ctx.sampleRate; rec.ctx.close(); return rate; }
function micError(e) {
  if (e.name === 'NotAllowedError') return 'The microphone is blocked for this page. In Chrome tap the icon left of the address (ⓘ or the lock) → Permissions → Microphone → Allow, then reload.';
  if (e.name === 'NotFoundError') return 'No microphone found on this device.';
  return e.message;
}
let rec = null, recBusy = false, micUp = false;
const micBtn = $('mic'), micLabel = micBtn.querySelector('span');
async function micStart() {
  if (rec || recBusy) return;
  micUp = false;
  if (!window.isSecureContext || !navigator.mediaDevices) { $('insres').textContent = 'The microphone needs one Chrome setting first: open "Mic check" on the right.'; $('miccheck').open = true; renderMicSteps(); return; }
  recBusy = true;
  try { rec = await openMic(); } catch (e) { $('insres').textContent = micError(e); rec = null; recBusy = false; return; }
  recBusy = false;
  if (micUp) { micStop(); return; }                  // let go while the mic was opening
  micBtn.classList.add('rec'); micLabel.textContent = 'Listening… let go'; $('insres').textContent = 'Listening…';
}
async function micStop() {
  micUp = true;
  if (!rec) return; const r = rec; rec = null;
  micBtn.classList.remove('rec'); micLabel.textContent = 'Hold to talk';
  const rate = closeMic(r);
  if (r.len < rate * 0.3) { $('insres').textContent = 'Too short: hold the button while you speak.'; return; }
  $('insres').textContent = 'Understanding what you said…';
  let res; try { res = await (await fetch('/api/listen', { method: 'POST', headers: { 'Content-Type': 'audio/wav', 'X-Brightly': '1' }, body: encodeWav(r.chunks, r.len, rate) })).json(); }
  catch (e) { res = { ok: false, error: e.message }; }
  if (!res.ok) { $('insres').textContent = 'Could not understand: ' + res.error; return; }
  if (!res.text) { $('insres').textContent = 'Heard nothing clear. Try again, a bit louder.'; return; }
  talkMode === 'say' ? sayExact(res.text) : instruct(res.text, 'portal voice');
}
micBtn.addEventListener('pointerdown', (e) => { e.preventDefault(); try { micBtn.setPointerCapture(e.pointerId); } catch {} micStart(); });
['pointerup', 'pointercancel'].forEach((ev) => micBtn.addEventListener(ev, micStop));

// mic check: says exactly what is wrong
async function renderMicSteps() {
  const steps = [];
  const secure = window.isSecureContext;
  steps.push([secure, secure ? 'This page is allowed to use a microphone.'
    : `This page is not allowed to use a microphone yet. In <b>Chrome</b>: open <code>chrome://flags/#unsafely-treat-insecure-origin-as-secure</code>, set it to <b>Enabled</b>, type exactly <code>${esc(location.origin)}</code> in the box (no / at the end), tap <b>Relaunch</b>. Samsung Internet can't do this; use Chrome.`]);
  steps.push([!!navigator.mediaDevices, navigator.mediaDevices ? 'This browser supports microphones.' : 'Microphone not available in this browser (fix step 1 first, or use Chrome).']);
  let perm = 'unknown';
  try { perm = (await navigator.permissions.query({ name: 'microphone' })).state; } catch {}
  steps.push([perm === 'denied' ? false : perm === 'granted' ? true : null, perm === 'denied' ? 'Permission is BLOCKED: tap the icon left of the address → Permissions → Microphone → Allow, then reload.'
    : perm === 'granted' ? 'Permission is granted.' : 'Chrome will ask for permission when you test: tap Allow.']);
  steps.push([null, 'Press "Test the microphone", say something for 3 seconds, and check the text below. On the tablet, use the Tablet ears page (same rules).']);
  $('micsteps').innerHTML = steps.map(([ok, t]) => `<li class="${ok === true ? 'ok' : ok === false ? 'bad' : ''}">${ok === true ? '✓ ' : ok === false ? '✗ ' : ''}${t}</li>`).join('');
}
$('miccheck').addEventListener('toggle', () => { if ($('miccheck').open) renderMicSteps(); });
$('mictest').onclick = async () => {
  if (!window.isSecureContext || !navigator.mediaDevices) { renderMicSteps(); $('micres').textContent = '✗ Fix step 1 first.'; return; }
  let r; try { r = await openMic((lvl) => ($('miclvl').style.width = Math.min(100, lvl * 600) + '%')); }
  catch (e) { $('micres').textContent = '✗ ' + micError(e); renderMicSteps(); return; }
  $('micres').textContent = 'Recording… speak now (3 s)';
  await new Promise((ok) => setTimeout(ok, 3000));
  const rate = closeMic(r); $('miclvl').style.width = '0';
  $('micres').textContent = 'Sending to the robot to understand…';
  let res; try { res = await (await fetch('/api/listen', { method: 'POST', headers: { 'Content-Type': 'audio/wav', 'X-Brightly': '1' }, body: encodeWav(r.chunks, r.len, rate) })).json(); }
  catch (e) { res = { ok: false, error: e.message }; }
  $('micres').textContent = !res.ok ? '✗ The robot could not turn it into text: ' + res.error : res.text ? `✓ It heard: "${res.text}" (${res.took_s}s). The microphone works.` : '? It heard nothing clear: speak louder or closer.';
  renderMicSteps();
};

// ═════════ teach: sub-tabs ═════════
function showTeach(which) {
  sub = which;
  document.querySelectorAll('#teachtabs a').forEach((a) => a.classList.toggle('on', a.dataset.sub === which));
  document.querySelectorAll('.sub').forEach((s) => (s.hidden = s.dataset.sub !== which));
  $('pagesub').textContent = { knows: 'what it knows', talks: 'how it talks', people: 'people it recognises' }[which];
  if (which === 'knows') { loadMemory(); loadSession(); }
  if (which === 'talks') loadBrain();
  if (which === 'people') loadPeople();
}

// ═════════ teach: what it knows (memory) ═════════
let MEM = [], USED = [], memFilter = 'all';
const CATS = ['info', 'person', 'place', 'rule', 'schedule'];
async function loadMemory() { const r = await api('memory'); if (r.ok === false) return toast(r.error, true); MEM = r.items || []; USED = r.last_used || []; renderMemory(); }
function renderMemory() {
  const q = $('memsearch').value.trim().toLowerCase();
  const c = { all: MEM.length }; CATS.forEach((k) => (c[k] = MEM.filter((m) => m.category === k).length));
  $('memchips').innerHTML = ['all', ...CATS].map((k) => `<button class="chip${memFilter === k ? ' on' : ''}" data-k="${k}">${k === 'all' ? 'All' : k[0].toUpperCase() + k.slice(1)} ${c[k]}</button>`).join('');
  $('memchips').querySelectorAll('button').forEach((b) => (b.onclick = () => { memFilter = b.dataset.k; renderMemory(); }));
  $('memcount').textContent = `${MEM.filter((m) => m.enabled !== false).length} switched on`;
  const items = MEM.filter((m) => (memFilter === 'all' || m.category === memFilter) && (!q || m.text.toLowerCase().includes(q)))
    .slice().sort((a, b) => (b.pinned ? 1 : 0) - (a.pinned ? 1 : 0) || (b.created || 0) - (a.created || 0));
  $('memlist').innerHTML = items.map((m) => `<div class="mem${m.enabled === false ? ' off' : ''}${USED.includes(m.id) ? ' used' : ''}" data-id="${esc(m.id)}">
    <label class="switch" title="Use this fact"><input type="checkbox" data-act="toggle"${m.enabled === false ? '' : ' checked'}><span></span></label>
    <div><div class="text">${esc(m.text)}</div><div class="meta"><span class="cat ${esc(m.category)}">${esc(m.category)}</span><span>${m.modes === 'both' ? 'both modes' : esc(m.modes) + ' only'}</span>
      ${m.source === 'example' ? '<span class="tag example">example: edit me</span>' : `<span>· from ${esc(m.source || 'portal')}</span>`}
      ${USED.includes(m.id) ? '<span class="tag used">used in the last answer</span>' : ''}</div></div>
    <div class="acts"><button class="ghost${m.pinned ? ' pinned' : ''}" data-act="pin" title="Pinned facts are always used">${m.pinned ? 'Pinned' : 'Pin'}</button><button class="ghost" data-act="edit">Edit</button><button class="ghost danger" data-act="del">Delete</button></div></div>`).join('')
    || `<p class="empty">${MEM.length ? 'Nothing matches.' : 'No facts yet. Add one on the left, or press "Add the examples again".'}</p>`;
}
$('memsearch').oninput = renderMemory;
$('memf').onsubmit = async (e) => {
  e.preventDefault(); const text = $('memtext').value.trim(); if (!text) return;
  const r = await api('memory', { action: 'add', text, category: $('memcat').value, modes: $('memmodes').value });
  if (r.ok === false) return toast(r.error, true); $('memtext').value = ''; MEM = r.items; renderMemory(); toast('Remembered');
};
$('memlist').onclick = async (e) => {
  const act = e.target.dataset?.act; if (!act || act === 'toggle') return;
  const card = e.target.closest('.mem'), id = card.dataset.id, m = MEM.find((x) => x.id === id);
  let r;
  if (act === 'pin') r = await api('memory', { action: 'update', id, pinned: !m.pinned });
  if (act === 'del') { if (!confirm('Delete this fact?\n\n' + m.text)) return; r = await api('memory', { action: 'delete', id }); }
  if (act === 'edit') {
    card.querySelector('.text').innerHTML = `<textarea rows="3" maxlength="600">${esc(m.text)}</textarea>
      <div class="row wrap" style="margin-top:6px"><select>${CATS.map((c) => `<option${c === m.category ? ' selected' : ''}>${c}</option>`).join('')}</select>
      <select data-modes><option value="both"${m.modes === 'both' ? ' selected' : ''}>both modes</option><option value="standby"${m.modes === 'standby' ? ' selected' : ''}>standby only</option><option value="crisis"${m.modes === 'crisis' ? ' selected' : ''}>crisis only</option></select>
      <span class="spacer"></span><button class="ghost" data-act="cancel">Cancel</button><button class="primary" data-act="save">Save</button></div>`;
    card.querySelector('textarea').focus(); return;
  }
  if (act === 'cancel') return renderMemory();
  if (act === 'save') r = await api('memory', { action: 'update', id, text: card.querySelector('textarea').value, category: card.querySelector('select').value, modes: card.querySelector('[data-modes]').value, enabled: true });
  if (r) { if (r.ok === false) return toast(r.error, true); MEM = r.items; renderMemory(); }
};
$('memlist').onchange = async (e) => {
  if (e.target.dataset?.act !== 'toggle') return;
  const r = await api('memory', { action: 'update', id: e.target.closest('.mem').dataset.id, enabled: e.target.checked }); if (r.ok !== false) { MEM = r.items; renderMemory(); }
};
$('memexamples').onclick = async () => { const r = await api('memory', { action: 'examples' }); if (r.ok === false) return toast(r.error, true); MEM = r.items; renderMemory(); toast('Examples added (switched off: edit them, then switch on)'); };
$('memexport').onclick = () => {
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([JSON.stringify(MEM, null, 1)], { type: 'application/json' }));
  a.download = `brightly-memory-${new Date().toISOString().slice(0, 10)}.json`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
$('memimport').onchange = async (e) => {
  const f = e.target.files[0]; if (!f) return; e.target.value = '';
  let items; try { items = JSON.parse(await f.text()); } catch { return toast('That file is not valid JSON', true); }
  if (!Array.isArray(items)) return toast('Expected a list of facts', true);
  const r = await api('memory', { action: 'import', items }); if (r.ok === false) return toast(r.error, true); MEM = r.items; renderMemory(); toast(`Imported ${items.length} facts`);
};

// ═════════ teach: how it talks (personality) ═════════
const EXAMPLES = {
  standby: [
    ['Polite protocol droid (default)', null],
    ['Friendly museum guide', 'You are Brightly, a cheerful museum guide robot. Welcome visitors warmly, share one short interesting fact when asked about an exhibit, and guide people to rooms. Keep answers short and friendly.'],
    ['Fun robot for kids', 'You are Brightly, a playful robot friend for children. Use simple words, be kind and encouraging, add a little fun (a beep or a gentle joke), never be rude or scary. One or two short sentences.'],
    ['Formal office assistant', 'You are Brightly, a formal and efficient office assistant robot. Greet people politely, answer clearly and briefly, and guide visitors to the right office. No jokes.'],
    ['Hospital helper', 'You are Brightly, a gentle hospital helper robot. Speak calmly and kindly, help visitors find wards and departments, and remind people to keep quiet near patients. Never give medical advice: suggest asking a nurse.'],
    ['School receptionist', 'You are Brightly (also called Rover One), a polite and friendly service robot at a school. You greet visitors, answer their questions, and guide people to rooms. Speak like a courteous assistant: warm, clear and brief. If you don\'t know something, say so honestly and suggest asking the school office.'],
  ],
  crisis: [
    ['Rescue assistant (default)', null],
    ['Fire evacuation guide', 'You are Brightly, a fire evacuation robot. Speak slowly and clearly. Tell people to stay low under smoke, cover nose and mouth with cloth, never use lifts, and follow you or the exit signs to the assembly point. Ask if anyone is hurt or trapped.'],
    ['Earthquake helper', 'You are Brightly, an emergency robot after an earthquake. Tell people to keep away from windows and cracked walls, protect their head, and wait for rescuers if trapped. Ask if they are hurt and say help is coming.'],
    ['Medical emergency', 'You are Brightly, a calm first-response robot. Ask if the person is awake and breathing, tell people nearby to call 112 and stay with them, and keep everyone calm. Do not give detailed medical treatment instructions.'],
  ],
};
let DEFAULTS = {}, previewMode = null;
document.querySelectorAll('select.example').forEach((sel) => {
  sel.innerHTML += EXAMPLES[sel.dataset.for].map(([n], i) => `<option value="${i}">${esc(n)}</option>`).join('');
  sel.onchange = () => {
    if (sel.value === '') return; const m = sel.dataset.for, [, text] = EXAMPLES[m][+sel.value];
    $('p-' + m).value = text ?? DEFAULTS[m] ?? ''; count($('p-' + m)); sel.value = ''; toast('Example loaded: press Save to use it');
  };
});
async function loadBrain() {
  const s = await api('state'); if (s.ok === false) return toast(s.error, true);
  DEFAULTS = s.default_personas || {};
  for (const m of ['standby', 'crisis']) { const ta = $('p-' + m); if (document.activeElement !== ta) ta.value = s.personas[m]; count(ta); }
  if (!previewMode) { previewMode = s.mode; document.querySelectorAll('#previewseg button').forEach((x) => x.classList.toggle('on', x.dataset.preview === previewMode)); }
  applyState(s); loadPreview();
}
function count(ta) { ta.closest('.card').querySelector('.count').textContent = `${ta.value.length} / 4000`; }
document.querySelectorAll('.prompt textarea').forEach((ta) => (ta.oninput = () => count(ta)));
document.querySelectorAll('[data-save]').forEach((b) => (b.onclick = async () => {
  const m = b.dataset.save, r = await api('prompt', { mode: m, text: $('p-' + m).value });
  if (r.ok === false) return toast(r.error, true); toast(`Saved: used from the next answer in ${m} mode`); loadPreview();
}));
document.querySelectorAll('[data-reset]').forEach((b) => (b.onclick = async () => {
  const m = b.dataset.reset; if (!confirm(`Put the ${m} personality back to the default text?`)) return;
  const r = await api('prompt', { mode: m, reset: true }); if (r.ok === false) return toast(r.error, true);
  $('p-' + m).value = r.text; count($('p-' + m)); toast('Default restored'); loadPreview();
}));
document.querySelectorAll('#previewseg button').forEach((b) => (b.onclick = () => {
  previewMode = b.dataset.preview; document.querySelectorAll('#previewseg button').forEach((x) => x.classList.toggle('on', x === b)); loadPreview(); }));
async function loadPreview() { const r = await api('prompt_preview?mode=' + (previewMode || 'standby')); $('preview').textContent = r.text || r.error || ''; }
$('testf').onsubmit = (e) => { e.preventDefault(); const t = $('testin').value.trim(); if (!t) return; $('testin').value = ''; instruct(t, 'portal test', $('testout')); };

// ═════════ teach: people (faces) ═════════
let PEOPLE = [];
function faceProblem(st) {
  const e = st?.error || '';
  if (/not running/.test(e)) return 'Face recognition runs with the brain: start the robot with <code>~/start_rover.sh</code>.';
  if (/missing|get_face_models/.test(e)) return 'The face models are not on the robot yet. On the Pi run once:<br><code>bash ~/robotics-Brightly-/tools/pi/get_face_models.sh</code><br>then restart the robot.';
  if (/OpenCV|cv2|4\.8/.test(e)) return `OpenCV on the Pi is too old or missing. Run:<br><code>~/Coral/bin/pip install 'opencv-python-headless&gt;=4.8,&lt;4.11'</code><br>then restart the robot. <small>(${esc(e)})</small>`;
  return esc(e || 'starting…');
}
async function loadPeople() {
  const r = await api('people');
  const st = r.status || {};
  $('facestatus').innerHTML = st.ready ? '' : `<div class="card statusbox warn"><b class="warn">Face recognition is not ready.</b> ${faceProblem(st)}</div>`;
  PEOPLE = r.people || [];
  const seen = new Set(r.in_view || []);
  $('peoplecount').textContent = `${PEOPLE.length}`;
  $('peoplelist').innerHTML = PEOPLE.map((p) => `<div class="person${seen.has(p.name) ? ' seen' : ''}" data-id="${esc(p.id)}">
      ${p.thumb ? `<img src="/people/${encodeURIComponent(p.id)}.jpg?v=${p.samples}" alt="">` : `<span class="noimg">${esc(p.name[0] || '?')}</span>`}
      <div class="grow"><b>${esc(p.name)}</b><small>${seen.has(p.name) ? 'in front of the camera now' : p.last_seen ? 'seen ' + ago(p.last_seen) : 'added ' + (p.created ? when(p.created) : '')} · ${p.samples} photo${p.samples === 1 ? '' : 's'}</small>
      <div class="acts"><button data-pact="more" title="Take 3 more photos (better recognition)">More photos</button><button data-pact="rename">Rename</button><button class="danger" data-pact="del">Forget</button></div></div></div>`).join('')
    || '<p class="empty">Nobody yet. Introduce someone on the left.</p>';
}
setInterval(() => { if (page === 'teach' && sub === 'people' && !document.hidden) loadPeople(); }, 4000);
$('enrollf').onsubmit = async (e) => {
  e.preventDefault();
  const name = $('enrollname').value.trim();
  if (!name) { $('enrollres').textContent = 'Type their name first.'; return; }
  if (!$('enrollok').checked) { $('enrollres').textContent = 'Tick the box: only remember people who agreed.'; return; }
  $('enrollbtn').disabled = true; $('enrollres').textContent = `${name}: look straight at the camera and hold still…`;
  const r = await api('people', { action: 'enroll', name, consent: true });
  $('enrollbtn').disabled = false;
  if (r.ok === false) { $('enrollres').textContent = '✗ ' + r.error; return; }
  $('enrollres').textContent = `✓ Remembered ${r.person.name} (${r.person.added} of 3 photos had a clear face). Ask the robot "who am I?" to test.`;
  $('enrollname').value = ''; $('enrollok').checked = false; loadPeople();
};
$('peoplelist').onclick = async (e) => {
  const act = e.target.dataset?.pact; if (!act) return;
  const id = e.target.closest('.person').dataset.id, p = PEOPLE.find((x) => x.id === id);
  let r;
  if (act === 'more') { e.target.disabled = true; toast(`${p.name}: look at the camera…`); r = await api('people', { action: 'add_sample', id }); if (r.ok !== false) toast(`More photos of ${p.name} saved`); }
  if (act === 'rename') { const n = prompt('New name', p.name); if (!n || n.trim() === p.name) return; r = await api('people', { action: 'rename', id, name: n }); }
  if (act === 'del') { if (!confirm(`Forget ${p.name}? Their face picture and numbers are deleted from the robot.`)) return; r = await api('people', { action: 'delete', id }); if (r.ok !== false) toast(`${p.name} forgotten`); }
  if (r && r.ok === false) toast(r.error, true);
  loadPeople();
};
$('whobtn').onclick = async () => {
  $('whores').textContent = 'Looking…';
  const r = await api('people', { action: 'identify' });
  if (r.ok === false) { $('whores').textContent = '✗ ' + r.error; return; }
  const f = r.faces || [];
  $('whores').textContent = !f.length ? 'No face in front of the camera (come closer, in good light).'
    : f.map((x) => x.name ? `${x.name} (${Math.round(x.similarity * 100)}% match)` : `someone new (closest match ${Math.round(x.similarity * 100)}%)`).join(' · ');
  loadPeople();
};

// ═════════ look around (servo scan) ═════════
let SCAN = null, scanShown = null, scanTimer = null;
async function loadScan(id) {
  clearTimeout(scanTimer);
  const r = await api('scan');
  if (r.ok === false) { $('scanstate').textContent = r.error; return; }
  SCAN = r;
  const rig = r.rig || {};
  $('scanrig').innerHTML = `${esc(rig.text || '')}${rig.ok === false ? ' · <a href="#settings/servos">fix in Settings</a>' : ''}. The camera turns, takes a photo in every direction, finds things and people, then the vision AI describes the surroundings.`;
  $('scanico').classList.toggle('busy', !!r.busy);
  $('scanrun').disabled = !!r.busy || r.running === false;
  const m = /photo (\d+) of (\d+)/.exec(r.progress || '');
  $('scanprog').hidden = !r.busy;
  $('scanprog').firstElementChild.style.width = m ? Math.round(+m[1] / +m[2] * 60) + '%' : r.progress === 'checking the floor' ? '65%' : r.progress === 'looking at the photos' ? '75%' : r.progress === 'asking the vision AI' ? '88%' : '8%';
  $('scanstate').textContent = r.busy ? `Working: ${r.progress}…` : r.running === false ? 'The look-around runs with the brain: start the robot with start_rover.sh.' : '';
  $('scanlist').innerHTML = (r.scans || []).map((x) => `<button class="chip${(scanShown || r.last?.id) === x.id ? ' on' : ''}" data-scan="${esc(x.id)}">${esc(when(x.t))}${x.ai ? ' · AI' : ''}</button>`).join('') || '<p class="hint">No scans yet.</p>';
  if (id || !scanShown || scanShown === r.last?.id) showReport(id ? await api('scan?id=' + encodeURIComponent(id)) : r.last);
  if (page === 'scan') scanTimer = setTimeout(loadScan, r.busy ? 1000 : 5000);
}
function showReport(rep) {
  if (!rep || rep.ok === false) { $('scanreport').innerHTML = ''; return; }
  scanShown = rep.id;
  const lines = (rep.ai || '').split('\n').filter((l) => l.trim());
  const dist = rep.distances ? Object.entries(rep.distances).map(([k, v]) => `${{ f: 'front', l: 'left', r: 'right' }[k] || k} ${v == null ? 'clear' : v + ' cm'}`).join(' · ') : '';
  const views = [...(rep.views || []), ...(rep.floor ? [{ image: rep.floor, dir: 'floor ahead', objects: [], people: [] }] : [])];
  $('scanreport').innerHTML = `<div class="card">
    <div class="row wrap"><h2 style="margin:0">Scan of ${esc(when(rep.t))}</h2><span class="spacer"></span><span class="tag">${esc(rep.took_s)} s · ${views.length} photos${rep.ai_provider ? ' · ' + esc(rep.ai_provider) : ''}</span></div>
    ${rep.spoken ? `<p class="said">“${esc(rep.spoken)}”</p>` : ''}
    ${lines.length ? `<div class="aibox">${lines.map(esc).join('\n')}</div>` : `<p class="hint">${rep.ai_provider === null ? 'No vision AI description (offline, switched off, or no Gemini key): below is what the robot worked out by itself.' : ''}</p>`}
    <p class="hint"><b>Worked out on the robot:</b> ${esc(rep.summary || '')}${dist ? ` · <b>Distance sensors:</b> ${esc(dist)}` : ''}${rep.error ? ` · <span class="bad">${esc(rep.error)}</span>` : ''}</p>
    <div class="scangrid">${views.map((v) => `<figure class="view" style="margin:0"><img loading="lazy" src="/scans/${encodeURIComponent(rep.id)}/${encodeURIComponent(v.image)}" alt="${esc(v.dir)}"><span class="dir">${esc(v.dir)}</span>
      <figcaption class="what">${[...(v.people || []).map((n) => `<b>${esc(n)}</b>`), ...(v.objects || []).filter(([l]) => l !== 'person' || !(v.people || []).length).map(([l, s]) => `${esc(l)} ${Math.round(s * 100)}%`)].join(', ') || '<span class="muted">nothing recognised</span>'}</figcaption></figure>`).join('')}</div></div>`;
}
$('scanlist').onclick = (e) => { const id = e.target.dataset?.scan; if (id) { scanShown = id; loadScan(id); } };
$('scanrun').onclick = async () => {
  const r = await api('scan', { action: 'run' });
  if (r.ok === false) return toast(r.error || r.message, true);
  toast(r.message || 'Looking around'); scanShown = null; setTimeout(loadScan, 300);
};

// ═════════ health ═════════
function renderHealth(s) {
  const a = s.arduino, p = s.pi, c = s.camera, g = s.gps, v = s.voice, t = s.tablet, pe = s.people, sc = s.scan, cards = [];
  const card = (lbl, val, sub, cls, href) => cards.push(`<${href ? `a href="${href}"` : 'div'} class="card hcard ${cls || ''}"${href ? ' style="text-decoration:none;color:inherit"' : ''}><span class="lbl"><i></i>${lbl}</span><span class="val">${val}</span><span class="sub">${sub || ''}</span></${href ? 'a' : 'div'}>`);
  card('Arduino', a.connected ? (a.error ? 'Problem' : 'Connected') : 'Not connected', a.error ? esc(a.error) : a.firmware ? esc(a.firmware.replace('READY ', '')) : a.connected ? 'old sketch (no version)' : 'driving only moves the map', a.connected && !a.error ? 'ok' : 'warn');
  const d = a.distances;
  const allClear = d && ['front', 'left', 'right'].every((k) => d[k] == null);
  card('Obstacle sensors', !d ? 'No data' : allClear ? 'All clear' : ['front', 'left', 'right'].map((k) => `${k} ${d[k] == null ? 'clear' : d[k] + ' cm'}`).join(' · '),
    d ? 'nothing within 4 m = clear' : 'needs sketch v3 + 3 sensors', d ? 'ok' : 'warn');
  card('Camera', c.ok ? `${c.fps} fps` : c.idle ? 'Resting' : 'Starting', c.ok ? 'live' : c.idle ? 'turns on when someone looks' : esc(c.error || ''), c.ok || c.idle ? 'ok' : 'warn');
  if (v) {
    const word = v.engine === 'espeak' ? 'Robot voice' : { loaded: 'Natural · fast', 'per-reply': 'Natural · slower', starting: 'Starting', 'robot-fallback': 'Natural FAILED', broken: 'No voice' }[v.mode] || v.mode;
    card('Voice', word, v.error ? esc(v.error) : v.voice ? esc(v.voice) + (v.first_sound_s != null ? ` · first sound ${v.first_sound_s}s` : '') : '', v.mode === 'broken' ? 'bad' : v.mode === 'robot-fallback' ? 'warn' : 'ok', '#settings/voice');
  }
  card('Tablet ears', t?.online ? ({ off: 'Paused', listening: 'Listening', hearing: 'Hearing', thinking: 'Working' }[t.state] || 'Open') : 'Closed', t?.online ? 'the /ears page is open on a tablet' : t?.seen_s != null ? `last seen ${dur(t.seen_s)} ago` : 'open /ears on the tablet', t?.online ? (t.state === 'off' ? 'warn' : 'ok') : 'warn', '#settings/ears');
  if (pe) card('Face recognition', pe.ready ? `${pe.known} people` : 'Not ready', pe.ready ? (pe.in_view.length ? 'sees: ' + esc(pe.in_view.join(', ')) : 'nobody known in view') : esc(pe.error || 'starting'), pe.ready ? 'ok' : 'warn', '#teach/people');
  if (sc) card('Camera servos', sc.busy ? 'Scanning…' : /servos off/.test(sc.rig) ? 'Problem' : /no camera servos/.test(sc.rig) ? 'None' : 'Ready', esc(sc.rig), /servos off/.test(sc.rig) ? 'warn' : 'ok', '#scan');
  card('Pi power', p.undervoltage_now ? 'TOO LOW' : p.undervoltage_since_boot ? 'Dipped' : 'OK', p.undervoltage_now || p.undervoltage_since_boot ? 'charger too weak: use the official 5.1 V 3 A supply' : 'no under-voltage', p.undervoltage_now ? 'bad' : p.undervoltage_since_boot ? 'warn' : 'ok');
  card('CPU temperature', p.cpu_temp_c != null ? `${p.cpu_temp_c} °C` : '–', p.cpu_temp_c > 75 ? 'too hot: add a fan' : '', p.cpu_temp_c > 75 ? 'bad' : p.cpu_temp_c > 65 ? 'warn' : 'ok');
  card('Internet', s.net ? (s.net.online ? 'Online' : 'Offline') : '?', s.net && !s.net.online ? `for ${dur(s.net.for_s)}: offline brain in use` : 'cloud AI available', s.net ? (s.net.online ? 'ok' : 'bad') : '');
  card('Wi-Fi signal', p.wifi ? `${p.wifi.signal_dbm} dBm` : '–', p.wifi ? (p.wifi.signal_dbm > -60 ? 'strong' : p.wifi.signal_dbm > -75 ? 'okay' : 'weak') : '', p.wifi && p.wifi.signal_dbm < -75 ? 'warn' : 'ok');
  card('GPS', !g ? 'Off' : g.state === 'fix' ? `${g.lat.toFixed(5)}, ${g.lon.toFixed(5)}` : g.state === 'no fix' ? 'No satellites yet' : 'Not connected', g?.state === 'fix' ? `${g.sats} satellites` : 'needs open sky / see Parts guide', g?.state === 'fix' ? 'ok' : '');
  if (Array.isArray(s.llm)) card('AI brains', s.llm.map((x) => `${esc(x.provider)} ${x.available ? '✓' : '…'}`).join(' · '), s.llm.map((x) => `${x.used_today} today`).join(' · '), s.llm.some((x) => x.available) ? 'ok' : 'warn');
  if (s.ears) card('Speech-to-text', s.ears.whisper.startsWith('ok') ? 'Ready' : 'Problem', esc(s.ears.whisper), s.ears.whisper.startsWith('ok') ? 'ok' : 'warn');
  if (s.state) card('Memory', `${s.state.memory_count} facts`, 'Teach page', 'ok', '#teach');
  card('Load / RAM', `${p.load_1m ?? '–'} / ${p.mem_used_pct ?? '–'}%`, 'load above 4 = very busy', p.load_1m > 4 ? 'warn' : 'ok');
  card('Running for', dur(p.uptime_s), 'since the Pi started', '');
  card('Battery', 'Not measured', 'needs a voltage divider (Parts guide)', '');
  $('health').innerHTML = cards.join('');
}

// ═════════ logs ═════════
const KINDS = ['heard', 'said', 'saw', 'did', 'llm', 'net', 'error', 'system'];
const L = { day: null, today: null, last: -1, all: [], filter: 'all', missedFrom: null, loading: false };
let unread = 0;
function badge() { for (const id of ['lbadge', 'lbadge2']) { $(id).textContent = unread > 999 ? '999+' : unread; $(id).hidden = !unread; } }
function chipBar() {
  const c = { all: L.all.length }; KINDS.forEach((k) => (c[k] = 0)); L.all.forEach((e) => (c[e.kind] = (c[e.kind] || 0) + 1));
  $('chips').innerHTML = ['all', ...KINDS].map((k) => `<button class="chip${L.filter === k ? ' on' : ''}" data-k="${k}">${k === 'all' ? 'All' : k === 'llm' ? 'AI' : k[0].toUpperCase() + k.slice(1)} ${c[k] || 0}</button>`).join('');
  $('chips').querySelectorAll('button').forEach((b) => (b.onclick = () => { L.filter = b.dataset.k; renderLogs(); }));
}
function evHtml(e) {
  const t = new Date(e.t * 1000).toLocaleTimeString([], { hour12: false });
  const missed = L.missedFrom !== null && L.day === L.today && e.seq > L.missedFrom;
  return `<div class="ev k-${e.kind}${missed ? ' missed' : ''}"><time>${t}</time><b>${e.kind === 'llm' ? 'ai' : e.kind}</b><span>${esc(e.text)}</span></div>`;
}
function visible(e) { const q = $('lsearch').value.trim().toLowerCase(); return (L.filter === 'all' || e.kind === L.filter) && (!q || e.text.toLowerCase().includes(q)); }
function renderLogs() {
  if (page !== 'logs') return; chipBar(); const box = $('loglist');
  box.innerHTML = L.all.filter(visible).slice(-4000).map(evHtml).join('') || '<p class="empty">Nothing logged yet.</p>';
  if ($('lfollow').checked) box.scrollTop = box.scrollHeight;
}
$('lsearch').oninput = renderLogs;
$('lday').onchange = () => { L.day = $('lday').value; L.last = -1; L.all = []; fetchLogs(); };
async function fetchLogs() {
  if (L.loading) return; L.loading = true;
  try {
    const r = await api(`logs?day=${L.day || ''}&since=${L.last}`); if (!r.events) return;
    if (!L.day) L.day = r.day; L.today = r.today;
    const sel = $('lday'); if (sel.options.length !== r.days.length) sel.innerHTML = r.days.map((d) => `<option${d === L.day ? ' selected' : ''}>${d}</option>`).join('');
    if (!r.events.length) return;
    const first = L.last < 0;
    L.all.push(...r.events); if (L.all.length > 20000) L.all.splice(0, L.all.length - 20000); L.last = L.all[L.all.length - 1].seq;
    if (page !== 'logs') { if (!first) { unread += r.events.length; badge(); } return; }
    const box = $('loglist'), atEnd = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
    if (L.filter === 'all' && !$('lsearch').value && box.firstElementChild?.classList.contains('ev')) { chipBar(); box.insertAdjacentHTML('beforeend', r.events.filter(visible).map(evHtml).join('')); }
    else renderLogs();
    if ($('lfollow').checked && atEnd) box.scrollTop = box.scrollHeight;
  } finally { L.loading = false; }
}
setInterval(() => { if (L.day === L.today || L.day === null) fetchLogs(); }, 1500);

// ═════════ settings ═════════
// GPIO number -> header pin (14/15 are the GPS, 2/3 I2C: avoid those)
const HEADER = { 2: 3, 3: 5, 4: 7, 5: 29, 6: 31, 7: 26, 8: 24, 9: 21, 10: 19, 11: 23, 12: 32, 13: 33, 14: 8, 15: 10, 16: 36, 17: 11, 18: 12, 19: 35, 20: 38, 21: 40, 22: 15, 23: 16, 24: 18, 25: 22, 26: 37, 27: 13 };
for (const id of ['sv-pan_pin', 'sv-tilt_pin']) $(id).innerHTML = Object.entries(HEADER).map(([g, h]) => `<option value="${g}">GPIO${g} (pin ${h})${{ 12: ' · default pan', 13: ' · default tilt', 14: ' · GPS!', 15: ' · GPS!' }[g] || ''}</option>`).join('');
const VOICE_WORDS = {
  loaded: ['ok', 'Natural voice ready, kept loaded (fast).'], 'per-reply': ['ok', 'Natural voice works, but starts a new Piper for every reply (a bit slower).'],
  starting: ['warn', 'Preparing the natural voice…'], 'robot-fallback': ['bad', 'The natural voice FAILED, so the robot voice is used.'], broken: ['bad', 'No voice works: install espeak-ng or fix Piper.'],
};
async function loadSettings() {
  const [s, v, sc, pe] = await Promise.all([api('state'), api('voices'), api('scan'), api('people')]);
  if (s.ok === false) return toast(s.error, true);
  document.querySelectorAll('input[name=voice]').forEach((r) => (r.checked = r.value === s.voice_engine));
  document.querySelectorAll('input[name=rmic]').forEach((r) => (r.checked = r.value === (s.robot_mic || 'off')));
  $('rmicdev').value = s.robot_mic_device || 'default';
  $('beep').checked = s.thinking_sound !== false;
  $('cscan').checked = !!s.crisis_scan; $('cscans').value = s.crisis_scan_s;
  $('sesstimeout').value = Math.round((s.session_timeout_s || 300) / 60);
  $('tlisten').checked = s.tablet_listen !== false; $('tall').checked = s.tablet_answer_all !== false;
  $('gpeople').checked = s.greet_people !== false; $('gstrangers').checked = s.greet_strangers !== false;
  // voice
  const list = v.voices || [], cur = s.voice_model || v.current || '';
  $('voicemodel').innerHTML = (list.length ? list : [cur || 'no voices found']).map((n) => `<option${n === cur ? ' selected' : ''} value="${esc(n)}">${esc(n)}${v.problems?.[n] ? ' (broken)' : ''}</option>`).join('');
  $('voiceproblems').innerHTML = Object.entries(v.problems || {}).map(([n, w]) => `<p class="problem">⚠ ${esc(n)}: ${esc(w)}</p>`).join('');
  renderVoiceStatus(v.status, s.voice_engine);
  $('voicehint').innerHTML = 'Faster models: "low" is quickest, "medium" is a good balance, "high" sounds best but is slowest. Get another one on the Pi with:<br><code>cd ~/piper/piper && curl -fLO https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/low/en_US-ryan-low.onnx && curl -fLO https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/low/en_US-ryan-low.onnx.json</code>';
  // tablet
  const t = ST?.tablet;
  $('earsstatus').className = 'statusbox ' + (t?.online ? 'ok' : 'warn');
  $('earsstatus').innerHTML = t?.online ? `<b class="ok">The tablet page is open</b> · ${esc({ off: 'paused', listening: 'listening', hearing: 'hearing someone', thinking: 'working' }[t.state] || 'open')}` : '<b class="warn">No tablet connected.</b> Open /ears on the tablet.';
  // people
  const ps = pe.status || {};
  $('peoplestatus').className = 'statusbox ' + (ps.ready ? 'ok' : 'warn');
  $('peoplestatus').innerHTML = ps.ready ? `<b class="ok">Face recognition ready</b> · ${ps.people} ${ps.people === 1 ? 'person' : 'people'} known · OpenCV ${esc(ps.opencv || '')}` : `<b class="warn">Not ready.</b> ${faceProblem(ps)}`;
  // servos
  const cfg = sc.rig?.settings || {};
  for (const k of ['pan', 'tilt', 'pan_pin', 'tilt_pin', 'turn_s', 'speed', 'steps', 'tilt_level', 'tilt_down']) if (cfg[k] !== undefined) $('sv-' + k).value = cfg[k];
  $('sv-flip').checked = !!cfg.flip; $('sv-ai').checked = cfg.ai !== false;
  renderServoStatus(sc);
}
function renderVoiceStatus(vs, engine) {
  if (!vs) { $('voicestatus').className = 'statusbox warn'; $('voicestatus').innerHTML = '<b class="warn">The brain is not running</b>, so the voice can\'t be checked.'; return; }
  const [cls, word] = engine === 'espeak' ? ['ok', 'Instant robot voice selected.'] : VOICE_WORDS[vs.mode] || ['warn', vs.mode];
  $('voicestatus').className = 'statusbox ' + cls;
  $('voicestatus').innerHTML = `<b class="${cls}">${esc(word)}</b>${vs.voice ? ` · ${esc(vs.voice)}` : ''}${vs.first_sound_s != null ? ` · first sound after ${vs.first_sound_s}s` : ''}${vs.error ? `<pre>${esc(vs.error)}</pre>` : ''}${vs.espeak === false ? '<p class="hint">Robot voice (fallback) not installed: <code>sudo apt install -y espeak-ng</code></p>' : ''}`;
}
function renderServoStatus(sc) {
  const rig = sc.rig || {};
  $('servostatus').className = 'statusbox ' + (rig.ok === false ? 'warn' : 'ok');
  $('servostatus').innerHTML = `<b class="${rig.ok === false ? 'warn' : 'ok'}">${esc(rig.text || 'unknown')}</b>${sc.running === false ? ' · <span class="muted">tests need the brain running (start_rover.sh)</span>' : ''}${sc.busy ? ' · scanning now' : ''}`;
}
$('voicetest').onclick = async () => {
  $('voicetest').disabled = true; $('voicetestres').textContent = 'Speaking… listen to the robot';
  const r = await api('voice_test', {});
  $('voicetest').disabled = false;
  $('voicetestres').textContent = r.ok ? `✓ Natural voice works (${r.voice}, prepared in ${r.prepare_s}s). Did you hear it?` : `✗ ${r.error || 'failed'}`;
  const v = await api('voices'); renderVoiceStatus(v.status, ST?.state?.voice_engine);
};
async function saveSetting(obj, msg) { const r = await api('state', obj); if (r.ok === false) { toast(r.error, true); return null; } toast(msg || 'Saved'); return r; }
document.querySelectorAll('input[name=voice]').forEach((r) => (r.onchange = () => saveSetting({ voice_engine: r.value }, r.value === 'espeak' ? 'Instant robot voice (needs espeak-ng on the Pi)' : 'Natural voice')));
$('voicemodel').onchange = () => saveSetting({ voice_model: $('voicemodel').value }, 'Voice changed: loading it (about 10 s), then press "Test the voice"');
$('beep').onchange = () => saveSetting({ thinking_sound: $('beep').checked });
$('tlisten').onchange = () => saveSetting({ tablet_listen: $('tlisten').checked }, $('tlisten').checked ? 'The tablet listens all the time' : 'The tablet stops listening');
$('tall').onchange = () => saveSetting({ tablet_answer_all: $('tall').checked }, $('tall').checked ? 'It answers everything it hears' : 'It only answers "Rover, …" sentences');
$('gpeople').onchange = () => saveSetting({ greet_people: $('gpeople').checked });
$('gstrangers').onchange = () => saveSetting({ greet_strangers: $('gstrangers').checked });
document.querySelectorAll('input[name=rmic]').forEach((r) => (r.onchange = () => saveSetting({ robot_mic: r.value }, r.value === 'off' ? 'Robot microphone off' : 'Robot microphone on: watch Logs for "[ears]"')));
$('rmicsave').onclick = () => saveSetting({ robot_mic_device: $('rmicdev').value || 'default' });
$('cscan').onchange = () => saveSetting({ crisis_scan: $('cscan').checked });
$('cscansave').onclick = async () => { const r = await saveSetting({ crisis_scan_s: +$('cscans').value }); if (r) $('cscans').value = r.crisis_scan_s; };
$('sesssave').onclick = async () => { const r = await saveSetting({ session_timeout_s: Math.round(+$('sesstimeout').value * 60) }); if (r) $('sesstimeout').value = Math.round(r.session_timeout_s / 60); };
function servoForm() {
  const o = {}; for (const k of ['pan', 'tilt']) o[k] = $('sv-' + k).value;
  for (const k of ['pan_pin', 'tilt_pin', 'turn_s', 'speed', 'steps', 'tilt_level', 'tilt_down']) o[k] = +$('sv-' + k).value;
  o.flip = $('sv-flip').checked; o.ai = $('sv-ai').checked; return o;
}
$('svsave').onclick = async () => { const r = await saveSetting({ scan: servoForm() }, 'Servo settings saved'); if (r) renderServoStatus(await api('scan')); };
document.querySelectorAll('[data-sv]').forEach((b) => (b.onclick = async () => {
  const saved = await api('state', { scan: servoForm() });          // test with what is on screen
  if (saved.ok === false) return toast(saved.error, true);
  $('svres').textContent = 'Moving…'; b.disabled = true;
  const r = await api('scan', { action: 'test', test: b.dataset.sv });
  b.disabled = false;
  $('svres').textContent = r.ok === false ? '✗ ' + (r.error || 'failed') : '✓ ' + r.message;
  renderServoStatus(await api('scan'));
}));

// ═════════ checks & help ═════════
let CHECKS = [], RESULTS = {};
async function loadChecks() {
  if (!CHECKS.length) { try { CHECKS = await (await fetch('/static/checks.json', { cache: 'no-store' })).json(); } catch { CHECKS = []; } }
  RESULTS = (await api('checks')).results || {}; renderChecks();
}
function renderChecks() {
  const groups = [...new Set(CHECKS.map((c) => c.group))];
  $('checklist').innerHTML = groups.map((g) => `<div class="checkgroup"><h3>${esc(g)}</h3>${CHECKS.filter((c) => c.group === g).map((c) => {
    const r = RESULTS[c.id] || {};
    return `<div class="check ${r.status || ''}" data-id="${esc(c.id)}"><div><div class="t">${esc(c.title)}</div><div class="how">How: ${esc(c.how)}</div><div class="exp">Expected: <b>${esc(c.expect)}</b></div></div>
      <div class="btns">${['pass', 'fail', 'skip'].map((s) => `<button class="${s}${r.status === s ? ' on' : ''}" data-s="${s}">${s === 'pass' ? '✓ Works' : s === 'fail' ? '✗ Problem' : 'Skip'}</button>`).join('')}</div>
      ${r.status === 'fail' || r.note ? `<input class="cnote" placeholder="What happened? (saved on the robot)" value="${esc(r.note || '')}">` : ''}</div>`; }).join('')}</div>`).join('');
  const done = CHECKS.filter((c) => RESULTS[c.id]).length, passed = CHECKS.filter((c) => RESULTS[c.id]?.status === 'pass').length;
  $('checkcount').textContent = `${passed} working · ${done}/${CHECKS.length} checked`;
  $('checkbar').style.width = (CHECKS.length ? Math.round(done / CHECKS.length * 100) : 0) + '%';
}
$('checklist').onclick = async (e) => {
  const s = e.target.dataset?.s; if (!s) return; const id = e.target.closest('.check').dataset.id;
  const r = await api('checks', { id, status: RESULTS[id]?.status === s ? '' : s, note: RESULTS[id]?.note || '' }); if (r.ok === false) return toast(r.error, true);
  RESULTS = r.results; renderChecks();
};
$('checklist').onchange = async (e) => {
  if (!e.target.classList.contains('cnote')) return; const id = e.target.closest('.check').dataset.id;
  const r = await api('checks', { id, status: RESULTS[id]?.status || 'fail', note: e.target.value }); if (r.ok !== false) RESULTS = r.results;
};
$('checkreset').onclick = async () => { if (!confirm('Clear all test results?')) return; for (const id of Object.keys(RESULTS)) await api('checks', { id, status: '' }); RESULTS = {}; renderChecks(); };
function md(src) {
  const inline = (t) => esc(t).replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, txt, href) => /\.md$/.test(href) ? `<a href="#" data-doc="${esc(href.split('/').pop())}">${txt}</a>` : /^https?:\/\//.test(href) ? `<a href="${esc(href)}" target="_blank" rel="noopener">${txt}</a>` : txt);
  const L2 = src.replace(/\r/g, '').split('\n'), out = []; let i = 0;
  const isList = (l) => /^\s*([-*]|\d+\.)\s+/.test(l);
  while (i < L2.length) {
    const l = L2[i];
    if (l.startsWith('```')) { const b = []; i++; while (i < L2.length && !L2[i].startsWith('```')) b.push(L2[i++]); i++; out.push('<pre>' + esc(b.join('\n')) + '</pre>'); continue; }
    const h = l.match(/^(#{1,4})\s+(.*)/); if (h) { const n = Math.min(3, h[1].length); out.push(`<h${n}>${inline(h[2])}</h${n}>`); i++; continue; }
    if (/^\|/.test(l)) { let rows = []; while (i < L2.length && /^\|/.test(L2[i])) rows.push(L2[i++]); rows = rows.filter((r) => !/^\|[\s:|-]+\|?\s*$/.test(r));
      out.push('<table>' + rows.map((r, ri) => '<tr>' + r.replace(/^\||\|\s*$/g, '').split('|').map((c) => ri ? `<td>${inline(c.trim())}</td>` : `<th>${inline(c.trim())}</th>`).join('') + '</tr>').join('') + '</table>'); continue; }
    if (isList(l)) { const ord = /^\s*\d+\./.test(l), items = [];
      while (i < L2.length && isList(L2[i])) { items.push(L2[i].replace(/^\s*([-*]|\d+\.)\s+/, '')); i++; while (i < L2.length && /^\s{2,}\S/.test(L2[i]) && !isList(L2[i])) items[items.length - 1] += ' ' + L2[i++].trim(); }
      out.push((ord ? '<ol>' : '<ul>') + items.map((t) => `<li>${inline(t)}</li>`).join('') + (ord ? '</ol>' : '</ul>')); continue; }
    if (!l.trim()) { i++; continue; }
    const b = [l]; i++; while (i < L2.length && L2[i].trim() && !/^(#|```|\|)/.test(L2[i]) && !isList(L2[i])) b.push(L2[i++]);
    out.push('<p>' + inline(b.join(' ')) + '</p>');
  }
  return out.join('');
}
async function openDoc(name) { $('docview').innerHTML = '<p class="hint">Loading…</p>'; const r = await api('doc?name=' + encodeURIComponent(name)); $('docview').innerHTML = r.text ? md(r.text) : `<p class="bad">${esc(r.error || 'not found')}</p>`; $('docview').scrollIntoView({ behavior: 'smooth' }); }
document.addEventListener('click', (e) => { const d = e.target.closest?.('[data-doc]')?.dataset.doc; if (d) { e.preventDefault(); openDoc(d); } });

// ═════════ start ═════════
poll(); setInterval(poll, 1000); fetchLogs(); route();
