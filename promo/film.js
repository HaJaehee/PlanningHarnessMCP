// The film: one line, one shot. The dot is the model, the arrow is the person, and the
// camera follows the line from the dark (nothing stops the model) through the gate into
// the light. Everything is placed in world pixels; the line is y = 0.
//
// Time is in seconds. Cuts sit on a 120 bpm grid (0.5 s a beat, 2 s a bar) so that music
// can be laid under it later; cues below lists where a sound effect would go.
const tl = gsap.timeline({ paused: true, defaults: { ease: 'power3.out', duration: 0.6 } });
const world = document.getElementById('world');
const DURATION = 78;
const cues = [];
const cue = (t, sound, what) => cues.push({ t, sound, what });

const NS = 'http://www.w3.org/2000/svg';
const NIGHT_INK = '#e8eaed', INK = '#16181d', AMBER = '#d9a441', GREEN = '#1a7f37',
  GREEN_LIT = '#5dbb77', RED = '#b42318', RED_LIT = '#f97066', DAY = '#f6f7f9';

// Where things stand on the line.
const SIGN = 7500, GATE = 9600, ST = [11900, 13900, 15900, 18300], HOLD = 17650,
  GATE2 = 19500, LOOP = 22100, R = 300, ZERO_Y = -R, END = 25600;

// ---- making things ----------------------------------------------------------
function el(cls, x, y, html = '', style = '', parent = world, tag = 'div') {
  const node = document.createElement(tag);
  node.className = cls;
  node.style.cssText = `left:${x}px;top:${y}px;${style}`;
  node.innerHTML = html;
  parent.appendChild(node);
  return node;
}
function svg(z) {
  const node = document.createElementNS(NS, 'svg');
  node.style.zIndex = z;
  world.appendChild(node);
  return node;
}
function shape(parent, name, attrs) {
  const node = document.createElementNS(NS, name);
  for (const k in attrs) node.setAttribute(k, attrs[k]);
  parent.appendChild(node);
  return node;
}
// Type. `|` breaks the line; every word gets its own mask so it can rise into place.
function type(text, x, y, size, { cls = '', weight = 800, z = 4, style = '' } = {}) {
  const html = text.split('|').map((line) => `<span class="l">${
    line.split(' ').map((w) => `<span class="w"><i>${w}</i></span>`).join(' ')}</span>`).join('');
  return el(`t ${cls}`, x, y, html, `font-size:${size}px;font-weight:${weight};z-index:${z};${style}`);
}
const words = (node) => node.querySelectorAll('.w>i');
function show(node, t, { gap = 0.07, dur = 0.55 } = {}) {
  tl.fromTo(words(node), { yPercent: 118 }, { yPercent: 0, duration: dur, stagger: gap, ease: 'power4.out' }, t);
}
function hide(node, t, { gap = 0.03, dur = 0.35 } = {}) {
  tl.to(words(node), { yPercent: -118, duration: dur, stagger: gap, ease: 'power3.in' }, t);
}
// Present only between two times. Everything outside the frame costs time to paint.
function during(node, from, to) {
  tl.set(node, { autoAlpha: 0 }, 0).set(node, { autoAlpha: 1 }, from);
  if (to != null) tl.set(node, { autoAlpha: 0 }, to);
}
function pop(node, t, { from = 0.7, dur = 0.45, origin = '50% 100%' } = {}) {
  tl.fromTo(node, { autoAlpha: 0, scale: from, transformOrigin: origin },
    { autoAlpha: 1, scale: 1, duration: dur, ease: 'back.out(2.2)' }, t);
}
function buzz(node, t, amp = 16) {
  tl.to(node, { keyframes: { x: [0, -amp, amp * 0.8, -amp * 0.55, amp * 0.3, 0] }, duration: 0.42, ease: 'none' }, t);
}

// ---- state that is drawn by hand each frame ---------------------------------
const cam = { x: 0, y: -90, s: 1, follow: 0, off: 0, shake: 0 };
const dot = { x: 0, y: 0, lap: 0, way: 0, r: 17, press: 0, hue: 0, on: 1 };
const gate = { y: -1500, hue: 0 }, gate2 = { y: -1500, hue: 0 }, hold = { y: -1500, hue: 0 };
const ring = { rx: R, ry: R, w: 6, open: 0, blade: 0, hue: 0, cy: ZERO_Y, gone: 0 };
const hand = { x: 0, y: 0, s: 1, on: 0 };

const to = (obj, t, dur, vars, ease = 'power3.inOut') => tl.to(obj, { ...vars, duration: dur, ease }, t);

// ---- ground: the day, the line, its ticks ------------------------------------
el('day', GATE, -4000, '', 'width:22000px;height:8000px;z-index:0');
const low = svg(1);
const line = (x1, x2, stroke, w, o = 1) => shape(low, 'line', { x1, x2, y1: 0, y2: 0, stroke, 'stroke-width': w, opacity: o });
for (let x = -2000; x < END; x += 100) {
  if (Math.abs(x - LOOP) < 460) continue;           // the loop's own text sits there
  shape(low, 'line', { x1: x, x2: x, y1: 12, y2: x % 500 ? 22 : 34,
    stroke: x < GATE ? NIGHT_INK : INK, 'stroke-width': 2, opacity: 0.22 });
}
line(-4000, GATE, NIGHT_INK, 3, 0.28);
line(GATE, END, INK, 3, 0.22);
const wakeNight = line(0, 0, NIGHT_INK, 6);
const wakeDay = line(GATE, GATE, INK, 6);

// ---- the two characters, and the gates ---------------------------------------
const high = svg(20);
const gateBar = (x) => shape(high, 'rect', { x: x - 15, y: -900, width: 30, height: 1800, fill: AMBER });
const bar = gateBar(GATE), bar2 = gateBar(GATE2);
const barHold = shape(high, 'rect', { x: HOLD - 11, y: -46, width: 22, height: 92, fill: AMBER });
const loopArc = shape(high, 'ellipse', { cx: LOOP, cy: ZERO_Y, rx: R, ry: R, fill: 'none',
  stroke: INK, 'stroke-width': 6, pathLength: 360 });
const track = shape(low, 'circle', { cx: LOOP, cy: ZERO_Y, r: R, fill: 'none', stroke: INK, 'stroke-width': 3, opacity: 0 });
const blade = shape(high, 'line', { stroke: AMBER, 'stroke-width': 14, 'stroke-linecap': 'round' });
const tail = shape(high, 'line', { 'stroke-linecap': 'round', opacity: 0.4 });
const body = shape(high, 'ellipse', { fill: NIGHT_INK });
const halo = shape(high, 'circle', { fill: 'none', 'stroke-width': 3 });
const arrow = shape(svg(40), 'g', {});
shape(arrow, 'path', { d: 'M0 0 L0 58 L14 45 L24 68 L36 63 L26 40 L45 40 Z', fill: INK,
  stroke: '#fff', 'stroke-width': 4, 'stroke-linejoin': 'round' });
const handTag = el('human', 0, 0, '사람', 'z-index:40');

// The approval page's own cards, drawn with the approval page's own stylesheet.
const [cards, pageCss] = await Promise.all([
  fetch('cards.json').then((r) => r.json()),
  fetch('../planning/web/page.css').then((r) => r.text()),
]);
const cardCss = pageCss.replaceAll(':root', ':host').replace('@media(prefers-color-scheme:dark)', '@media not all')
  + `:host{font-family:"Wanted Sans",sans-serif;color:var(--ink);letter-spacing:-.01em}
     .card{box-shadow:0 18px 50px rgba(22,24,29,.14),0 2px 6px rgba(22,24,29,.1);max-width:none}
     textarea{resize:none}`;
function card(html, parent) {
  const host = el('cardhost', 0, 0, '', '', parent);
  const root = host.attachShadow({ mode: 'open' });
  root.innerHTML = `<style>${cardCss}</style><div class="card">${html}</div>`;
  return { host, root, x: 0, y: 0, s: 1, base: 0,
    find: (sel) => root.querySelector(sel),
    // The middle of something on the card, in the card's own unscaled pixels.
    spot(sel, fx = 0.5, fy = 0.5) {
      const a = host.getBoundingClientRect(), b = (typeof sel === 'string' ? root.querySelector(sel) : sel).getBoundingClientRect();
      return [b.left - a.left + b.width * fx, b.top - a.top + b.height * fy];
    } };
}
// A window onto a card just right of a gate; the card moves inside it like a second camera.
const PANE_W = 1262, PANE_TOP = -630;
const pane = (x) => el('pane', x + 16, PANE_TOP, '', `width:${PANE_W}px;height:1080px;z-index:8`);
const paneA = pane(GATE), paneB = pane(GATE2);
const plan = card(cards.plan, paneA), planB = card(cards.planB, paneA), done = card(cards.done, paneB);
const paneC = el('at', 0, 0, '', 'z-index:8');
const halt = card(cards.halt, paneC);

await Promise.all(['800 40px "Wanted Sans"', '400 16px "Wanted Sans"', '500 30px "Plex Mono"', '600 30px "Plex Mono"']
  .map((f) => document.fonts.load(f, '가A')));
await document.fonts.ready;

const sizes = new Map([plan, planB, done, halt].map((c) => [c, c.host.getBoundingClientRect().height]));
// Put the point (px,py) of the card at (x,y) of its window, at scale s.
const frame = (c, [px, py], s, x = PANE_W / 2, y = 540) => ({ s, x: x - px * s, y: y - py * s });
const whole = (c, s) => frame(c, [360, sizes.get(c) / 2], s);
// Where that point of the card is in the world, to send the hand to.
const inWorld = (gx, f, [px, py]) => ({ x: gx + 16 + f.x + px * f.s, y: PANE_TOP + f.y + py * f.s });

const clickAt = (t, p, dur = 0.7) => {          // the hand arrives, then presses at t
  to(hand, t - dur - 0.12, dur, { x: p.x, y: p.y });
  to(hand, t - 0.07, 0.08, { s: 0.84 }, 'power2.in');
  to(hand, t + 0.02, 0.25, { s: 1 }, 'back.out(3)');
  cue(t, 'click', '사람이 누름');
};

// =============================================================================
// 0-10  Nothing stops it
// =============================================================================
const ask = type('3분기 매출 보고서 요약해서|팀장에게 메일로 보내줘', -720, -372, 104);
const chars = [];
words(ask).forEach((w) => {
  w.innerHTML = [...w.textContent].map((c) => `<b style="font-weight:inherit">${c}</b>`).join('');
  chars.push(...w.children);
});
tl.set(chars, { opacity: 0 }, 0);
chars.forEach((c, i) => tl.set(c, { opacity: 1 }, 0.2 + (i * 1.2) / chars.length));
cue(0.2, 'typing', '요청 입력');
const caret = el('at', 0, 0, '', `width:12px;height:104px;background:${AMBER};z-index:4`);
chars.concat(null).forEach((c, i) => {
  const b = (chars[i - 1] || chars[0]).getBoundingClientRect(), o = world.getBoundingClientRect();
  tl.set(caret, { left: (i ? b.right : b.left) - o.left + 10, top: b.top - o.top + 8 }, i ? 0.2 + ((i - 1) * 1.2) / chars.length : 0);
});
during(caret, 0, 1.95);
during(ask, 0, 3.2);
const who = el('tag', 0, 48, '모델', 'z-index:21');
during(who, 0, 2.05);

const RUN = [1300, 2100, 2900, 3700];
to(dot, 2.0, 0.5, { x: RUN[0] }, 'power2.in');
to(dot, 2.5, 1.5, { x: RUN[3] }, 'none');
to(dot, 4.0, 0.6, { x: 4300 }, 'power2.out');
to(cam, 1.95, 0.5, { follow: 1, off: 120 }, 'power2.inOut');
cue(2.0, 'whoosh', '모델 출발');
const claims = ['보고서 확인', '매출 집계', '요약 작성', '메일 발송'].map((name, i) => {
  const at = 2.5 + i * 0.5;
  const mark = shape(low, 'circle', { cx: RUN[i], cy: 0, r: 13, fill: '#15171c', stroke: NIGHT_INK, 'stroke-width': 6 });
  tl.set(mark, { attr: { fill: NIGHT_INK } }, at);
  const label = el('t c', RUN[i], -218, `<span class="l">${name}</span>`, 'font-size:104px;z-index:4');
  const state = el('t c', RUN[i], 46, '완료', 'font-size:92px;z-index:4;font-weight:600');
  const truth = el('t c', RUN[i], 46, '근거 없음', `font-size:92px;z-index:4;font-weight:800;color:${RED_LIT}`);
  tl.fromTo([label, state], { autoAlpha: 0, y: 40 }, { autoAlpha: 1, y: 0, duration: 0.22, stagger: 0.04 }, at - 0.12);
  cue(at, 'tick', `${name} 완료`);
  tl.set(truth, { autoAlpha: 0 }, 0);
  const turn = 7 + i * 0.25;
  tl.set(state, { autoAlpha: 0 }, turn).set(truth, { autoAlpha: 1 }, turn).set(mark, { attr: { fill: '#15171c', stroke: RED_LIT } }, turn);
  buzz(truth, turn, 18);
  tl.set([label, truth, mark], { autoAlpha: 0 }, 11);
  cue(turn, 'error-soft', `${name}: 근거 없음`);
  return label;
});
const all = type('모두 완료했습니다.', 4980, -250, 170, { cls: 'c' });
show(all, 4.0, { gap: 0.12 });
to(dot, 4.6, 0.8, { x: 5740 }, 'power2.inOut');
to(cam, 4.0, 0.55, { x: 4980, follow: 0, y: -110 }, 'power3.out');
to(cam, 6.0, 1.0, { x: 3330, y: -170, s: 0.375 });
cue(6.0, 'whoosh-back', '뒤로 물러남');
const nobody = type('확인한 사람은 아무도 없습니다.', 3330, -1190, 300, { cls: 'c' });
show(nobody, 8.0);
cue(8.0, 'low-hit', '확인한 사람은 아무도 없습니다');
during(nobody, 7.9, 11);
during(all, 3.9, 11);

// =============================================================================
// 10-21  Asking does not work, so it does not ask
// =============================================================================
to(cam, 10.0, 1.1, { x: SIGN - 250, y: -130, s: 1 });
const told = type('멈추라고 지시해도', SIGN - 780, -370, 150);
show(told, 10.9);
during(told, 10.8, 13.9);
const sign = 'STOP_AND_WAIT_FOR_USER';
const step = 57, signX = SIGN - (sign.length * step) / 2;
const plate = el('', signX - 30, -62, '', `width:${sign.length * step + 60}px;height:124px;background:#15171c;z-index:2;transform-origin:100% 50%`);
const letters = [...sign].map((c, i) => el('mono', signX + i * step, -58, c,
  'font-size:94px;line-height:112px;z-index:3;font-weight:600;color:' + AMBER));
letters.forEach((n, i) => tl.fromTo(n, { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.05 }, 11.0 + i * 0.02));
cue(11.0, 'type-fast', 'STOP_AND_WAIT_FOR_USER');
// Straight through it: every letter is thrown as the dot reaches it.
const T0 = 12.0, T1 = 12.6, from = signX - 90, into = signX + sign.length * step + 60;
to(dot, 10.2, 1.1, { x: from - 260 });
to(dot, 11.6, 0.4, { x: from }, 'power2.in');
tl.to(plate, { scaleX: 0, duration: T1 - T0, ease: 'none' }, T0);
to(dot, T0, T1 - T0, { x: into }, 'none');
cue(12.0, 'scatter', '글자를 뚫고 지나감');
const rnd = gsap.utils.pipe((i) => Math.sin(i * 127.1 + 11.7) * 43758.5453, (v) => v - Math.floor(v));
letters.forEach((n, i) => {
  const at = T0 + ((signX + i * step + 25 - from) / (into - from)) * (T1 - T0);
  const up = i % 2 ? -1 : 1, d = 1.5;
  tl.to(n, { x: 240 + rnd(i) * 420, rotation: (rnd(i + 9) - 0.5) * 900, duration: d, ease: 'power2.out' }, at)
    .to(n, { y: up * (150 + rnd(i + 30) * 330), duration: d, ease: 'power3.out' }, at)
    .to(n, { autoAlpha: 0, duration: 0.5, ease: 'none' }, at + 0.7);
});
const passes = type('모델은 지나갑니다.', SIGN - 780, 170, 150);
show(passes, 12.15);
during(passes, 12.1, 13.9);

to(dot, T1, 1.4, { x: GATE - 33 }, 'none');
const askNot = type('부탁하지 않습니다.', GATE - 1230, -520, 128);
show(askNot, 13.45, { dur: 0.4 });
during(askNot, 13.3, 16.6);
to(cam, 13.2, 0.75, { x: GATE - 400, y: -130 }, 'power3.inOut');
// The slam. Beat 28.
tl.to(gate, { y: 0, duration: 0.16, ease: 'power4.in' }, 13.84);
tl.to(gate, { keyframes: { y: [0, -26, 0, -7, 0] }, duration: 0.4, ease: 'sine.inOut' }, 14.0);
tl.fromTo(cam, { shake: 1 }, { shake: 0, duration: 0.7, ease: 'power2.out', immediateRender: false }, 14.0);
tl.fromTo(dot, { press: 1 }, { press: 0, duration: 0.9, ease: 'elastic.out(1.1,0.32)', immediateRender: false }, 14.0);
to(dot, 14.0, 0.22, { x: GATE - 120 }, 'power2.out');
to(dot, 14.22, 0.7, { x: GATE - 33 }, 'power2.inOut');
cue(14.0, 'gate-slam', '게이트가 내려옴 (가장 큰 타격음)');
const stops = type('세웁니다.', GATE - 1236, -356, 264);
show(stops, 14.0, { dur: 0.3 });
during(stops, 13.95, 16.6);
hide(askNot, 16.1); hide(stops, 16.15);

const name = type('Planning|Harness|MCP', GATE - 1236, -600, 158, { weight: 900 });
show(name, 16.6, { gap: 0.12 });
const line1 = type('계획하고, 승인받고, 실행하고, 보고하게|만드는 로컬 MCP 서버', GATE - 1230, 70, 52, { weight: 600 });
show(line1, 17.2, { gap: 0.05 });
cue(16.5, 'title', '제품명 등장');
during(name, 16.5, 21); during(line1, 17.1, 21);
hide(name, 20.1); hide(line1, 20.1);
[14.9, 18.6].forEach((t) => {                    // still trying
  to(dot, t, 0.16, { press: 0.4 }, 'power2.out');
  to(dot, t + 0.16, 0.7, { press: 0 }, 'elastic.out(1,0.35)');
});

// =============================================================================
// 21-32  The plan goes to a person
// =============================================================================
to(cam, 20.4, 1.1, { x: GATE + 320, y: -90 });
const side = (text, a, b, y = -430) => {
  const n = type(text, GATE - 580, y, 72);
  show(n, a); hide(n, b - 0.4); during(n, a - 0.05, b);
  return n;
};
const f0 = whole(plan, 1.3), below = { ...f0, y: f0.y + 1150 };
const radio = plan.root.querySelectorAll('input[type=radio]')[1];
const okB = planB.find('button.ok');
const fOpt = frame(plan, [plan.spot(radio)[0] + 210, plan.spot(radio)[1] + 4], 2.25);
const fBtn = frame(planB, planB.spot('.row'), 1.75, PANE_W / 2, 760);
for (const c of [plan, planB]) {
  Object.assign(c, below);
  to(c, 20.7, 0.9, f0, 'power4.out');
  to(c, 23.4, 0.8, fOpt);
  to(c, 25.7, 0.8, fBtn);
  to(c, 27.4, 0.8, f0);
}
cue(20.8, 'slide', '승인 페이지가 올라옴');
plan.root.querySelectorAll('.task').forEach((n, i) =>
  tl.fromTo(n, { opacity: 0, x: 40 }, { opacity: 1, x: 0, duration: 0.45 }, 21.3 + i * 0.12));
side('계획은 먼저|사람에게 갑니다.', 21.5, 23.6);
side('모델이 제안하고,|사람이 고릅니다.', 23.9, 27.1);
during(planB.host, 25.0);
during(plan.host, 20.6, 25.0);
tl.set(hand, { x: GATE + 1500, y: 560, on: 1 }, 23.0);
clickAt(25.0, inWorld(GATE, fOpt, plan.spot(radio)), 1.0);
to(hand, 25.75, 0.75, { x: inWorld(GATE, fBtn, planB.spot(okB)).x + 170, y: inWorld(GATE, fBtn, planB.spot(okB)).y + 70 });
tl.fromTo(okB, { filter: 'brightness(1)' }, { keyframes: { filter: ['brightness(1.45)', 'brightness(1)'] }, duration: 0.6 }, 26.45);
to(hand, 27.4, 0.8, { x: GATE + 1100, y: 300 });

side('모델은 스스로|승인할 수 없습니다.', 27.5, 30.4);
const forged = el('slip', GATE - 560, 64, '<b>decision</b><span class="mono">"APPROVED"</span>', `z-index:21;font-size:34px;border-color:${NIGHT_INK}`);
forged.querySelector('b').style.background = '#3a3f47';
pop(forged, 28.1, { origin: '100% 0%' });
to(forged, 28.55, 0.45, { x: 118 }, 'power4.in');
tl.to(forged, { x: 0, duration: 0.6, ease: 'back.out(2)' }, 29.0);
tl.to(forged, { borderColor: RED, duration: 0.05 }, 29.0).to(forged.querySelector('b'), { backgroundColor: RED, duration: 0.05 }, 29.0);
tl.fromTo(dot, { press: 0.8 }, { press: 0, duration: 0.8, ease: 'elastic.out(1,0.35)', immediateRender: false }, 29.0);
tl.fromTo(cam, { shake: 0.35 }, { shake: 0, duration: 0.4, immediateRender: false }, 29.0);
const denied = el('code', GATE - 556, 172, 'APPROVAL_PENDING', `z-index:21;color:${RED_LIT}`);
const denied2 = el('t', GATE - 556, 220, '사람의 답이 아직 없습니다', `z-index:21;font-size:34px;font-weight:600`);
pop(denied, 29.1, { origin: '0% 50%' }); pop(denied2, 29.2, { origin: '0% 50%' });
cue(28.1, 'slip', '모델이 만든 승인 값');
cue(28.55, 'throw', '게이트로 던짐');
cue(29.0, 'bounce', '스스로 승인 시도가 튕겨 나옴');
during(forged, 28.05, 30.9);
tl.to([forged, denied, denied2], { autoAlpha: 0, duration: 0.25 }, 30.4);

const okWhole = inWorld(GATE, f0, planB.spot(okB));
clickAt(31.0, { x: okWhole.x + 20, y: okWhole.y + 6 }, 0.9);
tl.to(okB, { scale: 0.97, duration: 0.08 }, 30.95).to(okB, { scale: 1, duration: 0.2 }, 31.05);
to(gate, 31.0, 0.15, { hue: 1 }, 'none');
tl.to(gate, { y: 40, duration: 0.2, ease: 'power2.out' }, 31.2).to(gate, { y: -2000, duration: 0.5, ease: 'power3.in' }, 31.4);
to(dot, 31.0, 0.2, { hue: 1 }, 'none');
to(dot, 32.4, 0.9, { hue: 0 }, 'none');
for (const c of [planB]) to(c, 31.35, 0.6, { y: f0.y - 1250 }, 'power3.in');
to(hand, 31.3, 0.6, { x: GATE + 1700, y: 700 }, 'power2.in');
tl.set(hand, { on: 0 }, 32);
cue(31.0, 'approve', '승인: 게이트가 초록으로 바뀜');
cue(31.4, 'gate-open', '게이트가 열림');

// =============================================================================
// 32-50  The run: four stations, each with its own question
// =============================================================================
const TASKS = ['보고서 파일 찾기', '매출 집계', '다섯 줄 요약 작성', '팀장에게 메일 발송'];
const stations = ST.map((x, i) => {
  const c = shape(low, 'circle', { cx: x, cy: 0, r: 30, fill: DAY, stroke: INK, 'stroke-width': 6 });
  const label = el('t ink c', x, 58, `${i + 1}. ${TASKS[i]}`, 'font-size:46px;font-weight:700;z-index:4');
  return { x, c, label };
});
const pass = (i, t) => {
  tl.set(stations[i].c, { attr: { fill: GREEN, stroke: GREEN } }, t);
  tl.fromTo(stations[i].c, { attr: { r: 44 } }, { attr: { r: 30 }, duration: 0.5, ease: 'back.out(3)', immediateRender: false }, t);
  cue(t, 'confirm', `${i + 1}번 태스크 통과`);
};
const beside = (node) => node.offsetLeft + node.offsetWidth + 34;
const report = (x, y, text, status = 'DONE') => el('slip', x, y, `<b>${status}</b><span>${text}</span>`, 'z-index:6');
const refuse = (node, t) => {
  tl.to(node, { borderColor: RED, duration: 0.05 }, t).to(node.querySelector('b'), { backgroundColor: RED, duration: 0.05 }, t);
  buzz(node, t);
  cue(t, 'error', '보고 반려');
};
[34.0, 36.0, 38.0, 40.0].forEach((t) => cue(t, 'slip', '완료 보고'));
[35.0, 39.0, 44.0, 48.9].forEach((t) => cue(t, 'dash', '다음 태스크로'));
const accept = (node, t) =>
  tl.to(node, { borderColor: GREEN, duration: 0.1 }, t).to(node.querySelector('b'), { backgroundColor: GREEN, duration: 0.1 }, t);
const bounce = (x, t) => {
  to(dot, t - 0.16, 0.16, { x: x + 60 }, 'power2.in');
  tl.fromTo(dot, { press: 0.8 }, { press: 0, duration: 0.8, ease: 'elastic.out(1,0.35)', immediateRender: false }, t);
  to(dot, t, 0.5, { x }, 'back.out(2)');
};

const only = type('승인된 뒤에야|실행합니다.', ST[0] - 60, -540, 128, { cls: 'ink' });
show(only, 32.9); during(only, 32.8, 35.8);
to(dot, 31.75, 2.0, { x: ST[0] }, 'power2.inOut');
to(cam, 31.7, 1.0, { follow: 1, off: 120, y: -190 }, 'power2.inOut');
cue(31.8, 'whoosh', '밝은 구간으로 달림');

// 1: a report that says what came of it
to(cam, 32.9, 0.8, { off: 330 });
const s1 = report(ST[0] - 60, -190, 'q3_sales.xlsx를 찾았습니다. 시트 3개.');
pop(s1, 34.0, { origin: '8% 100%' }); accept(s1, 34.5); pass(0, 34.5);
to(dot, 35.0, 1.0, { x: ST[1] });

// 2: a report that says nothing
const claim = type('‘완료했습니다’는|증거가 아닙니다.', ST[1] - 60, -540, 128, { cls: 'ink' });
show(claim, 36.5); during(claim, 36.4, 39.7); 
const s2 = report(ST[1] - 60, -190, '완료했습니다');
pop(s2, 36.0, { origin: '8% 100%' }); refuse(s2, 36.5); bounce(ST[1], 36.5);
const no2 = el('code', beside(s2), -158, 'MISSING_RESULT_LOG', `color:${RED};z-index:6`);
pop(no2, 36.6, { origin: '0% 50%' });
tl.to([s2, no2], { autoAlpha: 0, duration: 0.15 }, 37.85);
const s2b = report(ST[1] - 60, -190, '7·8·9월 합계 3행을 표로 만들었습니다.');
pop(s2b, 38.0, { origin: '8% 100%' }); accept(s2b, 38.5); pass(1, 38.5);
to(dot, 39.0, 1.0, { x: ST[2] });
to(cam, 39.0, 1.0, { y: -110 });

// 3: a file the server goes and looks for
const looks = type('파일은 서버가|직접 찾아봅니다.', ST[2] - 60, -540, 128, { cls: 'ink' });
show(looks, 40.5); during(looks, 40.4, 44.6);
const s3 = report(ST[2] - 60, -190, 'summary.md에 저장했습니다.');
pop(s3, 40.0, { origin: '8% 100%' });
const dir = el('folder', ST[2] + 420, 60,
  '<p>D:/reports/<em>지정한 폴더</em></p><p>q3_sales.xlsx<em>47.1 KB</em></p><p>q3_total.csv<em>2.0 KB</em></p><p class="sum"><span>summary.md</span><em>1.1 KB</em></p>', 'z-index:6');
tl.fromTo(dir, { autoAlpha: 0, y: 50 }, { autoAlpha: 1, y: 0, duration: 0.4 }, 40.3);
const scan = el('at', 0, 0, '', `width:754px;height:8px;background:${AMBER};z-index:7`, dir);
tl.fromTo(scan, { top: 62 }, { top: 268, duration: 0.6, ease: 'power1.inOut' }, 40.8).to(scan, { autoAlpha: 0, duration: 0.1 }, 41.4);
cue(40.8, 'scan', '서버가 폴더를 확인');
const sum = dir.querySelector('.sum'), sumText = sum.querySelectorAll('span,em');
tl.set(sumText, { opacity: 0 }, 0);
const gap = el('at', 24, 9, 'summary.md 없음', `color:${RED};font-size:32px;line-height:50px;font-weight:600`, sum);
tl.fromTo(gap, { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.05 }, 41.5).set(gap, { autoAlpha: 0 }, 42.6);
refuse(s3, 41.5); bounce(ST[2], 41.5);
const no3 = el('code', beside(s3), -158, 'FILE_NOT_FOUND', `color:${RED};z-index:6`);
pop(no3, 41.6, { origin: '0% 50%' });
tl.to(no3, { autoAlpha: 0, duration: 0.15 }, 42.6);
tl.set(sumText, { opacity: 1 }, 42.6);
tl.fromTo(sum, { backgroundColor: '#fdf0e3' }, { backgroundColor: '#e6f4ea', duration: 0.5, immediateRender: false }, 42.6);
cue(42.6, 'write', '파일이 실제로 생김');
accept(s3, 43.0); pass(2, 43.0);
const seen = el('verdict', beside(s3), -166, '✔ 이 태스크 중 생성됨', 'z-index:6');
pop(seen, 43.1, { origin: '0% 50%' });

tl.to(dir, { autoAlpha: 0, duration: 0.2 }, 44.35);

// Between 3 and 4: a person steps in
to(dot, 44.0, 1.0, { x: HOLD - 28 });
to(cam, 44.0, 1.0, { off: 330 });
tl.to(hold, { y: 0, duration: 0.18, ease: 'power3.in' }, 44.7);
tl.fromTo(dot, { press: 0.6 }, { press: 0, duration: 0.8, ease: 'elastic.out(1,0.35)', immediateRender: false }, 45.0);
cue(45.0, 'gate-small', '실행 중에 멈춰 세움');
const stepIn = type('실행 중에도|끼어들 수 있습니다.', HOLD - 480, -540, 128, { cls: 'ink' });
show(stepIn, 44.9); during(stepIn, 44.8, 49.6);
const note = el('note', HOLD - 20, -196, '', 'z-index:7;transform-origin:0 100%');
const said = [...'보내기 전에 초안부터 보여주세요'].map((c) => {
  const s = document.createElement('span'); s.textContent = c; note.appendChild(s); return s;
});
pop(note, 45.4, { origin: '0% 100%' });
tl.set(hand, { x: HOLD + 1300, y: 420, on: 1 }, 44.6);
to(hand, 44.7, 0.75, { x: HOLD + 655, y: -120 });
tl.set(said, { opacity: 0 }, 0);
said.forEach((s, i) => tl.set(s, { opacity: 1 }, 45.5 + i * 0.055));
cue(45.5, 'typing', '의견 입력');
const old = stations[3].label;
const strike = el('at', -6, 28, '', `height:6px;background:${RED};width:calc(100% + 12px);transform-origin:0 50%`, old);
tl.fromTo(strike, { scaleX: 0 }, { scaleX: 1, duration: 0.3, ease: 'power3.inOut' }, 46.9);
tl.to(old, { opacity: 0.45, duration: 0.3 }, 47.0);
const fresh = el('t ink c', ST[3], 122, '4. 메일 초안을 만들어 검토받기', 'font-size:46px;font-weight:800;z-index:4');
tl.fromTo(fresh, { autoAlpha: 0, y: 24 }, { autoAlpha: 1, y: 0, duration: 0.4 }, 47.2);
cue(47.2, 'write', '남은 태스크를 다시 씀');
const okSmall = el('btn', ST[3] - 78, 204, '승인', 'z-index:7');
pop(okSmall, 47.6);
clickAt(48.5, { x: ST[3] + 14, y: 240 }, 0.65);
tl.to(okSmall, { scale: 0.92, duration: 0.08 }, 48.45).to(okSmall, { scale: 1, duration: 0.2 }, 48.55);
to(hold, 48.5, 0.12, { hue: 1 }, 'none');
tl.to(hold, { y: -900, duration: 0.45, ease: 'power3.in' }, 48.7);
tl.to(okSmall, { autoAlpha: 0, duration: 0.2 }, 49.0);
to(hand, 48.8, 0.6, { x: ST[3] + 1300, y: 700 }, 'power2.in');
tl.set(hand, { on: 0 }, 49.5);
to(dot, 48.9, 0.6, { x: ST[3] }, 'power2.in');
pass(3, 49.5);

// =============================================================================
// 50-54  And a person says when it is finished
// =============================================================================
to(dot, 49.5, 0.75, { x: GATE2 - 33 }, 'power2.out');
to(cam, 49.4, 1.0, { follow: 0, x: GATE2 + 320, y: -90 });
tl.set(gate2, { y: 0 }, 48);
tl.fromTo(dot, { press: 0.5 }, { press: 0, duration: 0.8, ease: 'elastic.out(1,0.35)', immediateRender: false }, 50.2);
const g0 = whole(done, 1.16), gSee = frame(done, [300, done.spot('.ck.ok')[1] + 40], 1.9);
Object.assign(done, { ...g0, y: g0.y + 1150 });
to(done, 49.9, 0.8, g0, 'power4.out');
to(done, 51.0, 0.7, gSee);
to(done, 52.4, 0.7, g0);
cue(50.0, 'slide', '완료 보고서가 올라옴');
done.root.querySelectorAll('.ck.ok').forEach((n, i) => {
  tl.fromTo(n, { opacity: 0.15 }, { opacity: 1, duration: 0.2 }, 51.4 + i * 0.2);
});
const last = type('끝났다는 말도|사람이|확정합니다.', GATE2 - 580, -480, 80, { cls: 'ink' });
show(last, 50.3); hide(last, 53.6); during(last, 50.2, 54.1);
const okDone = inWorld(GATE2, g0, done.spot('button.ok'));
tl.set(hand, { x: GATE2 + 1500, y: 620, on: 1 }, 52);
clickAt(53.5, { x: okDone.x + 20, y: okDone.y + 6 }, 0.9);
tl.to(done.find('button.ok'), { scale: 0.97, duration: 0.08 }, 53.45).to(done.find('button.ok'), { scale: 1, duration: 0.2 }, 53.55);
to(gate2, 53.5, 0.12, { hue: 1 }, 'none');
tl.to(gate2, { y: -2000, duration: 0.5, ease: 'power3.in' }, 53.7);
to(done, 53.75, 0.55, { y: g0.y - 1250 }, 'power3.in');
to(hand, 53.75, 0.5, { x: GATE2 + 1700, y: 700 }, 'power2.in');
tl.set(hand, { on: 0 }, 54.4);
cue(53.5, 'approve', '완료 승인');

// =============================================================================
// 54-63  Going round in circles
// =============================================================================
to(dot, 54.0, 1.5, { x: LOOP }, 'power2.inOut');
to(cam, 54.0, 1.5, { x: LOOP + 380, y: -300 });
tl.fromTo(track, { attr: { opacity: 0 } }, { attr: { opacity: 0.22 }, duration: 0.6 }, 54.4).set(track, { attr: { opacity: 0 } }, 62.9);
to(dot, 55.5, 1.5, { lap: 1 }, 'power1.in');
to(dot, 57.0, 1.0, { lap: 2 }, 'none');
to(dot, 58.0, 0.22, { lap: 2.215 }, 'none');
const rings = [0, 1].map((n) => {
  const rr = R + 56 + n * 66, len = 2 * Math.PI * rr, d = `M${LOOP} ${ZERO_Y + rr} a${rr} ${rr} 0 1 0 -0.01 0`;
  const g = shape(high, 'g', {});
  const id = `r${n}`, defs = shape(g, 'defs', {});
  shape(defs, 'path', { id, d });
  const mask = shape(defs, 'mask', { id: `m${id}`, maskUnits: 'userSpaceOnUse', x: LOOP - 600, y: ZERO_Y - 600, width: 1200, height: 1200 });
  const sweep = shape(mask, 'path', { d, fill: 'none', stroke: '#fff', 'stroke-width': 80, pathLength: 100, 'stroke-dasharray': '100 100', 'stroke-dashoffset': 100 });
  const text = shape(g, 'text', { mask: `url(#m${id})`, fill: INK, 'font-size': 40, 'font-weight': 700, 'font-family': 'Wanted Sans', opacity: n ? 0.45 : 0.85,
    stroke: DAY, 'stroke-width': 12, 'paint-order': 'stroke', 'stroke-linejoin': 'round' });
  const tp = shape(text, 'textPath', { href: `#${id}`, textLength: len - 6 });
  tp.textContent = '잠깐, 다시 생각해 보면… '.repeat(n ? 6 : 5);
  tl.to(sweep, { attr: { 'stroke-dashoffset': 0 }, duration: n ? 1 : 1.5, ease: n ? 'none' : 'power1.in' }, n ? 57 : 55.5);
  tl.to(g, { opacity: 0.28, duration: 0.3 }, 58.3).to(g, { opacity: 0, duration: 0.4 }, 62.6);
  return g;
});
const callName = el('code', LOOP, ZERO_Y - 92, 'plan_and_think', `color:${INK};z-index:6;transform:translateX(-50%);font-size:32px`);
const counts = [1, 2, 3].map((n) => {
  const c = el('t ink c', LOOP, ZERO_Y - 48, `${n}회`, `font-size:150px;z-index:6;font-weight:900;${n === 3 ? `color:#8a5a00` : ''}`);
  const t = [55.5, 57, 58][n - 1];
  tl.fromTo(c, { autoAlpha: 0, scale: 1.25 }, { autoAlpha: 1, scale: 1, duration: 0.25 }, t);
  if (n < 3) tl.set(c, { autoAlpha: 0 }, [57, 58][n - 1]);
  cue(t, n < 3 ? 'loop' : 'loop-last', `같은 호출 ${n}회`);
  return c;
});
tl.fromTo(callName, { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.3 }, 55.4);
tl.to([callName, counts[2]], { autoAlpha: 0, duration: 0.3 }, 62.6);
// The breaker opens.
tl.set(ring, { open: 1 }, 58.2);
tl.to(ring, { blade: 1, duration: 0.6, ease: 'back.out(3)' }, 58.2);
tl.fromTo(cam, { shake: 0.6 }, { shake: 0, duration: 0.5, immediateRender: false }, 58.2);
tl.fromTo(dot, { press: 0.8 }, { press: 0, duration: 0.8, ease: 'elastic.out(1,0.35)', immediateRender: false }, 58.22);
cue(58.2, 'breaker', '서킷 브레이커가 열림');
const cut = type('맴돌면,|회로를 끊습니다.', LOOP + 480, -760, 112, { cls: 'ink' });
show(cut, 58.5); hide(cut, 62.5); during(cut, 58.4, 63);
halt.s = 1.14; halt.x = LOOP + 486; halt.y = 700;
to(halt, 59.2, 0.8, { y: -470 }, 'power4.out');
to(halt, 62.4, 0.6, { y: 700 }, 'power3.in');
cue(59.2, 'slide', '반복 감지 카드');

// =============================================================================
// 63-69  The circle closes into a zero
// =============================================================================
to(ring, 62.6, 0.4, { blade: 0 }, 'power3.in');
tl.set(ring, { open: 0, hue: 1 }, 63.0);
to(dot, 62.8, 0.2, { on: 0 }, 'none');
to(ring, 63.0, 0.7, { rx: 214, ry: 268, w: 100, cy: -330 }, 'back.out(1.6)');
to(cam, 62.8, 1.0, { x: LOOP - 330, y: -270 });
cue(63.0, 'zero', '원이 숫자 0으로 바뀜');
const pk = type('설치할 패키지', LOOP - 1130, -630, 142, { cls: 'ink' });
show(pk, 63.4);
const facts = ['Python 3.9 이상, 표준 라이브러리만 사용', '127.0.0.1에서만 열리는 승인 페이지', '인터넷이 없는 폐쇄망에 파일로 반입']
  .map((s, i) => { const n = type(s, LOOP - 1124, -416 + i * 84, 46, { cls: 'ink', weight: 600 }); show(n, 64.4 + i * 0.5, { gap: 0.04 }); cue(64.4 + i * 0.5, 'tick', s); return n; });
const unit = type('개', LOOP + 322, -312, 250, { cls: 'ink' });
show(unit, 63.7);
[pk, unit, ...facts].forEach((n) => { hide(n, 67.9); during(n, 63.3, 68.5); });

// =============================================================================
// 68-78  Sideways: the line to Seoul goes on, the dot leaves it for Busan
// =============================================================================
tl.set(dot, { lap: 0, x: LOOP, on: 1 }, 68.35);
to(ring, 67.85, 0.5, { rx: 8, ry: 8, w: 18, cy: 0 }, 'power3.in');
tl.set(ring, { gone: 1 }, 68.35);
const RESTX = END - 1000, SAY = 172, LOWER = 322, LEFT = RESTX - 800;
to(cam, 68.4, 1.5, { x: RESTX, y: 158 });
cue(68.4, 'whoosh', '마지막 이동');

// The words are the names of the stations under them.
const say = { cls: 'ink', weight: 900 };
const above = (y) => y - SAY * 1.44;
const sideways = type('모로 가면', LEFT, above(0), SAY, say);
const seoul = type('서울이 아니라', LEFT + sideways.offsetWidth + SAY * 0.22, above(0), SAY, say);
const right = seoul.offsetLeft + seoul.offsetWidth;
const busan = type('부산에 가니까', 0, above(LOWER), SAY, say);
busan.style.left = `${right - busan.offsetWidth - 34}px`;
const under = (node) => {                          // the middle of the word's first two letters
  const w = words(node)[0].getBoundingClientRect(), o = world.getBoundingClientRect();
  return w.left - o.left + w.width / 3;
};
const FORK = busan.offsetLeft - 268, STOP = right;
const branchD = `M${FORK} 0 C${FORK + 70} 0 ${FORK + 84} 24 ${FORK + 104} 58 L${FORK + 204} ${LOWER - 58} `
  + `C${FORK + 224} ${LOWER - 24} ${FORK + 238} ${LOWER} ${FORK + 308} ${LOWER} L${STOP} ${LOWER}`;
const branch = shape(low, 'path', { d: branchD, fill: 'none', stroke: INK, 'stroke-width': 3, opacity: 0 });
const wakeOff = shape(low, 'path', { d: branchD, fill: 'none', stroke: INK, 'stroke-width': 6, pathLength: 1 });
const branchLen = branch.getTotalLength();
const stop = (node, y, stroke) => shape(high, 'circle', { cx: under(node), cy: y, r: 17, fill: DAY, stroke, 'stroke-width': 7, opacity: 0 });
const atSeoul = stop(seoul, 0, GREEN), atBusan = stop(busan, LOWER, RED);
high.append(tail, body, halo);                     // the dot passes over the stations

to(dot, 68.4, 1.8, { x: FORK }, 'power3.inOut');
show(sideways, 69.2, { gap: 0.12 });
tl.to(atSeoul, { attr: { opacity: 1 }, duration: 0.3 }, 69.8);
to(dot, 70.4, 1.5, { way: 1 }, 'power2.inOut');
cue(69.8, 'station-seoul', '서울역이 나타남');
cue(70.5, 'veer', '점이 옆으로 샘');
cue(71.05, 'station-busan', '부산역을 지남');
tl.to(branch, { attr: { opacity: 0.22 }, duration: 0.3 }, 70.2);
show(seoul, 70.5, { gap: 0.12 });
tl.to(atBusan, { attr: { opacity: 1 }, duration: 0.2 }, 70.8).to(atBusan, { attr: { fill: RED }, duration: 0.12 }, 71.05);
show(busan, 70.9, { gap: 0.14 });
to(dot, 72.0, 0.35, { r: 20, y: -67 }, 'back.out(2)');
cue(72.0, 'final-hit', '점이 마침표가 됨');
const sign2 = type('PlanningHarnessMCP', LEFT + 6, LOWER + 74, 60, { cls: 'ink', weight: 800 });
show(sign2, 73.0);
cue(73.0, 'resolve', '제품명. 음악이 제자리로 돌아옴');
const small = `color:${INK};font-size:34px;z-index:4;white-space:nowrap`;
const sign3 = el('mono', LEFT + 6, LOWER + 160, 'github.com/HaJaehee/PlanningHarnessMCP', small);
const sign4 = el('mono', right, LOWER + 160, 'v3.3.1 · MIT License', `${small};transform:translateX(-100%)`);
tl.fromTo([sign3, sign4], { opacity: 0 }, { opacity: 0.7, duration: 0.6 }, 73.4);
tl.set({}, {}, DURATION);

// =============================================================================
// Drawing one frame
// =============================================================================
const mix = gsap.utils.interpolate;
const set = (node, attrs) => { for (const k in attrs) node.setAttribute(k, attrs[k]); };
const place = () => {
  if (dot.way > 0) {
    const at = branch.getPointAtLength(dot.way * branchLen);
    return { x: at.x, y: at.y + dot.y };
  }
  const a = dot.lap * Math.PI * 2;
  return { x: dot.x + R * Math.sin(a), y: dot.y - R * (1 - Math.cos(a)) };
};
function seek(t) {
  // Never exactly 0: the playhead resting there undoes the sets placed at 0.
  tl.seek(Math.max(0, t - 1 / 60) + 0.001, false);
  const was = place();
  tl.seek(t + 0.001, false);
  const p = place();
  const dx = t > 0 ? p.x - was.x : 0, dy = t > 0 ? p.y - was.y : 0;
  const speed = Math.min(60, Math.hypot(dx, dy)), angle = (Math.atan2(dy, dx) * 180) / Math.PI;

  const x = cam.x + (dot.x + cam.off - cam.x) * cam.follow;
  const jolt = cam.shake * 22;
  const sx = Math.sin(t * 83) * jolt, sy = Math.cos(t * 97) * jolt * 0.7;
  world.style.transform = `translate(${960 + sx - x * cam.s}px,${540 + sy - cam.y * cam.s}px) scale(${cam.s})`;

  // The dot: longer along its way the faster it goes, flat against whatever stops it.
  const day = p.x > GATE - 2;
  const ink = mix(day ? INK : NIGHT_INK, GREEN_LIT, dot.hue);
  const grow = 1 / Math.max(cam.s, 0.55);
  const long = 1 + speed / 40;
  const rx = dot.r * grow * long * (1 - dot.press * 0.5), ry = dot.r * grow * (1 / Math.sqrt(long)) * (1 + dot.press * 0.55);
  set(body, { rx: Math.max(0, rx), ry: Math.max(0, ry), fill: ink, opacity: dot.on,
    transform: `translate(${p.x + dot.press * 8} ${p.y}) rotate(${speed > 1 ? angle : 0})` });
  set(tail, { x1: p.x, y1: p.y, x2: p.x - dx * 3.2, y2: p.y - dy * 3.2, stroke: ink,
    'stroke-width': dot.r * 1.1 * grow, opacity: speed > 6 ? 0.28 * dot.on : 0 });
  const waiting = (t > 14.6 && t < 31) || (t > 45.4 && t < 48.6) || (t > 50.8 && t < 53.6) || (t > 58.6 && t < 62.7) || t < 2;
  const beat = (t % 1) / 1;
  set(halo, { cx: p.x, cy: p.y, r: 20 + beat * 34, stroke: ink, opacity: waiting ? (1 - beat) * 0.55 : 0 });

  set(wakeNight, { x2: Math.min(dot.x, GATE) });
  set(wakeDay, { x2: Math.max(GATE, dot.x) });
  set(wakeOff, { 'stroke-dasharray': `${dot.way} 2`, visibility: dot.way > 0 ? 'visible' : 'hidden' });

  for (const [node, g] of [[bar, gate], [bar2, gate2], [barHold, hold]]) {
    set(node, { transform: `translate(0 ${g.y})`, fill: mix(AMBER, GREEN, g.hue), visibility: g.y < -1400 ? 'hidden' : 'visible' });
  }

  const gapLen = 32, drawn = Math.min(1, dot.lap || (ring.hue ? 1 : 0));
  set(loopArc, { rx: Math.max(0, ring.rx), ry: Math.max(0, ring.ry), cy: ring.cy, 'stroke-width': ring.w,
    visibility: drawn > 0 && !ring.gone ? 'visible' : 'hidden', stroke: ring.hue ? GREEN : INK,
    'stroke-dasharray': ring.open ? `${360 - gapLen} ${gapLen}` : `${360 * drawn} 400`,
    'stroke-dashoffset': ring.open || drawn >= 1 ? 0 : -(90 - 360 * drawn) });
  const hinge = { x: LOOP + R, y: ZERO_Y }, reach = 2 * R * Math.sin((gapLen * Math.PI) / 360);
  const lean = ((-90 - gapLen / 2 + ring.blade * 52) * Math.PI) / 180;
  set(blade, { x1: hinge.x, y1: hinge.y, x2: hinge.x + reach * Math.cos(lean), y2: hinge.y + reach * Math.sin(lean),
    visibility: ring.open ? 'visible' : 'hidden' });

  for (const c of [plan, planB, done, halt]) {
    c.host.style.transform = `translate(${c.x}px,${c.y}px) scale(${c.s})`;
  }
  const zoom = 1 / cam.s;
  arrow.setAttribute('transform', `translate(${hand.x} ${hand.y}) scale(${1.15 * hand.s * zoom})`);
  arrow.style.visibility = handTag.style.visibility = hand.on ? 'visible' : 'hidden';
  handTag.style.left = `${hand.x + 48}px`; handTag.style.top = `${hand.y + 58}px`;
}
seek(0);
window.film = { seek, duration: DURATION, cues: cues.sort((a, b) => a.t - b.t) };

// Opened by hand it plays; ?t=14 holds that second.
if (!navigator.webdriver) {
  const q = new URLSearchParams(location.search).get('t');
  const fit = () => { document.getElementById('stage').style.zoom = Math.min(innerWidth / 1920, innerHeight / 1080); };
  addEventListener('resize', fit); fit();
  if (q) seek(Number(q));
  else { const t0 = performance.now(); (function tick(now) { seek(((now - t0) / 1000) % DURATION); requestAnimationFrame(tick); })(t0); }
}
