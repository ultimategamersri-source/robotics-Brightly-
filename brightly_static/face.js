// Brightly's animated face (SVG, no libraries): the Brightly logo robot (white round head, dark visor,
// glowing eyes, headset with a microphone, orbit rings and sparkles), drawn so it can move.
// Used on the tablet ears page.   const face = createFace(element);  face.set({ state, mode });
// state: idle | listening | hearing | thinking | talking | off | offline     mode: standby | crisis
const GLOW = { standby: '#4aa8ff', crisis: '#ff4d6d', off: '#7d8aa3', offline: '#7d8aa3' };
const RING = { standby: ['#5ad1ff', '#4f7dff', '#a58bff'], crisis: ['#ff8a9e', '#f43f5e', '#c026d3'], off: ['#6b7890', '#56627a', '#6b7890'] };

const STAR = 'M0 -10 Q2 -2 10 0 Q2 2 0 10 Q-2 2 -10 0 Q-2 -2 0 -10Z';
const SVG = `
<svg viewBox="0 0 400 320" class="bface" role="img" aria-label="Brightly's face">
  <defs>
    <radialGradient id="bf-head" cx="0.38" cy="0.3" r="0.85"><stop offset="0" stop-color="#ffffff"/><stop offset="0.62" stop-color="#eef2ff"/><stop offset="1" stop-color="#b9c8f5"/></radialGradient>
    <linearGradient id="bf-visor" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0d1b4a"/><stop offset="1" stop-color="#050b24"/></linearGradient>
    <linearGradient id="bf-ring" x1="0" y1="0" x2="1" y2="0"><stop offset="0" class="bf-r0" stop-color="#5ad1ff"/><stop offset="0.55" class="bf-r1" stop-color="#4f7dff"/><stop offset="1" class="bf-r2" stop-color="#a58bff"/></linearGradient>
    <linearGradient id="bf-cup" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7fb4ff"/><stop offset="1" stop-color="#2f5fe0"/></linearGradient>
    <filter id="bf-glow" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="5" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
    <filter id="bf-soft" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="2"/></filter>
    <clipPath id="bf-front"><rect x="0" y="196" width="400" height="140"/></clipPath>
  </defs>
  <g class="bf-all">
    <!-- orbit rings (back half) -->
    <g class="bf-rings" fill="none" stroke-linecap="round">
      <ellipse cx="200" cy="190" rx="178" ry="70" transform="rotate(-14 200 190)" stroke="url(#bf-ring)" stroke-width="9" opacity="0.55"/>
      <ellipse class="bf-comet" cx="200" cy="190" rx="178" ry="70" transform="rotate(-14 200 190)" stroke="url(#bf-ring)" stroke-width="11" stroke-dasharray="190 1000"/>
      <ellipse class="bf-gold" cx="205" cy="200" rx="150" ry="52" transform="rotate(-14 205 200)" stroke="#ffc83d" stroke-width="5" opacity="0.8" stroke-dasharray="560 400"/>
    </g>
    <!-- sparkles -->
    <g class="bf-stars">
      <path class="bf-star" d="${STAR}" fill="#4aa8ff" transform="translate(62 92) scale(1.5)"/>
      <path class="bf-star" d="${STAR}" fill="#ffc83d" transform="translate(40 130) scale(1.1)"/>
      <path class="bf-star" d="${STAR}" fill="#ffc83d" transform="translate(338 84) scale(1.2)"/>
      <path class="bf-star" d="${STAR}" fill="#1f4fd8" transform="translate(352 178) scale(1.1)"/>
      <circle class="bf-star" cx="368" cy="226" r="7" fill="#6ea2ff"/>
    </g>
    <g class="bf-bot">
      <!-- body + hands -->
      <ellipse cx="200" cy="268" rx="62" ry="30" fill="url(#bf-head)" stroke="#16308f" stroke-width="5"/>
      <ellipse class="bf-handL" cx="140" cy="270" rx="34" ry="26" fill="url(#bf-head)" stroke="#16308f" stroke-width="5"/>
      <ellipse class="bf-handR" cx="262" cy="270" rx="34" ry="26" fill="url(#bf-head)" stroke="#16308f" stroke-width="5"/>
      <!-- headset band -->
      <path d="M96 150 Q110 42 214 40 Q306 44 318 140" fill="none" stroke="#16308f" stroke-width="9" stroke-linecap="round"/>
      <!-- head -->
      <ellipse cx="206" cy="150" rx="112" ry="104" fill="url(#bf-head)" stroke="#16308f" stroke-width="6"/>
      <ellipse cx="170" cy="86" rx="46" ry="18" fill="#fff" opacity="0.8" filter="url(#bf-soft)"/>
      <!-- visor -->
      <path class="bf-visor" d="M128 132 Q128 98 186 94 Q262 88 288 112 Q306 132 296 168 Q286 196 232 196 Q162 202 140 188 Q124 172 128 132Z" fill="url(#bf-visor)" stroke="#16308f" stroke-width="4"/>
      <path d="M150 112 Q196 100 252 104" fill="none" stroke="#fff" stroke-opacity="0.12" stroke-width="6" stroke-linecap="round"/>
      <!-- eyes -->
      <g class="bf-eyes" filter="url(#bf-glow)" stroke-linecap="round" fill="none">
        <g class="bf-eyeL"><path class="bf-arc" d="M-22 10 Q0 -26 22 10" stroke="#fff" stroke-width="10"/><ellipse class="bf-open" rx="13" ry="18" fill="#fff" stroke="none"/><path class="bf-flat" d="M-18 0 L18 0" stroke="#fff" stroke-width="8"/></g>
        <g class="bf-eyeR"><path class="bf-arc" d="M-22 10 Q0 -26 22 10" stroke="#fff" stroke-width="10"/><ellipse class="bf-open" rx="13" ry="18" fill="#fff" stroke="none"/><path class="bf-flat" d="M-18 0 L18 0" stroke="#fff" stroke-width="8"/></g>
      </g>
      <!-- mouth (only while talking) + thinking dots -->
      <g class="bf-mouth" filter="url(#bf-glow)"><rect class="bf-mrect" x="196" y="176" width="26" height="6" rx="3" fill="#fff"/></g>
      <g class="bf-dots" filter="url(#bf-glow)"><circle cx="232" cy="80" r="5" fill="#fff"/><circle cx="250" cy="66" r="6.5" fill="#fff"/><circle cx="272" cy="50" r="8" fill="#fff"/></g>
      <!-- ear cups -->
      <g class="bf-cupL"><ellipse cx="98" cy="160" rx="24" ry="42" fill="url(#bf-cup)" stroke="#16308f" stroke-width="5"/><ellipse cx="108" cy="160" rx="10" ry="38" fill="#ffc83d" stroke="#16308f" stroke-width="3"/></g>
      <g class="bf-cupR"><ellipse cx="316" cy="150" rx="26" ry="44" fill="url(#bf-cup)" stroke="#16308f" stroke-width="5"/><ellipse cx="304" cy="150" rx="10" ry="40" fill="#ffc83d" stroke="#16308f" stroke-width="3"/>
        <ellipse class="bf-cuplight" cx="322" cy="150" rx="11" ry="22" fill="#9fe3ff" opacity="0.7"/></g>
      <!-- microphone -->
      <path d="M314 186 Q300 222 252 226" fill="none" stroke="#16308f" stroke-width="7" stroke-linecap="round"/>
      <rect x="226" y="214" width="34" height="22" rx="11" fill="#2f5fe0" stroke="#16308f" stroke-width="4"/>
      <circle class="bf-mic" cx="236" cy="225" r="5" fill="#9fe3ff" filter="url(#bf-glow)"/>
      <g class="bf-waves" fill="none" stroke-linecap="round" stroke-width="4"><path d="M214 214 Q206 225 214 236"/><path d="M204 206 Q190 225 204 244"/></g>
    </g>
    <!-- orbit rings (front half, over the robot) -->
    <g clip-path="url(#bf-front)" fill="none" stroke-linecap="round">
      <ellipse cx="200" cy="190" rx="178" ry="70" transform="rotate(-14 200 190)" stroke="url(#bf-ring)" stroke-width="9"/>
      <ellipse class="bf-comet" cx="200" cy="190" rx="178" ry="70" transform="rotate(-14 200 190)" stroke="#fff" stroke-opacity="0.7" stroke-width="4" stroke-dasharray="120 1060"/>
      <ellipse class="bf-gold" cx="205" cy="200" rx="150" ry="52" transform="rotate(-14 205 200)" stroke="#ffc83d" stroke-width="5" stroke-dasharray="560 400"/>
    </g>
    <text class="bf-z" x="300" y="70" font-size="30" font-weight="700" font-family="system-ui,sans-serif">z</text>
  </g>
</svg>`;

export function createFace(el) {
  el.innerHTML = SVG;
  const $ = (s) => el.querySelector(s), $$ = (s) => [...el.querySelectorAll(s)];
  const svg = $('svg');
  const eyes = [$('.bf-eyeL'), $('.bf-eyeR')], EYE = [[180, 146], [248, 142]];
  const comets = $$('.bf-comet'), golds = $$('.bf-gold'), stars = $$('.bf-star');
  const starBase = stars.map((s) => s.getAttribute('transform') || '');
  const mouth = $('.bf-mouth'), mrect = $('.bf-mrect'), dots = $$('.bf-dots circle'), waves = $$('.bf-waves path');
  let state = 'idle', mode = 'standby', running = true;
  const look = { x: 0, y: 0 }, target = { x: 0, y: 0 };
  let nextLook = 0, nextBlink = performance.now() + 2500, blinkStart = -1, talk = 0, spin = 0, last = performance.now();

  const asleep = () => state === 'off' || state === 'offline';
  function paint() {
    const key = asleep() ? 'off' : mode === 'crisis' ? 'crisis' : 'standby';
    const g = GLOW[key], r = RING[key];
    ['.bf-r0', '.bf-r1', '.bf-r2'].forEach((c, i) => $(c).setAttribute('stop-color', r[i]));
    $$('.bf-eyes path, .bf-eyes ellipse').forEach((e) => (e.tagName === 'path' ? e.setAttribute('stroke', asleep() ? '#9aa7c0' : '#fff') : e.setAttribute('fill', asleep() ? '#9aa7c0' : '#fff')));
    $('.bf-eyes').style.color = g;
    // the glow colour of the eyes = the blur of a coloured copy: tint with a drop shadow
    $('.bf-eyes').style.filter = asleep() ? 'none' : `drop-shadow(0 0 6px ${g}) drop-shadow(0 0 14px ${g})`;
    $('.bf-mic').setAttribute('fill', asleep() ? '#56627a' : mode === 'crisis' ? '#ffb3c0' : '#9fe3ff');
    $('.bf-cuplight').setAttribute('fill', asleep() ? '#56627a' : mode === 'crisis' ? '#ffb3c0' : '#9fe3ff');
    waves.forEach((w) => w.setAttribute('stroke', g));
    svg.style.filter = asleep() ? 'grayscale(0.75)' : 'none';
    svg.style.opacity = asleep() ? 0.7 : 1;
  }
  function show(eye, which) { for (const c of ['.bf-arc', '.bf-open', '.bf-flat']) eye.querySelector(c).style.display = c === which ? '' : 'none'; }

  function frame(now) {
    if (!running) return;
    requestAnimationFrame(frame);
    const dt = Math.min(0.1, (now - last) / 1000); last = now;
    const off = asleep(), crisis = mode === 'crisis' && !off;
    // eyes: happy arcs (idle / talking, like the logo), open ovals (listening / hearing / thinking / crisis), flat (off)
    const which = off ? '.bf-flat' : (state === 'idle' || state === 'talking') && !crisis ? '.bf-arc' : '.bf-open';
    eyes.forEach((e) => show(e, which));
    if (state === 'thinking') { target.x = 0.7; target.y = -0.8; }
    else if (state === 'listening' || state === 'hearing' || state === 'talking') { target.x = 0; target.y = 0; }
    else if (now > nextLook) { target.x = (Math.random() * 2 - 1) * 0.8; target.y = (Math.random() * 2 - 1) * 0.4; nextLook = now + 1800 + Math.random() * 3000; }
    look.x += (target.x - look.x) * 0.07; look.y += (target.y - look.y) * 0.07;
    let sy = 1;
    if (off) sy = 1;
    else {
      if (blinkStart < 0 && now > nextBlink) blinkStart = now;
      if (blinkStart >= 0) {
        const k = (now - blinkStart) / 170;
        sy = k < 1 ? Math.max(which === '.bf-arc' ? 0.45 : 0.1, Math.abs(1 - 2 * k)) : 1;
        if (k >= 1) { blinkStart = -1; nextBlink = now + 2400 + Math.random() * 3600; }
      }
    }
    const wide = state === 'hearing' ? 1.15 : 1;
    const bounce = state === 'talking' ? 1 + 0.06 * Math.sin(now / 110) : 1;
    eyes.forEach((e, i) => {
      const [cx, cy] = EYE[i];
      const tilt = crisis ? (i ? -10 : 10) : 0;          // a little determined in crisis
      e.setAttribute('transform', `translate(${(cx + look.x * 12).toFixed(1)} ${(cy + look.y * 10).toFixed(1)}) rotate(${tilt}) scale(${wide} ${(sy * wide * bounce).toFixed(3)})`);
    });
    // mouth while talking
    talk += ((state === 'talking' ? 1 : 0) - talk) * 0.2;
    mouth.style.display = talk > 0.03 ? '' : 'none';
    const mh = 4 + talk * (4 + 12 * Math.abs(Math.sin(now / 90) * Math.cos(now / 150)));
    mrect.setAttribute('height', mh.toFixed(1)); mrect.setAttribute('y', (180 - mh / 2).toFixed(1));
    mrect.setAttribute('width', (20 + 10 * talk).toFixed(1)); mrect.setAttribute('x', (204 - (20 + 10 * talk) / 2).toFixed(1));
    // thinking dots
    $('.bf-dots').style.display = state === 'thinking' ? '' : 'none';
    dots.forEach((d, i) => d.setAttribute('opacity', (0.25 + 0.75 * Math.max(0, Math.sin(now / 220 - i * 0.9))).toFixed(2)));
    // microphone + sound waves when it hears someone
    const hear = state === 'hearing', lis = state === 'listening';
    $('.bf-mic').setAttribute('opacity', off ? 0.4 : hear ? 0.6 + 0.4 * Math.sin(now / 70) : lis ? 0.7 + 0.3 * Math.sin(now / 500) : 0.85);
    $('.bf-waves').style.display = hear || state === 'talking' ? '' : 'none';
    waves.forEach((w, i) => w.setAttribute('opacity', Math.max(0, Math.sin(now / 160 - i * 1.2)).toFixed(2)));
    $('.bf-cuplight').setAttribute('opacity', off ? 0.3 : (lis || hear) ? 0.55 + 0.45 * Math.sin(now / (hear ? 90 : 450)) : 0.6);
    // orbit: a bright streak travels round the ring (faster while thinking / in crisis)
    const speed = off ? 0 : state === 'thinking' ? 520 : crisis ? 380 : state === 'talking' ? 260 : 140;
    spin = (spin + speed * dt) % 1180;
    comets.forEach((c) => c.setAttribute('stroke-dashoffset', (-spin).toFixed(1)));
    golds.forEach((g) => g.setAttribute('stroke-dashoffset', (spin * 0.6).toFixed(1)));
    // sparkles twinkle
    stars.forEach((s, i) => {
      const k = off ? 0.15 : 0.35 + 0.65 * Math.max(0, Math.sin(now / (500 + i * 140) + i * 1.7));
      s.setAttribute('opacity', k.toFixed(2));
      if (s.tagName === 'path') s.setAttribute('transform', `${starBase[i]} scale(${(0.75 + 0.35 * k).toFixed(2)})`);
    });
    // sleeping "z"
    const z = $('.bf-z');
    z.style.display = off ? '' : 'none';
    if (off) { const t = (now / 1800) % 1; z.setAttribute('y', (78 - 30 * t).toFixed(1)); z.setAttribute('opacity', (1 - t).toFixed(2)); z.setAttribute('fill', '#9aa7c0'); }
    // hands wave a little when it talks, gentle float the rest of the time
    const wave = state === 'talking' ? 4 * Math.sin(now / 140) : 0;
    $('.bf-handL').setAttribute('transform', `translate(0 ${(-wave).toFixed(1)})`);
    $('.bf-handR').setAttribute('transform', `translate(0 ${wave.toFixed(1)})`);
    const fl = off ? 0 : 4 * Math.sin(now / 900);
    const tiltHead = state === 'thinking' ? -4 : state === 'hearing' ? 3 : 0;
    $('.bf-bot').setAttribute('transform', `translate(0 ${fl.toFixed(2)}) rotate(${tiltHead} 206 170)`);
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
