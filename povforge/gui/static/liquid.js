/*
MIT License

Copyright (c) 2026 Bilal Abdullah Gürşen

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
*/

// Alpine owns the controls. No canvas receives focus, input, or application data.
const root = document.documentElement;
// The editor moves the primary class between its two tabs without replacing them.
const controls = '.btn.primary, .edit-tabs > .btn, .liquid-track, .segmented[role="radiogroup"]';
const systemDark = matchMedia('(prefers-color-scheme: dark)');
const limits = ['(prefers-reduced-motion: reduce)', '(prefers-reduced-transparency: reduce)',
  '(forced-colors: active)'].map(query => matchMedia(query));

// Keep the keyboard path available even if WebGL or the module is unavailable.
document.addEventListener('keydown', event => {
  if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return;
  const button = event.target.closest('.segmented > button[role="radio"]');
  if (!button) return;
  const step = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[event.key];
  if (!step && !['Home', 'End'].includes(event.key)) return;
  const buttons = [...button.parentElement.querySelectorAll('button[role="radio"]:enabled')]
    .filter(option => option.getClientRects().length);
  if (!buttons.length) return;
  event.preventDefault();
  const i = event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1 :
    (buttons.indexOf(button) + step + buttons.length) % buttons.length;
  buttons[i].focus();
  buttons[i].click();
});

// A single, stationary sheet of light sits behind the UI. Paint it only on a
// palette change. Each lens reads a small rectangle from this same canvas.
function paintField(field, dark) {
  const ctx = field.getContext('2d');
  const w = field.width, h = field.height;
  const style = getComputedStyle(root);
  const accent = style.getPropertyValue('--accent').trim();
  const neutral = root.dataset.accent === 'white';
  ctx.clearRect(0, 0, w, h);
  function glow(x, y, radius, color, opacity) {
    const g = ctx.createRadialGradient(x, y, 0, x, y, radius);
    g.addColorStop(0, color);
    g.addColorStop(1, 'transparent');
    ctx.globalAlpha = opacity;
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);
  }
  glow(0, 0, 990, accent, neutral ? .035 : dark ? .23 : .14);
  glow(w, h, 1050, neutral ? '#aab2c8' : '#629dfc', dark ? .26 : .20);
  glow(230, h, 750, neutral ? '#cdd1da' : '#ff9878', dark ? .13 : .16);
  const curve = new Path2D('M-20 830 C690 870 655 192 1460 80 L1460 920 L-20 920 Z');
  const ribbon = ctx.createLinearGradient(430, 220, 980, 880);
  ribbon.addColorStop(0, '#fff');
  ribbon.addColorStop(.44, neutral ? '#c7cfdf' : '#86b7ff');
  ribbon.addColorStop(1, 'transparent');
  ctx.fillStyle = ribbon;
  ctx.globalAlpha = dark ? .095 : .14;
  ctx.fill(curve);
  ctx.strokeStyle = dark ? '#bedaff' : '#fff';
  ctx.lineWidth = 2;
  ctx.globalAlpha = dark ? .14 : .8;
  ctx.stroke(curve);
  // The second edge cuts across the first one. Both are static, including
  // while a long demo list scrolls over them.
  const fold = new Path2D('M-20 910 C790 955 892 225 1460 210 L1460 920 L-20 920Z');
  ctx.globalAlpha = dark ? .12 : .20;
  ctx.fill(fold);
  ctx.globalAlpha = dark ? .16 : .76;
  ctx.stroke(fold);
  ctx.globalAlpha = 1;
}

function mount(host, { engine, stepSpring, field, frame, lost }) {
  const input = host.querySelector('input.switch');
  const primary = host.classList.contains('btn');
  const group = !primary && !input;
  const lens = document.createElement('canvas');
  lens.className = 'liquid-lens';
  lens.setAttribute('aria-hidden', 'true');
  const ctx = lens.getContext('2d');
  if (!ctx) throw Error('No canvas');
  host.append(lens);

  const spring = {omega: 30, zeta: .78};
  const center = {x: 0, v: 0}, width = {x: 0, v: 0}, press = {x: 0, v: 0};
  let box, down = false, moving = false;
  function invalidate() {
    view.visible = view.dirty = view.repaint = true;
    engine.wake();
  }
  function measure() {
    const selected = group && host.querySelector('button[aria-checked="true"]');
    const w = host.offsetWidth, h = host.offsetHeight;
    if (!w || !h || (group && !selected) || (primary && !host.classList.contains('primary')) ||
        host.disabled || input?.disabled) {
      host.removeAttribute('data-liquid-ready');
      view.visible = false;
      box = null;
      return;
    }
    const rect = host.getBoundingClientRect();
    const style = getComputedStyle(host);
    const dark = root.dataset.liquid === 'dark';
    const surface = style.getPropertyValue('--glass-surface').trim();
    const density = parseFloat(style.getPropertyValue('--glass-density')) / 100;
    const diameter = h - 4;
    const x = input ? (input.checked ? w - h / 2 : h / 2) :
      primary ? w / 2 : selected.offsetLeft + selected.offsetWidth / 2;
    const length = input ? diameter : primary ? w : selected.offsetWidth;
    if (!box) {
      center.x = x;
      width.x = length;
    }
    const fill = engine.resolveColor(style.getPropertyValue('--action-fill').trim());
    box = {w, h, rect, dark, density, x, length, surface,
      height: input ? diameter : primary ? h : selected.offsetHeight,
      color: primary ? fill.slice(0, 3) : input || !dark ? [1, 1, 1] : [.54, .68, .88],
      floor: engine.resolveColor(surface).slice(0, 3),
      track: input && (input.checked ? style.getPropertyValue(root.dataset.accent === 'white' ?
        '--green' : '--accent').trim() : dark ? '#47526a' : '#adb8cb'),
      tint: primary ? (dark && root.dataset.accent === 'white' ? .18 : .83) : input ? .87 : .56};
  }

  const view = {
    canvas: lens, ctx, visible: true, dirty: true, choices: false,
    lost: () => queueMicrotask(lost),
    step(dt) {
      if (!view.visible) return false;
      if (view.dirty) measure();
      if (!box) return false;
      const slide = stepSpring(center, box.x, spring, dt);
      const stretch = stepSpring(width, box.length, spring, dt);
      const squeeze = stepSpring(press, Number(down), spring, dt);
      moving = slide || stretch || squeeze;
      return moving;
    },
    drawn() {
      if (!host.hasAttribute('data-liquid-ready')) host.setAttribute('data-liquid-ready', '');
      // Keep the bitmap while idle. Pointer moves elsewhere must not repaint it.
      view.visible = moving;
      if (moving) frame();
    },
    lens() {
      if (!box) return null;
      const {w, h, rect, dark, density, surface, color, floor, track, tint} = box;
      const pad = 4, height = box.height + (input ? 2 * press.x : 0);
      const length = width.x + (input ? 2 * press.x : 0);
      return {
        left: -pad, top: -pad, width: w + pad * 2, height: h + pad * 2,
        unit: height / 120, cx: pad + center.x, cy: pad + h / 2, hx: length / 2, hy: height / 2,
        radius: height / 2, bodyX: 0, bevel: 47, strength: 1, edgeClear: .75,
        screenX: rect.left + center.x, screenY: rect.top + h / 2, cursorLight: true,
        shadow: .15, shadowSoftness: 17, shadowOffset: 5, color, surface: floor,
        border: [1,1,1], borderWidth: .92, borderAlpha: dark ? .38 : .65,
        tune: {rim: 1.06, inner: .73, reflection: .86, saturation: 1.15, frostEdge: .32},
        refraction: {
          refract: 24, magnify: .08, dispersion: .08, blurCenter: .25, blurEdge: 1.1,
          bezel: {depth: height * .28, bend: height * (.41 + press.x * .22),
            zoom: 1.025 + .1 * press.x, split: .05, shine: .58},
          frost: tint * (primary ? .80 + .20 * density : .46 + .54 * density),
          paint(back) {
            const sx = field.width / innerWidth, sy = field.height / innerHeight;
            const bw = w + 2 * pad, bh = h + 2 * pad;
            back.fillStyle = surface;
            back.fillRect(0, 0, bw, bh);
            back.drawImage(field, (rect.left - pad) * sx, (rect.top - pad) * sy,
              bw * sx, bh * sy, 0, 0, bw, bh);
            if (track) {
              back.fillStyle = track;
              back.beginPath();
              back.roundRect(pad, pad, w, h, h / 2);
              back.fill();
            }
          },
        },
      };
    },
  };
  const observer = new MutationObserver(invalidate);
  observer.observe(host, {subtree: true, attributes: true, childList: group,
    attributeFilter: ['aria-checked', 'disabled', 'checked', 'class']});
  const resize = new ResizeObserver(invalidate);
  resize.observe(host);
  engine.add(view);
  return {
    invalidate,
    press(value) { down = value; invalidate(); },
    dispose() {
      observer.disconnect();
      resize.disconnect();
      engine.remove(view);
      host.removeAttribute('data-liquid-ready');
      lens.remove();
    },
  };
}

// Registration follows Alpine's templates, with GPU resources held only for
// currently visible controls. Hidden tabs and x-if removals release their views.
function attach(engine, stepSpring, lost) {
  const field = document.createElement('canvas');
  field.className = 'liquid-field';
  field.setAttribute('aria-hidden', 'true');
  field.width = 1440;
  field.height = 900;
  const live = new Map();
  const events = new AbortController();
  const {signal} = events;
  let timer, refreshId, held, monitor, active, lastFrame, slow = 0;
  // Count only consecutive animation frames. Time between two isolated
  // clicks, asynchronous loads or scroll-end refreshes isn't a missed frame.
  function checkSpeed(now) {
    monitor = 0;
    if (!active || document.hidden) {
      lastFrame = 0;
      slow = 0;
      return;
    }
    active = false;
    slow = lastFrame && now - lastFrame > 33 ? slow + 1 : 0;
    lastFrame = now;
    if (slow >= 8) lost();
    else monitor = requestAnimationFrame(checkSpeed);
  }
  function frame() {
    active = true;
    if (!monitor) monitor = requestAnimationFrame(checkSpeed);
  }
  function release(host) {
    const handle = live.get(host);
    if (held === handle) held = null;
    handle?.dispose();
    live.delete(host);
  }
  function refresh() {
    for (const handle of live.values()) handle.invalidate();
  }
  function palette() {
    const dark = root.dataset.theme === 'dark' || (root.dataset.theme !== 'light' && systemDark.matches);
    root.dataset.liquid = dark ? 'dark' : 'light';
    paintField(field, dark);
    refresh();
  }
  function schedule() {
    if (refreshId) return;
    refreshId = requestAnimationFrame(() => {
      refreshId = 0;
      palette();
    });
  }
  palette();
  document.body.prepend(field);
  const visible = new IntersectionObserver(entries => {
    for (const {isIntersecting, target} of entries) {
      if (!isIntersecting || !target.isConnected) release(target);
      else if (!signal.aborted && !live.has(target)) {
        try {
          live.set(target, mount(target, {engine, stepSpring, field, frame, lost}));
        } catch {
          lost();
          return;
        }
      }
    }
  });
  function visit(node, added) {
    if (node.nodeType !== 1 || node.tagName === 'CANVAS') return;
    function register(host) {
      if (added) visible.observe(host);
      else {
        visible.unobserve(host);
        release(host);
      }
    }
    if (node.matches(controls)) register(node);
    node.querySelectorAll(controls).forEach(register);
  }
  visit(document.body, true);
  const tree = new MutationObserver(records => {
    for (const record of records) {
      for (const node of record.removedNodes) visit(node, false);
      for (const node of record.addedNodes) visit(node, true);
    }
  });
  tree.observe(document.body, {childList: true, subtree: true});
  const colors = new MutationObserver(schedule);
  colors.observe(root, {attributes: true, attributeFilter: ['data-theme', 'data-accent', 'data-font', 'style']});
  systemDark.addEventListener('change', schedule, {signal});
  function on(name, handler) {
    window.addEventListener(name, handler, {signal, passive: true, capture: true});
  }
  function settled() {
    clearTimeout(timer);
    timer = setTimeout(refresh, 110);
  }
  on('scroll', settled);
  on('resize', settled);
  function changed(event) {
    if (event.target.matches?.('.switch')) live.get(event.target.parentElement)?.invalidate();
  }
  on('change', changed);
  on('transitionrun', changed); // programmatic changes to the native checked property
  function up() {
    held?.press(false);
    held = null;
  }
  function down(event) {
    up();
    held = live.get(event.target.closest?.(controls));
    held?.press(true);
  }
  on('pointerdown', down);
  on('pointerup', up);
  on('pointercancel', up);
  on('blur', up);
  on('keydown', e => { if (!e.repeat && (e.key === ' ' || e.key === 'Enter')) down(e); });
  on('keyup', up);
  return () => {
    events.abort();
    cancelAnimationFrame(monitor);
    cancelAnimationFrame(refreshId);
    clearTimeout(timer);
    tree.disconnect();
    colors.disconnect();
    visible.disconnect();
    for (const host of live.keys()) release(host);
    field.remove();
    delete root.dataset.liquid;
  };
}

let cleanup, revision = 0, blocked = false;
function stop() {
  ++revision;
  cleanup?.();
  cleanup = null;
}
function fallback() {
  blocked = true;
  stop();
}
async function start() {
  stop();
  if (blocked || limits.some(pref => pref.matches)) return;
  const id = revision;
  try {
    // Even --disable-gpu can leave WebGL2 available on a software driver.
    const gl = document.createElement('canvas').getContext('webgl2');
    if (!gl) return;
    const debug = gl.getExtension('WEBGL_debug_renderer_info');
    const renderer = debug && gl.getParameter(debug.UNMASKED_RENDERER_WEBGL);
    gl.getExtension('WEBGL_lose_context')?.loseContext();
    if (/Basic Render Driver|SwiftShader|llvmpipe|Software Rasterizer/i.test(renderer)) return;
    const {getGlassEngine, stepSpring} = await import('./vendor/liquid-glass.js');
    if (id !== revision) return;
    const engine = getGlassEngine();
    if (engine) cleanup = attach(engine, stepSpring, fallback);
  } catch {
    fallback();
  }
}
for (const pref of limits) pref.addEventListener('change', start);
window.addEventListener('pagehide', stop);
window.addEventListener('pageshow', event => { if (event.persisted) start(); });
start();
