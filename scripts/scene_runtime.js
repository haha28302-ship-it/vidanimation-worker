/**
 * Safe Node VM + @napi-rs/canvas scene runtime for vidanimation.
 * Provides built-in s.ease, s.ui, and s.icon helpers so scenes stay concise,
 * deterministic, and consistent across Windows and Linux cloud runners.
 */
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { GlobalFonts, Path2D } = require('@napi-rs/canvas');
const { drawIcon } = require('./icons');

const FONTS_DIR = path.resolve(__dirname, '..', 'assets', 'fonts');
let _fontsRegistered = false;
let _defaultFamily = 'sans-serif';

function registerStudioFonts() {
  if (_fontsRegistered) return _defaultFamily;
  _fontsRegistered = true;
  if (!fs.existsSync(FONTS_DIR)) return _defaultFamily;

  const files = fs.readdirSync(FONTS_DIR).filter(f => /\.(ttf|otf)$/i.test(f));
  let hasStudioSans = false;
  for (const file of files) {
    const full = path.join(FONTS_DIR, file);
    if (fs.statSync(full).size < 1000) continue;
    const lower = file.toLowerCase();
    if (lower.includes('jetbrains')) {
      GlobalFonts.registerFromPath(full, 'JetBrainsMono');
      GlobalFonts.registerFromPath(full, 'StudioMono');
    } else if (lower.includes('robotomono')) {
      GlobalFonts.registerFromPath(full, 'RobotoMono');
      GlobalFonts.registerFromPath(full, 'StudioMono');
    } else if (lower.includes('mono')) {
      GlobalFonts.registerFromPath(full, 'StudioMono');
    } else if (lower.includes('baloo2')) {
      GlobalFonts.registerFromPath(full, 'Baloo2');
    } else if (lower.includes('bungee')) {
      GlobalFonts.registerFromPath(full, 'Bungee');
    } else if (lower.includes('fredoka')) {
      GlobalFonts.registerFromPath(full, 'Fredoka');
    } else if (lower.includes('nunito')) {
      GlobalFonts.registerFromPath(full, 'Nunito');
    } else if (lower.includes('poppins')) {
      GlobalFonts.registerFromPath(full, 'Poppins');
    } else if (lower.includes('plusjakarta')) {
      GlobalFonts.registerFromPath(full, 'Plus Jakarta Sans');
      GlobalFonts.registerFromPath(full, 'PlusJakartaSans');
      GlobalFonts.registerFromPath(full, 'StudioSans');
      GlobalFonts.registerFromPath(full, 'Segoe UI');
      GlobalFonts.registerFromPath(full, 'Arial');
      hasStudioSans = true;
    } else {
      GlobalFonts.registerFromPath(full, 'StudioSans');
      GlobalFonts.registerFromPath(full, 'Segoe UI');
      GlobalFonts.registerFromPath(full, 'Arial');
      hasStudioSans = true;
    }
  }
  if (hasStudioSans && GlobalFonts.has('StudioSans')) {
    _defaultFamily = 'StudioSans';
  }
  return _defaultFamily;
}

function compileScene(code) {
  const cleaned = String(code || '').trim();
  const sandbox = Object.create(null);
  sandbox.Math = Math;
  sandbox.Number = Number;
  sandbox.String = String;
  sandbox.Boolean = Boolean;
  sandbox.Array = Array;
  sandbox.Object = Object;
  sandbox.JSON = JSON;
  sandbox.parseInt = parseInt;
  sandbox.parseFloat = parseFloat;
  sandbox.isNaN = isNaN;
  sandbox.isFinite = isFinite;
  sandbox.Path2D = Path2D;

  const ctx = vm.createContext(sandbox, {
    name: 'vidanimation-scene',
    codeGeneration: { strings: false, wasm: false }
  });
  const fn = vm.runInContext(`(${cleaned})`, ctx, { timeout: 500 });
  if (typeof fn !== 'function') {
    throw new Error('Scene code must evaluate to a function (s, ctx) { ... }');
  }
  return fn;
}

function clamp(v, a, b) {
  return Math.max(a, Math.min(b, v));
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function inCubic(x) {
  const u = clamp(x, 0, 1);
  return u * u * u;
}

function outCubic(x) {
  const u = clamp(x, 0, 1);
  return 1 - Math.pow(1 - u, 3);
}

function inOutCubic(x) {
  const u = clamp(x, 0, 1);
  return u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2;
}

function outBack(x) {
  const u = clamp(x, 0, 1);
  const c1 = 1.70158;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(u - 1, 3) + c1 * Math.pow(u - 1, 2);
}

function smoothstep(edge0, edge1, x) {
  const t = clamp((x - edge0) / (edge1 - edge0 || 1), 0, 1);
  return t * t * (3 - 2 * t);
}

function rrect(ctx, x, y, w, h, r) {
  const rr = Math.max(0, Math.min(r, w / 2, h / 2));
  ctx.beginPath();
  ctx.moveTo(x + rr, y);
  ctx.arcTo(x + w, y, x + w, y + h, rr);
  ctx.arcTo(x + w, y + h, x, y + h, rr);
  ctx.arcTo(x, y + h, x, y, rr);
  ctx.arcTo(x, y, x + w, y, rr);
  ctx.closePath();
}

function fitFont(ctx, text, weight, baseSize, maxW, family) {
  const fontFam = family || _defaultFamily;
  let sz = baseSize;
  ctx.font = `${weight} ${sz}px "${fontFam}", sans-serif`;
  while (sz > 12 && ctx.measureText(text).width > maxW) {
    sz -= 1;
    ctx.font = `${weight} ${sz}px "${fontFam}", sans-serif`;
  }
  return sz;
}

function drawPill(ctx, text, cx, cy, opts = {}) {
  const size = opts.size || 20;
  const weight = opts.weight || 800;
  const padX = opts.padX !== undefined ? opts.padX : 24;
  const padY = opts.padY !== undefined ? opts.padY : 10;
  const radius = opts.radius !== undefined ? opts.radius : -1;
  const fill = opts.fill || 'rgba(56, 189, 248, 0.18)';
  const stroke = opts.stroke || 'rgba(56, 189, 248, 0.72)';
  const lineWidth = opts.lineWidth !== undefined ? opts.lineWidth : 2;
  const color = opts.color || '#F8FAFC';
  const maxWidth = opts.maxWidth || 620;
  const family = opts.family || _defaultFamily;

  ctx.save();
  const sz = fitFont(ctx, text, weight, size, maxWidth - padX * 2, family);
  const tw = ctx.measureText(text).width;
  const bw = Math.ceil(tw + padX * 2);
  const bh = Math.ceil(sz * 1.2 + padY * 2);
  const rr = radius < 0 ? bh / 2 : radius;
  rrect(ctx, cx - bw / 2, cy - bh / 2, bw, bh, rr);
  ctx.fillStyle = fill;
  ctx.fill();
  if (stroke && lineWidth > 0) {
    ctx.strokeStyle = stroke;
    ctx.lineWidth = lineWidth;
    ctx.stroke();
  }
  ctx.fillStyle = color;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, cx, cy + 1);
  ctx.restore();
  return { w: bw, h: bh };
}

function drawCard(ctx, lines, cx, cy, opts = {}) {
  const padX = opts.padX !== undefined ? opts.padX : 28;
  const padY = opts.padY !== undefined ? opts.padY : 16;
  const gap = opts.gap !== undefined ? opts.gap : 6;
  const radius = opts.radius !== undefined ? opts.radius : 18;
  const fill = opts.fill || 'rgba(15, 23, 42, 0.92)';
  const stroke = opts.stroke || '#38BDF8';
  const lineWidth = opts.lineWidth !== undefined ? opts.lineWidth : 2;
  const maxWidth = opts.maxWidth || 620;
  const family = opts.family || _defaultFamily;

  ctx.save();
  const limitW = maxWidth - padX * 2;
  const metrics = [];
  let maxW = 0;
  let totalH = 0;
  for (let i = 0; i < lines.length; i++) {
    const ln = typeof lines[i] === 'string' ? { text: lines[i] } : lines[i];
    const weight = ln.weight || 700;
    const baseSz = ln.size || 22;
    const sz = fitFont(ctx, ln.text, weight, baseSz, limitW, family);
    const tw = ctx.measureText(ln.text).width;
    const lh = Math.ceil(sz * 1.24);
    if (tw > maxW) maxW = tw;
    totalH += lh + (i > 0 ? gap : 0);
    metrics.push({ text: ln.text, sz, weight, color: ln.color || '#F8FAFC', lh });
  }
  const bw = Math.ceil(maxW + padX * 2);
  const bh = Math.ceil(totalH + padY * 2);
  rrect(ctx, cx - bw / 2, cy - bh / 2, bw, bh, radius);
  ctx.fillStyle = fill;
  ctx.fill();
  if (stroke && lineWidth > 0) {
    ctx.strokeStyle = stroke;
    ctx.lineWidth = lineWidth;
    ctx.stroke();
  }
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  let curY = cy - bh / 2 + padY;
  for (const m of metrics) {
    ctx.font = `${m.weight} ${m.sz}px "${family}", sans-serif`;
    ctx.fillStyle = m.color;
    ctx.fillText(m.text, cx, curY + m.lh / 2);
    curY += m.lh + gap;
  }
  ctx.restore();
  return { w: bw, h: bh };
}

function drawSubtitle(ctx, s, opts = {}) {
  const words = (s.caption && s.caption.words) ? s.caption.words : [];
  if (!words.length) return;

  const W = s.w || 720;
  const H = s.h || 1280;
  const isLandscape = W > H;
  const fontSize = opts.size || (isLandscape ? 36 : 40);
  const maxW = opts.maxWidth || (isLandscape ? Math.round(W * 0.72) : Math.round(W * 0.80));
  const yCenter = opts.y !== undefined ? opts.y : (isLandscape ? H - 108 : H - 230);
  const bgFill = opts.bgFill || 'rgba(6, 14, 25, 0.90)';
  const borderStroke = opts.borderStroke || 'rgba(56, 189, 248, 0.65)';
  const accentColor = opts.accentColor || '#FACC15';
  const textColor = opts.textColor || '#F8FAFC';
  const highlightBg = opts.highlightBg || 'rgba(250, 204, 21, 0.22)';
  const family = opts.family || _defaultFamily;

  ctx.save();
  ctx.font = `800 ${fontSize}px "${family}", sans-serif`;
  ctx.textBaseline = 'middle';
  ctx.textAlign = 'left';
  const spaceW = ctx.measureText(' ').width;

  const pages = [];
  let curLines = [[]];
  let curW = 0;
  for (let i = 0; i < words.length; i++) {
    const ww = ctx.measureText(words[i].text).width;
    const needed = curLines[curLines.length - 1].length === 0 ? ww : curW + spaceW + ww;
    if (needed <= maxW) {
      curLines[curLines.length - 1].push({ w: words[i], width: ww, idx: i });
      curW = needed;
    } else if (curLines.length < 2) {
      curLines.push([{ w: words[i], width: ww, idx: i }]);
      curW = ww;
    } else {
      pages.push(curLines);
      curLines = [[{ w: words[i], width: ww, idx: i }]];
      curW = ww;
    }
  }
  if (curLines[0].length > 0) pages.push(curLines);

  let activeIdx = -1;
  for (let j = 0; j < words.length; j++) {
    if (s.t >= words[j].at) activeIdx = j;
  }
  if (activeIdx < 0) {
    ctx.restore();
    return;
  }

  let page = pages[0];
  for (const pg of pages) {
    const fI = pg[0][0].idx;
    const lastLine = pg[pg.length - 1];
    const lI = lastLine[lastLine.length - 1].idx;
    if (activeIdx >= fI && activeIdx <= lI) {
      page = pg;
      break;
    }
  }

  const visLines = [];
  for (const line of page) {
    const lineVis = line.filter(it => s.t >= it.w.at);
    if (lineVis.length > 0) visLines.push(lineVis);
  }
  if (!visLines.length) {
    ctx.restore();
    return;
  }

  const lineH = Math.round(fontSize * 1.32);
  const padX = 24;
  const padY = 14;
  let visMaxW = 0;
  const lineWidths = visLines.map(ln => {
    const lw = ln.reduce((acc, it, idx) => acc + it.width + (idx > 0 ? spaceW : 0), 0);
    if (lw > visMaxW) visMaxW = lw;
    return lw;
  });

  const boxW = Math.ceil(Math.max(visMaxW + padX * 2, 120));
  const boxH = Math.ceil(visLines.length * lineH + padY * 2);
  const boxX = (W - boxW) / 2;
  const boxY = yCenter - boxH / 2;

  rrect(ctx, boxX, boxY, boxW, boxH, 18);
  ctx.fillStyle = bgFill;
  ctx.fill();
  ctx.strokeStyle = borderStroke;
  ctx.lineWidth = 2;
  ctx.stroke();

  for (let l = 0; l < visLines.length; l++) {
    const ln = visLines[l];
    let x = W / 2 - lineWidths[l] / 2;
    const y = boxY + padY + l * lineH + lineH / 2;
    for (const it of ln) {
      const isCur = it.idx === activeIdx && s.t <= it.w.end + 0.25;
      const popAge = Math.max(0, s.t - it.w.at);
      const wordScale = isCur ? (1.0 + 0.06 * Math.exp(-popAge * 10)) : 1.0;

      ctx.save();
      ctx.translate(x + it.width / 2, y);
      ctx.scale(wordScale, wordScale);
      if (isCur || it.w.key) {
        rrect(ctx, -it.width / 2 - 6, -fontSize * 0.52, it.width + 12, fontSize * 1.04, 8);
        ctx.fillStyle = highlightBg;
        ctx.fill();
      }
      ctx.lineWidth = 4.5;
      ctx.strokeStyle = 'rgba(4, 9, 16, 0.95)';
      ctx.textAlign = 'center';
      ctx.strokeText(it.w.text, 0, 0);
      ctx.fillStyle = (isCur || it.w.key) ? accentColor : textColor;
      ctx.fillText(it.w.text, 0, 0);
      ctx.restore();
      x += it.width + spaceW;
    }
  }
  ctx.restore();
}

function createSceneArg(t, dur, words, lw, lh, sfxCollector, voiceLevel = 0) {
  const randFn = (i) => {
    const x = Math.sin(i * 127.1 + 311.7) * 43758.5453;
    return x - Math.floor(x);
  };
  const cam = {
    apply: (ctx, opts = {}) => {
      const zoom = opts.zoom !== undefined ? opts.zoom : 1;
      const x = opts.x || 0;
      const y = opts.y || 0;
      const roll = opts.roll || 0;
      const shakeAmt = opts.shake || 0;
      const sx = shakeAmt ? (randFn(Math.floor(t * 30) * 7 + 1) - 0.5) * 2 * shakeAmt : 0;
      const sy = shakeAmt ? (randFn(Math.floor(t * 30) * 7 + 2) - 0.5) * 2 * shakeAmt : 0;
      ctx.translate(lw / 2 + sx, lh / 2 + sy);
      if (roll) ctx.rotate(roll);
      if (zoom !== 1) ctx.scale(zoom, zoom);
      ctx.translate(-lw / 2 - x, -lh / 2 - y);
    },
    push: (fromZoom, toZoom, progress) => lerp(fromZoom, toZoom, outCubic(progress)),
    pull: (fromZoom, toZoom, progress) => lerp(fromZoom, toZoom, outCubic(progress)),
    punch: (curT, atTime, strength = 0.14, pDur = 0.42) => {
      const dt = curT - atTime;
      if (dt < 0 || dt > pDur) return 1;
      const u = dt / pDur;
      return 1 + strength * Math.sin(u * Math.PI) * Math.exp(-u * 3.2);
    },
    shake: (curT, atTime, intensity = 10, sDur = 0.5) => {
      const dt = curT - atTime;
      if (dt < 0 || dt > sDur) return { dx: 0, dy: 0 };
      const decay = (1 - dt / sDur) * intensity;
      const f = Math.floor(curT * 30);
      return {
        dx: (randFn(f * 13 + 3) - 0.5) * 2 * decay,
        dy: (randFn(f * 13 + 5) - 0.5) * 2 * decay
      };
    },
    dutch: (deg, progress = 1) => (deg * Math.PI / 180) * clamp(progress, 0, 1)
  };

  const s = {
    t,
    dur,
    w: lw,
    h: lh,
    p: Math.min(1, dur > 0 ? t / dur : 1),
    voiceLevel: clamp(Number(voiceLevel) || 0, 0, 1),
    rand: randFn,
    caption: {
      text: words.map(w => w.text).join(' '),
      words,
      size: 42,
      maxWidth: Math.round(lw * 0.80)
    },
    sfx: (name, time, gain = 1, pitch = 1) => {
      if (sfxCollector) sfxCollector(name, time, gain, pitch);
    },
    cam,
    ease: {
      clamp,
      lerp,
      inCubic,
      outCubic,
      inOutCubic,
      outBack,
      smoothstep
    },
    ui: {
      rrect,
      fitFont,
      drawPill,
      drawCard,
      drawSubtitle: (ctx, opts) => drawSubtitle(ctx, s, opts)
    },
    icon: (ctx, name, cx, cy, size, color, lineWidth) =>
      drawIcon(ctx, name, cx, cy, size, color, lineWidth)
  };
  return s;
}

module.exports = {
  registerStudioFonts,
  compileScene,
  createSceneArg
};
