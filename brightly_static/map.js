// Brightly map tab: 2D floor plan (with editor), 3D view (three.js, loaded only when opened),
// guiding, robot position, GPS and calibration. Coordinates are metres, x right, y down;
// heading 0 = right, 90 = down (clockwise).
export function initMap({ api, toast, esc, $, dur }) {
  const cv = $('map2d'), stage = $('mapstage');
  const get = (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } };
  const put = (k, v) => { try { localStorage.setItem(k, v); } catch {} };
  let M = null, E = null, undo = [], NS = null, disp = null;
  let view = get('brightly.mapview', '2d'), tool = 'wall', visible = false, pollTimer = null, raf = null;
  let drag = null, poseMode = false, three = null, threeLoading = null, hover = null;
  const T = { s: 1, ox: 0, oy: 0, dpr: 1, W: 0, H: 0 };
  const mapNow = () => E || M;
  const css = (v) => getComputedStyle(stage).getPropertyValue(v).trim();   // the map stage is always dark
  const angDiff = (a, b) => ((b - a + 540) % 360) - 180;
  const compass = (h) => ['east (right on the map)', 'south-east', 'south (down)', 'south-west', 'west (left)', 'north-west', 'north (up)', 'north-east'][Math.round(((h % 360) + 360) % 360 / 45) % 8];

  // ───────── data ─────────
  async function loadMap() {
    const m = await api('map');
    if (m.ok === false || !m.walls) { toast(m.error || 'map not available', true); return; }
    M = m; if (three) three.rebuild(); renderPlaces(); fitInputs(); layout(); $('mapname-label').textContent = M.name;
  }
  async function pollNav() {
    const r = await api('nav');
    if (r.ok === false || !r.pose) return;
    NS = r; if (!disp) disp = { ...r.pose };
    renderSide();
  }

  // ───────── 2D view ─────────
  function layout() {
    const m0 = mapNow();
    if (m0 && window.innerWidth < 700) {      // phones: fit the box to the map instead of a tall empty frame
      const w = stage.getBoundingClientRect().width;
      stage.style.height = Math.max(240, Math.round(w * m0.height / m0.width + 70)) + 'px';
    } else stage.style.height = '';
    const r = stage.getBoundingClientRect(), dpr = Math.min(2, window.devicePixelRatio || 1);
    cv.width = Math.max(1, r.width * dpr); cv.height = Math.max(1, r.height * dpr);
    Object.assign(T, { dpr, W: r.width, H: r.height });
    const m = mapNow(); if (!m) return;
    const pad = 30;
    T.s = Math.max(4, Math.min((r.width - 2 * pad) / m.width, (r.height - 2 * pad) / m.height));
    T.ox = (r.width - m.width * T.s) / 2; T.oy = (r.height - m.height * T.s) / 2;
    if (three) three.resize();
  }
  const P = (x, y) => [T.ox + x * T.s, T.oy + y * T.s];
  const Mm = (cx, cy) => [(cx - T.ox) / T.s, (cy - T.oy) / T.s];

  function draw() {
    const c = cv.getContext('2d'), m = mapNow();
    c.setTransform(T.dpr, 0, 0, T.dpr, 0, 0); c.clearRect(0, 0, T.W, T.H);
    if (!m) return;
    const accent = css('--accent') || '#22d3c5', text = css('--text') || '#fff', muted = css('--muted') || '#999';
    const [x0, y0] = P(0, 0);
    c.fillStyle = 'rgba(255,255,255,0.035)'; c.fillRect(x0, y0, m.width * T.s, m.height * T.s);
    c.strokeStyle = 'rgba(140,155,184,0.10)'; c.lineWidth = 1; c.beginPath();
    for (let x = 0; x <= m.width + 1e-6; x += 1) { const [a, b] = P(x, 0), [, d] = P(x, m.height); c.moveTo(a, b); c.lineTo(a, d); }
    for (let y = 0; y <= m.height + 1e-6; y += 1) { const [a, b] = P(0, y), [d] = P(m.width, y); c.moveTo(a, b); c.lineTo(d, b); }
    c.stroke();
    // scale bar
    const [sx, sy] = [T.W - 18 - 2 * T.s, T.H - 16];
    c.strokeStyle = muted; c.lineWidth = 2; c.beginPath(); c.moveTo(sx, sy); c.lineTo(sx + 2 * T.s, sy); c.stroke();
    c.fillStyle = muted; c.font = '11px system-ui'; c.textAlign = 'center'; c.fillText('2 m', sx + T.s, sy - 5);
    // trail
    if (NS?.trail?.length > 1 && !E) {
      c.strokeStyle = 'rgba(140,155,184,0.35)'; c.lineWidth = 2; c.setLineDash([2, 4]); c.beginPath();
      NS.trail.forEach(([x, y], i) => { const [a, b] = P(x, y); i ? c.lineTo(a, b) : c.moveTo(a, b); }); c.stroke(); c.setLineDash([]);
    }
    // planned route
    const active = NS && ['starting', 'turning', 'driving', 'waiting'].includes(NS.status);
    if (NS?.path?.length > 1 && !E && (active || NS.status === 'arrived')) {
      c.lineWidth = 3; c.strokeStyle = accent; c.globalAlpha = active ? 0.9 : 0.35; c.setLineDash([10, 7]); c.beginPath();
      const start = active && disp ? [disp.x, disp.y] : NS.path[0];
      const rest = active ? NS.path.slice(Math.max(1, NS.index)) : NS.path.slice(1);
      [start, ...rest].forEach(([x, y], i) => { const [a, b] = P(x, y); i ? c.lineTo(a, b) : c.moveTo(a, b); });
      c.stroke(); c.setLineDash([]); c.globalAlpha = 1;
      const [tx, ty] = P(...NS.path[NS.path.length - 1]), pulse = (Date.now() / 600) % 1;
      c.strokeStyle = accent; c.lineWidth = 2; c.globalAlpha = 1 - pulse;
      c.beginPath(); c.arc(tx, ty, 8 + pulse * 18, 0, 7); c.stroke(); c.globalAlpha = 1;
    }
    // walls
    c.strokeStyle = '#dbe4f0'; c.lineCap = 'round'; c.lineWidth = Math.max(3, 0.15 * T.s);
    c.beginPath(); for (const [a, b, d, e] of m.walls) { const p1 = P(a, b), p2 = P(d, e); c.moveTo(...p1); c.lineTo(...p2); } c.stroke();
    // places
    const small = T.s < 22;
    c.font = small ? '600 10px system-ui' : '600 12px system-ui'; c.textAlign = 'left';
    for (const p of m.places) {
      const [a, b] = P(p.x, p.y), target = NS?.target === p.name && active;
      c.fillStyle = target ? accent : hover === p ? text : '#9fb0d0';
      c.beginPath(); c.arc(a, b, target ? 7 : small ? 4 : 5, 0, 7); c.fill();
      const w = c.measureText(p.name).width, lh = small ? 14 : 18;
      c.fillStyle = 'rgba(7,13,26,0.78)'; c.fillRect(a + 7, b - lh / 2, w + 8, lh);
      c.fillStyle = target ? accent : text; c.fillText(p.name, a + 11, b + (small ? 3.5 : 4));
    }
    // home spot
    if (m.home) { const [a, b] = P(m.home.x, m.home.y); c.strokeStyle = muted; c.lineWidth = 1.5; c.strokeRect(a - 7, b - 7, 14, 14);
      c.fillStyle = muted; c.font = '10px system-ui'; c.fillText('home', a + 10, b + 16); }
    // robot
    const rp = (drag?.kind === 'robot' && drag.to) ? { x: drag.to[0], y: drag.to[1], heading: disp?.heading ?? 0 }
      : (poseMode && drag?.kind === 'pose') ? { x: drag.at[0], y: drag.at[1], heading: drag.heading } : disp;
    if (rp && !E) drawRobot(c, rp, accent);
    if (E && m.home) drawRobot(c, { x: m.home.x, y: m.home.y, heading: m.home.heading }, muted, true);
    // edit previews
    if (drag?.kind === 'wall' && drag.b) {
      c.strokeStyle = accent; c.lineWidth = Math.max(3, 0.15 * T.s); c.beginPath(); c.moveTo(...P(...drag.a)); c.lineTo(...P(...drag.b)); c.stroke();
      const L = Math.hypot(drag.b[0] - drag.a[0], drag.b[1] - drag.a[1]);
      c.fillStyle = accent; c.font = '12px system-ui'; const [a, b] = P(...drag.b); c.fillText(`${L.toFixed(1)} m`, a + 8, b - 8);
    }
  }
  function drawRobot(c, r, color, ghost = false) {
    const [a, b] = P(r.x, r.y), rad = Math.max(9, 0.27 * T.s), h = (r.heading || 0) * Math.PI / 180;
    c.save(); c.translate(a, b); c.rotate(h); c.globalAlpha = ghost ? 0.5 : 1;
    if (!ghost && NS?.pose?.moving && NS.pose.moving !== 'S') { c.strokeStyle = color; c.globalAlpha = 0.35; c.lineWidth = 6; c.beginPath(); c.arc(0, 0, rad + 6, 0, 7); c.stroke(); c.globalAlpha = 1; }
    c.fillStyle = color; c.strokeStyle = 'rgba(0,0,0,0.6)'; c.lineWidth = 2;
    c.beginPath(); c.roundRect ? c.roundRect(-rad, -rad * 0.75, rad * 2, rad * 1.5, rad * 0.35) : c.rect(-rad, -rad * 0.75, rad * 2, rad * 1.5); c.fill(); c.stroke();
    c.fillStyle = 'rgba(0,0,0,0.65)'; c.beginPath(); c.moveTo(rad * 0.95, 0); c.lineTo(rad * 0.25, -rad * 0.45); c.lineTo(rad * 0.25, rad * 0.45); c.closePath(); c.fill();
    c.restore();
  }

  // ───────── pointer: guide, move the robot, set pose, edit ─────────
  const evM = (e) => { const r = cv.getBoundingClientRect(); return Mm(e.clientX - r.left, e.clientY - r.top); };
  const near = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  function snap([x, y]) {
    const m = mapNow(); let best = null, bd = 0.25;
    for (const w of m.walls) for (const p of [[w[0], w[1]], [w[2], w[3]]]) { const d = near(p, [x, y]); if (d < bd) { bd = d; best = p; } }
    if (best) return [...best];
    return [Math.min(m.width, Math.max(0, Math.round(x * 10) / 10)), Math.min(m.height, Math.max(0, Math.round(y * 10) / 10))];
  }
  function segDist([px, py], [x1, y1, x2, y2]) {
    const dx = x2 - x1, dy = y2 - y1, L2 = dx * dx + dy * dy; if (!L2) return Math.hypot(px - x1, py - y1);
    const t = Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / L2)); return Math.hypot(px - x1 - t * dx, py - y1 - t * dy);
  }
  const placeAt = (pt) => mapNow()?.places.find((p) => near([p.x, p.y], pt) < Math.max(0.5, 14 / T.s));
  cv.addEventListener('pointerdown', (e) => {
    if (view !== '2d' || !mapNow()) return; const pt = evM(e); cv.setPointerCapture(e.pointerId);
    if (poseMode) { drag = { kind: 'pose', at: pt, heading: disp?.heading ?? 0 }; return draw(); }
    if (E) {
      if (tool === 'wall') drag = { kind: 'wall', a: snap(pt) };
      else if (tool === 'move') { const p = placeAt(pt); if (p) { undo.push(JSON.stringify(E)); drag = { kind: 'moveplace', p }; } }
      else if (tool === 'home') { undo.push(JSON.stringify(E)); E.home = { x: pt[0], y: pt[1], heading: E.home?.heading ?? 0 }; drag = { kind: 'home', at: pt }; }
      else drag = { kind: 'click', at: pt };
      return draw();
    }
    if (disp && near([disp.x, disp.y], pt) < Math.max(0.6, 16 / T.s)) { drag = { kind: 'robot', to: pt }; return; }
    drag = { kind: 'click', at: pt };
  });
  cv.addEventListener('pointermove', (e) => {
    if (view !== '2d' || !mapNow()) return; const pt = evM(e);
    if (!drag) { const p = !E || tool === 'move' ? placeAt(pt) : null; if (p !== hover) { hover = p; cv.style.cursor = p ? 'pointer' : ''; draw(); } return; }
    if (drag.kind === 'wall') drag.b = snap(pt);
    else if (drag.kind === 'moveplace') { drag.p.x = Math.round(pt[0] * 10) / 10; drag.p.y = Math.round(pt[1] * 10) / 10; }
    else if (drag.kind === 'home' && near(drag.at, pt) > 0.2) E.home.heading = (Math.atan2(pt[1] - drag.at[1], pt[0] - drag.at[0]) * 180 / Math.PI + 360) % 360;
    else if (drag.kind === 'pose' && near(drag.at, pt) > 0.2) drag.heading = (Math.atan2(pt[1] - drag.at[1], pt[0] - drag.at[0]) * 180 / Math.PI + 360) % 360;
    else if (drag.kind === 'robot') drag.to = pt;
    draw();
  });
  cv.addEventListener('pointerup', async (e) => {
    if (!drag) return; const d = drag; drag = null; const pt = evM(e);
    if (d.kind === 'wall' && d.b && near(d.a, d.b) >= 0.2) { undo.push(JSON.stringify(E)); E.walls.push([...d.a, ...d.b].map((v) => Math.round(v * 100) / 100)); }
    else if (d.kind === 'click' && E && tool === 'place') {
      const name = prompt('Name of this place (for example: Office room):'); if (name && name.trim()) {
        const aliases = (prompt('Other names people might say (comma separated, optional):', '') || '').split(',').map((s) => s.trim()).filter(Boolean);
        undo.push(JSON.stringify(E)); E.places.push({ name: name.trim(), x: Math.round(pt[0] * 10) / 10, y: Math.round(pt[1] * 10) / 10, aliases }); renderPlaces(); }
    } else if (d.kind === 'click' && E && tool === 'erase') {
      let best = null, bd = Math.max(0.4, 12 / T.s);
      E.walls.forEach((w, i) => { const dd = segDist(pt, w); if (dd < bd) { bd = dd; best = ['wall', i]; } });
      E.places.forEach((p, i) => { const dd = near([p.x, p.y], pt); if (dd < Math.max(0.6, bd)) { bd = dd; best = ['place', i]; } });
      if (best) { undo.push(JSON.stringify(E)); (best[0] === 'wall' ? E.walls : E.places).splice(best[1], 1); renderPlaces(); }
    } else if (d.kind === 'click' && !E) {
      const p = placeAt(d.at); if (p && confirm(`Guide the robot to the ${p.name}?`)) go(p.name);
    } else if (d.kind === 'robot' && d.to && near(d.to, [disp.x, disp.y]) > 0.05) {
      const r = await api('nav', { action: 'pose', x: d.to[0], y: d.to[1] }); if (r.ok === false) toast(r.error, true); else { disp = { ...r.pose }; toast('Robot position corrected'); }
    } else if (d.kind === 'pose') {
      poseMode = false; $('maphint').textContent = defaultHint;
      const r = await api('nav', { action: 'pose', x: d.at[0], y: d.at[1], heading: d.heading }); if (r.ok === false) toast(r.error, true); else { disp = { ...r.pose }; toast('Position and direction set'); }
    } else if (d.kind === 'moveplace') renderPlaces();
    draw();
  });

  // ───────── editing ─────────
  const defaultHint = 'Click a place to guide there · drag the robot to correct where it is';
  const toolHints = { wall: 'Drag to draw a wall (snaps to 10 cm and to wall ends). Leave gaps for doors.', place: 'Click where a place is, then type its name.',
    move: 'Drag a place to move it.', erase: 'Click a wall or a place to delete it.', home: 'Click the robot\'s home spot, drag to point its direction.' };
  function startEdit() { E = JSON.parse(JSON.stringify(M)); undo = []; $('editbar').hidden = false; $('editbtn').hidden = true; setView('2d'); fitInputs(); $('maphint').textContent = toolHints[tool]; layout(); draw(); }
  function stopEdit() { E = null; $('editbar').hidden = true; $('editbtn').hidden = false; $('maphint').textContent = defaultHint; layout(); renderPlaces(); draw(); }
  function fitInputs() { const m = mapNow(); if (!m) return; $('mapname').value = m.name; $('mapw').value = m.width; $('maph').value = m.height; }
  $('editbtn').onclick = startEdit;
  $('mapcancel').onclick = () => { if (!undo.length || confirm('Throw away your changes to the map?')) stopEdit(); };
  $('mapundo').onclick = () => { if (undo.length) { E = JSON.parse(undo.pop()); renderPlaces(); fitInputs(); layout(); draw(); } };
  $('mapsave').onclick = async () => {
    const r = await api('map', { map: E }); if (r.ok === false) return toast(r.error, true);
    M = r.map; stopEdit(); if (three) three.rebuild(); $('mapname-label').textContent = M.name; toast('Map saved on the robot');
  };
  $('mapreset').onclick = async () => {
    if (!confirm('Replace the map with the demo school floor? Your walls and places will be lost.')) return;
    const r = await api('map', { reset: true }); if (r.ok === false) return toast(r.error, true);
    M = r.map; stopEdit(); if (three) three.rebuild(); toast('Demo map restored');
  };
  $('mapname').oninput = () => { if (E) E.name = $('mapname').value; };
  for (const [id, k] of [['mapw', 'width'], ['maph', 'height']]) $(id).onchange = () => { if (!E) return; const v = +$(id).value; if (v >= 2 && v <= 200) { undo.push(JSON.stringify(E)); E[k] = v; layout(); draw(); } };
  document.querySelectorAll('#tools button').forEach((b) => (b.onclick = () => { tool = b.dataset.tool; document.querySelectorAll('#tools button').forEach((x) => x.classList.toggle('on', x === b)); $('maphint').textContent = toolHints[tool]; }));

  // ───────── side panel ─────────
  async function go(name) { const r = await api('nav', { action: 'go', place: name }); if (r.ok === false) toast(r.error || r.message, true); else toast(r.message); pollNav(); }
  function renderPlaces() {
    const m = mapNow(); if (!m) return;
    $('places').innerHTML = m.places.map((p) => `<button data-place="${esc(p.name)}">${esc(p.name)}</button>`).join('') || '<p class="hint">No places yet: Edit map → Place.</p>';
    $('places').querySelectorAll('button').forEach((b) => (b.onclick = () => { if (E) return toast('Save or discard the map edits first', true); go(b.dataset.place); }));
  }
  $('navstop').onclick = async () => { await api('nav', { action: 'stop' }); toast('Guiding stopped'); pollNav(); };
  $('posehome').onclick = async () => { const r = await api('nav', { action: 'home' }); if (r.ok !== false) { disp = { ...r.pose }; toast('Robot placed at the home spot'); } };
  $('poseset').onclick = () => { if (E) return; poseMode = true; setView('2d'); $('maphint').textContent = 'Press where the robot really is, then drag the way it faces.'; };
  const label = { idle: 'Idle', starting: 'Starting', turning: 'Turning', driving: 'Driving', waiting: 'Waiting', arrived: 'Arrived', cancelled: 'Stopped', error: 'Problem' };
  function renderSide() {
    const s = NS, active = ['starting', 'turning', 'driving', 'waiting'].includes(s.status);
    const left = active && s.started && s.eta_s ? Math.max(0, s.eta_s - (Date.now() / 1000 - s.started)) : null;
    const prog = s.path?.length > 1 ? Math.min(1, (s.status === 'arrived' ? 1 : (s.index - 1) / (s.path.length - 1))) : 0;
    $('navstatus').innerHTML = `<b>${label[s.status] || esc(s.status)}</b>${s.target ? ` · ${esc(s.target)}` : ''}<br><span style="color:var(--muted)">${esc(s.message || '')}${left != null ? ` · about ${dur(left)} left` : ''}</span>`
      + (s.path?.length > 1 ? `<div class="progress"><i style="width:${Math.round(prog * 100)}%"></i></div>` : '');
    $('navstop').disabled = !active;
    document.querySelectorAll('#places button').forEach((b) => b.classList.toggle('target', active && b.dataset.place === s.target));
    const p = s.pose;
    $('posedl').innerHTML = `<dt>Position</dt><dd>x ${p.x.toFixed(2)} m, y ${p.y.toFixed(2)} m</dd><dt>Facing</dt><dd>${p.heading.toFixed(0)}° · ${compass(p.heading)}</dd>
      <dt>Motors</dt><dd>${p.moving === 'S' ? 'stopped' : p.moving + ' @ ' + p.level}</dd><dt>Driven</dt><dd>${p.odo_m.toFixed(1)} m total</dd>
      <dt>Mode</dt><dd class="${s.driver === 'robot' ? 'ok' : 'warn'}">${s.driver === 'robot' ? 'real robot (and the map follows)' : 'simulation (no Arduino)'}</dd>`;
    const c = s.calibration;
    $('caldl').innerHTML = `<dt>Speed</dt><dd>${c.mps} m/s at level ${c.level}</dd><dt>Turning</dt><dd>${c.dps}°/s</dd><dt>Status</dt><dd class="${c.calibrated ? 'ok' : 'warn'}">${c.calibrated ? 'calibrated' : 'guessed values, please calibrate'}</dd>`;
    if (document.activeElement !== $('callevel')) $('callevel').value = c.level;
    renderGps(s.gps);
  }
  function renderGps(g) {
    if (!g) { $('gpsbox').innerHTML = '<p class="hint">GPS reader not running.</p>'; return; }
    let h = `<div class="gpsstate"><span class="pill ${g.state === 'fix' ? 'ok' : g.state === 'no fix' ? 'warn' : ''}">${g.state}</span><span class="hint" style="margin:0">${esc(g.port)}</span></div>`;
    if (g.state === 'fix') {
      h += `<div class="coords">${g.lat.toFixed(6)}, ${g.lon.toFixed(6)}</div>
        <dl class="kv" style="margin-top:6px"><dt>Satellites</dt><dd>${g.sats}</dd><dt>Accuracy (HDOP)</dt><dd>${g.hdop ?? '–'} ${g.good_fix ? '' : '(too weak to judge movement)'}</dd><dt>Speed</dt><dd>${g.speed_kmh ?? '–'} km/h</dd></dl>
        <div class="row wrap" style="margin-top:8px"><button class="ghost" id="gpscopy">Copy coordinates</button><a href="https://www.google.com/maps?q=${g.lat},${g.lon}" target="_blank" rel="noopener">Open in maps (needs internet)</a></div>`;
    } else if (g.state === 'no fix') {
      h += '<p class="hint">The module is talking but has no satellites yet. It needs open sky; indoors it may never get a fix. No warnings until it does.</p>';
    } else {
      h += `<p class="hint">Not connected: the map runs on wheel commands (demo mode) and no problem warnings are raised.${g.error ? '<br>' + esc(g.error) : ''}</p>`;
    }
    if (g.state !== 'not connected') for (const f of g.flags || []) h += `<div class="flag">⚠ ${new Date(f.t * 1000).toLocaleTimeString()}: ${esc(f.text)}</div>`;
    if ($('gpsbox').dataset.h !== h) { $('gpsbox').innerHTML = h; $('gpsbox').dataset.h = h; const b = $('gpscopy');
      if (b) b.onclick = () => navigator.clipboard?.writeText(`${g.lat.toFixed(6)}, ${g.lon.toFixed(6)}`).then(() => toast('Copied'), () => toast(`${g.lat.toFixed(6)}, ${g.lon.toFixed(6)}`)); }
    drawTrack(g.track_m || []);
  }
  function drawTrack(pts) {
    const c2 = $('gpstrack'), r = c2.getBoundingClientRect(), dpr = Math.min(2, devicePixelRatio || 1);
    c2.width = r.width * dpr; c2.height = r.height * dpr; const c = c2.getContext('2d'); c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.clearRect(0, 0, r.width, r.height); c.fillStyle = css('--muted'); c.font = '11px system-ui';
    if (pts.length < 2) { c.fillText('GPS track appears here once it has a fix', 10, r.height / 2); return; }
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    const minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
    const span = Math.max(5, maxx - minx, maxy - miny), s = Math.min(r.width - 20, r.height - 20) / span;
    const cx = r.width / 2 - ((minx + maxx) / 2) * s, cy = r.height / 2 + ((miny + maxy) / 2) * s;
    c.strokeStyle = css('--accent'); c.lineWidth = 2; c.beginPath();
    pts.forEach(([x, y], i) => (i ? c.lineTo(cx + x * s, cy - y * s) : c.moveTo(cx + x * s, cy - y * s))); c.stroke();
    const [lx, ly] = pts[pts.length - 1]; c.fillStyle = css('--accent'); c.beginPath(); c.arc(cx + lx * s, cy - ly * s, 4, 0, 7); c.fill();
    c.fillStyle = css('--muted'); c.fillText(`${span.toFixed(0)} m across`, 8, 14);
  }
  document.querySelectorAll('[data-cal]').forEach((b) => (b.onclick = async () => {
    if (!confirm(b.dataset.cal === 'forward' ? 'The robot will drive FORWARD for 2 seconds. Clear space in front of it, then measure how far it went.' : 'The robot will TURN RIGHT for 2 seconds. Note its direction first, then estimate how many degrees it turned.')) return;
    b.disabled = true; const r = await api('nav', { action: 'calibrate_run', kind: b.dataset.cal, seconds: 2 }); b.disabled = false;
    toast(r.message || r.error, r.ok === false);
  }));
  document.querySelectorAll('[data-calset]').forEach((b) => (b.onclick = async () => {
    const kind = b.dataset.calset, v = +$({ forward: 'calf', turn: 'calt', level: 'callevel' }[kind]).value;
    if (!(v > 0)) return toast('Enter the measured number first', true);
    const r = await api('nav', { action: 'calibrate_set', kind, value: v }); if (r.ok === false) return toast(r.error, true);
    toast(`Saved: ${r.calibration.mps} m/s, ${r.calibration.dps}°/s, guiding speed ${r.calibration.level}`); pollNav();
  }));

  // ───────── 3D view ─────────
  function setView(v) {
    view = v; put('brightly.mapview', v);
    document.querySelectorAll('#viewseg button').forEach((b) => b.classList.toggle('on', b.dataset.view === v));
    cv.hidden = v !== '2d'; $('map3d').hidden = v !== '3d'; $('follow').closest('label').hidden = v !== '3d';
    if (v === '3d') { load3d(); if (E) stopEdit(); } else if (three) three.stop();
    layout(); draw();
  }
  document.querySelectorAll('#viewseg button').forEach((b) => (b.onclick = () => setView(b.dataset.view)));
  async function load3d() {
    if (three) { three.resize(); three.start(); return; }
    if (threeLoading) return;
    $('maphint').textContent = 'Loading the 3D view…';
    threeLoading = make3d().then((t) => { three = t; $('maphint').textContent = 'Drag to rotate · scroll/pinch to zoom · right-drag to pan'; if (view === '3d') three.start(); })
      .catch((e) => { toast('3D view could not start: ' + e.message, true); setView('2d'); }).finally(() => (threeLoading = null));
  }
  async function make3d() {
    const THREE = await import('three');
    const { OrbitControls } = await import('/static/vendor/OrbitControls.js');
    const box = $('map3d');
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(2, devicePixelRatio || 1)); renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    box.appendChild(renderer.domElement); renderer.domElement.style.width = '100%'; renderer.domElement.style.height = '100%';
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 1000);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true; controls.maxPolarAngle = Math.PI * 0.46; controls.minDistance = 2; controls.maxDistance = 120;
    scene.add(new THREE.HemisphereLight(0xd6e4ff, 0x0b1426, 1.15));
    const sun = new THREE.DirectionalLight(0xffffff, 1.5); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -0.0005;
    scene.add(sun); scene.add(sun.target);
    const mapGroup = new THREE.Group(); scene.add(mapGroup);
    const accentMat = new THREE.MeshStandardMaterial({ color: css('--accent'), roughness: 0.45, metalness: 0.1 });
    // robot model
    const robot = new THREE.Group();
    const darkMat = new THREE.MeshStandardMaterial({ color: 0x1f2937, roughness: 0.6 });
    const body = new THREE.Mesh(new THREE.BoxGeometry(0.56, 0.16, 0.38), darkMat); body.position.y = 0.17; body.castShadow = true; robot.add(body);
    const deck = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.06, 0.3), accentMat); deck.position.y = 0.28; deck.castShadow = true; robot.add(deck);
    const mast = new THREE.Mesh(new THREE.CylinderGeometry(0.018, 0.018, 0.26, 10), darkMat); mast.position.set(0.16, 0.43, 0); robot.add(mast);
    const head = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.09, 0.16), darkMat); head.position.set(0.18, 0.58, 0); head.castShadow = true; robot.add(head);
    const eye = new THREE.Mesh(new THREE.SphereGeometry(0.03, 12, 10), new THREE.MeshStandardMaterial({ color: 0xffffff, emissive: css('--accent'), emissiveIntensity: 1.2 }));
    eye.position.set(0.235, 0.58, 0); robot.add(eye);
    const wheelGeo = new THREE.CylinderGeometry(0.085, 0.085, 0.06, 22), wheelMat = new THREE.MeshStandardMaterial({ color: 0x0b0f17, roughness: 0.9 });
    for (const [x, z] of [[0.18, 0.22], [-0.18, 0.22], [0.18, -0.22], [-0.18, -0.22]]) { const w = new THREE.Mesh(wheelGeo, wheelMat); w.rotation.x = Math.PI / 2; w.position.set(x, 0.085, z); w.castShadow = true; robot.add(w); }
    const halo = new THREE.Mesh(new THREE.RingGeometry(0.42, 0.62, 48), new THREE.MeshBasicMaterial({ color: css('--accent'), transparent: true, opacity: 0.55, side: THREE.DoubleSide }));
    halo.rotation.x = -Math.PI / 2; halo.position.y = 0.015; robot.add(halo);
    const beacon = new THREE.Mesh(new THREE.CylinderGeometry(0.01, 0.01, 1.6, 6), new THREE.MeshBasicMaterial({ color: css('--accent'), transparent: true, opacity: 0.6 }));
    beacon.position.y = 1.2; robot.add(beacon);
    scene.add(robot);
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.38, 0.5, 40), new THREE.MeshBasicMaterial({ color: css('--accent'), transparent: true, side: THREE.DoubleSide }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = 0.02; scene.add(ring);
    const lineMat = new THREE.LineDashedMaterial({ color: css('--accent'), dashSize: 0.35, gapSize: 0.2 });
    let pathLine = null, trailLine = null, lastPathKey = '', lastTrail = 0, lastMode = document.body.dataset.mode;
    function label(text) {
      const c = document.createElement('canvas'), g = c.getContext('2d'); g.font = '600 34px system-ui';
      const w = Math.ceil(g.measureText(text).width) + 36; c.width = w; c.height = 58;
      g.font = '600 34px system-ui'; g.fillStyle = 'rgba(7,13,26,0.85)'; g.beginPath(); g.roundRect ? g.roundRect(0, 0, w, 58, 14) : g.rect(0, 0, w, 58); g.fill();
      g.fillStyle = '#ffffff'; g.fillText(text, 18, 41);
      const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace;
      const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false })); s.scale.set(w / 58 * 0.45, 0.45, 1); s.renderOrder = 10; return s;
    }
    function rebuild() {
      while (mapGroup.children.length) { const o = mapGroup.children.pop(); o.traverse?.((x) => { x.geometry?.dispose(); x.material?.map?.dispose(); x.material?.dispose?.(); }); }
      const m = M; if (!m) return;
      const ground = new THREE.Mesh(new THREE.PlaneGeometry(m.width + 40, m.height + 40), new THREE.MeshStandardMaterial({ color: 0x060b16, roughness: 1 }));
      ground.rotation.x = -Math.PI / 2; ground.position.set(m.width / 2, -0.01, m.height / 2); ground.receiveShadow = true; mapGroup.add(ground);
      const floor = new THREE.Mesh(new THREE.PlaneGeometry(m.width, m.height), new THREE.MeshStandardMaterial({ color: 0x223150, roughness: 0.95 }));
      floor.rotation.x = -Math.PI / 2; floor.position.set(m.width / 2, 0, m.height / 2); floor.receiveShadow = true; mapGroup.add(floor);
      const gp = []; for (let x = 0; x <= m.width; x++) gp.push(x, 0.005, 0, x, 0.005, m.height); for (let y = 0; y <= m.height; y++) gp.push(0, 0.005, y, m.width, 0.005, y);
      const gg = new THREE.BufferGeometry(); gg.setAttribute('position', new THREE.Float32BufferAttribute(gp, 3));
      mapGroup.add(new THREE.LineSegments(gg, new THREE.LineBasicMaterial({ color: 0x33456b, transparent: true, opacity: 0.6 })));
      const wh = Math.min(m.wall_height || 2.6, 1.3), wallMat = new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.85 });
      const capMat = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.7 });
      for (const [x1, y1, x2, y2] of m.walls) {
        const L = Math.hypot(x2 - x1, y2 - y1), a = -Math.atan2(y2 - y1, x2 - x1);
        const w = new THREE.Mesh(new THREE.BoxGeometry(L + 0.14, wh, 0.14), wallMat); w.position.set((x1 + x2) / 2, wh / 2, (y1 + y2) / 2); w.rotation.y = a; w.castShadow = true; w.receiveShadow = true; mapGroup.add(w);
        const cap = new THREE.Mesh(new THREE.BoxGeometry(L + 0.16, 0.03, 0.16), capMat); cap.position.set((x1 + x2) / 2, wh + 0.015, (y1 + y2) / 2); cap.rotation.y = a; mapGroup.add(cap);
      }
      for (const p of m.places) {
        const disc = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.22, 0.04, 28), new THREE.MeshStandardMaterial({ color: 0x9fb0d0 })); disc.position.set(p.x, 0.02, p.y); mapGroup.add(disc);
        const pin = new THREE.Mesh(new THREE.CylinderGeometry(0.015, 0.015, 1.4, 8), new THREE.MeshBasicMaterial({ color: 0x9fb0d0 })); pin.position.set(p.x, 0.7, p.y); mapGroup.add(pin);
        const l = label(p.name); l.position.set(p.x, 1.6, p.y); l.userData.place = p.name; mapGroup.add(l);
      }
      const S = Math.max(m.width, m.height);
      sun.position.set(m.width * 0.25, S * 1.2, -m.height * 0.3); sun.target.position.set(m.width / 2, 0, m.height / 2);
      Object.assign(sun.shadow.camera, { left: -S, right: S, top: S, bottom: -S, near: 0.5, far: S * 4 }); sun.shadow.camera.updateProjectionMatrix();
      controls.target.set(m.width / 2, 0, m.height / 2);
      camera.position.set(m.width / 2, S * 0.75, m.height / 2 + S * 0.8); controls.update();
      lastPathKey = '';
    }
    function resize() { const r = box.getBoundingClientRect(); if (!r.width) return; renderer.setSize(r.width, r.height, false); camera.aspect = r.width / r.height; camera.updateProjectionMatrix(); }
    function updatePath() {
      const active = NS && ['starting', 'turning', 'driving', 'arrived'].includes(NS.status) && NS.path?.length > 1;
      const key = active ? NS.status + JSON.stringify(NS.path) + NS.index : '';
      if (key === lastPathKey) return; lastPathKey = key;
      if (pathLine) { scene.remove(pathLine); pathLine.geometry.dispose(); pathLine = null; }
      ring.visible = !!active;
      if (!active) return;
      const pts = NS.path.map(([x, y]) => new THREE.Vector3(x, 0.06, y));
      pathLine = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), lineMat); pathLine.computeLineDistances(); scene.add(pathLine);
      const [tx, ty] = NS.path[NS.path.length - 1]; ring.position.set(tx, 0.02, ty);
    }
    function updateTrail() {
      const t = NS?.trail || []; if (t.length === lastTrail) return; lastTrail = t.length;
      if (trailLine) { scene.remove(trailLine); trailLine.geometry.dispose(); trailLine = null; }
      if (t.length < 2) return;
      trailLine = new THREE.Line(new THREE.BufferGeometry().setFromPoints(t.map(([x, y]) => new THREE.Vector3(x, 0.03, y))), new THREE.LineBasicMaterial({ color: 0x8c9bb8, transparent: true, opacity: 0.5 }));
      scene.add(trailLine);
    }
    let running = false;
    function frame() {
      if (!running) return; requestAnimationFrame(frame);
      if (document.body.dataset.mode !== lastMode) { lastMode = document.body.dataset.mode; const a = css('--accent'); accentMat.color.set(a); eye.material.emissive.set(a); ring.material.color.set(a); lineMat.color.set(a); halo.material.color.set(a); beacon.material.color.set(a); }
      if (disp) {
        const old = robot.position.clone();
        robot.position.set(disp.x, 0, disp.y); robot.rotation.y = -disp.heading * Math.PI / 180;
        if ($('follow').checked) { const d = robot.position.clone().sub(old); camera.position.add(d); controls.target.lerp(robot.position, 0.08); }
      }
      updatePath(); updateTrail();
      ring.material.opacity = 0.5 + 0.5 * Math.sin(Date.now() / 250);
      controls.update(); renderer.render(scene, camera);
    }
    new ResizeObserver(resize).observe(box);
    rebuild(); resize();
    return { rebuild, resize, start() { if (!running) { running = true; resize(); frame(); } }, stop() { running = false; } };
  }

  // ───────── animation: smooth the robot between position updates ─────────
  function tick() {
    raf = visible ? requestAnimationFrame(tick) : null;
    if (NS?.pose && disp && !(drag?.kind === 'robot')) {
      const p = NS.pose, k = 0.18;
      disp.x += (p.x - disp.x) * k; disp.y += (p.y - disp.y) * k; disp.heading = (disp.heading + angDiff(disp.heading, p.heading) * k + 360) % 360;
    }
    if (view === '2d') draw();
  }
  new ResizeObserver(() => { layout(); draw(); }).observe(stage);
  window.addEventListener('resize', () => { layout(); draw(); });

  loadMap(); pollNav();
  return {
    show() {
      visible = true; layout(); setView(view);
      if (!pollTimer) pollTimer = setInterval(pollNav, 300);
      if (!raf) tick();
    },
    hide() { visible = false; clearInterval(pollTimer); pollTimer = null; if (three) three.stop(); },
  };
}
