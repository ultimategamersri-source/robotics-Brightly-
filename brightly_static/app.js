// Brightly rover console: everything except the map (map.js).
import { initMap } from '/static/map.js';

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const store = { get(k, d) { try { return localStorage.getItem(k) ?? d; } catch { return d; } },
                set(k, v) { try { localStorage.setItem(k, v); } catch {} } };

async function api(path, body) {
  const opt = body === undefined ? { cache: 'no-store' }
    : { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Brightly': '1' }, body: JSON.stringify(body) };
  let r, j = {};
  try { r = await fetch('/api/' + path, opt); } catch (e) { return { ok: false, error: 'no connection to the robot' }; }
  try { j = await r.json(); } catch {}
  if (!r.ok && j.ok === undefined) j.ok = false;
  return j;
}
let toastTimer;
function toast(msg, bad = false) {
  const t = $('toast'); t.textContent = msg; t.className = 'on' + (bad ? ' bad' : '');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.className = ''), 3500);
}
function dur(s) { if (s == null) return '–'; s = Math.round(s); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60);
  return h ? `${h}h ${m}m` : m ? `${m}m ${s % 60}s` : `${s}s`; }
const MIC_HELP = (origin) => `The browser only allows the microphone on a "secure" page. Easiest fix, once, in Chrome on that device:
1. Open chrome://flags/#unsafely-treat-insecure-origin-as-secure
2. Set it to Enabled and type ${origin} in the box
3. Tap Relaunch.`;

// ───────── tabs ─────────
let mapApi = null;
function showTab(t) {
  document.querySelectorAll('.tab').forEach((s) => (s.hidden = s.id !== 'tab-' + t));
  document.querySelectorAll('#tabs button').forEach((b) => b.classList.toggle('on', b.dataset.tab === t));
  store.set('brightly.tab', t);
  if (t === 'map') { if (!mapApi) mapApi = initMap({ api, toast, esc, $, dur }); mapApi.show(); } else if (mapApi) mapApi.hide();
  if (t === 'logs') { unread = 0; $('lbadge').hidden = true; renderLogs(); }
  if (t === 'brain') loadBrain();
  if (t === 'memory') loadMemory();
}
document.querySelectorAll('#tabs button').forEach((b) => (b.onclick = () => showTab(b.dataset.tab)));

// ───────── power + modes ─────────
let ST = null;  // last /api/status
function applyState(state) {
  if (!state) return;
  document.body.dataset.mode = state.mode;
  document.querySelectorAll('#modes button').forEach((b) => b.classList.toggle('on', b.dataset.mode === state.mode));
  const p = $('power'); p.classList.toggle('off', !state.power); $('powertext').textContent = state.power ? 'ON' : 'OFF';
  document.querySelectorAll('.prompt').forEach((c) => {
    const live = c.dataset.mode === state.mode; c.classList.toggle('active', live); c.querySelector('.tag.live').hidden = !live; });
}
$('power').onclick = async () => {
  const on = !(ST?.state?.power ?? true);
  if (!on && !confirm('Switch the robot OFF? It will stop, stay quiet and ignore instructions until switched back on.')) return;
  const r = await api('state', { power: on });
  if (r.ok === false) return toast(r.error, true);
  applyState(r); toast(on ? 'Robot switched ON' : 'Robot switched OFF');
};
document.querySelectorAll('#modes button').forEach((b) => (b.onclick = async () => {
  if (b.dataset.mode === 'crisis' && ST?.state?.mode !== 'crisis' && !confirm('Start CRISIS mode (rescue operations)? The robot changes personality and starts looking for people.')) return;
  const r = await api('state', { mode: b.dataset.mode });
  if (r.ok === false) return toast(r.error, true);
  applyState(r); toast(b.dataset.mode === 'crisis' ? 'Crisis mode: rescue operations' : 'Standby mode: answers & guides');
}));

// ───────── banners ─────────
let lostAt = null, lostSeq = null, reconnect = null;
function banners(s) {
  const out = [];
  if (reconnect) out.push(`<div class="banner info">${esc(reconnect)} <button data-act="showlogs">Show in Logs</button><button data-act="hidere">✕</button></div>`);
  if (!s) { out.push('<div class="banner bad">LINK LOST: the portal can\'t reach the robot. Everything is still being logged on the robot.</div>'); }
  else {
    const st = s.state || {};
    if (st.power === false) out.push('<div class="banner warn">The robot is switched OFF: it won\'t move, talk or obey until you press the power button (or someone says "wake up").</div>');
    if (st.mode === 'crisis') {
      const g = s.gps || {};
      const where = g.state === 'fix' ? ` · GPS ${g.lat.toFixed(5)}, ${g.lon.toFixed(5)}` : '';
      out.push(`<div class="banner crisis">CRISIS MODE: rescue operations${where}</div>`);
    }
    if (s.net && !s.net.online) out.push(`<div class="banner bad">NO INTERNET since ${new Date(s.net.since * 1000).toLocaleTimeString()} (${dur(s.net.for_s)}): the robot uses its offline brain. Everything is being logged.</div>`);
    const now = Date.now() / 1000;
    for (const a of (st.alerts || []).slice(-2)) if (now - a.t < 90) out.push(`<div class="banner ${a.kind === 'problem' ? 'bad' : 'warn'}">${new Date(a.t * 1000).toLocaleTimeString()}: ${esc(a.text)}</div>`);
  }
  const html = out.join('');
  if ($('banners').dataset.html !== html) { $('banners').innerHTML = html; $('banners').dataset.html = html; }
}
$('banners').onclick = (e) => {
  const act = e.target.dataset?.act;
  if (act === 'showlogs') { reconnect = null; showTab('logs'); }
  if (act === 'hidere') { reconnect = null; banners(ST); }
};

// ───────── camera ─────────
const cam = $('cam');
function startCam() { cam.src = '/stream.mjpg?' + Date.now(); }
cam.onload = () => ($('cammsg').hidden = true);
cam.onerror = () => { $('cammsg').hidden = false; $('cammsg').textContent = 'Camera stream lost, retrying…'; setTimeout(startCam, 2500); };
document.addEventListener('visibilitychange', () => { if (document.hidden) cam.removeAttribute('src'); else startCam(); });
startCam();
$('look').onclick = async () => {
  $('lookres').textContent = 'looking…';
  const r = await api('look', {});
  const o = (r.objects || []).map((x) => `${x.label} ${Math.round(x.score * 100)}%`).join(', ');
  $('lookres').textContent = o || ('nothing: ' + (r.note || r.error || 'no reason given'));
};

// ───────── drive (hold to move; the server stops 0.6 s after the last repeat) ─────────
let held = null, holdTimer = null;
const speed = () => +$('speed').value;
$('speed').oninput = () => ($('speedv').textContent = speed());
function sendHold() { if (held) api('drive', { dir: held, speed: speed() }).then((r) => { if (r.ok === false) { toast(r.error, true); release(); } }); }
function press(d) { if (held === d) return; held = d; mark(); sendHold(); clearInterval(holdTimer); holdTimer = setInterval(sendHold, 200); }
function release() { clearInterval(holdTimer); holdTimer = null; if (held) { held = null; mark(); api('drive', { dir: 'S' }); } }
function mark() { document.querySelectorAll('#pad [data-d]').forEach((b) => b.classList.toggle('held', b.dataset.d === held)); }
document.querySelectorAll('#pad [data-d]').forEach((b) => {
  b.addEventListener('pointerdown', (e) => { e.preventDefault(); b.setPointerCapture(e.pointerId); press(b.dataset.d); });
  ['pointerup', 'pointercancel', 'lostpointercapture'].forEach((ev) => b.addEventListener(ev, release));
  b.addEventListener('contextmenu', (e) => e.preventDefault());
});
$('stop').addEventListener('pointerdown', (e) => { e.preventDefault(); release(); api('drive', { dir: 'S' }); api('nav', { action: 'stop' }); });
const keys = { w: 'F', arrowup: 'F', s: 'B', arrowdown: 'B', a: 'L', arrowleft: 'L', d: 'R', arrowright: 'R' };
const typing = (e) => ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName);
document.addEventListener('keydown', (e) => {
  if (typing(e) || $('tab-control').hidden) return;
  const k = e.key.toLowerCase();
  if (k === ' ') { e.preventDefault(); release(); api('drive', { dir: 'S' }); return; }
  if (keys[k]) { e.preventDefault(); press(keys[k]); }
});
document.addEventListener('keyup', (e) => { const k = e.key.toLowerCase(); if (keys[k] && held === keys[k]) release(); });
window.addEventListener('blur', release);
document.addEventListener('visibilitychange', () => { if (document.hidden) release(); });

// ───────── instruct (typed or spoken) + say ─────────
async function instruct(text, source, out = $('insres')) {
  out.textContent = `You: ${text}   …thinking`;
  const r = await api('instruct', { text, source });
  out.textContent = r.ok ? `You: ${text}  →  Robot: ${r.reply || '(done)'}  (${r.took_s}s)` : `Not sent: ${r.error || 'error'}`;
}
$('insf').onsubmit = (e) => { e.preventDefault(); const t = $('ins').value.trim(); if (!t) return; $('ins').value = ''; instruct(t, 'portal text'); };
$('sayf').onsubmit = async (e) => { e.preventDefault(); const t = $('say').value.trim(); if (!t) return;
  const r = await api('say', { text: t }); if (r.ok === false) toast(r.error, true); else $('say').value = ''; };

// microphone: record while held, send 16 kHz WAV to the Pi (whisper.cpp), then instruct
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
let rec = null;
const micBtn = $('mic');
if (!window.isSecureContext || !navigator.mediaDevices) {
  micBtn.title = MIC_HELP(location.origin);
  micBtn.onclick = () => alert(MIC_HELP(location.origin) + '\n\n(Or open https://' + location.hostname + ':8443 and accept the certificate warning.) Typing works without any of this.');
}
async function micStart() {
  if (rec || !window.isSecureContext || !navigator.mediaDevices) return;
  rec = { chunks: [], len: 0 };
  try { rec.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } }); }
  catch (e) { $('insres').textContent = 'Microphone blocked: ' + e.message; rec = null; return; }
  if (!rec) return;
  rec.ctx = new (window.AudioContext || window.webkitAudioContext)();
  const src = rec.ctx.createMediaStreamSource(rec.stream);
  rec.node = rec.ctx.createScriptProcessor(4096, 1, 1);
  rec.node.onaudioprocess = (e) => { if (rec && rec.len < rec.ctx.sampleRate * 20) { const d = new Float32Array(e.inputBuffer.getChannelData(0)); rec.chunks.push(d); rec.len += d.length; } };
  src.connect(rec.node); rec.node.connect(rec.ctx.destination);
  micBtn.classList.add('rec'); micBtn.textContent = '● Listening'; $('insres').textContent = 'Listening… release to send';
}
async function micStop() {
  if (!rec) return; const r = rec; rec = null;
  micBtn.classList.remove('rec'); micBtn.textContent = '🎤 Hold';
  if (!r.ctx) return;
  r.node.disconnect(); r.stream.getTracks().forEach((t) => t.stop());
  const rate = r.ctx.sampleRate; r.ctx.close();
  if (r.len < rate * 0.3) { $('insres').textContent = 'Too short: hold the mic while you speak.'; return; }
  $('insres').textContent = 'Understanding what you said…';
  let res;
  try { res = await (await fetch('/api/listen', { method: 'POST', headers: { 'Content-Type': 'audio/wav', 'X-Brightly': '1' }, body: encodeWav(r.chunks, r.len, rate) })).json(); }
  catch (e) { res = { ok: false, error: e.message }; }
  if (!res.ok) { $('insres').textContent = 'Could not understand: ' + res.error; return; }
  if (!res.text) { $('insres').textContent = 'Heard nothing clear. Try again, a bit louder.'; return; }
  instruct(res.text, 'portal voice');
}
micBtn.addEventListener('pointerdown', (e) => { if (!window.isSecureContext) return; e.preventDefault(); micBtn.setPointerCapture(e.pointerId); micStart(); });
['pointerup', 'pointercancel', 'lostpointercapture'].forEach((ev) => micBtn.addEventListener(ev, micStop));
document.addEventListener('keydown', (e) => { if (e.key.toLowerCase() === 'm' && !e.repeat && !typing(e) && !$('tab-control').hidden) micStart(); });
document.addEventListener('keyup', (e) => { if (e.key.toLowerCase() === 'm') micStop(); });

// ───────── status + telemetry (every second) ─────────
function row(k, v, cls = '') { return `<dt>${k}</dt><dd class="${cls}">${v}</dd>`; }
function pill(el, text, cls) { el.textContent = text; el.className = 'pill ' + (cls || ''); }
async function poll() {
  let s = null;
  try { const r = await fetch('/api/status', { cache: 'no-store' }); if (r.ok) s = await r.json(); } catch {}
  if (!s) { pill($('link'), 'LINK LOST', 'bad'); if (lostAt === null) { lostAt = new Date(); lostSeq = L.last; } banners(null); return; }
  ST = s;
  pill($('link'), 'robot online', 'ok');
  if (lostAt !== null) { const since = lostAt; lostAt = null; await fetchLogs(); const n = L.all.filter((e) => e.seq > lostSeq).length; L.missedFrom = lostSeq;
    reconnect = `Reconnected. ${n} event${n === 1 ? '' : 's'} happened while you were away (since ${since.toLocaleTimeString()}).`; renderLogs(); }
  applyState(s.state);
  pill($('netpill'), s.net ? (s.net.online ? 'internet ok' : 'NO INTERNET') : 'internet ?', s.net ? (s.net.online ? 'ok' : 'bad') : '');
  const g = s.gps;
  pill($('gpspill'), !g ? 'GPS off' : g.state === 'fix' ? `GPS ${g.sats} sats` : g.state === 'no fix' ? 'GPS no fix' : 'GPS not connected',
    !g ? '' : g.state === 'fix' ? 'ok' : g.state === 'no fix' ? 'warn' : '');
  banners(s);
  const a = s.arduino, p = s.pi, c = s.camera; let h = '';
  h += row('Arduino', a.connected ? (a.error ? 'error: ' + esc(a.error) : 'connected') : 'not connected (map runs as simulation)', a.connected && !a.error ? 'ok' : 'warn');
  h += row('Moving', a.moving === 'S' ? 'stopped' : `${a.moving} @ speed ${a.speed}`);
  h += row('Last command', a.last_cmd ? `${esc(a.last_cmd)} (${a.last_cmd_age_s}s ago)` : '–');
  h += row('Camera', c.ok ? `${c.fps} fps` : c.idle ? 'off (nobody watching)' : esc(c.error || 'starting…'), c.ok || c.idle ? 'ok' : 'warn');
  h += row('CPU temp', p.cpu_temp_c != null ? `${p.cpu_temp_c} °C` : '–', p.cpu_temp_c > 75 ? 'bad' : p.cpu_temp_c > 65 ? 'warn' : '');
  const uv = p.undervoltage_now ? 'UNDER-VOLTAGE NOW' : p.undervoltage_since_boot ? 'dipped since boot (weak charger?)' : 'ok';
  h += row('Pi power', uv, p.undervoltage_now ? 'bad' : p.undervoltage_since_boot ? 'warn' : 'ok');
  if (s.net) h += row('Internet', s.net.online ? 'online' : 'OFFLINE ' + dur(s.net.for_s), s.net.online ? 'ok' : 'bad');
  h += row('Wi-Fi', p.wifi ? `${p.wifi.signal_dbm} dBm (${p.wifi.iface})` : '–', p.wifi && p.wifi.signal_dbm < -75 ? 'warn' : '');
  h += row('Load / RAM', `${p.load_1m ?? '–'} / ${p.mem_used_pct ?? '–'}%`);
  h += row('Uptime', dur(p.uptime_s));
  if (g) h += row('GPS', g.state === 'fix' ? `${g.lat.toFixed(5)}, ${g.lon.toFixed(5)} (${g.sats} sats)` : g.state, g.state === 'fix' ? 'ok' : '');
  h += row('Battery', esc(s.battery));
  if (s.ears) { h += row('Speech-to-text', esc(s.ears.whisper), s.ears.whisper.startsWith('ok') ? 'ok' : 'warn'); }
  if (s.tablet_last) h += row('Tablet heard', esc(s.tablet_last.text) + (s.tablet_last.command ? '' : ' (no wake word)'));
  if (!s.instruct) h += row('Brain', 'not running (portal only)', 'warn');
  if (Array.isArray(s.llm)) h += row('AI models', s.llm.map((x) => `${esc(x.provider)} ${x.available ? 'ok' : 'resting ' + Math.round(x.resting_for_s) + 's'} (${x.used_today} today)`).join('<br>'));
  $('tele').innerHTML = h;
}
poll(); setInterval(poll, 1000);

// ───────── logs ─────────
const KINDS = ['heard', 'said', 'saw', 'did', 'llm', 'net', 'error', 'system'];
const L = { day: null, today: null, last: -1, all: [], filter: 'all', missedFrom: null, loading: false };
let unread = 0;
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
  if ($('tab-logs').hidden) return; chipBar(); const box = $('loglist');
  box.innerHTML = L.all.filter(visible).slice(-4000).map(evHtml).join('') || '<p class="empty">Nothing logged yet.</p>';
  if ($('lfollow').checked) box.scrollTop = box.scrollHeight;
}
$('lsearch').oninput = renderLogs;
$('lday').onchange = () => { L.day = $('lday').value; L.last = -1; L.all = []; fetchLogs(); };
async function fetchLogs() {
  if (L.loading) return; L.loading = true;
  try {
    const r = await api(`logs?day=${L.day || ''}&since=${L.last}`);
    if (!r.events) return;
    if (!L.day) L.day = r.day; L.today = r.today;
    const sel = $('lday'); if (sel.options.length !== r.days.length) sel.innerHTML = r.days.map((d) => `<option${d === L.day ? ' selected' : ''}>${d}</option>`).join('');
    if (r.events.length) {
      L.all.push(...r.events); if (L.all.length > 20000) L.all.splice(0, L.all.length - 20000); L.last = L.all[L.all.length - 1].seq;
      if ($('tab-logs').hidden) { unread += r.events.length; $('lbadge').textContent = unread > 999 ? '999+' : unread; $('lbadge').hidden = false; }
      else {
        const box = $('loglist'), atEnd = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
        if (L.filter === 'all' && !$('lsearch').value && box.firstElementChild?.classList.contains('ev')) { chipBar(); box.insertAdjacentHTML('beforeend', r.events.filter(visible).map(evHtml).join('')); }
        else renderLogs();
        if ($('lfollow').checked && atEnd) box.scrollTop = box.scrollHeight;
      }
    }
  } finally { L.loading = false; }
}
fetchLogs(); setInterval(() => { if (L.day === L.today || L.day === null) fetchLogs(); }, 1500);

// ───────── brain: prompts, preview, voice, crisis scan, test ─────────
let previewMode = 'standby', previewChosen = false;
async function loadBrain() {
  const s = await api('state');
  if (s.ok === false) return toast(s.error, true);
  for (const m of ['standby', 'crisis']) {
    const ta = $('p-' + m); if (document.activeElement !== ta) ta.value = s.personas[m]; count(ta);
  }
  document.querySelectorAll('input[name=voice]').forEach((r) => (r.checked = r.value === s.voice_engine));
  $('cscan').checked = !!s.crisis_scan; $('cscans').value = s.crisis_scan_s;
  if (!previewChosen) { previewMode = s.mode; document.querySelectorAll('#previewseg button').forEach((x) => x.classList.toggle('on', x.dataset.preview === previewMode)); }
  applyState(s); loadPreview();
}
function count(ta) { ta.closest('.card').querySelector('.count').textContent = `${ta.value.length} / 4000 characters`; }
document.querySelectorAll('.prompt textarea').forEach((ta) => (ta.oninput = () => count(ta)));
document.querySelectorAll('[data-save]').forEach((b) => (b.onclick = async () => {
  const m = b.dataset.save, r = await api('prompt', { mode: m, text: $('p-' + m).value });
  if (r.ok === false) return toast(r.error, true); toast(`${m} personality saved: used from the next answer`); loadPreview();
}));
document.querySelectorAll('[data-reset]').forEach((b) => (b.onclick = async () => {
  const m = b.dataset.reset; if (!confirm(`Put the ${m} personality back to the default text?`)) return;
  const r = await api('prompt', { mode: m, reset: true }); if (r.ok === false) return toast(r.error, true);
  $('p-' + m).value = r.text; count($('p-' + m)); toast('Default restored'); loadPreview();
}));
document.querySelectorAll('#previewseg button').forEach((b) => (b.onclick = () => {
  previewMode = b.dataset.preview; previewChosen = true; document.querySelectorAll('#previewseg button').forEach((x) => x.classList.toggle('on', x === b)); loadPreview(); }));
async function loadPreview() { const r = await api('prompt_preview?mode=' + previewMode); $('preview').textContent = r.text || r.error || ''; }
document.querySelectorAll('input[name=voice]').forEach((r) => (r.onchange = async () => {
  const x = await api('state', { voice_engine: r.value }); if (x.ok === false) return toast(x.error, true);
  toast(r.value === 'espeak' ? 'Instant robot voice (needs espeak-ng installed on the Pi)' : 'Natural voice');
}));
$('cscan').onchange = async () => { await api('state', { crisis_scan: $('cscan').checked }); toast('Saved'); };
$('cscansave').onclick = async () => { const r = await api('state', { crisis_scan_s: +$('cscans').value }); $('cscans').value = r.crisis_scan_s; toast('Saved'); };
$('testf').onsubmit = (e) => { e.preventDefault(); const t = $('testin').value.trim(); if (!t) return; $('testin').value = ''; instruct(t, 'portal test', $('testout')); };

// ───────── memory ─────────
let MEM = [], memFilter = 'all';
const CATS = ['info', 'person', 'place', 'rule', 'schedule'];
async function loadMemory() { const r = await api('memory'); if (r.ok === false) return toast(r.error, true); MEM = r.items || []; renderMemory(); }
function renderMemory() {
  const q = $('memsearch').value.trim().toLowerCase();
  const c = { all: MEM.length }; CATS.forEach((k) => (c[k] = MEM.filter((m) => m.category === k).length));
  $('memchips').innerHTML = ['all', ...CATS].map((k) => `<button class="chip${memFilter === k ? ' on' : ''}" data-k="${k}">${k === 'all' ? 'All' : k[0].toUpperCase() + k.slice(1)} ${c[k]}</button>`).join('');
  $('memchips').querySelectorAll('button').forEach((b) => (b.onclick = () => { memFilter = b.dataset.k; renderMemory(); }));
  $('memcount').textContent = `${MEM.filter((m) => m.enabled !== false).length} in use`;
  const items = MEM.filter((m) => (memFilter === 'all' || m.category === memFilter) && (!q || m.text.toLowerCase().includes(q))).slice().reverse();
  $('memlist').innerHTML = items.map((m) => `<div class="mem${m.enabled === false ? ' off' : ''}" data-id="${m.id}">
    <label class="switch" title="Use this memory"><input type="checkbox" data-act="toggle"${m.enabled === false ? '' : ' checked'}><span></span></label>
    <div><div class="text">${esc(m.text)}</div><div class="meta"><span class="cat ${m.category}">${m.category}</span><span>${m.modes === 'both' ? 'both modes' : m.modes + ' only'}</span><span>· from ${esc(m.source || 'portal')}</span><span>· ${new Date((m.updated || m.created) * 1000).toLocaleDateString()}</span></div></div>
    <div class="acts"><button class="ghost" data-act="edit">Edit</button><button class="ghost danger" data-act="del">Delete</button></div></div>`).join('')
    || `<p class="empty">${MEM.length ? 'Nothing matches.' : 'Nothing remembered yet. Add facts on the left, e.g. who the principal is, room locations, timings, rules.'}</p>`;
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
  if (act === 'del') { if (!confirm('Delete this memory?\n\n' + m.text)) return;
    const r = await api('memory', { action: 'delete', id }); if (r.ok === false) return toast(r.error, true); MEM = r.items; renderMemory(); }
  if (act === 'edit') {
    const box = card.querySelector('.text');
    box.innerHTML = `<textarea rows="3" maxlength="600">${esc(m.text)}</textarea>
      <div class="row" style="margin-top:6px"><select>${CATS.map((c) => `<option${c === m.category ? ' selected' : ''}>${c}</option>`).join('')}</select>
      <select data-modes><option value="both"${m.modes === 'both' ? ' selected' : ''}>both modes</option><option value="standby"${m.modes === 'standby' ? ' selected' : ''}>standby only</option><option value="crisis"${m.modes === 'crisis' ? ' selected' : ''}>crisis only</option></select>
      <span class="spacer"></span><button class="ghost" data-act="cancel">Cancel</button><button class="primary" data-act="save">Save</button></div>`;
    box.querySelector('textarea').focus();
  }
  if (act === 'cancel') renderMemory();
  if (act === 'save') {
    const r = await api('memory', { action: 'update', id, text: card.querySelector('textarea').value, category: card.querySelector('select').value, modes: card.querySelector('[data-modes]').value });
    if (r.ok === false) return toast(r.error, true); MEM = r.items; renderMemory(); toast('Saved');
  }
};
$('memlist').onchange = async (e) => {
  if (e.target.dataset?.act !== 'toggle') return; const id = e.target.closest('.mem').dataset.id;
  const r = await api('memory', { action: 'update', id, enabled: e.target.checked }); if (r.ok !== false) { MEM = r.items; renderMemory(); }
};
$('memexport').onclick = () => {
  const blob = new Blob([JSON.stringify(MEM, null, 1)], { type: 'application/json' });
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `brightly-memory-${new Date().toISOString().slice(0, 10)}.json`; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
$('memimport').onchange = async (e) => {
  const f = e.target.files[0]; if (!f) return; e.target.value = '';
  let items; try { items = JSON.parse(await f.text()); } catch { return toast('That file is not valid JSON', true); }
  if (!Array.isArray(items)) return toast('Expected a list of memories', true);
  const r = await api('memory', { action: 'import', items }); if (r.ok === false) return toast(r.error, true);
  MEM = r.items; renderMemory(); toast(`Imported ${items.length} memories`);
};

showTab(store.get('brightly.tab', 'control'));
