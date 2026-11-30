// Brightly's animated face (SVG, no libraries). Used on the home screen and the tablet page.
//   const face = createFace(element);  face.set({ state, mode });
// state: idle | listening | hearing | thinking | talking | off | offline     mode: standby | crisis
const COLORS = { standby: '#22d3c5', crisis: '#f43f5e', off: '#5d6c8a', offline: '#5d6c8a' };

const SVG = `
<svg viewBox="0 0 400 320" class="bface" role="img" aria-label="Brightly's face">
  <defs>
    <linearGradient id="bf-screen" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#14213d"/><stop offset="1" stop-color="#070d1a"/></linearGradient>
    <radialGradient id="bf-eye" cx="0.5" cy="0.4" r="0.7"><stop offset="0" stop-color="#ffffff"/><stop offset="0.55" class="bf-eyecol" stop-color="#bff7f2"/><stop offset="1" class="bf-eyeedge" stop-color="#22d3c5"/></radialGradient>
    <filter id="bf-glow" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="6" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
  </defs>
  <g class="bf-all">
    <line x1="200" y1="44" x2="200" y2="14" stroke="#3b4a6b" stroke-width="6" stroke-linecap="round"/>
    <circle class="bf-ant" cx="200" cy="12" r="9" filter="url(#bf-glow)"/>
    <rect x="4" y="128" width="22" height="70" rx="10" class="bf-ear"/>
    <rect x="374" y="128" width="22" height="70" rx="10" class="bf-ear"/>
    <rect class="bf-head" x="22" y="42" width="356" height="262" rx="70" fill="url(#bf-screen)" stroke-width="7" filter="url(#bf-glow)"/>
    <rect x="44" y="64" width="312" height="218" rx="54" fill="none" stroke="rgba(255,255,255,0.05)" stroke-width="2"/>
    <path class="bf-brow bf-browL" d="M108 102 Q138 92 168 102" fill="none" stroke-width="7" stroke-linecap="round"/>
    <path class="bf-brow bf-browR" d="M232 102 Q262 92 292 102" fill="none" stroke-width="7" stroke-linecap="round"/>
    <g class="bf-eyeL"><rect x="103" y="112" width="70" height="86" rx="32" fill="url(#bf-eye)" filter="url(#bf-glow)"/>
      <g class="bf-pupil"><circle cx="138" cy="158" r="19" fill="#06121f"/><circle cx="145" cy="150" r="6" fill="#fff"/></g></g>
    <g class="bf-eyeR"><rect x="227" y="112" width="70" height="86" rx="32" fill="url(#bf-eye)" filter="url(#bf-glow)"/>
      <g class="bf-pupil"><circle cx="262" cy="158" r="19" fill="#06121f"/><circle cx="269" cy="150" r="6" fill="#fff"/></g></g>
    <circle class="bf-cheek" cx="92" cy="222" r="17"/><circle class="bf-cheek" cx="308" cy="222" r="17"/>
    <path class="bf-smile" d="M160 238 Q200 268 240 238" fill="none" stroke-width="9" stroke-linecap="round"/>
    <g class="bf-bars"></g>
    <circle class="bf-o" cx="200" cy="246" r="10" fill="none" stroke-width="7"/>
    <g class="bf-dots"><circle cx="178" cy="248" r="7"/><circle cx="200" cy="248" r="7"/><circle cx="222" cy="248" r="7"/></g>
  </g>
</svg>`;

export function createFace(el) {
  el.innerHTML = SVG;
  const $ = (s) => el.querySelector(s), $$ = (s) => [...el.querySelectorAll(s)];
  const svg = $('svg'), eyes = [$('.bf-eyeL'), $('.bf-eyeR')], pupils = $$('.bf-pupil');
  const brows = [$('.bf-browL'), $('.bf-browR')], smile = $('.bf-smile'), o = $('.bf-o'), dots = $$('.bf-dots circle');
  const barsG = $('.bf-bars'), NB = 7, bars = [];
  for (let i = 0; i < NB; i++) {
    const r = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
    r.setAttribute('width', 14); r.setAttribute('rx', 7); r.setAttribute('x', 200 - (NB * 22) / 2 + i * 22 + 4);
    barsG.appendChild(r); bars.push(r);
  }
  let state = 'idle', mode = 'standby', running = true;
  const look = { x: 0, y: 0 }, target = { x: 0, y: 0 };
  let nextLook = 0, nextBlink = performance.now() + 2000, blinkStart = -1, talkLevel = 0;

  function paint() {
    const c = COLORS[state === 'off' ? 'off' : state === 'offline' ? 'offline' : mode] || COLORS.standby;
    svg.style.setProperty('--bf', c);
    $('.bf-head').setAttribute('stroke', c);
    $('.bf-ant').setAttribute('fill', c);
    $$('.bf-ear').forEach((e) => e.setAttribute('fill', c));
    $$('.bf-brow').forEach((e) => e.setAttribute('stroke', c));
    smile.setAttribute('stroke', c); o.setAttribute('stroke', c);
    dots.forEach((d) => d.setAttribute('fill', c)); bars.forEach((b) => b.setAttribute('fill', c));
    $$('.bf-cheek').forEach((e) => { e.setAttribute('fill', c); e.setAttribute('opacity', state === 'off' || state === 'offline' ? 0 : 0.18); });
    el.querySelector('.bf-eyeedge').setAttribute('stop-color', c);
    el.querySelector('.bf-eyecol').setAttribute('stop-color', state === 'off' || state === 'offline' ? '#9aa7c0' : mix(c));
    svg.style.opacity = state === 'off' || state === 'offline' ? 0.6 : 1;
  }
  function mix(hex) {          // light tint of the colour for the eye middle
    const n = parseInt(hex.slice(1), 16), r = n >> 16, g = (n >> 8) & 255, b = n & 255;
    const m = (v) => Math.round(v + (255 - v) * 0.7);
    return `rgb(${m(r)},${m(g)},${m(b)})`;
  }
  function eyeTransform(i, sy, sx = 1) {
    const cx = i ? 262 : 138, cy = 155;
    eyes[i].setAttribute('transform', `translate(${cx} ${cy}) scale(${sx} ${sy}) translate(${-cx} ${-cy})`);
  }

  function frame(now) {
    if (!running) return;
    requestAnimationFrame(frame);
    const asleep = state === 'off' || state === 'offline';
    // where the eyes look
    if (state === 'thinking') { target.x = 0.65; target.y = -0.75; }
    else if (state === 'listening' || state === 'hearing') { target.x = 0; target.y = -0.15; }
    else if (now > nextLook) { target.x = (Math.random() * 2 - 1) * 0.8; target.y = (Math.random() * 2 - 1) * 0.5; nextLook = now + 1500 + Math.random() * 3000; }
    look.x += (target.x - look.x) * 0.08; look.y += (target.y - look.y) * 0.08;
    pupils.forEach((p) => p.setAttribute('transform', `translate(${look.x * 13} ${look.y * 14})`));
    // blinking
    let sy = 1;
    if (asleep) sy = 0.09;
    else {
      if (blinkStart < 0 && now > nextBlink) blinkStart = now;
      if (blinkStart >= 0) {
        const k = (now - blinkStart) / 160;
        sy = k < 1 ? Math.max(0.08, Math.abs(1 - 2 * k)) : 1;
        if (k >= 1) { blinkStart = -1; nextBlink = now + 2200 + Math.random() * 3800; }
      }
    }
    const wide = state === 'hearing' ? 1.08 : 1;
    eyeTransform(0, sy * wide, wide); eyeTransform(1, sy * wide, wide);
    // eyebrows: worried in crisis, one raised when thinking
    const crisis = mode === 'crisis' && !asleep;
    brows[0].setAttribute('d', crisis ? 'M108 96 Q138 92 168 108' : state === 'thinking' ? 'M108 98 Q138 84 168 96' : 'M108 102 Q138 92 168 102');
    brows[1].setAttribute('d', crisis ? 'M232 108 Q262 92 292 96' : 'M232 102 Q262 92 292 102');
    // mouth
    const talking = state === 'talking';
    talkLevel += ((talking ? 1 : 0) - talkLevel) * 0.2;
    smile.style.display = state === 'idle' || asleep ? '' : 'none';
    smile.setAttribute('d', asleep ? 'M168 248 Q200 250 232 248' : crisis ? 'M165 250 Q200 236 235 250' : 'M160 238 Q200 268 240 238');
    barsG.style.display = talkLevel > 0.02 ? '' : 'none';
    bars.forEach((b, i) => {
      const h = 10 + talkLevel * (16 + 34 * Math.abs(Math.sin(now / 95 + i * 1.3) * Math.cos(now / 170 + i * 0.7)));
      b.setAttribute('height', h.toFixed(1)); b.setAttribute('y', (248 - h / 2).toFixed(1));
    });
    o.style.display = state === 'listening' || state === 'hearing' ? '' : 'none';
    o.setAttribute('r', (state === 'hearing' ? 12 + 4 * Math.sin(now / 90) : 9 + 1.5 * Math.sin(now / 400)).toFixed(1));
    $('.bf-dots').style.display = state === 'thinking' ? '' : 'none';
    dots.forEach((d, i) => d.setAttribute('cy', (248 - 8 * Math.max(0, Math.sin(now / 160 - i * 0.9))).toFixed(1)));
    // antenna light + gentle breathing
    $('.bf-ant').setAttribute('opacity', asleep ? 0.3 : state === 'hearing' || state === 'talking' ? 0.6 + 0.4 * Math.sin(now / 80) : 0.65 + 0.35 * Math.sin(now / 700));
    $('.bf-all').setAttribute('transform', `translate(200 170) scale(${1 + 0.008 * Math.sin(now / 900)}) translate(-200 -170)`);
  }
  paint(); requestAnimationFrame(frame);
  return {
    set(s = {}) {
      const changed = (s.state && s.state !== state) || (s.mode && s.mode !== mode);
      if (s.state) state = s.state;
      if (s.mode) mode = s.mode;
      if (changed) { paint(); if (state === 'talking' || state === 'hearing') nextBlink = performance.now() + 900; }
    },
    get state() { return state; },
    destroy() { running = false; el.innerHTML = ''; },
  };
}

export const FACE_WORDS = {
  idle: 'Ready to help', listening: 'Listening…', hearing: 'Hearing you…', thinking: 'Thinking…',
  talking: 'Talking…', off: 'Switched off', offline: "Can't reach the robot",
};
