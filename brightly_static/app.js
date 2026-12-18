// Brightly robot console v5: left page tabs, dashboard (live camera, stats, activity), chat with Brightly on the
// right, one page per job. The map lives in map.js. Navy look by default, night look as an option.
import { initMap } from '/static/map.js';
import { FACE_WORDS } from '/static/face.js';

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
  chart: '<path d="M4 19h16"/><path d="M5 15l4-5 4 3 6-7"/>',
  ear: '<path d="M7 9a5 5 0 0 1 10 0c0 3-3 4-3 7a3 3 0 0 1-6 0"/><path d="M10 9a2 2 0 0 1 4 0"/>',
  people: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><circle cx="17" cy="9" r="2.5"/><path d="M16 14.5a5 5 0 0 1 5.5 5.5"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  send: '<path d="M4 12l16-8-6 16-3-7z"/>',
  speaker: '<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M16 9a4 4 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11"/>',
  alert: '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  chat: '<path d="M4 5h16v11H9l-5 4z"/><path d="M8 9.5h8M8 12.5h5"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  close: '<path d="M6 6l12 12M18 6L6 18"/>',
  refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 5v6h-6"/>',
  moon: '<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  spark: '<path d="M12 3l2.2 6.8L21 12l-6.8 2.2L12 21l-2.2-6.8L3 12l6.8-2.2z"/>',
  photo: '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>',
};
const icon = (n) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n] || ''}</svg>`;
function paintIcons(root = document) { root.querySelectorAll('i[data-icon]').forEach((el) => { el.outerHTML = el.className ? `<span class="${el.className}">${icon(el.dataset.icon)}</span>` : icon(el.dataset.icon); }); }
paintIcons();
// ═════════ pages ═════════
const PAGES = {
  home: ['Dashboard', 'everything at a glance'], drive: ['Drive', 'camera · move · obstacle sensors'],
  map: ['Map & guide', 'where it is · take people to rooms'], teach: ['Teach', 'what it knows · how it talks · people'],
  scan: ['Look around', 'scan the surroundings with the camera servos'], health: ['Health', 'is everything OK?'],
  logs: ['Logs', 'everything it heard, said, saw and did'],
  conversations: ['Conversations', 'every conversation, noted on the robot'], settings: ['Settings', 'voice, languages, people, servos, guides'],
  data: ['Data', 'the sensors: temperature, air, battery, tilt, rear distance'],
  gallery: ['Gallery', 'photos it took · what it watches for · tracking'],
};
const ALIASES = { talk: 'drive', personality: 'teach/talks', people: 'teach/people', memory: 'teach', servos: 'settings/servos', help: 'settings/guides', sensors: 'data' };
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
  if (p === 'home') { loadProfile(); renderActivity(true); setTimeout(pollLife, 60); setTimeout(pollHome, 80); }   // later: the timers are declared below
  if (p === 'data') setTimeout(pollData, 60);
  if (p === 'drive') setTimeout(pollSensors, 60);                                       // fast radar (declared below)
  setSide(false);
  if (p === 'teach') showTeach(['knows', 'talks', 'people'].includes(sub) ? sub : 'knows');
  if (p === 'scan') loadScan();
  if (p === 'gallery') loadGallery();
  if (p === 'logs') { unread = 0; badge(); renderLogs(); }
  if (p === 'settings') { loadSettings().then(() => { if (sub) $('set-' + sub)?.scrollIntoView({ behavior: 'smooth', block: 'start' }); }); }
  if (p === 'conversations') loadConvs();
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
  themeColor();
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
  const hp = s?.help;
  if (hp?.open) out.push(hp.state === 'answering'
    ? `<div class="banner help answering">🙋 You are talking to the customer through Brightly: tap 🎤 Speak, talk, tap again (or type in the chat). Their answers appear in the chat. <button class="primary" data-act="helpmic">🎤 Speak</button><button data-act="helpdone">Done</button></div>`
    : `<div class="banner help">🙋 <b>Someone asks for the supervisor:</b> <q>${esc(hp.text)}</q> <small>(${esc(hp.how)}, ${dur(hp.age_s)} ago)</small> <button class="primary" data-act="helpanswer">Answer</button><button data-act="helpdone">Done</button></div>`);
  helpAlarm(hp);
  if (reconnect) out.push(`<div class="banner info">${esc(reconnect)} <button data-act="showlogs">Show in Logs</button><button data-act="hidere" aria-label="Hide">✕</button></div>`);
  if (!s) out.push('<div class="banner bad">Can\'t reach the robot. Check the Wi-Fi. The robot keeps logging everything meanwhile.</div>');
  else {
    const st = s.state || {};
    if (st.power === false) out.push('<div class="banner warn">The robot is switched OFF. Press the OFF button at the top to switch it on.</div>');
    if (st.mode === 'crisis') { const g = s.gps || {}, cr = s.life?.crisis;
      const ask = cr?.asking ? ` · <b>How should Brightly proceed?</b>${cr.wait_s != null ? ` (it decides by itself in ${cr.wait_s} s)` : ''} ${crisisChoices(cr, true)}`
        : cr?.decision_text ? ` · ${esc(cr.decision_text)}` : '';
      out.push(`<div class="banner crisis">CRISIS MODE: rescue operations${g.state === 'fix' ? ` · GPS ${g.lat.toFixed(5)}, ${g.lon.toFixed(5)}` : ''}${ask}</div>`); }
    if (s.net && !s.net.online) out.push(`<div class="banner bad">NO INTERNET for ${dur(s.net.for_s)}: the robot uses its offline brain.</div>`);
    const now = Date.now() / 1000;
    const newest = {}; for (const a of st.alerts || []) newest[a.kind] = a;     // one (the newest) per kind
    for (const a of Object.values(newest)) if (now - a.t < 60) out.push(`<div class="banner ${a.kind === 'problem' ? 'bad' : (a.kind === 'person' && st.mode !== 'crisis') || a.kind === 'photo' ? 'info' : 'warn'}">${a.kind === 'watch' ? '👁 ' : ''}${esc(a.text)} <small>(${ago(a.t)})</small>${(a.kind === 'watch' || a.kind === 'photo') && page !== 'gallery' ? ' <a class="btn small" href="#gallery">Gallery</a>' : ''}</div>`);
    galSeen(st.alerts || []);
  }
  const html = out.join('');
  if ($('banners').dataset.html !== html) { $('banners').innerHTML = html; $('banners').dataset.html = html; }
}
$('banners').onclick = async (e) => {
  const a = e.target.dataset?.act;
  if (a === 'showlogs') { reconnect = null; location.hash = '#logs'; }
  if (a === 'hidere') { reconnect = null; banners(ST); }
  if (a === 'helpanswer') { const r = await api('help', { action: 'answer' }); if (r.ok === false) return toast(r.error, true);
    setChat(true); setTalkMode('say'); $('ins').placeholder = 'Type what Brightly should say to the customer…'; $('ins').focus(); toast('Brightly told them you are listening. Type your words: it says them exactly.'); }
  if (a === 'helpmic') { setChat(true); setTalkMode('say'); if (rec || recBusy) micStop(); else micStart('chat'); return; }
  if (a === 'helpdone') { const r = await api('help', { action: 'done' }); if (r.ok === false) return toast(r.error, true); setTalkMode('ask'); toast('Supervisor call closed'); }
};
// a ringing sound + the tab title until someone presses Answer or Done
let helpRing = 0, helpAudio = null;
function ring() {
  try {
    helpAudio = helpAudio || new (window.AudioContext || window.webkitAudioContext)();
    const c = helpAudio, t = c.currentTime;
    for (const [f, d] of [[880, 0], [1175, 0.18], [880, 0.36]]) {
      const o = c.createOscillator(), g = c.createGain(); o.frequency.value = f; o.type = 'sine';
      g.gain.setValueAtTime(0.0001, t + d); g.gain.exponentialRampToValueAtTime(0.25, t + d + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + d + 0.16);
      o.connect(g).connect(c.destination); o.start(t + d); o.stop(t + d + 0.17);
    }
  } catch {}
}
function helpAlarm(hp) {
  const calling = !!(hp?.open && hp.state === 'calling');
  $('helpbadge').hidden = !hp?.open;
  document.title = calling ? '🙋 Someone asks for you · Brightly' : 'Brightly Console';
  if (calling && Date.now() - helpRing > 8000) { helpRing = Date.now(); ring(); }
  if (!calling) helpRing = 0;
}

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
  if (!s) { ST = null; pill($('link'), "can't reach robot", 'bad'); if (lostAt === null) { lostAt = new Date(); lostSeq = L.last; } banners(null); homeStatus(null); setFace(); return; }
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
  homeStatus(s); vitals(s); dataBadge(s);
  if (page === 'drive') renderDrive(s);
  if (page === 'health') renderHealth(s);
  if (page === 'settings') renderMic(s.ears);
}

// ═════════ layout: page tabs (left), chat (right), navy / night look ═════════
const WIDE = matchMedia('(min-width: 1280px)');
const chatOpen = () => document.body.classList.contains('chat-open');
function syncScrim() { $('scrim').hidden = !(document.body.classList.contains('side-open') || (chatOpen() && !WIDE.matches)); }
function setSide(open) { document.body.classList.toggle('side-open', !!open); $('menubtn').setAttribute('aria-expanded', String(!!open)); syncScrim(); }
function setChat(open, remember = true) {
  document.body.classList.toggle('chat-open', !!open);
  if (remember && WIDE.matches) store.set('brightly.chat', open ? 'open' : 'closed');
  $('chatbtn').classList.toggle('on', !!open); $('chatbtn').setAttribute('aria-expanded', String(!!open));
  syncScrim();
  if (open) { loadSession(); pollBusy(); }
  requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));       // charts / map follow the new width
}
$('chatbtn').onclick = () => setChat(!chatOpen());
$('chatfab').onclick = () => { setChat(true); $('ins').focus(); };
$('chatclose').onclick = () => setChat(false);
$('menubtn').onclick = () => setSide(!document.body.classList.contains('side-open'));
$('scrim').onclick = () => { setSide(false); if (!WIDE.matches && chatOpen()) setChat(false, false); };
document.addEventListener('click', (e) => { if (e.target.closest?.('[data-openchat]')) { setChat(true); $('ins').focus(); } });
document.addEventListener('keydown', (e) => { if (e.key !== 'Escape') return; setSide(false); if (!WIDE.matches && chatOpen()) setChat(false, false); });
WIDE.addEventListener('change', () => setChat(WIDE.matches && store.get('brightly.chat', 'open') !== 'closed', false));
const theme = () => (document.documentElement.dataset.theme === 'night' ? 'night' : 'navy');
function themeColor() {
  const crisis = document.body.dataset.mode === 'crisis';
  document.querySelector('meta[name=theme-color]').content = theme() === 'night' ? (crisis ? '#16070d' : '#0d1124') : (crisis ? '#5b1427' : '#26365f');
}
function setTheme(t, save = true) {
  document.documentElement.dataset.theme = t; if (save) store.set('brightly.theme', t);
  $('themebtn').innerHTML = t === 'night' ? `${icon('sun')}<span>Navy look</span>` : `${icon('moon')}<span>Night look</span>`;
  themeColor(); renderActivity(true); drawVitals(); if (ST && page === 'drive') drawRadar(ST.arduino);
}
$('themebtn').onclick = () => setTheme(theme() === 'night' ? 'navy' : 'night');

// ═════════ Brightly's state (chat avatar) ═════════
let BUSY = null, busyTimer = null, busySeq = 0;
async function pollBusy() {
  const my = ++busySeq; clearTimeout(busyTimer);
  if (document.hidden) return;
  let b = null; try { const r = await fetch('/api/busy', { cache: 'no-store' }); b = r.ok ? await r.json() : null; } catch {}
  if (my !== busySeq) return;                                     // a newer poll took over
  BUSY = b; setFace();
  busyTimer = setTimeout(pollBusy, chatOpen() || page === 'home' ? 500 : 2500);
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) { pollBusy(); setTimeout(pollLife, 60); } });
function setFace() {
  const b = BUSY;
  let st = 'idle';
  if (!ST || !b) st = 'offline';
  else if (b.power === false) st = 'off';
  else if (b.busy) st = 'talking';
  else if (b.thinking) st = 'thinking';
  else if (b.ears === 'hearing' || b.ears === 'thinking') st = 'hearing';
  else if (b.ears === 'listening') st = 'listening';
  for (const id of ['chatavatar', 'chatfab']) $(id).dataset.state = st;
  const el = $('facestate');
  el.className = 'facestate ' + st;
  el.textContent = st === 'listening' ? 'Listening through the tablet' : st === 'idle' && b && !b.ears ? 'Ready · tablet ears closed' : FACE_WORDS[st];
}

// ═════════ dashboard: numbers, status, camera, vitals, activity ═════════
let PROFILE = null;
async function loadProfile() {
  const p = await api('profile'); if (p.ok === false) return;
  const first = !PROFILE; PROFILE = p; kpis();
  if (first) renderChat();                                        // the greeting uses the name
  homePeople();
}
async function homePeople() {
  const r = await api('people'); if (r.ok === false) return;
  const seen = new Set(r.in_view || []), list = (r.people || []).slice().sort((a, b) => (seen.has(b.name) - seen.has(a.name)) || (b.last_seen || 0) - (a.last_seen || 0));
  $('homepeople').innerHTML = list.slice(0, 8).map((p) => `<li class="${seen.has(p.name) ? 'seen' : ''}">${p.thumb ? `<img src="/people/${encodeURIComponent(p.id)}.jpg?v=${p.samples}" alt="">` : `<span class="noimg">${esc(p.name[0] || '?')}</span>`}
    <span class="grow"><b>${esc(p.name)}</b><small>${seen.has(p.name) ? 'here now' : p.last_seen ? 'seen ' + ago(p.last_seen) : 'not seen yet'}</small></span></li>`).join('')
    || `<li class="empty">${r.status && !r.status.ready ? 'Face recognition is not ready yet (see Teach → People).' : 'Nobody yet. Introduce yourself and Brightly will greet you by name.'}</li>`;
}
setInterval(() => { if (page === 'home' && !document.hidden) loadProfile(); }, 15000);
function kpis() {
  const p = PROFILE; if (!p) return;
  const inView = (ST?.people?.in_view?.length || 0) + (ST?.people?.unknown_in_view || 0);
  const said = L.day === L.today ? L.all.filter((e) => e.kind === 'said').length : null;
  $('k-people').textContent = p.people ?? 0;
  $('k-people-s').textContent = inView ? `${inView} in front of the camera now` : p.people === 1 ? 'person it knows by face' : 'people it knows by face';
  $('k-heard').textContent = p.heard_today ?? 0;
  $('k-heard-s').textContent = said != null ? `heard today · ${said} answer${said === 1 ? '' : 's'}` : 'things heard today';
  $('k-facts').textContent = p.facts ?? 0;
  $('k-facts-s').textContent = 'facts it remembers';
  $('k-places').textContent = p.places ?? 0;
  $('k-places-s').textContent = 'places it can guide to';
}
function homeStatus(s) {
  if (!s) {
    $('herofacts').innerHTML = '<li class="bad"><i>✗</i><span>Can\'t reach Brightly. Check that the robot is running and on the same Wi-Fi.</span></li>';
    $('statuscount').textContent = ''; $('statusbar').innerHTML = ''; $('camfps').textContent = ''; return;
  }
  const st = s.state || { power: true, mode: 'standby' };
  const a = s.arduino, p = s.pi, v = s.voice;
  const vOk = !v ? null : v.mode === 'broken' ? false : v.mode === 'robot-fallback' ? null : true;
  const rows = [
    [!st.power ? null : st.mode === 'crisis' ? null : true, !st.power ? 'Switched off: not moving, talking or listening' : st.mode === 'crisis' ? 'Crisis mode: rescue operations' : 'Standby mode: helps and guides'],
    [a.connected && !a.error, a.connected ? (a.error ? 'Arduino problem: ' + a.error : 'Arduino connected') : 'No Arduino (driving is simulated)'],
    [s.camera.ok || s.camera.idle ? true : null, s.camera.ok ? 'Camera live' : s.camera.idle ? 'Camera resting' : 'Camera starting'],
    [vOk, !v ? 'Voice unknown' : v.engine === 'espeak' ? 'Robot voice' : v.mode === 'robot-fallback' ? 'Natural voice failed: robot voice used' : v.mode === 'broken' ? 'No voice' : 'Natural voice'],
    [s.net ? s.net.online : null, s.net?.online ? 'Internet: cloud AI ready' : 'No internet: offline brain'],
    [p.undervoltage_now ? false : p.undervoltage_since_boot ? null : true, p.undervoltage_now ? 'Pi power too low' : p.undervoltage_since_boot ? 'Pi power dipped (weak charger)' : 'Pi power OK'],
    [a.distances ? true : null, a.distances ? 'Obstacle sensors working' : 'No obstacle sensors yet'],
    [s.people ? (s.people.ready ? true : null) : null, s.people?.ready ? 'Face recognition ready' : 'Face recognition not ready'],
  ];
  const cls = (ok) => (ok === true ? 'ok' : ok === false ? 'bad' : 'warn');
  $('herofacts').innerHTML = rows.map(([ok, t]) => `<li class="${cls(ok)}"><i>${ok === true ? '✓' : ok === false ? '✗' : '!'}</i><span>${esc(t)}</span></li>`).join('');
  const n = { ok: 0, warn: 0, bad: 0 }; rows.forEach(([ok]) => n[cls(ok)]++);
  $('statuscount').textContent = `${n.ok} OK · ${n.warn} to check · ${n.bad} problem${n.bad === 1 ? '' : 's'}`;
  $('statusbar').innerHTML = ['ok', 'warn', 'bad'].filter((k) => n[k]).map((k) => `<i class="${k}" style="flex:${n[k]}"></i>`).join('');
  $('herotext').textContent = PROFILE?.model || '';
  $('camfps').textContent = s.camera.ok && camOn === 'home' ? `${s.camera.fps} fps` : '';
  const who = s.people?.in_view || [];
  $('camwho').hidden = !(who.length || s.people?.unknown_in_view);
  if (who.length || s.people?.unknown_in_view) $('camwho').textContent = 'Brightly sees: ' + [...who, ...(s.people.unknown_in_view ? [`${s.people.unknown_in_view} new face${s.people.unknown_in_view > 1 ? 's' : ''}`] : [])].join(', ');
  kpis();
}

// small line / area chart (SVG): thin lines, light area wash, direct labels, crosshair + tooltip on hover
function lineChart(box, { xs, series, height = 170, yMin = 0, yMax, yfmt = (v) => v, xfmt = (x) => x, xticks = [], area = true, labels = true }) {
  const W = Math.max(240, box.clientWidth || 300), H = height, pad = { l: 34, r: labels && series.length > 1 ? 74 : 12, t: 10, b: 22 };
  const all = series.flatMap((s) => s.values).filter((v) => v != null);
  let lo = yMin ?? Math.min(...all), hi = yMax ?? Math.max(...all, lo + 1);
  if (yMin == null) { lo = Math.floor(lo - 1); hi = Math.ceil(hi + 1); }
  else { const step = hi <= 5 ? 1 : hi <= 10 ? 2 : Math.pow(10, Math.floor(Math.log10(hi))) * (hi / Math.pow(10, Math.floor(Math.log10(hi))) > 5 ? 2 : 1); hi = Math.ceil(hi / step) * step; if ((hi / step) % 2) hi += step; }
  const x0 = xs[0], x1 = xs[xs.length - 1];
  const X = (x) => pad.l + (x1 === x0 ? 0.5 : (x - x0) / (x1 - x0)) * (W - pad.l - pad.r);
  const Y = (v) => pad.t + (hi - v) / (hi - lo || 1) * (H - pad.t - pad.b);
  const grid = [lo, (lo + hi) / 2, hi].map((v) => `<line x1="${pad.l}" x2="${W - pad.r}" y1="${Y(v)}" y2="${Y(v)}" class="gl"/><text x="${pad.l - 6}" y="${Y(v) + 4}" class="ax" text-anchor="end">${esc(yfmt(Math.round(v * 10) / 10))}</text>`).join('');
  const kept = [];                                          // drop axis labels that would touch each other (keep the last one)
  for (const x of xticks) { while (kept.length && X(x) - X(kept[kept.length - 1]) < 46) { if (x === xticks[xticks.length - 1]) kept.pop(); else break; } if (!kept.length || X(x) - X(kept[kept.length - 1]) >= 46) kept.push(x); }
  const xt = kept.map((x, i) => `<text x="${X(x)}" y="${H - 5}" class="ax" text-anchor="${kept.length > 1 && i === kept.length - 1 && X(x) > W - pad.r - 20 ? 'end' : 'middle'}">${esc(xfmt(x))}</text>`).join('');
  const pts = (s) => s.values.map((v, i) => [X(xs[i]), v == null ? null : Y(v)]);
  const line = (p) => { let pen = 'M'; return p.map(([x, y]) => { if (y == null) { pen = 'M'; return ''; } const c = `${pen}${x.toFixed(1)},${y.toFixed(1)}`; pen = 'L'; return c; }).join(''); };
  const paths = series.map((s) => { const p = pts(s); const gaps = p.some((q) => q[1] == null);
    if (gaps) { const lone = p.filter((q, i) => q[1] != null && (i === 0 || p[i - 1][1] == null) && (i === p.length - 1 || p[i + 1][1] == null));
      return `<path d="${line(p)}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>` + lone.map(([x, y]) => `<circle cx="${x}" cy="${y}" r="2.5" fill="${s.color}"/>`).join(''); }
    return `${area ? `<path d="${line(p)}L${p[p.length - 1][0].toFixed(1)},${Y(lo)}L${p[0][0].toFixed(1)},${Y(lo)}Z" fill="${s.color}" fill-opacity=".12" stroke="none"/>` : ''}<path d="${line(p)}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`; }).join('');
  let ends = '';
  if (labels && series.length > 1) {                     // direct labels at the right end, pushed apart so they never overlap
    const L2 = series.map((s) => ({ s, y: Y(s.values[s.values.length - 1] ?? lo) })).sort((a, b) => a.y - b.y);
    for (let i = 1; i < L2.length; i++) if (L2[i].y - L2[i - 1].y < 14) L2[i].y = L2[i - 1].y + 14;
    const over = L2.length ? L2[L2.length - 1].y - (H - pad.b) : 0; if (over > 0) L2.forEach((l) => (l.y -= over));
    ends = L2.map(({ s, y }) => `<circle cx="${W - pad.r + 8}" cy="${y}" r="4" fill="${s.color}"/><text x="${W - pad.r + 16}" y="${y + 4}" class="lbl">${esc(s.name)}</text>`).join('');
  }
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" role="img" aria-label="${esc(series.map((s) => s.name).join(', '))} chart">${grid}${xt}${paths}${ends}<g class="hover" hidden><line class="cross" y1="${pad.t}" y2="${H - pad.b}"/>${series.map((s) => `<circle r="4.5" fill="${s.color}" class="hdot"/>`).join('')}</g><rect class="hit" x="${pad.l}" y="0" width="${W - pad.l - pad.r}" height="${H}" fill="transparent"/></svg><div class="tip" hidden></div>`;
  const svg = box.firstElementChild, g = svg.querySelector('.hover'), tip = box.querySelector('.tip');
  const show = (ev) => {
    const r = svg.getBoundingClientRect(), mx = (ev.clientX - r.left) * W / r.width;
    let i = 0, best = Infinity; xs.forEach((x, k) => { const d = Math.abs(X(x) - mx); if (d < best) { best = d; i = k; } });
    g.hidden = false; const cx = X(xs[i]);
    g.querySelector('.cross').setAttribute('x1', cx); g.querySelector('.cross').setAttribute('x2', cx);
    g.querySelectorAll('.hdot').forEach((c, k) => { const v = series[k].values[i]; c.style.display = v == null ? 'none' : ''; c.setAttribute('cx', cx); c.setAttribute('cy', Y(v ?? lo)); });
    tip.hidden = false;
    tip.innerHTML = `<b>${esc(xfmt(xs[i], true))}</b>` + series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}<b>${s.values[i] == null ? '–' : esc(yfmt(s.values[i]))}</b></span>`).join('');
    const left = cx / W * r.width; tip.style.left = Math.min(Math.max(0, left + 12), r.width - tip.offsetWidth) + 'px';
    if (left + 12 + tip.offsetWidth > r.width) tip.style.left = Math.max(0, left - 12 - tip.offsetWidth) + 'px';
  };
  svg.addEventListener('pointermove', show); svg.addEventListener('pointerdown', show);
  svg.addEventListener('pointerleave', () => { g.hidden = true; tip.hidden = true; });
}
const seriesColor = (n, onDark) => getComputedStyle(onDark || document.body).getPropertyValue('--s' + n).trim();

// CPU temperature: the robot keeps the last 2 hours (every 15 s); this page adds a value every 5 s. Shows 1 hour.
const VIT = []; let vitT = 0, vitLoaded = false;
const tempCls = (c) => (c == null ? '' : c >= 80 ? 'bad' : c >= 75 ? 'warn' : '');
async function loadVitals() {
  vitLoaded = true;
  try {
    const r = await (await fetch('/api/heat', { cache: 'no-store' })).json();
    if (Array.isArray(r.samples) && r.samples.length) { VIT.splice(0, VIT.length, ...r.samples.filter((x) => !VIT.length || x[0] < VIT[0][0]), ...VIT); drawVitals(); }
  } catch {}
}
function vitals(s) {
  const p = s.pi || {}, now = Date.now() / 1000;
  if (!vitLoaded) loadVitals();
  if (p.cpu_temp_c != null && now - vitT >= 5) { vitT = now; VIT.push([now, p.cpu_temp_c]); while (VIT.length && VIT[0][0] < now - 3600) VIT.shift(); if (page === 'home') drawVitals(); }
  if (page !== 'home') return;
  if (VIT.length < 2) drawVitals();
  $('v-temp').textContent = p.cpu_temp_c != null ? `${p.cpu_temp_c} °C` : '–';
  $('v-temp').className = 'bignum ' + tempCls(p.cpu_temp_c);
  $('v-temp').title = 'Fine below 75 °C · warm 75-79 °C (Brightly watches less) · from 80 °C the Pi slows itself down';
  $('v-load').textContent = p.load_1m ?? '–';
  $('v-ram').textContent = p.mem_used_pct != null ? p.mem_used_pct + '%' : '–';
  $('v-wifi').textContent = p.wifi ? `${p.wifi.signal_dbm} dBm` : '–';
  $('v-up').textContent = dur(p.uptime_s);
}
function drawVitals() {
  const box = $('v-chart'); if (page !== 'home') return;
  if (VIT.length < 2) { const t = ST && ST.pi?.cpu_temp_c == null ? 'No temperature reading on this computer.' : 'Collecting… (the robot keeps the last 2 hours)';
    if (box.textContent !== t) box.innerHTML = `<p class="hint">${t}</p>`; return; }
  const t1 = VIT[VIT.length - 1][0];
  lineChart(box, { xs: VIT.map((v) => v[0]), series: [{ name: 'CPU °C', color: seriesColor(1, box), values: VIT.map((v) => v[1]) }], height: 96, yMin: null,
    yfmt: (v) => `${v}°`, xfmt: (x, full) => (full ? new Date(x * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : t1 - x < 30 ? 'now' : `-${Math.round((t1 - x) / 60)} min`),
    xticks: [VIT[0][0], t1], labels: false });
}

// activity today: per hour, from the logs this page already has
const ACT = [['heard', 'Heard', ['heard']], ['said', 'Said', ['said']], ['did', 'Did & saw', ['did', 'saw']]];
let actT = 0;
function renderActivity(force) {
  if (page !== 'home') return;
  const now = Date.now(); if (!force && now - actT < 5000) return; actT = now;
  const box = $('actchart'), card = box.closest('.card');
  const evs = L.all.filter((e) => ACT.some(([, , k]) => k.includes(e.kind)));
  const today = L.day === L.today || L.day === null;
  const hourOf = (t) => new Date(t * 1000).getHours();
  const endH = today ? new Date().getHours() : 23;
  const firstH = evs.length ? hourOf(evs[0].t) : endH;
  const startH = Math.max(0, Math.min(firstH, endH - 7));
  const xs = []; for (let h = startH; h <= endH; h++) xs.push(h);
  const series = ACT.map(([id, name, kinds], n) => ({ name, color: seriesColor(n + 1, card), values: xs.map((h) => evs.filter((e) => kinds.includes(e.kind) && hourOf(e.t) === h).length) }));
  const max = Math.max(1, ...series.flatMap((s) => s.values));
  const hh = (h) => `${String(h).padStart(2, '0')}:00`;
  const step = xs.length > 12 ? 4 : xs.length > 6 ? 2 : 1;
  lineChart(box, { xs, series, height: 190, yMin: 0, yMax: max, xfmt: (h, full) => (full ? `${hh(h)}–${hh((h + 1) % 24)}` : hh(h)), xticks: xs.filter((h, i) => i % step === 0 || i === xs.length - 1) });
  $('actlegend').innerHTML = series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)} ${s.values.reduce((a, b) => a + b, 0)}</span>`).join('');
  $('acttable').innerHTML = `<table><tr><th>Hour</th>${series.map((s) => `<th>${esc(s.name)}</th>`).join('')}</tr>${xs.map((h, i) => `<tr><td>${hh(h)}</td>${series.map((s) => `<td>${s.values[i]}</td>`).join('')}</tr>`).join('')}</table>`;
  card.querySelector('h2').textContent = today ? 'Activity today' : `Activity on ${L.day}`;
  renderFeed();
}
const FEED = { heard: ['ear', 's1', 'heard'], said: ['speaker', 's2', 'said'], did: ['drive', 's3', 'did'], saw: ['eye', 's3', 'saw'], error: ['alert', 'bad', 'problem'], net: ['health', 'warn', 'internet'] };
function renderFeed() {          // the newest things, in plain words (motor details stay in Logs)
  const evs = L.all.filter((e) => FEED[e.kind] && !/^\[motor/.test(e.text)).slice(-6).reverse();
  $('feed').innerHTML = evs.map((e) => { const [ic, c, word] = FEED[e.kind];
    return `<li><span class="fic ${c}">${icon(ic)}</span><span class="ftext">${esc(e.text.replace(/^ROVER-1:\s*/, ''))}</span><span class="fmeta"><span class="tag">${word}</span><small>${new Date(e.t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</small></span></li>`; }).join('')
    || '<li class="empty">Nothing yet today. Say hello in the chat.</li>';
}
let rsz = 0;
window.addEventListener('resize', () => { cancelAnimationFrame(rsz); rsz = requestAnimationFrame(() => { if (page === 'home') { renderActivity(true); drawVitals(); } }); });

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
// two ways to drive: "Tap to go" (tap = go, tap again or STOP = stop; default on touch screens) and
// "Hold" (moves while the finger/mouse is down, a quick tap = a small step)
const LATCH_MAX_MS = 15000;                // tap-to-go stops by itself after 15 s, to be safe
let moveMode = store.get('brightly.movemode', matchMedia('(pointer: coarse)').matches ? 'tap' : 'hold'), latchTimer = null;
function setMoveMode(m) {
  moveMode = m; store.set('brightly.movemode', m); stopNow();
  document.querySelectorAll('#movemode button').forEach((b) => b.classList.toggle('on', b.dataset.mm === m));
  $('moveexplain').innerHTML = m === 'tap' ? '<b>Tap</b> an arrow = go. <b>Tap it again</b> or STOP = stop. (It stops by itself after 15 s.)'
    : '<b>Hold</b> an arrow = keep moving, let go = stop. A quick tap = a small step.';
}
document.querySelectorAll('#movemode button').forEach((b) => (b.onclick = () => setMoveMode(b.dataset.mm)));
function press(d) {
  clearTimeout(tapTimer); tapping = false;
  if (held === d) return;
  try { navigator.vibrate?.(15); } catch {}
  held = d; pressT = Date.now(); mark(); sendHold();
  clearInterval(holdTimer); holdTimer = setInterval(sendHold, 200);
  clearTimeout(latchTimer); if (moveMode === 'tap') latchTimer = setTimeout(stopNow, LATCH_MAX_MS);
  $('driveres').textContent = `Moving ${DIRS[d]}…` + (moveMode === 'tap' ? ' tap again to stop' : '');
}
function arrowDown(d) { if (moveMode === 'tap') { if (held === d) stopNow(); else press(d); } else press(d); }
function arrowUp() { if (moveMode === 'hold') release(); }
function release() {                       // a quick tap keeps going a little (a small step)
  if (!held || tapping) return;
  const dt = Date.now() - pressT;
  if (dt < 350) { tapping = true; tapTimer = setTimeout(stopNow, 650 - dt); } else stopNow();
}
function stopNow() {
  clearTimeout(tapTimer); clearTimeout(latchTimer); tapping = false; clearInterval(holdTimer); holdTimer = null;
  if (held) { held = null; mark(); api('drive', { dir: 'S' }); $('driveres').textContent = 'Stopped.'; }
}
function mark() { document.querySelectorAll('#pad [data-d]').forEach((b) => b.classList.toggle('held', b.dataset.d === held)); }
// touch screens get real touch events (some Android browsers cancel "pointer" presses on buttons);
// mouse and pen use pointer events. A touch also fires pointer events: those are ignored.
function bindPress(el, down, up) {
  let lastTouch = 0;
  const t = () => Date.now() - lastTouch < 800;
  el.addEventListener('touchstart', (e) => { e.preventDefault(); lastTouch = Date.now(); down(); }, { passive: false });
  for (const ev of ['touchend', 'touchcancel']) el.addEventListener(ev, (e) => { e.preventDefault(); lastTouch = Date.now(); up(); }, { passive: false });
  el.addEventListener('pointerdown', (e) => { if (e.pointerType === 'touch' || t()) return; e.preventDefault(); try { el.setPointerCapture(e.pointerId); } catch {} down(); });
  for (const ev of ['pointerup', 'pointercancel']) el.addEventListener(ev, (e) => { if (e.pointerType === 'touch' || t()) return; up(); });
  el.addEventListener('contextmenu', (e) => e.preventDefault());
}
document.querySelectorAll('#pad [data-d]').forEach((b) => bindPress(b, () => arrowDown(b.dataset.d), arrowUp));
bindPress($('stop'), () => { stopNow(); api('drive', { dir: 'S' }); api('nav', { action: 'stop' }); $('driveres').textContent = 'Stopped.'; try { navigator.vibrate?.(30); } catch {} }, () => {});
setMoveMode(moveMode);
const keys = { w: 'F', arrowup: 'F', s: 'B', arrowdown: 'B', a: 'L', arrowleft: 'L', d: 'R', arrowright: 'R' };
const typing = (e) => ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName);
document.addEventListener('keydown', (e) => {
  if (typing(e) || page !== 'drive' || e.repeat || e.ctrlKey || e.metaKey || e.altKey) return;
  const k = e.key.toLowerCase();
  if (k === ' ') { e.preventDefault(); stopNow(); api('drive', { dir: 'S' }); return; }
  if (keys[k]) { e.preventDefault(); press(keys[k]); }               // the keyboard always works like "Hold"
});
document.addEventListener('keyup', (e) => { const k = e.key.toLowerCase(); if (keys[k] && held === keys[k]) stopNow(); });
window.addEventListener('blur', stopNow);
document.addEventListener('visibilitychange', () => { if (document.hidden) stopNow(); });
function renderDrive(s) {
  const a = s.arduino;
  $('replies').innerHTML = (a.replies || []).slice().reverse().map((l) => `<li class="${/OBSTACLE|BLOCKED/.test(l) ? 'stop' : ''}">${esc(l)}</li>`).join('')
    || `<li>${a.connected ? (a.link_ok === undefined ? 'Replies show here with the new brain.' : 'Nothing yet. Press an arrow.') : 'No Arduino: driving only moves the map (simulation).'}</li>`;
  if (a.last_stop && Date.now() / 1000 - a.last_stop.t < 6) $('driveres').textContent = a.last_stop.text.replace('OBSTACLE stopped:', 'Stopped for an obstacle:').replace('BLOCKED forward:', "Won't go forward, something is close:");
  if (a.error && held) $('driveres').textContent = '✗ ' + a.error;
  renderCollision(a);
  if (!SENS) drawRadar(a);
}
// Fast sensor feed for the Drive page (4 times a second, light): the radar shows what the Arduino measures now
let SENS = null, sensTimer = null;
async function pollSensors() {
  clearTimeout(sensTimer);
  if (page !== 'drive' || document.hidden) { SENS = null; return; }
  try {
    const r = await fetch('/api/sensors', { cache: 'no-store' });
    if (r.ok) {
      SENS = await r.json();
      drawRadar(SENS);
      const age = SENS.dist_age_s;
      if (SENS.connected && age != null && age > 2) $('sonartext').textContent = `No new distances for ${Math.round(age)} s: the Arduino stopped sending (sketch / USB?).`;
      if (SENS.last_stop && Date.now() / 1000 - SENS.last_stop.t < 3 && held) $('driveres').textContent = SENS.last_stop.text.replace('OBSTACLE stopped:', 'Stopped for an obstacle:').replace('BLOCKED forward:', "Won't go forward, something is close:") + ' It goes on by itself when the way is clear.';
    }
  } catch {}
  sensTimer = setTimeout(pollSensors, 250);
}
document.addEventListener('visibilitychange', () => { if (!document.hidden && page === 'drive') pollSensors(); });
// collision distances (settings 'collision', sent to the Arduino as "Z front,side,range;")
let collDirty = false;
['collfront', 'collside', 'collrange'].forEach((id) => $(id).addEventListener('input', () => { collDirty = true; }));
function cm(v) { return v >= 100 ? (v / 100).toFixed(v % 100 ? 1 : 0) + ' m' : v + ' cm'; }
function renderCollision(a) {
  const c = a.collision;
  if (!c) { $('collres').textContent = 'Needs the new robot program.'; return; }
  if (!collDirty && !$('collf').contains(document.activeElement)) {
    $('collfront').value = c.front; $('collside').value = c.side; $('collrange').value = c.range;
  }
  const on = a.limits_on_arduino;
  $('collres').textContent = !a.connected ? 'Saved on the robot; the Arduino is not connected.'
    : !a.sets_limits ? `Saved, but the Arduino sketch is older than v3.3 (${a.firmware || '?'}): upload v3.3 to use it.`
    : on && on.front === c.front && on.side === c.side && on.range === c.range ? `✓ The Arduino uses: front ${cm(on.front)}, corners ${cm(on.side)}, range ${cm(on.range)}`
    : 'Sending to the Arduino…';
  if (c.range < 30) $('collres').textContent += ` · Careful: with a range of ${cm(c.range)} the sensors see almost nothing, so it hardly ever stops.`;
}
async function saveCollision(front, side, range) {
  const r = await api('state', { collision: { front, side, range } });
  if (r.ok === false) return toast(r.error, true);
  collDirty = false; toast(`Collision distance: front ${cm(r.collision.front)}, corners ${cm(r.collision.side)}`);
  $('collfront').value = r.collision.front; $('collside').value = r.collision.side; $('collrange').value = r.collision.range;
  $('collres').textContent = 'Sending to the Arduino…';
}
$('collf').onsubmit = (e) => { e.preventDefault(); saveCollision(+$('collfront').value, +$('collside').value, +$('collrange').value); };
$('collchips').onclick = (e) => { const b = e.target.closest('[data-c]'); if (!b) return; const [f, sd, rg] = b.dataset.c.split(',').map(Number); saveCollision(f, sd, rg); };

function drawRadar(a) {
  const c = $('radar'), dpr = Math.min(2, devicePixelRatio || 1), W = c.clientWidth || 320, H = Math.round(W * 170 / 320);
  if (c.width !== W * dpr) { c.width = W * dpr; c.height = H * dpr; }
  const g = c.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  const cx = W / 2, cy = H - 26, R = H - 44, maxCm = Math.max(100, Math.min(400, a?.collision?.range || 200)), d = a?.distances, lim = a?.limits || { front: 25, left: 15, right: 15 };
  const css = getComputedStyle(document.body);
  for (const [name, ang] of [['left', -38], ['front', 0], ['right', 38]]) {
    const v = d ? d[name] : undefined, rad = (ang - 90) * Math.PI / 180;
    const len = v == null ? R : Math.max(8, Math.min(1, v / maxCm) * R);
    const col = !d ? '#3a4a6b' : v == null ? '#34d399' : v < lim[name] ? '#f87171' : v < lim[name] * 2 + 20 ? '#fbbf24' : '#34d399';
    g.fillStyle = col + (v == null ? '33' : '55'); g.beginPath(); g.moveTo(cx, cy); g.arc(cx, cy, len, rad - 0.22, rad + 0.22); g.closePath(); g.fill();
    g.fillStyle = css.getPropertyValue('--text'); g.font = '600 13px system-ui'; g.textAlign = 'center';
    const tx = cx + Math.cos(rad) * (R * 0.62), ty = cy + Math.sin(rad) * (R * 0.62);
    g.fillText(!d ? '–' : v == null ? 'clear' : v + ' cm', tx, ty);
  }
  g.fillStyle = css.getPropertyValue('--accent'); g.beginPath(); g.roundRect ? g.roundRect(cx - 22, cy - 10, 44, 30, 7) : g.rect(cx - 22, cy - 10, 44, 30); g.fill();
  $('sonartext').textContent = !d ? (a?.firmware?.includes('v3') ? 'Sketch v3 is running but no distances yet: check the sensor wires.' : 'No distances: flash the Arduino sketch v3 and connect the sensors (see Settings → Guides → Parts guide).')
    : 'Green = clear, yellow = getting close, red = too close (it won\'t drive forward). "clear" = nothing within the sensor range. Change the distances below.';
}

// ═════════ talk ═════════
// Operator commands only. The customer questions ("where is the washroom?", "who am I?"...) are on the tablet's
// /ears page, where customers can tap them.
const TRY = ['look around', 'what do you see?', 'stop', 'go back to your spot', 'what do you remember?',
  'remember that …', 'crisis mode', 'standby mode', 'go to sleep', 'wake up'];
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
  $('ins').placeholder = m === 'ask' ? 'Ask Brightly something…' : 'The robot says these exact words…';
  $('insres').textContent = m === 'ask' ? "It goes to the robot's brain, as if you said it to the robot." : 'The robot says your words exactly (no AI).';
}
document.querySelectorAll('#talkmode button').forEach((b) => (b.onclick = () => setTalkMode(b.dataset.tm)));
async function instruct(text, source, out = $('insres')) {
  const inChat = out === $('insres');
  if (inChat) { PENDING = text; renderChat(); out.textContent = 'Brightly is thinking…'; }
  else out.textContent = `You: "${text}"   …thinking`;
  const r = await api('instruct', { text, source });
  if (inChat) { PENDING = null; out.textContent = r.ok ? `Answered in ${r.took_s}s · it also says it out loud.` : `Not sent: ${r.error || 'error'}`; }
  else out.textContent = r.ok ? `Brightly: ${r.reply || '(done)'}  (${r.took_s}s)` : `Not sent: ${r.error || 'error'}`;
  await loadSession();
}
async function sayExact(text, out = $('insres')) {
  const r = await api('say', { text });
  if (r.ok === false) { out.textContent = '✗ ' + r.error; return toast(r.error, true); }
  out.textContent = `✓ Speaking: "${text}"`;
  loadSession();                                  // it is noted in the conversation too
}
// Drive -> Speak exactly
const SAY_PHRASES = ['Hello! Welcome.', 'Please follow me.', 'Excuse me, coming through.', 'Please wait here a moment.',
  'My supervisor will be with you shortly.', 'Thank you!', 'Goodbye, have a nice day!'];
$('saychips').innerHTML = SAY_PHRASES.map((t) => `<button class="chip" type="button">${esc(t)}</button>`).join('');
$('saychips').onclick = (e) => { if (e.target.classList.contains('chip')) sayExact(e.target.textContent, $('sayres')); };
$('sayf').onsubmit = (e) => { e.preventDefault(); const t = $('saytext').value.trim(); if (!t) return; $('saytext').value = ''; sayExact(t, $('sayres')); };
$('insf').onsubmit = (e) => { e.preventDefault(); const t = $('ins').value.trim(); if (!t) return; $('ins').value = ''; talkMode === 'say' ? sayExact(t) : instruct(t, 'portal text'); };
function bubbles(el, sess) {
  const turns = sess?.turns || [];
  el.innerHTML = turns.map((t) => (t.user ? `<div class="bubble you">${t.who === 'visitor' ? '<small class="by">Customer</small>' : ''}${esc(t.user)}</div>` : '') + `<div class="bubble bot">${esc(t.bot)}</div>`).join('')
    || `<p class="empty">${sess?.note ? esc(sess.note) : 'Nothing said yet in this conversation.'}</p>`;
  el.scrollTop = el.scrollHeight;
}
// the chat panel: a greeting, this conversation (short-term memory: typed, spoken to the tablet, or said to the robot), "typing…"
let SESS = null, PENDING = null;
const SRC = { tablet: 'tablet ears', ears: "robot's microphone", 'portal text': 'console', 'portal voice': 'console mic', 'portal say': 'say exactly', 'portal test': 'test', console: 'Pi keyboard', portal: 'console' };
const AV = '<img class="mav" src="/static/brightly-avatar.webp" alt="" width="30" height="30">';
function renderChat() {
  const el = $('bubbles'), turns = SESS?.turns || [];
  const bot = (html, cls = '') => `<div class="msg bot ${cls}">${AV}<div class="bubble bot">${html}</div></div>`;
  const you = (t) => `<div class="msg you"><div class="bubble you">${esc(t)}</div></div>`;
  const visitor = (t) => `<div class="msg visitor"><span class="vav">${icon('people')}</span><div class="bubble"><small class="by">Customer · ${esc(SRC[t.source] || t.source || '')}</small>${esc(t.user)}${t.help ? '<span class="helptag">asked for you</span>' : ''}${t.to_operator ? '<span class="helptag">for you</span>' : ''}</div></div>`;
  let h = bot(`Hello, I am ${esc(PROFILE?.name || 'Brightly')}, at your service. Ask me anything, tell me where to take someone, or tap a command below. (Customers get their own suggestions on the tablet.)`, 'hello');
  // session 16 (KK: "report it in the chat, not only in the gallery"): a photo taken for this turn, and watch reports
  const pic = (t) => t.photo ? `<a class="chatpic" href="/photos/${encodeURIComponent(t.photo)}" target="_blank" rel="noopener"><img loading="lazy" src="/photos/${encodeURIComponent(t.photo)}" alt="photo"></a>` : '';
  h += turns.map((t) => t.kind === 'say' ? bot(`<small class="by">said for you (exact words)</small>${esc(t.bot)}`)
    : t.kind === 'report' ? bot(`<small class="by">👁 report${t.who === 'visitor' ? ' (for the customer, said out loud)' : ''}</small>${esc(t.bot)}${pic(t)}`, 'report')
    : (t.who === 'visitor' ? visitor(t) : you(t.user)) + (t.bot ? bot(esc(t.bot) + pic(t)) : '')).join('');
  if (PENDING) h += you(PENDING) + bot('<span class="typing" aria-label="thinking"><i></i><i></i><i></i></span>');
  if (!turns.length && SESS?.note) h += `<p class="hint center">${esc(SESS.note)}</p>`;
  if (el.dataset.html === h) return;
  const atEnd = el.scrollHeight - el.scrollTop - el.clientHeight < 60 || !el.dataset.html;
  el.innerHTML = h; el.dataset.html = h;
  if (atEnd || PENDING) el.scrollTop = el.scrollHeight;
}
async function loadSession() {
  const s = await api('session');
  SESS = s.ok === false ? null : s; renderChat(); bubbles($('teachbubbles'), s);
  const mins = Math.round((s.timeout_s || 300) / 60);
  $('teachtimeout').textContent = `${mins} minute${mins === 1 ? '' : 's'}`;
  $('sessinfo').textContent = s.turns?.length ? `forgotten after ${mins} min of quiet` : '';
  $('sessinfo').title = s.turns?.length ? `Short-term memory: forgotten after ${mins} min of quiet${s.idle_s != null ? ` (quiet for ${dur(s.idle_s)})` : ''}. Long-term facts stay.` : '';
}
setInterval(() => { if (!document.hidden && (chatOpen() || (page === 'teach' && sub !== 'people' && sub !== 'talks'))) loadSession(); }, 3000);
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
// microphones: tap once to start, tap again to stop (stops by itself after 20 s).
// "chat" = the chat panel (Ask or Say exactly), "say" = Drive -> Speak exactly.
const MIC_MAX_MS = 20000;
let rec = null, recBusy = false, micUp = false, micOwner = null, micAuto = null;
const MICS = {
  chat: { btn: $('mic'), out: () => $('insres'), done: (t) => (talkMode === 'say' ? sayExact(t) : instruct(t, 'portal voice')) },
  say: { btn: $('saymic'), out: () => $('sayres'), done: (t) => sayExact(t, $('sayres')) },
};
function micLook(which, on) { const b = MICS[which].btn; b.classList.toggle('rec', on); b.querySelector('span').textContent = on ? 'Stop' : 'Talk'; b.title = on ? 'Tap to stop and send' : 'Tap to talk, tap again to stop'; }
async function micStart(which) {
  if (rec || recBusy) return;
  const out = MICS[which].out();
  micUp = false; micOwner = which;
  if (!window.isSecureContext || !navigator.mediaDevices) { out.textContent = 'The microphone needs one Chrome setting first: see Drive → Mic check.'; location.hash = '#drive'; $('miccheck').open = true; renderMicSteps(); return; }
  recBusy = true; micLook(which, true); out.textContent = 'Opening the microphone…';
  try { rec = await openMic(); } catch (e) { out.textContent = micError(e); rec = null; recBusy = false; micLook(which, false); return; }
  recBusy = false;
  if (micUp) { micStop(); return; }                  // tapped Stop while the mic was opening
  try { navigator.vibrate?.(15); } catch {}
  out.textContent = 'Listening… tap Stop when you finish.';
  clearTimeout(micAuto); micAuto = setTimeout(micStop, MIC_MAX_MS);
}
async function micStop() {
  micUp = true; clearTimeout(micAuto);
  if (!rec) return; const r = rec, which = micOwner; rec = null;
  micLook(which, false);
  const out = MICS[which].out(), rate = closeMic(r);
  if (r.len < rate * 0.3) { out.textContent = 'Too short: tap Talk, speak, then tap Stop.'; return; }
  out.textContent = 'Understanding what you said…';
  let res; try { res = await (await fetch('/api/listen', { method: 'POST', headers: { 'Content-Type': 'audio/wav', 'X-Brightly': '1' }, body: encodeWav(r.chunks, r.len, rate) })).json(); }
  catch (e) { res = { ok: false, error: e.message }; }
  if (!res.ok) { out.textContent = 'Could not understand: ' + res.error; return; }
  if (!res.text) { out.textContent = 'Heard nothing clear. Try again, a bit louder.'; return; }
  MICS[which].done(res.text);
}
for (const [which, m] of Object.entries(MICS)) {
  m.btn.addEventListener('click', (e) => { e.preventDefault(); if (rec || recBusy) { if (micOwner === which) micStop(); } else micStart(which); });
  m.btn.addEventListener('contextmenu', (e) => e.preventDefault());
}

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

// ═════════ gallery: photos, watching, tracking ═════════
let GAL = null, galTimer = null, galLast = +store.get('brightly.galseen', '0') || 0;
function galSeen(alerts) {               // a "!" on the Gallery tab for new watch reports / photos
  const newest = Math.max(0, ...alerts.filter((a) => a.kind === 'watch' || a.kind === 'photo').map((a) => a.t));
  if (page === 'gallery' && newest > galLast) { galLast = newest; store.set('brightly.galseen', String(newest)); }
  $('galbadge').hidden = !(newest > galLast);
}
async function loadGallery() {
  clearTimeout(galTimer);
  const r = await api('gallery');
  if (r.ok === false) { $('galgrid').innerHTML = `<p class="hint">${esc(r.error)}</p>`; return; }
  GAL = r;
  const w = r.watch || {}, rules = w.rules || [];
  $('watchlist').innerHTML = rules.length ? rules.map((x) => `<li${x.visible ? ' class="seen"' : ''}><span class="grow"><b>${esc(x.what)}</b><small>asked ${ago(x.t)} ${x.by === 'visitor' ? 'by voice (it says it out loud)' : 'from the console'} · ${x.reports || 0} report${x.reports === 1 ? '' : 's'}${x.visible ? ' · <b class="ok">in view now</b>' : ''}</small></span><button class="danger small" data-unwatch="${esc(x.id)}">Stop reporting</button></li>`).join('')
    : `<li class="empty">${w.off ? 'Watching runs with the brain and the camera.' : 'Not watching for anything.'}</li>`;
  $('watchlog').innerHTML = (w.log || []).slice(-6).reverse().map((l) => `<li><span>${l.photo ? '👁 ' : ''}${esc(l.text)}</span><small class="muted">${ago(l.t)}</small></li>`).join('');
  const tk = r.track;
  $('trackstate').className = 'statusbox' + (tk ? '' : ' muted');
  $('trackstate').innerHTML = tk ? `<b class="ok">Tracking ${esc(tk.locked || tk.words)}</b>${tk.locked ? (tk.seen_s != null && tk.seen_s < 2 ? ' · in view now' : ` · lost it, searching`) : ' · searching'} · for ${dur(tk.for_s || 0)}` : 'Not tracking.';
  $('trackstop').disabled = !tk;
  const want = $('galfilter').value, photos = (r.photos || []).filter((p) => want === 'all' || (p.kind || 'photo') === want);
  $('galcount').textContent = `${(r.photos || []).length} photo${(r.photos || []).length === 1 ? '' : 's'}`;
  const html = photos.length ? photos.map((p) => `<figure class="view" style="margin:0" data-pid="${esc(p.id)}"><a href="/photos/${encodeURIComponent(p.file)}" target="_blank" rel="noopener"><img loading="lazy" src="/photos/${encodeURIComponent(p.file)}" alt="${esc(p.caption || 'photo')}"></a><span class="dir">${p.kind === 'report' ? '👁 report' : 'photo'}</span>
      <figcaption class="what"><b>${esc(when(p.t))}</b> ${esc(p.caption || '')}<span class="galacts"><a class="btn small" href="/photos/${encodeURIComponent(p.file)}" download>Download</a><button class="small" data-gact="caption">Caption</button><button class="small danger" data-gact="del">Delete</button></span></figcaption></figure>`).join('')
    : '<p class="hint">No photos yet. Say "take a photo", or press "Take a photo now".</p>';
  if ($('galgrid').dataset.html !== html) { $('galgrid').innerHTML = html; $('galgrid').dataset.html = html; }
  if (page === 'gallery') galTimer = setTimeout(loadGallery, tk ? 1500 : 4000);
}
$('galfilter').onchange = () => loadGallery();
$('galtake').onclick = async () => {
  $('galtake').disabled = true; toast('Taking a photo…');
  const r = await api('gallery', { action: 'take' });
  $('galtake').disabled = false;
  if (r.ok === false) return toast(r.error, true);
  toast(r.message || 'Saved'); loadGallery();
};
$('galgrid').onclick = async (e) => {
  const act = e.target.dataset?.gact; if (!act) return;
  const id = e.target.closest('[data-pid]')?.dataset.pid; const p = (GAL?.photos || []).find((x) => x.id === id); if (!p) return;
  let r;
  if (act === 'del') { if (!confirm('Delete this photo?')) return; r = await api('gallery', { action: 'delete', id }); }
  if (act === 'caption') { const c = prompt('Caption for this photo:', p.caption || ''); if (c == null) return; r = await api('gallery', { action: 'caption', id, caption: c }); }
  if (r && r.ok === false) toast(r.error, true);
  loadGallery();
};
$('watchlist').onclick = async (e) => {
  const id = e.target.dataset?.unwatch; if (!id) return;
  const r = await api('gallery', { action: 'watch_remove', id });
  toast(r.ok === false ? r.error : r.message, r.ok === false); loadGallery();
};
$('watchaddbtn').onclick = async () => {
  const text = $('watchadd').value.trim(); if (!text) return;
  const r = await api('gallery', { action: 'watch_add', text });
  toast(r.ok === false ? r.error : r.message, r.ok === false);
  if (r.ok !== false) $('watchadd').value = '';
  loadGallery();
};
$('watchadd').onkeydown = (e) => { if (e.key === 'Enter') $('watchaddbtn').click(); };
$('trackbtn').onclick = async () => {
  const r = await api('gallery', { action: 'track', text: $('trackwhat').value.trim() || 'faces' });
  toast(r.ok === false ? r.error : r.message, r.ok === false); loadGallery();
};
$('trackwhat').onkeydown = (e) => { if (e.key === 'Enter') $('trackbtn').click(); };
$('trackstop').onclick = async () => { const r = await api('gallery', { action: 'track_stop' }); toast(r.ok === false ? r.error : r.message, r.ok === false); loadGallery(); };

// ═════════ health ═════════
$('aitest').onclick = async () => {
  $('aitest').disabled = true; $('aitestres').textContent = 'Asking…';
  const r = await api('llm', { action: 'test' });
  $('aitest').disabled = false;
  if (r.ok === false) { $('aitestres').textContent = r.error || 'failed'; return; }
  const NAME = { gemini: 'Gemini', nvidia: 'NVIDIA', local: 'Offline brain' };
  $('aitestres').innerHTML = (r.results || []).map((x) => `${esc(NAME[x.provider] || x.provider)}: ${x.ok ? `<b class="ok">OK</b> (${x.latency_s} s)` : `<b class="bad">NOT working</b> (${esc(x.detail || '')})`}`).join(' · ') || 'No AI configured.';
  poll();
};
function renderHealth(s) {
  const a = s.arduino, p = s.pi, c = s.camera, g = s.gps, v = s.voice, t = s.tablet, pe = s.people, sc = s.scan, cards = [];
  const card = (lbl, val, sub, cls, href) => cards.push(`<${href ? `a href="${href}"` : 'div'} class="card hcard ${cls || ''}"${href ? ' style="text-decoration:none;color:inherit"' : ''}><span class="lbl"><i></i>${lbl}</span><span class="val">${val}</span><span class="sub">${sub || ''}</span></${href ? 'a' : 'div'}>`);
  card('Arduino', a.connected ? (a.error ? 'Problem' : 'Connected') : 'Not connected', a.error ? esc(a.error) : a.firmware ? esc(a.firmware.replace('READY ', '')) : a.connected ? 'old sketch (no version)' : 'driving only moves the map', a.connected && !a.error ? 'ok' : 'warn');
  const d = a.distances;
  const allClear = d && ['front', 'left', 'right'].every((k) => d[k] == null);
  card('Obstacle sensors', !d ? 'No data' : allClear ? 'All clear' : ['front', 'left', 'right'].map((k) => `${k} ${d[k] == null ? 'clear' : d[k] + ' cm'}`).join(' · '),
    d ? 'clear = nothing within the sensors\' range' : 'needs sketch v3 + 3 sensors', d ? 'ok' : 'warn');
  card('Camera', c.ok ? `${c.fps} fps` : c.idle ? 'Resting' : 'Starting', c.ok ? 'live' : c.idle ? 'turns on when someone looks' : esc(c.error || ''), c.ok || c.idle ? 'ok' : 'warn');
  if (v) {
    const word = v.engine === 'espeak' ? 'Robot voice' : { loaded: 'Natural · fast', 'per-reply': 'Natural · slower', starting: 'Starting', 'robot-fallback': 'Natural FAILED', broken: 'No voice' }[v.mode] || v.mode;
    card('Voice', word, v.error ? esc(v.error) : v.voice ? esc(v.voice) + (v.first_sound_s != null ? ` · first sound ${v.first_sound_s}s` : '') : '', v.mode === 'broken' ? 'bad' : v.mode === 'robot-fallback' ? 'warn' : 'ok', '#settings/voice');
  }
  card('Tablet ears', t?.online ? ({ off: 'Paused', listening: 'Listening', hearing: 'Hearing', thinking: 'Working' }[t.state] || 'Open') : 'Closed', t?.online ? 'the /ears page is open on a tablet' : t?.seen_s != null ? `last seen ${dur(t.seen_s)} ago` : 'open /ears on the tablet', t?.online ? (t.state === 'off' ? 'warn' : 'ok') : 'warn', '#settings/ears');
  if (pe) card('Face recognition', pe.ready ? `${pe.known} people` : 'Not ready', pe.ready ? (pe.in_view.length ? 'sees: ' + esc(pe.in_view.join(', ')) : 'nobody known in view') : esc(pe.error || 'starting'), pe.ready ? 'ok' : 'warn', '#teach/people');
  if (sc) card('Camera servos', sc.busy ? 'Scanning…' : /servos off/.test(sc.rig) ? 'Problem' : /no camera servos/.test(sc.rig) ? 'None' : 'Ready', esc(sc.rig), /servos off/.test(sc.rig) ? 'warn' : 'ok', '#scan');
  card('Pi power', p.undervoltage_now ? 'TOO LOW' : p.undervoltage_since_boot ? 'Dipped' : 'OK', p.undervoltage_now || p.undervoltage_since_boot ? 'charger too weak: use the official 5.1 V 3 A supply' : 'no under-voltage', p.undervoltage_now ? 'bad' : p.undervoltage_since_boot ? 'warn' : 'ok');
  const tc = p.cpu_temp_c, h1 = p.heat_1h, slow = p.hot_now || p.throttled_now;
  card('CPU temperature', tc != null ? `${tc} °C` : '–',
    (slow || tc >= 80 ? 'the Pi is slowing itself down: needs a heatsink + fan' : tc >= 75 ? 'warm (OK up to ~76 °C; from 80 °C the Pi slows down)' : tc != null ? 'fine (under 75 °C)' : '') +
    (h1 ? ` · last hour: max ${h1.max_c} °C, ${h1.warm_min} min at 75+${h1.slowed_min ? `, slowed down ${h1.slowed_min} min` : ''}` : '') +
    (p.hot_since_boot && !slow ? ' · got too hot earlier (since the Pi started)' : ''),
    slow || tc >= 80 ? 'bad' : tc >= 75 || p.hot_since_boot ? 'warn' : 'ok');
  const top = p.cpu_top || [];
  if (top.length || p.cpu_temp_c != null) card('What uses the processor', top.length ? `${Math.round(top.reduce((a, x) => a + x.pct, 0))} % busy` : 'Measuring…',
    top.length ? top.slice(0, 5).map((x) => `${esc(x.name)} ${x.pct < 1 ? '<1' : Math.round(x.pct)} %`).join(' · ') : 'share of the whole Pi (4 cores = 100 %)', '');
  const ol = s.oled;
  if (ol) {
    const le = ol.last_error, perHour = ol.minutes > 0 ? ol.dropouts / Math.max(ol.minutes / 60, 1 / 6) : 0;
    card('OLED face', !ol.on ? 'Off' : !ol.answering ? 'Not answering' : ol.dropouts ? `${ol.dropouts} dropout${ol.dropouts > 1 ? 's' : ''}` : 'Working',
      !ol.on ? esc(ol.why || '') : `${esc(ol.screen || '')} · ${ol.emotion}` +
        (ol.glitches_fixed ? ` · ${ol.glitches_fixed} glitch${ol.glitches_fixed > 1 ? 'es' : ''} fixed by a 2nd try` : '') +
        (le ? ` · last problem ${when(le.t)}: ${esc(le.error)}${le.pi ? ' (Pi: ' + esc(le.pi) + ')' : ''}` : '') +
        (ol.dropouts ? ' · check the 4 wires (Parts guide §12)' : ''),
      !ol.on ? '' : !ol.answering ? 'bad' : perHour > 2 ? 'warn' : 'ok');
  }
  card('Internet', s.net ? (s.net.online ? 'Online' : 'Offline') : '?', s.net && !s.net.online ? `for ${dur(s.net.for_s)}: offline brain in use` : 'cloud AI available', s.net ? (s.net.online ? 'ok' : 'bad') : '');
  card('Wi-Fi signal', p.wifi ? `${p.wifi.signal_dbm} dBm` : '–', p.wifi ? (p.wifi.signal_dbm > -60 ? 'strong' : p.wifi.signal_dbm > -75 ? 'okay' : 'weak') : '', p.wifi && p.wifi.signal_dbm < -75 ? 'warn' : 'ok');
  card('GPS', !g ? 'Off' : g.state === 'fix' ? `${g.lat.toFixed(5)}, ${g.lon.toFixed(5)}` : g.state === 'no fix' ? 'No satellites yet' : 'Not connected', g?.state === 'fix' ? `${g.sats} satellites` : 'needs open sky / see Parts guide', g?.state === 'fix' ? 'ok' : '');
  if (Array.isArray(s.llm)) {
    const NAME = { gemini: 'Gemini', nvidia: 'NVIDIA', local: 'Offline brain' };
    const using = s.llm.find((x) => x.provider !== 'local' && (x.state === 'ok' || x.state === 'unused') && x.available !== false);
    for (const x of s.llm) {
      const st = x.state || (x.available ? 'ok' : 'trouble');
      const val = x.provider === 'local' && st === 'unused' ? 'Standing by' : { ok: 'Working', unused: 'Not asked yet', trouble: 'Problem', down: 'DOWN', resting: 'Daily limit reached' }[st] || st;
      const bits = [esc(x.model || '')];
      if (x.provider === 'local' && st === 'unused') bits.push('answers when there is no internet or the cloud AIs fail');
      if (x.detail && st !== 'ok') bits.push(`<b>${esc(x.detail)}</b>`);
      if (st === 'down' && x.down_since_t) bits.push(`since ${esc(when(x.down_since_t))} (${x.fails_in_row} failed tries)`);
      if ((st === 'down' || st === 'trouble') && x.provider !== 'local') bits.push(using ? `skipped: answers come from ${esc(NAME[using.provider] || using.provider)}` : 'answers come from the offline brain');
      if (st === 'ok' && x.latency_s != null) bits.push(`last answer in ${x.latency_s} s`);
      if (x.used_today != null) bits.push(`${x.used_today} today`);
      card(`AI: ${esc(NAME[x.provider] || x.provider)}`, val, bits.join(' · '), st === 'ok' ? 'ok' : st === 'down' ? 'bad' : st === 'unused' ? '' : 'warn');
    }
  }
  if (s.ears) { const ls = s.ears.last_stt, on = s.ears.online, wok = s.ears.whisper.startsWith('ok');
    const eng = ls ? (ls.engine === 'online' ? 'online AI' : ls.engine === 'whisper' ? 'whisper (Pi)' : esc(ls.model || '')) : '';
    const bits = [];
    if (on) bits.push(on.ok_t && (!on.fail_t || on.ok_t > on.fail_t) ? `online AI hears (${esc(on.model)}${on.latency_s != null ? `, ${on.latency_s} s` : ''})`
      : on.fail_t ? `<span class="warn">online AI hearing failed: ${esc(on.detail || '?')}${on.resting_for_s ? `, tries again in ${Math.round(on.resting_for_s)} s` : ''}</span>` : 'online AI: ready');
    bits.push('whisper: ' + esc(s.ears.whisper));
    if (ls) bits.push(`last: ${ls.audio_s} s of sound → text in ${ls.took_s} s by ${eng}${ls.lang ? `, language ${esc(ls.lang)}${ls.lang_sure ? ' (heard)' : ''}` : ''}${ls.backup ? ` <span class="warn">(online: ${esc(ls.backup)})</span>` : ''}${ls.clip_pct >= 0.5 ? ` <span class="warn">· mic overloaded ${ls.clip_pct}%</span>` : ''}`);
    card('Speech-to-text', !wok && !on ? 'Problem' : ls ? `${ls.took_s} s` : 'Ready', bits.join(' · '),
      !wok && !on ? 'warn' : (ls && ls.took_s > 3) || (on && on.fail_t && (!on.ok_t || on.fail_t > on.ok_t)) ? 'warn' : 'ok'); }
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
function badge() { $('lbadge2').textContent = unread > 999 ? '999+' : unread; $('lbadge2').hidden = !unread; }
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
    if (page === 'home') renderActivity(first);
    if (page !== 'logs') { if (!first) { unread += r.events.length; badge(); } return; }
    const box = $('loglist'), atEnd = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
    if (L.filter === 'all' && !$('lsearch').value && box.firstElementChild?.classList.contains('ev')) { chipBar(); box.insertAdjacentHTML('beforeend', r.events.filter(visible).map(evHtml).join('')); }
    else renderLogs();
    if ($('lfollow').checked && atEnd) box.scrollTop = box.scrollHeight;
  } finally { L.loading = false; }
}
setInterval(() => { if (L.day === L.today || L.day === null) fetchLogs(); }, 1500);

// ═════════ conversations (noted on the robot) ═════════
let CONV = null, convTimer = null;
async function loadConvs(day) {
  clearTimeout(convTimer);
  const r = await api('conversations' + (day ? '?day=' + encodeURIComponent(day) : ''));
  if (r.ok === false) { $('convlist').innerHTML = `<p class="empty">${esc(r.error)}</p>`; return; }
  CONV = r;
  const sel = $('cday'), days = r.days.length ? r.days : [r.day];
  sel.innerHTML = days.map((d) => `<option${d === r.day ? ' selected' : ''}>${d}${d === r.today ? ' (today)' : ''}</option>`).join('');
  renderConvs();
  if (page === 'conversations' && r.day === r.today) convTimer = setTimeout(() => loadConvs(r.day), 5000);
}
function renderConvs() {
  if (!CONV) return;
  const q = $('csearch').value.trim().toLowerCase(), onlyHelp = $('chelp').checked;
  const open = new Set([...document.querySelectorAll('#convlist details[open]')].map((d) => d.dataset.id));
  const first = !$('convlist').dataset.done;
  const tm = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  const line = (w, by, text, help) => `<div class="cline ${w}"><span class="w">${w === 'robot' ? 'Brightly' : w === 'operator' ? 'Operator' : 'Customer'}<small>${esc(by)}</small></span><span class="x">${esc(text)}${help ? '<span class="helptag">asked for the supervisor</span>' : ''}</span></div>`;
  const list = CONV.conversations.filter((c) => (!onlyHelp || c.help) && (!q || c.turns.some((t) => `${t.user} ${t.bot}`.toLowerCase().includes(q))));
  $('convlist').innerHTML = list.map((c, i) => `<details class="card conv" data-id="${esc(c.id)}"${open.has(c.id) || (first && i === 0) ? ' open' : ''}>
    <summary><b>${tm(c.start)}${c.end - c.start > 60 ? '–' + tm(c.end) : ''}</b>${c.who.map((w) => `<span class="tag">${w}</span>`).join('')}<span class="muted">${c.turns.length} turn${c.turns.length === 1 ? '' : 's'}</span>${c.help ? '<span class="helptag">supervisor</span>' : ''}</summary>
    <div class="lines">${c.turns.map((t) => (t.kind === 'say' ? '' : line(t.who || 'visitor', SRC[t.source] || t.source || '', t.user, t.help)) + (t.bot ? line('robot', t.kind === 'say' ? 'exact words from the operator' : tm(t.t), t.bot) : '')).join('')}</div></details>`).join('')
    || `<p class="empty">${CONV.conversations.length ? 'Nothing matches.' : 'No conversations on this day yet.'}</p>`;
  $('convlist').dataset.done = '1';
}
$('cday').onchange = () => { $('convlist').dataset.done = ''; loadConvs($('cday').value.slice(0, 10)); };
$('csearch').oninput = renderConvs; $('chelp').onchange = renderConvs;

// ═════════ settings ═════════
const VOICE_WORDS = {
  loaded: ['ok', 'Natural voice ready, kept loaded (fast).'], 'per-reply': ['ok', 'Natural voice works, but starts a new Piper for every reply (a bit slower).'],
  starting: ['warn', 'Preparing the natural voice…'], 'robot-fallback': ['bad', 'The natural voice FAILED, so the robot voice is used for now (it tries again every 2 minutes).'], broken: ['bad', 'No voice works: install espeak-ng or fix Piper.'],
};
async function loadSettings() {
  const [s, v, sc, pe, lf] = await Promise.all([api('state'), api('voices'), api('scan'), api('people'), api('life')]);
  if (s.ok === false) return toast(s.error, true);
  document.querySelectorAll('input[name=voice]').forEach((r) => (r.checked = r.value === s.voice_engine));
  document.querySelectorAll('input[name=rmic]').forEach((r) => (r.checked = r.value === (s.robot_mic || 'off')));
  $('rmicdev').value = s.robot_mic_device || 'auto';
  $('rmicall').checked = s.robot_mic_answer_all !== false; $('rmicthr').value = s.robot_mic_threshold || 0;
  $('rmicvoice').checked = s.robot_mic_voice_only !== false;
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
  const cfg = sc.rig?.settings || s.scan || {};
  for (const k of SV_FIELDS) if (cfg[k] !== undefined) $('sv-' + k).value = cfg[k];
  $('sv-body_turn').checked = cfg.body_turn !== false; $('sv-ai').checked = cfg.ai !== false;
  for (const k of HS_FIELDS) if (cfg[k] !== undefined) { $('hs-' + k).value = cfg[k]; showHs(k); }
  $('svwizard').open = !cfg.calibrated;
  renderServoStatus(sc);
  // behaviour
  const L = s.life || {};
  for (const k of LF_CHECKS) $('lf-' + k).checked = !!L[k];
  for (const k of LF_NUMS) if (L[k] !== undefined) $('lf-' + k).value = L[k];
  renderLifeStatus(lf);
  await loadSettings11(s);
}
const SV_FIELDS = ['driver', 'pan', 'tilt', 'look_floor'];
// the easy Head position sliders: saved as soon as you let go
const HS_FIELDS = ['pan_limit', 'tilt_range', 'head_speed', 'pan_travel', 'tilt_travel'];
const HS_UNIT = { pan_limit: (v) => `${v}° each way`, tilt_range: (v) => `${v}°`, head_speed: (v) => `${v}° per second`, pan_travel: (v) => `${v} %`, tilt_travel: (v) => `${v} %` };
function showHs(k) { $('hv-' + k).textContent = HS_UNIT[k]($('hs-' + k).value); }
for (const k of HS_FIELDS) {
  $('hs-' + k).addEventListener('input', () => showHs(k));
  $('hs-' + k).addEventListener('change', async () => {
    const r = await saveSetting({ scan: { [k]: +$('hs-' + k).value } }, 'Saved: sent to the Arduino');
    if (r) { renderServoStatus(await api('scan')); }
  });
}
const LF_CHECKS = ['enabled', 'look_at_people', 'greet', 'auto_move', 'look_behind', 'face_only', 'lively', 'chatty'];
const LF_NUMS = ['interest_s', 'follow_cm', 'max_speed', 'max_wander_m', 'hfov'];
const LIFE_WORDS = { off: 'Switched off', idle: 'Watching for people', greet: 'Saying hello', offer: 'Offering help', engaged: 'Helping someone',
  follow: 'Following someone', return: 'Going back to its spot', crisis: 'Crisis: looking for people', guiding: 'Guiding on the map',
  scan: 'Looking around', manual: 'The operator is driving', track: 'Tracking' };
function renderLifeStatus(lf) {
  const el = $('lifestatus');
  if (!lf || lf.running === false) { el.className = 'statusbox warn'; el.innerHTML = `<b class="warn">Not running.</b> ${esc(lf?.error || 'Start the robot with start_rover.sh')}`; return; }
  const per = lf.perception || {};
  const seeing = per.running ? `sees with ${[per.coral ? 'the Coral (people)' : '', per.faces ? 'faces' : ''].filter(Boolean).join(' + ') || '?'}, ${per.fps || 0} pictures/s` : `<span class="warn">not seeing: ${esc(per.error || 'starting')}</span>`;
  const bad = lf.error || (per.wanted && !per.running);
  el.className = 'statusbox ' + (bad ? 'warn' : 'ok');
  el.innerHTML = `<b class="${bad ? 'warn' : 'ok'}">${esc(LIFE_WORDS[lf.state] || lf.state)}</b> · ${esc(lf.msg || '')}<br>${seeing}` +
    ` · ${(per.people || []).filter((p) => p.confirmed).length} people in view` +
    (lf.auto_move ? (lf.can_move ? ' · may move by itself' : ` · moving paused: ${esc(lf.why_not || '')}`) : ' · does not move by itself') +
    (lf.station ? ` · its spot ${lf.from_station_m < 0.4 ? '(here)' : `${lf.from_station_m} m away`}` : '') +
    (lf.temp_c != null ? ` · Pi ${lf.temp_c} °C${lf.heat === 'hot' ? ' <b class="bad">TOO HOT: resting</b>' : lf.heat === 'warm' ? ' <b class="warn">warm: watching less</b>' : ''}` : '') +
    (per.error && per.running ? `<p class="hint">${esc(per.error)}</p>` : '') + (lf.error ? `<p class="problem">⚠ ${esc(lf.error)}</p>` : '');
  renderHeadNotes(lf.head_notes);
}
// session 16: what it learned about its head from its own turns (brightly_learn.py)
function renderHeadNotes(n) {
  const el = $('headnotes'); if (!el) return;
  if (!n) { el.innerHTML = ''; return; }
  const ax = (a, what) => a.learned ? `${what} <b>${a.fov}°</b> <small>(measured on ${a.samples} turns; Settings ${a.setting}°)</small>` : `${what} ${a.setting}° <small>(from Settings: measured ${a.samples} of 6 turns so far)</small>`;
  const side = (d) => Math.abs(d) < 12 ? 'straight ahead' : `${d > 0 ? 'right' : 'left'} ${Math.abs(d)}°`;
  el.innerHTML = `<b>What it learned about its head</b> · ${n.turns} turns watched<br>` +
    `The picture is ${ax(n.pan, 'across')} · ${ax(n.tilt, 'up-down')}<br>` +
    `Waits ${n.settle_s.toFixed(2)} s after a turn before it trusts a picture · turns ${Math.round(n.gain * 100)} % of the way to a face` +
    (n.err_now != null ? `<br>After a turn the face is ${n.err_now}° from the middle${n.err_first != null ? ` (at first ${n.err_first}°)` : ''}${n.overshoot_pct != null ? ` · turned past the face ${n.overshoot_pct} % of the time` : ''}` : '') +
    (n.people_dirs && n.people_dirs.length ? `<br>People mostly appear: ${n.people_dirs.map((d) => `${side(d.deg)} (${d.pct} %)`).join(', ')} · it looks there more often` : '') +
    (n.pan.mirrored || n.tilt.mirrored ? '<br><b class="warn">The picture looks mirrored against the servos: run the Camera check (Settings > Camera servos)</b>' : '') +
    (n.log && n.log.length ? `<details><summary>Its notes</summary><ul>${n.log.slice().reverse().map((l) => `<li>${new Date(l.t * 1000).toLocaleString()}: ${esc(l.text)}</li>`).join('')}</ul></details>` : '');
}
function renderVoiceStatus(vs, engine) {
  if (!vs) { $('voicestatus').className = 'statusbox warn'; $('voicestatus').innerHTML = '<b class="warn">The brain is not running</b>, so the voice can\'t be checked.'; return; }
  const [cls, word] = engine === 'espeak' ? ['ok', 'Instant robot voice selected.'] : VOICE_WORDS[vs.mode] || ['warn', vs.mode];
  $('voicestatus').className = 'statusbox ' + cls;
  $('voicestatus').innerHTML = `<b class="${cls}">${esc(word)}</b>${vs.voice ? ` · ${esc(vs.voice)}` : ''}${vs.first_sound_s != null ? ` · first sound after ${vs.first_sound_s}s` : ''}${vs.hint ? `<p class="fixhint"><b>What to do:</b> ${esc(vs.hint)}</p>` : ''}${vs.error ? `<pre>${esc(vs.error)}</pre>` : ''}${vs.espeak === false ? '<p class="hint">Robot voice (fallback) not installed: <code>sudo apt install -y espeak-ng</code></p>' : ''}`;
}
function renderServoStatus(sc) {
  const rig = sc.rig || {};
  const h = rig.head;
  $('servostatus').className = 'statusbox ' + (rig.ok === false ? 'warn' : 'ok');
  $('servostatus').innerHTML = `<b class="${rig.ok === false ? 'warn' : 'ok'}">${esc(rig.ok === false ? (rig.error || rig.text || 'not ready') : rig.text || 'ready')}</b>` +
    (h ? ` · now: ${h.pan > 0 ? 'right' : h.pan < 0 ? 'left' : 'front'} ${Math.abs(h.pan)}°, up ${h.tilt}° above the lowest point${h.on ? '' : ' (relaxed)'}` : '') +
    (rig.travel_ok === false && rig.ok !== false ? ' · <span class="warn">Turn range needs sketch v4.1 on the Arduino</span>' : '') +
    (rig.setup_mode ? ' · <b>set-up running</b>' : '') + (rig.held_s ? (rig.held_why ? ` · <b>head held</b> (${esc(rig.held_why)}) for ${rig.held_s} s: "look around again" or Done adjusting frees it` : ` · Alive leaves the head alone for ${rig.held_s} s while you adjust it`) : '') + (sc.running === false ? ' · <span class="muted">needs the brain running (start_rover.sh)</span>' : '') + (sc.busy ? ' · looking around now' : '');
}
$('voicetest').onclick = async () => {
  $('voicetest').disabled = true; $('voicetestres').textContent = 'Speaking… listen to the robot';
  const r = await api('voice_test', {});
  $('voicetest').disabled = false;
  $('voicetestres').textContent = r.ok ? `✓ Natural voice works (${r.voice}, prepared in ${r.prepare_s}s). Did you hear it?` : `✗ ${r.error || 'failed'}${r.hint ? ' → ' + r.hint : ''}`;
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
$('rmicsave').onclick = () => saveSetting({ robot_mic_device: $('rmicdev').value || 'auto' }, 'Microphone device saved: it starts again with it');
$('rmicall').onchange = () => saveSetting({ robot_mic_answer_all: $('rmicall').checked }, $('rmicall').checked ? 'The robot mic answers everything it hears' : 'The robot mic only answers "Rover, …" sentences');
$('rmicthrsave').onclick = () => saveSetting({ robot_mic_threshold: +$('rmicthr').value || 0 }, +$('rmicthr').value ? 'Fixed loudness saved' : 'Automatic loudness');
$('rmicvoice').onchange = () => saveSetting({ robot_mic_voice_only: $('rmicvoice').checked }, $('rmicvoice').checked ? 'Only real voices count: taps and clicks are ignored' : 'Every loud sound is written down (also taps and clicks)');
// the robot mic's live state: is it recording, how loud, what it heard and why it did (not) answer
function renderMic(e) {
  const box = $('micstatus'); if (!box || !e) return;
  const m = e.mic, mics = e.mics || [];
  $('rmiclist').innerHTML = ['auto', ...mics.map((c) => c.device)].map((d) => `<option value="${esc(d)}">`).join('');
  const found = mics.length ? 'Microphones on the Pi: ' + mics.map((c) => `${esc(c.name)}${c.usb ? ' (USB)' : ''} → <code>${esc(c.device)}</code>`).join(', ') : '<b class="bad">No microphone found on the Pi</b> (plugged in? try another USB port; PuTTY: <code>arecord -l</code>)';
  if (!m) { box.className = 'statusbox'; box.innerHTML = `<b>Off</b> · ${found}`; return; }
  const cls = m.state === 'error' ? 'bad' : m.state === 'starting' ? 'warn' : 'ok';
  const pct = Math.min(100, Math.round((m.level || 0) / Math.max(1, (m.threshold || 900) * 2) * 100));
  const h = m.last_heard, ago = h ? Math.round(Date.now() / 1000 - h.t) : null;
  box.className = 'statusbox ' + cls;
  box.innerHTML = `<b class="${cls}">${m.state === 'error' ? 'Problem' : m.state === 'hearing' ? 'Writing down what it heard…' : m.state === 'listening' ? 'Listening' : esc(m.state)}</b>` +
    ` · ${esc(m.device_used || m.device || '')}${m.error ? `<br><span class="bad">${esc(m.error)}</span>` : ''}` +
    `<div class="micbar" title="loudness now"><i style="width:${pct}%"></i><s style="left:50%"></s></div>` +
    `<small>Loudness now ${m.level ?? 0} · speech counts from ${m.threshold}${m.auto ? ' (automatic' + (m.noise != null ? `, room background ${m.noise}` : '') + ')' : ''}` +
    `${m.peak_speech ? ` · last sentence peaked at ${m.peak_speech}` : ''} · ${m.answer_all ? 'answers everything' : 'only "Rover, …"'}</small>` +
    (m.volume ? `<br><small>Mic volume ${m.volume.pct}%${m.volume.db != null ? ` (${m.volume.db > 0 ? '+' : ''}${m.volume.db} dB)` : ''}${m.volume.agc != null ? ` · its automatic gain ${m.volume.agc ? 'on' : 'off'}` : ''}${m.volume.auto ? ' · turned down by itself when it overloads' : ''}${m.volume.last_change ? ` · <span class="warn">${esc(m.volume.last_change.text)}</span>` : ''}</small>` : '') +
    (m.last_sound && m.last_sound.clip_pct >= 0.5 ? `<br><span class="warn">The last sentence overloaded the mic (${m.last_sound.clip_pct}% clipped): distorted sound is hard to understand. Talk a bit further away or lower the mic volume.</span>` : '') +
    (m.last_reject && Date.now() / 1000 - m.last_reject.t < 600 ? `<br><small class="muted">Ignored ${Math.round(Date.now() / 1000 - m.last_reject.t)} s ago: a ${m.last_reject.seconds} s sound with no voice in it (keyboard taps, clicks or knocks)${m.rejected_n > 1 ? ` · ${m.rejected_n} such sounds so far` : ''}</small>` : '') +
    (m.voice_check === false ? '<br><small class="warn">"Only real voices" is off: taps and clicks are written down too</small>' : '') +
    (m.waiting_for_question ? '<br><b class="ok">Heard "Rover": waiting for the question…</b>' : '') +
    (h ? `<br>Last heard (${ago < 90 ? ago + ' s' : Math.round(ago / 60) + ' min'} ago${h.engine ? ', ' + (h.engine === 'online' ? 'online AI' : 'whisper') : ''}${h.lang && h.lang !== 'en' ? ', ' + esc(h.lang) : ''}): “${esc(h.text)}” ${h.wake_only ? '<span class="ok">→ only the name: it said "Yes?"</span>' : h.ignored ? `<span class="warn">→ ignored: ${esc(h.ignored)}</span>` : '<span class="ok">→ answered</span>'}`
       : `<br><span class="muted">Nothing heard yet: talk from about 1 m. The bar should pass the line while you talk.</span>`) +
    `<br><small>${found}</small>`;
}
$('sesssave').onclick = async () => { const r = await saveSetting({ session_timeout_s: Math.round(+$('sesstimeout').value * 60) }); if (r) $('sesstimeout').value = Math.round(r.session_timeout_s / 60); };
function servoForm() {
  const o = {}; for (const k of ['driver', 'pan', 'tilt']) o[k] = $('sv-' + k).value;
  for (const k of ['look_floor']) o[k] = +$('sv-' + k).value;
  o.body_turn = $('sv-body_turn').checked; o.ai = $('sv-ai').checked; return o;
}
$('svsave').onclick = async () => { const r = await saveSetting({ scan: servoForm() }, 'Servo settings saved'); if (r) renderServoStatus(await api('scan')); };
document.querySelectorAll('[data-sv]').forEach((b) => (b.onclick = async () => {
  $('svres').textContent = 'Moving…'; b.disabled = true;
  const r = await api('scan', { action: 'test', test: b.dataset.sv });
  b.disabled = false;
  $('svres').textContent = r.ok === false ? '✗ ' + (r.error || 'failed') : '✓ ' + r.message;
  renderServoStatus(await api('scan'));
}));

// behaviour (the life engine)
LF_CHECKS.forEach((k) => ($('lf-' + k).onchange = async () => {
  if (k === 'auto_move' && $('lf-auto_move').checked && !confirm('Brightly will drive by itself (come closer after a hello, follow people, go back to its spot).\n\nTry it with the wheels lifted first. Switch it on?')) { $('lf-auto_move').checked = false; return; }
  const r = await saveSetting({ life: { [k]: $('lf-' + k).checked } }, 'Saved');
  if (r) renderLifeStatus(await api('life'));
}));
$('lfsave').onclick = async () => {
  const o = {}; for (const k of LF_NUMS) o[k] = +$('lf-' + k).value;
  const r = await saveSetting({ life: o }, 'Behaviour saved');
  if (r) for (const k of LF_NUMS) $('lf-' + k).value = r.life[k];
};
document.querySelectorAll('[data-lf]').forEach((b) => (b.onclick = async () => {
  const r = await api('life', { action: b.dataset.lf });
  $('lfres').textContent = r.ok === false ? '✗ ' + (r.error || 'failed') : '✓ ' + r.message;
  renderLifeStatus(await api('life'));
}));

// dashboard: what Brightly is doing + boxes around the people it sees (on the live camera)
let lifeTimer = null;
async function pollLife() {
  clearTimeout(lifeTimer);
  if (page !== 'home' || document.hidden) return;
  const lf = await api('life');
  drawLife(lf);
  lifeTimer = setTimeout(pollLife, 350);
}
function drawLife(lf) {
  const tag = $('lifetag'), svg = $('homeboxes'), img = $('homecam');
  if (!lf || lf.running === false || lf.state === 'off') { tag.hidden = true; svg.innerHTML = ''; return; }
  tag.hidden = false;
  tag.textContent = (LIFE_WORDS[lf.state] || lf.state) + (lf.mood ? ` · ${lf.mood}` : '');
  const box = svg.getBoundingClientRect(), W = box.width, H = box.height;
  const iw = img.naturalWidth || 640, ih = img.naturalHeight || 480;
  const sc = Math.max(W / iw, H / ih), dw = iw * sc, dh = ih * sc, ox = (W - dw) / 2, oy = (H - dh) / 2;   // object-fit: cover
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  const tid = lf.target?.id;
  svg.innerHTML = ((lf.perception || {}).people || []).filter((p) => p.seen_ago < 0.8).map((p) => {
    const b = p.face && p.kind !== 'person' ? p.face : p.box, x = ox + b[0] * dw, y = oy + b[1] * dh, w = b[2] * dw, h = b[3] * dh;
    const label = `${p.name || (p.kind === 'face' ? 'face' : 'person')}${p.dist ? ' · ' + p.dist + ' m' : ''}${p.looking > 0 ? ' · looking' : ''}`;
    return `<g class="${p.id === tid ? 'tgt' : ''}${p.confirmed ? '' : ' new'}"><rect x="${x}" y="${y}" width="${w}" height="${h}" rx="6"/><text x="${x + 4}" y="${Math.max(14, y - 6)}">${esc(label)}</text></g>`;
  }).join('');
  // other things it recognises (tv, chair, laptop, ...): thin green boxes, from the latest picture only
  const pc = lf.perception || {};
  if (pc.objects_ago != null && pc.objects_ago < 1.5) svg.innerHTML += (pc.objects || []).map(([lab, sc, bx, by, bw, bh]) => {
    const x = ox + bx * dw, y = oy + by * dh;
    return `<g class="obj"><rect x="${x}" y="${y}" width="${bw * dw}" height="${bh * dh}" rx="4"/><text x="${x + 4}" y="${Math.max(14, y + 14)}">${esc(lab)} ${Math.round(sc * 100)}%</text></g>`;
  }).join('');
}

// ═════════ guides (Settings → Guides) ═════════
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
document.addEventListener('click', (e) => { const d = e.target.closest?.('[data-doc]')?.dataset.doc; if (d) { e.preventDefault(); if (page !== 'settings') location.hash = '#settings/guides'; setTimeout(() => openDoc(d), page !== 'settings' ? 400 : 0); } });

// ═════════ dashboard: crisis plan, the room now, the school chatbot (session 11) ═════════
let homeTimer = null, CRISIS = null, BOT = null, botTyping = false;
async function pollHome() {
  clearTimeout(homeTimer);
  if (page !== 'home' || document.hidden) return;
  const inCrisis = ST?.state?.mode === 'crisis';
  const [room, cr, bot] = await Promise.all([api('room'), inCrisis ? api('crisis') : null,
    !BOT || Date.now() - BOT.at > 8000 ? api('chatbot') : null]);
  renderRoom(room);
  CRISIS = inCrisis ? cr : null; renderCrisis(CRISIS);
  if (bot && bot.ok !== false) { BOT = Object.assign(bot, { at: Date.now() }); renderBot(BOT); }
  homeTimer = setTimeout(pollHome, inCrisis ? 1000 : 2000);
}
const mins = (s) => (s >= 60 ? `${Math.round(s / 60)} min` : `${s} s`);
function renderRoom(r) {
  if (!r || r.ok === false || r.running === false) { $('room-line').textContent = r?.error || 'Starts with the robot (start_rover.sh).'; $('room-people').innerHTML = ''; $('room-mood').textContent = ''; return; }
  const rm = r.room || {};
  $('room-mood').textContent = { heated: 'heated', tense: 'tense', busy: 'busy', calm: 'calm', quiet: 'quiet', unknown: 'not seeing' }[rm.mood] || '';
  $('room-mood').className = 'tag' + (rm.mood === 'heated' ? ' bad' : rm.mood === 'tense' ? ' warn' : '');
  $('room-line').textContent = rm.seeing === false ? 'The camera is not watching (Alive off, or starting).' : rm.text || 'Nobody in view.';
  const ppl = rm.people || [];
  $('room-people').innerHTML = ppl.length ? ppl.map((m) => `<li><span class="pav">${icon('people')}</span><span class="grow"><b>${esc(m.name || 'Someone')}</b> <small>${esc(m.where)}${m.dist ? ' · ' + m.dist + ' m' : ''} · here ${mins(m.here_s)}</small></span>` +
    `${m.talking ? '<span class="tag">talking</span>' : m.waiting ? '<span class="tag warn">waiting</span>' : m.group != null ? '<span class="tag">together</span>' : ''}</li>`).join('') : '';
  const ai = r.room_ai?.text ? ` · Seen ${ago(r.room_ai.t)}: ${r.room_ai.text}` : '';
  const g = r.last_greeting ? ` · Last hello: “${r.last_greeting.text}”` : '';
  $('room-note').textContent = (r.today || '') + ai + g;
}
function renderBot(b) {
  const box = $('botstatus');
  const words = { ok: ['ok', 'Working'], off: ['warn', 'Switched off: Brightly answers everything itself'], off_there: ['warn', "Switched off in the chatbot's own dashboard"],
    unknown: ['', 'Not used yet (press Test it)'], down: ['bad', 'Not answering: Brightly answers with its own AI meanwhile'], error: ['bad', 'Problem'] };
  const [cls, w] = words[b.state] || (b.fails ? ['bad', 'Not answering'] : ['', b.state || '…']);
  box.className = 'statusbox ' + cls;
  box.innerHTML = `<b class="${cls}">${esc(w)}</b>${b.detail ? ` · ${esc(b.detail)}` : ''}${b.latency_s != null ? ` · ${b.latency_s} s` : ''}${b.answered ? ` · ${b.answered} answered` : ''}` +
    (b.last_q ? `<p class="hint">Last: “${esc(b.last_q)}” → “${esc((b.last_a || '').slice(0, 140))}”</p>` : '');
  $('bot-on').checked = !!b.enabled;
  if (!botTyping) { $('bot-url').value = b.url || ''; $('bot-who').value = b.who || 'customers'; $('bot-when').value = b.when || 'unknown'; }
}
$('bot-url').addEventListener('input', () => (botTyping = true));
$('bot-on').onchange = async () => {
  const r = await saveSetting({ chatbot: { enabled: $('bot-on').checked } }, $('bot-on').checked ? 'School chatbot ON: school questions go to it' : 'School chatbot OFF: Brightly answers everything itself');
  if (r) { BOT = null; pollHome(); }
};
$('botsave').onclick = async () => { const r = await saveSetting({ chatbot: { url: $('bot-url').value.trim() } }, 'Chatbot address saved'); if (r) { botTyping = false; BOT = null; pollHome(); } };
$('bot-who').onchange = () => saveSetting({ chatbot: { who: $('bot-who').value } });
$('bot-when').onchange = () => saveSetting({ chatbot: { when: $('bot-when').value } }, $('bot-when').value === 'unknown' ? "The chatbot is asked only when Brightly doesn't know" : 'School questions go straight to the chatbot');
$('bottest').onclick = async () => {
  $('bottest').disabled = true; $('botres').textContent = 'Asking it “hello”…';
  if (botTyping) { await saveSetting({ chatbot: { url: $('bot-url').value.trim() } }, 'Chatbot address saved'); botTyping = false; }
  const r = await api('chatbot', { action: 'test' });
  $('bottest').disabled = false;
  $('botres').textContent = (r.ok ? '✓ ' : '✗ ') + (r.detail || r.error || '');
  if (r.status) { BOT = Object.assign(r.status, { at: Date.now() }); renderBot(BOT); }
};

// crisis: Brightly asks the operator how to proceed (card on the Dashboard + buttons in the banner on every page)
const PSTATUS = { seen: ['', 'seen'], asked: ['', 'asked if OK'], ok: ['ok', 'OK'], guiding: ['ok', 'being guided out'], knows_way: ['ok', 'knows the way: left alone'],
  guided: ['ok', 'brought to the exit'], hurt: ['bad', 'hurt / needs help'], no_answer: ['bad', 'no answer'], told_way: ['ok', 'told the way'] };
function crisisChoices(cr, small) {
  if (!cr?.choices) return '';
  return Object.entries(cr.choices).map(([k, v]) => `<button class="${k === 'search' ? 'primary' : ''}${small ? ' small' : ''}" data-crisis="${esc(k)}">${esc(v)}</button>`).join('');
}
function renderCrisis(cr) {
  const card = $('crisiscard');
  if (!cr || cr.running === false || !cr.active) { card.hidden = true; return; }
  card.hidden = false;
  $('cr-phase').textContent = cr.asking ? 'waiting for you' : cr.decision_text ? (cr.by === 'timeout' ? 'decided by itself' : 'your choice') : '';
  $('cr-exit').textContent = cr.exit_place ? `Exit: ${cr.exit_place}` : 'No exit place on the map (Settings → Crisis)';
  $('cr-ask').innerHTML = cr.asking
    ? `<p class="crq"><b>How should Brightly proceed?</b>${cr.wait_s != null ? ` If you don't answer within <b>${cr.wait_s} s</b>, it searches for people by itself.` : ''}</p><div class="row wrap">${crisisChoices(cr)}</div>`
    : cr.decision_text ? `<p class="crq">Now: <b>${esc(cr.decision_text)}</b>${cr.guiding ? ` · guiding someone to ${esc(cr.guiding.place || 'the exit')}` : ''}</p><div class="row wrap"><span class="muted">Change:</span>${crisisChoices(cr, true)}</div>` : '';
  const ppl = cr.people || [];
  $('cr-people').innerHTML = ppl.length ? ppl.map((p) => { const [c, w] = PSTATUS[p.status] || ['', p.status_text || p.status];
    return `<li><span class="pav ${c}">${icon(c === 'bad' ? 'alert' : 'people')}</span><span class="grow"><b>${esc(p.name || 'Person ' + p.id.slice(1))}</b> <small>${esc(p.where || '')}${p.dist ? ' · ' + (Math.round(p.dist * 10) / 10) + ' m' : ''} · ${ago(p.t)}</small></span><span class="tag ${c}">${esc(w)}</span></li>`; }).join('') : '<li class="empty">Nobody found yet.</li>';
  $('cr-log').innerHTML = (cr.log || []).slice().reverse().map((l) => `<li><span class="fic ${/hurt|no answer|not answer/i.test(l.text) ? 'bad' : 's1'}">${icon(/hurt|no answer/i.test(l.text) ? 'alert' : 'chat')}</span><span class="grow">${esc(l.text)}</span><small class="muted">${new Date(l.t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}</small></li>`).join('') || '<li class="empty">…</li>';
}
document.addEventListener('click', async (e) => {
  const d = e.target.closest?.('[data-crisis]')?.dataset.crisis; if (!d) return;
  const r = await api('crisis', { action: 'decide', decision: d });
  if (r.ok === false) return toast(r.error, true);
  toast('Brightly: ' + r.message); if (page === 'home') pollHome();
});

// ═════════ Data: the sensors (sketch v4.2) ═════════
let dataTimer = null, dataRange = +store.get('brightly.datarange', '600'), DATA = null;
async function pollData() {
  clearTimeout(dataTimer);
  if (page !== 'data' || document.hidden) return;
  DATA = await api('data?range=' + dataRange);
  renderData(DATA);
  dataTimer = setTimeout(pollData, dataRange > 3600 ? 10000 : 2000);
}
document.querySelectorAll('#datarange button').forEach((b) => { b.classList.toggle('on', +b.dataset.r === dataRange);
  b.onclick = () => { dataRange = +b.dataset.r; store.set('brightly.datarange', String(dataRange)); document.querySelectorAll('#datarange button').forEach((x) => x.classList.toggle('on', x === b)); pollData(); }; });
const fmt1 = (v) => (v == null ? '–' : Math.round(v * 10) / 10);
function tile(name, value, unit, sub, cls = '', missing = '') {
  return `<div class="tile ${cls}${missing ? ' missing' : ''}"><small>${esc(name)}</small>` + (missing ? `<b class="muted">–</b><small class="where">${esc(missing)}</small>` :
    `<b>${esc(value)}<span class="u">${esc(unit)}</span></b><small class="sub">${sub}</small>`) + '</div>';
}
function renderData(d) {
  if (!d || d.ok === false) { $('dataproblem').innerHTML = `<div class="statusbox bad"><b class="bad">Can't read the sensors.</b> ${esc(d?.error || '')}</div>`; return; }
  const n = d.now || {}, pr = d.present || {}, set = d.settings || {}, S = d.sensors || {};
  const fw = d.firmware || '';
  const old = fw && !/v4\.[2-9]|v[5-9]/.test(fw);
  $('dataproblem').innerHTML = !d.running ? '<div class="statusbox warn"><b class="warn">The brain is not running.</b> Start the robot with start_rover.sh.</div>'
    : !fw ? '<div class="statusbox warn"><b class="warn">No Arduino connected.</b></div>'
    : old ? `<div class="statusbox warn"><b class="warn">The Arduino runs ${esc(fw.split(' ')[1] || fw)}.</b> The sensors need sketch <b>v4.2</b>: upload firmware/rover_motor (Settings → Guides → Startup procedure §3).</div>`
    : !d.any ? '<div class="statusbox"><b>Sketch v4.2 is running, no extra sensors plugged in yet.</b> Plug one in (see the list below): it appears here by itself.</div>' : '';
  const gasHigh = n.gas != null && n.gas >= (set.gas_alert || 400), hot = n.temp != null && n.temp >= (set.hot_c || 45), tipped = n.tilt != null && n.tilt >= (set.tilt_alert || 30);
  const batCls = n.battery_pct == null ? '' : n.battery_pct <= 15 ? 'bad' : n.battery_pct <= 35 ? 'warn' : 'ok';
  const miss = (k) => (pr[k] ? '' : `not plugged in · ${S[k]?.where || ''}`);
  $('datatiles').innerHTML = [
    tile('Temperature', fmt1(n.temp), ' °C', hot ? `${icon('alert')} too hot` : 'near the robot', hot ? 'bad' : '', miss('climate')),
    tile('Humidity', fmt1(n.hum), ' %', 'air moisture', '', miss('climate')),
    tile('Air (smoke / gas)', n.gas ?? '–', '', d.warming_up ? 'warming up (first minutes)' : gasHigh ? `${icon('alert')} HIGH: check the room` : 'normal', gasHigh ? 'bad' : '', miss('air')),
    tile('Battery', fmt1(n.battery_v), ' V', n.battery_pct != null ? `about ${n.battery_pct} %${batCls === 'bad' ? ' · charge it' : ''}` : '', batCls === 'bad' ? 'bad' : batCls === 'warn' ? 'warn' : '', miss('battery')),
    tile('Tilt', fmt1(n.tilt), '°', tipped ? `${icon('alert')} tipped over?` : n.bump != null ? `bumps ${(n.bump / 1000).toFixed(2)} g` : '', tipped ? 'bad' : '', miss('motion')),
    tile('Behind the robot', n.rear ?? 'clear', n.rear != null ? ' cm' : '', 'rear distance sensor', '', pr.rear ? '' : `clear, or not plugged in · ${S.rear?.where || ''}`),
    tile('Wheels', n.speed_l != null ? `${Math.round(n.speed_l)} / ${Math.round(n.speed_r)}` : '–', '', 'pulses per second, left / right', '', miss('wheels')),
  ].join('');
  // small multiples: one chart per measure (each its own scale)
  const sr = d.series || { t: [] }, xs = sr.t || [];
  const t1 = xs[xs.length - 1] || Date.now() / 1000;
  const xfmt = (x, full) => (full ? new Date(x * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: dataRange <= 3600 ? '2-digit' : undefined })
    : t1 - x < 30 ? 'now' : dataRange > 3600 ? `-${Math.round((t1 - x) / 3600)} h` : `-${Math.round((t1 - x) / 60)} min`);
  const CH = [['temp', 'Temperature', (v) => `${v} °C`, null], ['hum', 'Humidity', (v) => `${v} %`, 0], ['gas', 'Air sensor (0–1023, higher = worse)', (v) => v, 0],
    ['battery_v', 'Battery', (v) => `${v} V`, null], ['tilt', 'Tilt', (v) => `${v}°`, 0], ['bump', 'Bumps (milli-g)', (v) => v, 0], ['rear', 'Behind the robot (cm)', (v) => `${v} cm`, 0]];
  const box = $('datacharts');
  const have = CH.filter(([k]) => (sr[k] || []).some((v) => v != null));
  if (!have.length || xs.length < 2) { box.innerHTML = `<p class="hint">${d.any ? 'Collecting… (a point every second; the 24-hour view every 10 s)' : 'Charts appear when a sensor sends data.'}</p>`; }
  else {
    const want = have.map(([k]) => k).join(',');
    if (box.dataset.keys !== want) { box.innerHTML = have.map(([k, label]) => `<div class="card chartcard"><h3>${esc(label)}</h3><div class="spark" id="dc-${k}"></div></div>`).join(''); box.dataset.keys = want; }
    const first = xs[0], ticks = [first, t1];
    for (const [k, label, yf, yMin] of have) lineChart($('dc-' + k), { xs, series: [{ name: label, color: seriesColor(1, $('dc-' + k)), values: sr[k] }],
      height: 120, yMin, yfmt: yf, xfmt, xticks: ticks, labels: false, area: yMin === 0 });
  }
  $('datasensors').innerHTML = Object.entries(S).map(([k, v]) => `<li class="${v.present ? 'ok' : ''}"><i>${v.present ? '✓' : '–'}</i><span class="grow"><b>${esc(v.label)}</b> <small>${esc(v.where)}</small></span><span class="tag${v.present ? ' ok' : ''}">${v.present ? 'working' : k === 'rear' ? 'clear / not fitted' : 'not plugged in'}</span></li>`).join('');
  const al = (d.alerts || []).slice().reverse();
  $('dataalerts').innerHTML = al.length ? al.map((a) => `<li><span class="fic bad">${icon('alert')}</span><span class="grow">${esc(a.text)}</span><small class="muted">${ago(a.t)}</small></li>`).join('') : '<li class="empty">No alerts.</li>';
  for (const k of ['gas_alert', 'hot_c', 'tilt_alert', 'battery_full_v', 'battery_empty_v', 'divider']) { const el = $('sn-' + k); if (document.activeElement !== el && set[k] != null) el.value = set[k]; }
  const rows = xs.map((t, i) => [t, i]).slice(-30).reverse();
  $('datatable').innerHTML = rows.length ? `<table class="numtable"><tr><th>Time</th>${CH.map(([, l]) => `<th>${esc(l.split(' (')[0])}</th>`).join('')}</tr>` +
    rows.map(([t, i]) => `<tr><td>${new Date(t * 1000).toLocaleTimeString()}</td>${CH.map(([k]) => `<td>${sr[k]?.[i] ?? '–'}</td>`).join('')}</tr>`).join('') + '</table>' : '<p class="hint">No numbers yet.</p>';
}
$('snsave').onclick = async () => {
  const o = {}; for (const k of ['gas_alert', 'hot_c', 'tilt_alert', 'battery_full_v', 'battery_empty_v', 'divider']) o[k] = +$('sn-' + k).value;
  const r = await saveSetting({ sensors: o }, 'Sensor settings saved'); if (r) pollData();
};
function dataBadge(s) {
  const al = s?.sensors?.alerts || [], fresh = al.some((a) => Date.now() / 1000 - a.t < 600);
  $('databadge').hidden = !fresh;
}

// ═════════ Settings: crisis, languages, smart behaviour (session 11) ═════════
let SMART_AI = 0;
async function loadSettings11(s) {
  const c = s.crisis || {};
  $('cr-ask_operator').checked = c.ask_operator !== false; $('cr-wait_s').value = c.wait_s ?? 45; $('cr-guide').checked = c.guide !== false;
  let places = [];
  try { const m = await api('map'); places = (m.places || []).map((p) => p.name); } catch {}
  $('cr-exit_place').innerHTML = `<option value="">a place called entrance / exit / gate (automatic)</option>` + places.map((n) => `<option${n === c.exit_place ? ' selected' : ''}>${esc(n)}</option>`).join('');
  const m = s.smart || {};
  for (const k of ['greetings', 'room', 'step_in', 'side_talk']) $('sm-' + k).checked = m[k] !== false;
  $('sm-room_ai_min').value = m.room_ai_min ?? 0; SMART_AI = m.room_ai_min || 0;
  const lg = await api('language');
  const names = lg.names || {}, L = s.language || {};
  const opts = (first, cur) => first + Object.entries(names).map(([k, [en, own]]) => `<option value="${esc(k)}"${k === cur ? ' selected' : ''}>${esc(en)}${own && own !== en ? ' · ' + esc(own) : ''}</option>`).join('');
  $('lg-hear').innerHTML = opts(`<option value="auto"${(L.hear || 'auto') === 'auto' ? ' selected' : ''}>Any language (it finds out which)</option>`, L.hear);
  $('lg-reply').innerHTML = opts(`<option value="same"${(L.reply || 'same') === 'same' ? ' selected' : ''}>The language the person speaks</option>`, L.reply);
  $('lg-online_hear').checked = L.online_hear !== false;
  const ears = lg.ears || {}, pv = lg.piper || {};
  const multi = !!ears.multi_model;
  $('langstatus').className = 'statusbox ' + (multi ? 'ok' : 'warn');
  $('langstatus').innerHTML = `<b class="${multi ? 'ok' : 'warn'}">${multi ? 'Hears other languages' : 'Hears English only'}</b> · ${esc(ears.status || '')}` +
    `<br>Natural voices: ${Object.keys(pv).length ? Object.entries(pv).map(([k, f]) => `${esc(names[k]?.[0] || k)} (${esc(f)})`).join(', ') : 'English only'} · other languages use the eSpeak robot voice` +
    (ears.last?.lang ? `<br>Last heard: ${esc(names[ears.last.lang]?.[0] || ears.last.lang)}${ears.last.lang_sure ? ' (heard from the voice by the online AI)' : ears.last.lang_p ? ` (${Math.round(ears.last.lang_p * 100)} % sure)` : ''}` : '') +
    (ears.last?.model ? ` · by ${esc(ears.last.model)} in ${ears.last.took_s} s${ears.last.backup ? ` (online AI: ${esc(ears.last.backup)})` : ''}` : '');
  const sug = lg.suggest || {};
  $('langhelp').innerHTML = `<p class="hint">1) Hearing other languages: the multilingual whisper model (about 140 MB, once):</p><pre>cd ~/whisper.cpp && sh ./models/download-ggml-model.sh base</pre>` +
    `<p class="hint">2) A natural voice for a language (example: Hindi). It first checks the file exists:</p><pre>${esc(voiceBlock(sug.hi || 'hi_IN-pratham-medium'))}</pre>` +
    `<p class="hint">Other voices to try: ${Object.entries(sug).map(([k, v]) => `${esc(names[k]?.[0] || k)}: <code>${esc(v)}</code>`).join(' · ')}. Then restart the robot. No voice file = the eSpeak robot voice speaks that language (<code>sudo apt install -y espeak-ng</code>).</p>`;
}
function voiceBlock(v) {
  const m = v.match(/^([a-z]{2})_([A-Z]{2})-(.+)-(x_low|low|medium|high)$/);
  if (!m) return v;
  const base = `https://huggingface.co/rhasspy/piper-voices/resolve/main/${m[1]}/${m[1]}_${m[2]}/${m[3]}/${m[4]}/${v}`;
  return `cd ~/piper/piper && curl -fsI ${base}.onnx >/dev/null && curl -fLO ${base}.onnx && curl -fLO ${base}.onnx.json && echo VOICE OK || echo "VOICE NOT FOUND: pick another name"`;
}
$('crsave').onclick = async () => {
  const r = await saveSetting({ crisis: { ask_operator: $('cr-ask_operator').checked, wait_s: +$('cr-wait_s').value, guide: $('cr-guide').checked, exit_place: $('cr-exit_place').value },
    crisis_scan: $('cscan').checked, crisis_scan_s: +$('cscans').value }, 'Crisis settings saved');
  if (r) { $('cr-wait_s').value = r.crisis.wait_s; $('cscans').value = r.crisis_scan_s; }
};
$('lg-hear').onchange = () => saveSetting({ language: { hear: $('lg-hear').value } }, 'Hearing language saved (from the next sentence)');
$('lg-online_hear').onchange = () => saveSetting({ language: { online_hear: $('lg-online_hear').checked } }, $('lg-online_hear').checked ? 'Hearing with the online AI (whisper when offline)' : 'Hearing with whisper on the Pi only');
$('lg-reply').onchange = () => saveSetting({ language: { reply: $('lg-reply').value } }, 'Answer language saved');
$('smsave').onclick = async () => {
  const o = { room_ai_min: +$('sm-room_ai_min').value }; for (const k of ['greetings', 'room', 'step_in', 'side_talk']) o[k] = $('sm-' + k).checked;
  if (o.room_ai_min > 0 && !(SMART_AI > 0) && !confirm('Every ' + o.room_ai_min + ' minutes a photo of the room goes to the cloud vision AI (only while people are there).\n\nPlease make sure the school agrees. Switch it on?')) return;
  const r = await saveSetting({ smart: o }, 'Smart behaviour saved'); if (r) { $('sm-room_ai_min').value = r.smart.room_ai_min; SMART_AI = r.smart.room_ai_min; }
};

// Drive > What the Arduino says > Test the obstacle sensors (sketch v4.3 'V')
$('sensortest').onclick = async () => {
  const out = $('sensorres'); out.hidden = false; out.textContent = 'Testing… (about 2 s)';
  const r = await api('arduino', { action: 'sensor_test' });
  if (!r || !r.ok) { out.textContent = r?.error || 'failed'; return; }
  out.textContent = r.rows.map((row) => {
    const [name, idle, ...v] = row.split(' '), got = v.filter((x) => x !== 'none').map(Number);
    const spread = got.length ? Math.max(...got) - Math.min(...got) : 0;
    const note = idle === 'idle=HIGH' && name !== 'rear' ? 'ECHO wire stuck high: check ECHO / TRIG wires (swapped?) and 5 V'
      : name === 'rear' && idle === 'idle=HIGH' ? 'not fitted (fine)'
      : !got.length ? 'no echo at all: nothing within 4 m, or a wiring problem (TRIG / ECHO / 5 V / GND)'
      : got.length < v.length ? `misses ${v.length - got.length} of ${v.length} echoes: aim it straight at a flat surface; if it stays like this, check the wires`
      : spread > 10 ? `jumps by ${spread} cm: loose wire, or it hears another sensor` : 'good';
    return `${name.padEnd(6)} ${v.join(' ').padEnd(26)} ${note}`;
  }).join('\n');
};

// ═════════ start ═════════
setTheme(theme(), false);
setChat(WIDE.matches && store.get('brightly.chat', 'open') !== 'closed', false);
poll(); setInterval(poll, 1000); fetchLogs(); route(); pollBusy();
