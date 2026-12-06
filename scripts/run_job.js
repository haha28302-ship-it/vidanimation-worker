/**
 * Multi-scene pipeline runner for Universal Motion Video Studio (vidanimation).
 * Supports:
 * - Aspect ratios: 9:16 (720x1280 -> 1080x1920) & 16:9 (1280x720 -> 1920x1080)
 * - Batch MMS_FA forced alignment (loads model once per job)
 * - Procedural SFX synthesis (audio_mix.py) + BGM auto-mix + -14 LUFS loudnorm
 * - Parallel Canvas 2D rendering with fast JPEG preview & crisp PNG master
 * - Hybrid scene types: canvas (default), image_motion, ai_video
 * - Optional 2D finishing presets (clean, hand_drawn_2d, editorial_grain)
 */
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawn, execFileSync } = require('child_process');
const { createCanvas } = require('@napi-rs/canvas');
const { validateScene } = require('./validate_scene');
const { isStrictFreeMode, getCanvasEngine, loadProjectEnv } = require('./config');
const { registerStudioFonts, compileScene, createSceneArg } = require('./scene_runtime');

const IS_WIN = process.platform === 'win32';
const ROOT = path.resolve(__dirname, '..');
const PYTHON = process.env.PYTHON_PATH || path.join(ROOT, '.venv', IS_WIN ? 'Scripts' : 'bin', IS_WIN ? 'python.exe' : 'python');
const MODEL = path.join(ROOT, 'models', 'id_ID-news_tts-medium.onnx');
const TTS_PY = path.join(__dirname, 'tts_synth.py');
const TTS_EDGE_PY = path.join(__dirname, 'tts_edge.py');
const TTS_GEMINI_PY = path.join(__dirname, 'tts_gemini.py');
const TTS_PREP_PY = path.join(__dirname, 'tts_voice_prep.py');
const NORMALIZER_PY = path.join(__dirname, 'text_normalizer.py');
const ALIGN_BATCH_PY = path.join(__dirname, 'align_batch.py');
const AUDIO_MIX_PY = path.join(__dirname, 'audio_mix.py');
const QA_VIDEO_PY = path.join(__dirname, 'qa_video.py');
const POSTPROCESS_PY = path.join(__dirname, 'media', 'postprocess.py');
const BURN_CAPTIONS_PY = path.join(__dirname, 'media', 'burn_captions.py');
const CHROME = process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const THREE_BUILD_DIR = path.join(ROOT, 'node_modules', 'three', 'build');
const THREE_JSM_DIR = path.join(ROOT, 'node_modules', 'three', 'examples', 'jsm');
const FONTS_DIR = path.join(ROOT, 'assets', 'fonts');

function resolveChromePath() {
  const candidates = [
    process.env.CHROME_PATH,
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    '/usr/bin/google-chrome',
    '/usr/bin/google-chrome-stable',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser'
  ].filter(Boolean);
  for (const p of candidates) {
    if (fs.existsSync(p)) return p;
  }
  return CHROME;
}

function resolveBlenderPath() {
  if (process.env.BLENDER_PATH && fs.existsSync(process.env.BLENDER_PATH)) {
    return process.env.BLENDER_PATH;
  }
  if (IS_WIN) {
    const base = 'C:\\Program Files\\Blender Foundation';
    if (fs.existsSync(base)) {
      const dirs = fs.readdirSync(base, { withFileTypes: true })
        .filter(d => d.isDirectory() && /^blender/i.test(d.name))
        .map(d => d.name)
        .sort()
        .reverse();
      for (const dir of dirs) {
        const exe = path.join(base, dir, 'blender.exe');
        if (fs.existsSync(exe)) return exe;
      }
    }
    return 'blender.exe';
  }
  const unixCandidates = [
    path.join(ROOT, '.blender', 'blender'),
    '/opt/blender/blender',
    '/usr/local/bin/blender',
    '/usr/bin/blender'
  ];
  for (const p of unixCandidates) {
    if (fs.existsSync(p)) return p;
  }
  return 'blender';
}

function buildFontFaceCss() {
  if (!fs.existsSync(FONTS_DIR)) return '';
  const rules = [];
  for (const file of fs.readdirSync(FONTS_DIR)) {
    if (!/\.(ttf|otf)$/i.test(file)) continue;
    const full = path.join(FONTS_DIR, file);
    if (fs.statSync(full).size < 1000) continue;
    const b64 = fs.readFileSync(full).toString('base64');
    const lower = file.toLowerCase();
    let specs = [];
    if (lower.includes('jetbrains')) {
      specs = [['JetBrainsMono', '100 900'], ['StudioMono', '100 900']];
    } else if (lower.includes('robotomono')) {
      specs = [['RobotoMono', '100 900'], ['StudioMono', '100 900']];
    } else if (lower.includes('poppins-extrabold')) {
      specs = [['Poppins', '800 900']];
    } else if (lower.includes('poppins-bold')) {
      specs = [['Poppins', '700']];
    } else if (lower.includes('baloo2')) {
      specs = [['Baloo2', '100 900']];
    } else if (lower.includes('bungee')) {
      specs = [['Bungee', '400 800']];
    } else if (lower.includes('fredoka')) {
      specs = [['Fredoka', '100 900']];
    } else if (lower.includes('nunito')) {
      specs = [['Nunito', '100 900']];
    } else if (lower.includes('plusjakarta')) {
      specs = [['Plus Jakarta Sans', '100 900'], ['PlusJakartaSans', '100 900'], ['StudioSans', '100 900'], ['Segoe UI', '100 900'], ['Arial', '100 900']];
    } else if (lower.includes('mono')) {
      specs = [['StudioMono', '100 900']];
    } else {
      specs = [['StudioSans', '100 900'], ['Segoe UI', '100 900'], ['Arial', '100 900']];
    }
    for (const [fam, weight] of specs) {
      rules.push(`@font-face { font-family: "${fam}"; src: url(data:font/ttf;base64,${b64}) format("truetype"); font-weight: ${weight}; font-style: normal; }`);
    }
  }
  return rules.join('\n');
}
const FFMPEG = process.env.FFMPEG_PATH || 'ffmpeg';
const FFPROBE = process.env.FFPROBE_PATH || 'ffprobe';
const FINAL_DIR = process.env.FINAL_OUTPUT_DIR || 'D:\\AG\\05_Output\\engine-vid\\Final';

function writeStatus(jobDir, patch) {
  const sf = path.join(jobDir, 'status.json');
  const cur = fs.existsSync(sf) ? JSON.parse(fs.readFileSync(sf, 'utf8')) : {};
  const next = { ...cur, ...patch, updated_at: new Date().toISOString() };
  fs.writeFileSync(sf, JSON.stringify(next, null, 2), 'utf8');
  return next;
}

function computeVoiceEnergy(wavPath, fps, frames) {
  const out = new Float32Array(frames);
  try {
    const buf = fs.readFileSync(wavPath);
    if (buf.toString('ascii', 0, 4) !== 'RIFF') return out;
    let offset = 12;
    let sampleRate = 22050;
    let channels = 1;
    let dataStart = -1;
    let dataSize = 0;
    while (offset + 8 <= buf.length) {
      const id = buf.toString('ascii', offset, offset + 4);
      const sz = buf.readUInt32LE(offset + 4);
      if (id === 'fmt ' && offset + 24 <= buf.length) {
        channels = buf.readUInt16LE(offset + 10);
        sampleRate = buf.readUInt32LE(offset + 12);
      } else if (id === 'data') {
        dataStart = offset + 8;
        dataSize = Math.min(sz, buf.length - dataStart);
        break;
      }
      offset += 8 + sz + (sz % 2);
    }
    if (dataStart < 0 || dataSize <= 0) return out;
    const totalSamples = Math.floor(dataSize / (2 * channels));
    const samplesPerFrame = Math.max(1, Math.floor(sampleRate / fps));
    let maxRms = 1e-4;
    const rawRms = new Float32Array(frames);
    for (let f = 0; f < frames; f++) {
      const s0 = f * samplesPerFrame;
      if (s0 >= totalSamples) break;
      const s1 = Math.min(totalSamples, s0 + samplesPerFrame);
      let sumSq = 0;
      let cnt = 0;
      for (let i = s0; i < s1; i++) {
        const sample = buf.readInt16LE(dataStart + i * 2 * channels) / 32768.0;
        sumSq += sample * sample;
        cnt++;
      }
      const rms = cnt ? Math.sqrt(sumSq / cnt) : 0;
      rawRms[f] = rms;
      if (rms > maxRms) maxRms = rms;
    }
    let prev = 0;
    for (let f = 0; f < frames; f++) {
      const norm = Math.min(1, rawRms[f] / (maxRms * 0.72));
      prev = norm > prev ? prev * 0.4 + norm * 0.6 : prev * 0.72 + norm * 0.28;
      out[f] = Math.round(prev * 1000) / 1000;
    }
  } catch (_) {}
  return out;
}

async function renderCanvasSceneSkia(jobDir, item, LW, LH, PW, PH, scale, fps, profile) {
  const { sid, sc, words, dur, wavPath } = item;
  const outMp4 = path.join(jobDir, `scene_${sid}.mp4`);
  const frames = Math.ceil(dur * fps);
  if (frames > fps * 120) throw new Error(`Scene ${sid} exceeds max frames (${frames})`);

  registerStudioFonts();
  const sceneFn = compileScene(sc.javascript_function);
  const canvas = createCanvas(PW, PH);
  const ctx = canvas.getContext('2d');
  const voiceEnergy = computeVoiceEnergy(wavPath, fps, frames);

  const sfxEvents = [];
  const sfxCollector = (name, time, gain = 1, pitch = 1) => {
    sfxEvents.push({ name, time, gain, pitch });
  };

  const renderFrame = (frameIdx, t, collectSfx) => {
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, PW, PH);
    ctx.save();
    ctx.scale(scale, scale);
    const vLvl = voiceEnergy[frameIdx] || 0;
    const sArg = createSceneArg(t, dur, words, LW, LH, collectSfx ? sfxCollector : null, vLvl);
    sceneFn(sArg, ctx);
    ctx.restore();
    return canvas.data();
  };

  const buf0 = renderFrame(0, 0, true);
  let sceneAudio = wavPath;
  if (sfxEvents.length > 0) {
    const sfxJson = path.join(jobDir, `scene_${sid}_sfx.json`);
    const mixedWav = path.join(jobDir, `scene_${sid}_mixed.wav`);
    fs.writeFileSync(sfxJson, JSON.stringify(sfxEvents, null, 2), 'utf8');
    execFileSync(PYTHON, [AUDIO_MIX_PY, 'scene-sfx', wavPath, sfxJson, String(dur), mixedWav], { stdio: 'pipe', windowsHide: true });
    sceneAudio = mixedWav;
  }

  const isPreview = profile === 'preview';
  const ffPreset = isPreview ? 'ultrafast' : 'slow';
  const ffCrf = isPreview ? '25' : '16';
  const ffAudioBitrate = isPreview ? '192k' : '256k';

  const ff = spawn(FFMPEG, [
    '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', `${PW}x${PH}`, '-framerate', String(fps), '-i', '-',
    '-i', sceneAudio,
    '-vf', `fps=${fps},format=yuv420p`,
    '-c:v', 'libx264', '-preset', ffPreset, '-crf', ffCrf, '-pix_fmt', 'yuv420p',
    '-c:a', 'aac', '-b:a', ffAudioBitrate, '-ar', '48000', '-af', 'apad', '-t', String(dur), '-movflags', '+faststart', outMp4
  ], { stdio: ['pipe', 'ignore', 'pipe'], windowsHide: true });

  let ffErr = '';
  ff.stderr.on('data', d => { ffErr += d.toString(); });

  if (!ff.stdin.write(buf0)) {
    await new Promise(r => ff.stdin.once('drain', r));
  }

  for (let i = 1; i < frames; i++) {
    const buf = renderFrame(i, i / fps, false);
    if (!ff.stdin.write(buf)) {
      await new Promise(r => ff.stdin.once('drain', r));
    }
    if (i % 15 === 0) {
      await new Promise(r => setImmediate(r));
    }
  }
  ff.stdin.end();
  const code = await new Promise(r => ff.on('close', r));
  if (code !== 0) throw new Error(`FFmpeg failed (${code}): ${ffErr.slice(-500)}`);
  return outMp4;
}

async function renderCanvasSceneChrome(browser, jobDir, item, LW, LH, PW, PH, scale, fps, profile) {
  const { sid, sc, words, dur, wavPath } = item;
  const outMp4 = path.join(jobDir, `scene_${sid}.mp4`);
  const frames = Math.ceil(dur * fps);
  if (frames > fps * 120) throw new Error(`Scene ${sid} exceeds max frames (${frames})`);

  const page = await browser.newPage();
  try {
    await page.setRequestInterception(true);
    page.on('request', r => (r.url().startsWith('data:') || r.url() === 'about:blank') ? r.continue() : r.abort());
    await page.setViewport({ width: PW, height: PH });
    await page.setContent(`<body style="margin:0"><canvas id="c" width="${PW}" height="${PH}"></canvas></body>`);
    await page.evaluate((code, words, dur, lw) => {
      window.__scene = new Function('return (' + code + ')')();
      window.__ctx = document.getElementById('c').getContext('2d');
      window.__sfxEvents = [];
      window.__collecting = true;
      window.__mk = (t) => ({
        t,
        dur,
        p: Math.min(1, t / dur),
        rand: (i) => { const x = Math.sin(i * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); },
        caption: { text: words.map(w => w.text).join(' '), words, size: 44, maxWidth: Math.round(lw * 0.83) },
        sfx: (name, time, gain = 1, pitch = 1) => {
          if (window.__collecting) window.__sfxEvents.push({ name, time, gain, pitch });
        }
      });
    }, sc.javascript_function, words, dur, LW);

    const isPreview = profile === 'preview';
    const ffPreset = isPreview ? 'veryfast' : 'medium';
    const ffCrf = isPreview ? '23' : '18';

    // Render frame 0 first so we collect sfxEvents before spawning FFmpeg
    const frame0 = await page.evaluate((pw, ph, scScale) => {
      window.__collecting = true;
      const ctx = window.__ctx;
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, pw, ph);
      ctx.save();
      ctx.scale(scScale, scScale);
      window.__scene(window.__mk(0), ctx);
      ctx.restore();
      const dataUrl = document.getElementById('c').toDataURL('image/png');
      return { b64: dataUrl.split(',')[1], sfx: window.__sfxEvents };
    }, PW, PH, scale);

    let sceneAudio = wavPath;
    if (frame0.sfx && frame0.sfx.length > 0) {
      const sfxJson = path.join(jobDir, `scene_${sid}_sfx.json`);
      const mixedWav = path.join(jobDir, `scene_${sid}_mixed.wav`);
      fs.writeFileSync(sfxJson, JSON.stringify(frame0.sfx, null, 2), 'utf8');
      execFileSync(PYTHON, [AUDIO_MIX_PY, 'scene-sfx', wavPath, sfxJson, String(dur), mixedWav], { stdio: 'pipe', windowsHide: true });
      sceneAudio = mixedWav;
    }

    const ff = spawn(FFMPEG, [
      '-y', '-f', 'image2pipe', '-vcodec', 'png', '-framerate', String(fps), '-i', '-', '-i', sceneAudio,
      '-vf', 'format=yuv420p', '-r', String(fps),
      '-c:v', 'libx264', '-preset', ffPreset, '-crf', ffCrf, '-pix_fmt', 'yuv420p',
      '-c:a', 'aac', '-b:a', '192k', '-af', 'apad', '-t', String(dur), '-movflags', '+faststart', outMp4
    ], { stdio: ['pipe', 'ignore', 'pipe'], windowsHide: true });

    let ffErr = '';
    ff.stderr.on('data', d => { ffErr += d.toString(); });

    if (!ff.stdin.write(Buffer.from(frame0.b64, 'base64'))) {
      await new Promise(r => ff.stdin.once('drain', r));
    }

    for (let i = 1; i < frames; i++) {
      const b64 = await page.evaluate((t, pw, ph, scScale) => {
        window.__collecting = false;
        const ctx = window.__ctx;
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        ctx.clearRect(0, 0, pw, ph);
        ctx.save();
        ctx.scale(scScale, scScale);
        window.__scene(window.__mk(t), ctx);
        ctx.restore();
        return document.getElementById('c').toDataURL('image/png').split(',')[1];
      }, i / fps, PW, PH, scale);
      if (!ff.stdin.write(Buffer.from(b64, 'base64'))) {
        await new Promise(r => ff.stdin.once('drain', r));
      }
    }
    ff.stdin.end();
    const code = await new Promise(r => ff.on('close', r));
    if (code !== 0) throw new Error(`FFmpeg failed (${code}): ${ffErr.slice(-500)}`);
    return outMp4;
  } finally {
    await page.close();
  }
}

async function renderThreeDScene(browser, jobDir, item, LW, LH, PW, PH, scale, fps, profile) {
  const { sid, sc, words, dur, wavPath } = item;
  const outMp4 = path.join(jobDir, `scene_${sid}.mp4`);
  const frames = Math.ceil(dur * fps);
  if (frames > fps * 120) throw new Error(`Scene ${sid} exceeds max frames (${frames})`);
  if (!fs.existsSync(path.join(THREE_BUILD_DIR, 'three.module.js'))) {
    throw new Error('Three.js is not installed in node_modules/three/build');
  }

  const page = await browser.newPage();
  try {
    await page.setRequestInterception(true);
    const fontCss = buildFontFaceCss();
    const htmlDoc = `<!doctype html><html><head><style>
      ${fontCss}
      body { margin: 0; overflow: hidden; background: #000; }
    </style></head><body>
      <canvas id="gl" width="${PW}" height="${PH}" style="display:none"></canvas>
      <canvas id="hud" width="${PW}" height="${PH}" style="display:none"></canvas>
      <canvas id="out" width="${PW}" height="${PH}"></canvas>
      <script type="module">
        import * as THREE from 'https://vidanimation.local/three/three.module.js';
        window.__THREE = THREE;
        window.__threeReady = true;
      </script>
    </body></html>`;

    page.on('request', r => {
      const url = r.url();
      if (url === 'https://vidanimation.local/index.html') {
        return r.respond({
          status: 200,
          contentType: 'text/html; charset=utf-8',
          body: htmlDoc
        });
      }
      if (url.startsWith('data:') || url === 'about:blank') return r.continue();
      if (url.startsWith('https://vidanimation.local/three/')) {
        const fname = url.slice('https://vidanimation.local/three/'.length).split('?')[0];
        if (/^[a-zA-Z0-9._-]+\.js$/.test(fname)) {
          const filePath = path.join(THREE_BUILD_DIR, fname);
          if (fs.existsSync(filePath)) {
            return r.respond({
              status: 200,
              headers: { 'Access-Control-Allow-Origin': '*' },
              contentType: 'application/javascript; charset=utf-8',
              body: fs.readFileSync(filePath)
            });
          }
        }
      }
      return r.abort();
    });

    await page.setViewport({ width: PW, height: PH, deviceScaleFactor: 1 });
    await page.goto('https://vidanimation.local/index.html', { waitUntil: 'domcontentloaded' });

    await page.waitForFunction(() => window.__threeReady === true, { timeout: 15000 });
    await page.evaluate(() => document.fonts.ready);

    await page.evaluate((code, wordsArg, durArg, lwArg, lhArg, pwArg, phArg, scScale) => {
      const THREE = window.__THREE;
      const glCanvas = document.getElementById('gl');
      const hudCanvas = document.getElementById('hud');
      const outCanvas = document.getElementById('out');
      const hudCtx = hudCanvas.getContext('2d');
      const outCtx = outCanvas.getContext('2d');

      const renderer = new THREE.WebGLRenderer({ canvas: glCanvas, antialias: true, alpha: false, preserveDrawingBuffer: true });
      renderer.setSize(pwArg, phArg, false);
      renderer.shadowMap.enabled = true;
      renderer.shadowMap.type = THREE.PCFSoftShadowMap;
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.05;

      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(45, lwArg / lhArg, 0.1, 200);
      camera.position.set(0, 2, 6);

      const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
      const lerp = (a, b, t) => a + (b - a) * t;
      const inCubic = (x) => { const u = clamp(x, 0, 1); return u * u * u; };
      const outCubic = (x) => { const u = clamp(x, 0, 1); return 1 - Math.pow(1 - u, 3); };
      const inOutCubic = (x) => { const u = clamp(x, 0, 1); return u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2; };
      const outBack = (x) => { const u = clamp(x, 0, 1); const c1 = 1.70158; const c3 = c1 + 1; return 1 + c3 * Math.pow(u - 1, 3) + c1 * Math.pow(u - 1, 2); };
      const smoothstep = (e0, e1, x) => { const t = clamp((x - e0) / (e1 - e0 || 1), 0, 1); return t * t * (3 - 2 * t); };

      const rrect = (ctx, x, y, w, h, r) => {
        const rr = Math.max(0, Math.min(r, w / 2, h / 2));
        ctx.beginPath();
        ctx.moveTo(x + rr, y);
        ctx.arcTo(x + w, y, x + w, y + h, rr);
        ctx.arcTo(x + w, y + h, x, y + h, rr);
        ctx.arcTo(x, y + h, x, y, rr);
        ctx.arcTo(x, y, x + w, y, rr);
        ctx.closePath();
      };
      const fitFont = (ctx, text, weight, baseSize, maxW, family) => {
        const fam = family || 'StudioSans';
        let sz = baseSize;
        ctx.font = `${weight} ${sz}px "${fam}", sans-serif`;
        while (sz > 12 && ctx.measureText(text).width > maxW) {
          sz -= 1;
          ctx.font = `${weight} ${sz}px "${fam}", sans-serif`;
        }
        return sz;
      };
      const drawPill = (ctx, text, cx, cy, opts = {}) => {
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
        const family = opts.family || 'StudioSans';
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
      };
      const drawCard = (ctx, lines, cx, cy, opts = {}) => {
        const padX = opts.padX !== undefined ? opts.padX : 28;
        const padY = opts.padY !== undefined ? opts.padY : 16;
        const gap = opts.gap !== undefined ? opts.gap : 6;
        const radius = opts.radius !== undefined ? opts.radius : 18;
        const fill = opts.fill || 'rgba(15, 23, 42, 0.92)';
        const stroke = opts.stroke || '#38BDF8';
        const lineWidth = opts.lineWidth !== undefined ? opts.lineWidth : 2;
        const maxWidth = opts.maxWidth || 620;
        const family = opts.family || 'StudioSans';
        ctx.save();
        const limitW = maxWidth - padX * 2;
        const metrics = [];
        let maxW = 0, totalH = 0;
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
      };
      const drawSubtitle = (ctx, sObj, opts = {}) => {
        const wList = (sObj.caption && sObj.caption.words) ? sObj.caption.words : [];
        if (!wList.length) return;
        const W = sObj.w || 720, H = sObj.h || 1280;
        const isLandscape = W > H;
        const fontSize = opts.size || (isLandscape ? 36 : 40);
        const maxW = opts.maxWidth || (isLandscape ? Math.round(W * 0.72) : Math.round(W * 0.80));
        const yCenter = opts.y !== undefined ? opts.y : (isLandscape ? H - 108 : H - 230);
        const bgFill = opts.bgFill || 'rgba(6, 14, 25, 0.90)';
        const borderStroke = opts.borderStroke || 'rgba(56, 189, 248, 0.65)';
        const accentColor = opts.accentColor || '#FACC15';
        const textColor = opts.textColor || '#F8FAFC';
        const highlightBg = opts.highlightBg || 'rgba(250, 204, 21, 0.22)';
        const family = opts.family || 'StudioSans';
        ctx.save();
        ctx.font = `800 ${fontSize}px "${family}", sans-serif`;
        ctx.textBaseline = 'middle';
        ctx.textAlign = 'left';
        const spaceW = ctx.measureText(' ').width;
        const pages = [];
        let curLines = [[]], curW = 0;
        for (let i = 0; i < wList.length; i++) {
          const ww = ctx.measureText(wList[i].text).width;
          const needed = curLines[curLines.length - 1].length === 0 ? ww : curW + spaceW + ww;
          if (needed <= maxW) { curLines[curLines.length - 1].push({ w: wList[i], width: ww, idx: i }); curW = needed; }
          else if (curLines.length < 2) { curLines.push([{ w: wList[i], width: ww, idx: i }]); curW = ww; }
          else { pages.push(curLines); curLines = [[{ w: wList[i], width: ww, idx: i }]]; curW = ww; }
        }
        if (curLines[0].length > 0) pages.push(curLines);
        let activeIdx = -1;
        for (let j = 0; j < wList.length; j++) { if (sObj.t >= wList[j].at) activeIdx = j; }
        if (activeIdx < 0) { ctx.restore(); return; }
        let page = pages[0];
        for (const pg of pages) {
          const fI = pg[0][0].idx, lastLine = pg[pg.length - 1], lI = lastLine[lastLine.length - 1].idx;
          if (activeIdx >= fI && activeIdx <= lI) { page = pg; break; }
        }
        const visLines = [];
        for (const line of page) { const lineVis = line.filter(it => sObj.t >= it.w.at); if (lineVis.length > 0) visLines.push(lineVis); }
        if (!visLines.length) { ctx.restore(); return; }
        const lineH = Math.round(fontSize * 1.32), padX = 24, padY = 14;
        let visMaxW = 0;
        const lineWidths = visLines.map(ln => {
          const lw = ln.reduce((acc, it, idx) => acc + it.width + (idx > 0 ? spaceW : 0), 0);
          if (lw > visMaxW) visMaxW = lw;
          return lw;
        });
        const boxW = Math.ceil(Math.max(visMaxW + padX * 2, 120));
        const boxH = Math.ceil(visLines.length * lineH + padY * 2);
        const boxX = (W - boxW) / 2, boxY = yCenter - boxH / 2;
        rrect(ctx, boxX, boxY, boxW, boxH, 18);
        ctx.fillStyle = bgFill; ctx.fill();
        ctx.strokeStyle = borderStroke; ctx.lineWidth = 2; ctx.stroke();
        for (let l = 0; l < visLines.length; l++) {
          const ln = visLines[l];
          let x = W / 2 - lineWidths[l] / 2;
          const y = boxY + padY + l * lineH + lineH / 2;
          for (const it of ln) {
            const isCur = it.idx === activeIdx && sObj.t <= it.w.end + 0.25;
            const popAge = Math.max(0, sObj.t - it.w.at);
            const wordScale = isCur ? (1.0 + 0.06 * Math.exp(-popAge * 10)) : 1.0;
            ctx.save();
            ctx.translate(x + it.width / 2, y);
            ctx.scale(wordScale, wordScale);
            if (isCur || it.w.key) {
              rrect(ctx, -it.width / 2 - 6, -fontSize * 0.52, it.width + 12, fontSize * 1.04, 8);
              ctx.fillStyle = highlightBg; ctx.fill();
            }
            ctx.lineWidth = 4.5; ctx.strokeStyle = 'rgba(4, 9, 16, 0.95)'; ctx.textAlign = 'center';
            ctx.strokeText(it.w.text, 0, 0);
            ctx.fillStyle = (isCur || it.w.key) ? accentColor : textColor;
            ctx.fillText(it.w.text, 0, 0);
            ctx.restore();
            x += it.width + spaceW;
          }
        }
        ctx.restore();
      };

      const makeSprite = (pxW, pxH, worldW, worldH, drawFn, opts = {}) => {
        const c = document.createElement('canvas');
        c.width = pxW;
        c.height = pxH;
        const c2d = c.getContext('2d');
        if (typeof drawFn === 'function') drawFn(c2d, pxW, pxH);
        const tex = new THREE.CanvasTexture(c);
        tex.colorSpace = THREE.SRGBColorSpace;
        tex.needsUpdate = true;
        const alphaTest = opts.alphaTest !== undefined ? opts.alphaTest : 0.45;
        const mat = new THREE.MeshBasicMaterial({
          map: tex,
          transparent: true,
          alphaTest,
          side: THREE.DoubleSide
        });
        const geo = new THREE.PlaneGeometry(worldW, worldH);
        const mesh = new THREE.Mesh(geo, mat);
        mesh.castShadow = opts.castShadow !== false;
        mesh.receiveShadow = false;
        mesh.customDepthMaterial = new THREE.MeshDepthMaterial({
          depthPacking: THREE.RGBADepthPacking,
          map: tex,
          alphaTest
        });
        mesh.userData.__spriteCanvas = c;
        mesh.userData.__spriteCtx = c2d;
        mesh.userData.__spriteTex = tex;
        return mesh;
      };

      const updateSprite = (mesh, drawFn) => {
        const c = mesh && mesh.userData && mesh.userData.__spriteCanvas;
        const c2d = mesh && mesh.userData && mesh.userData.__spriteCtx;
        const tex = mesh && mesh.userData && mesh.userData.__spriteTex;
        if (!c || !c2d || !tex) return;
        c2d.clearRect(0, 0, c.width, c.height);
        if (typeof drawFn === 'function') drawFn(c2d, c.width, c.height);
        tex.needsUpdate = true;
      };

      window.__scene = new Function('return (' + code + ')')();
      window.__sfxEvents = [];
      window.__collecting = true;
      window.__renderer = renderer;
      window.__threeScene = scene;
      window.__camera = camera;
      window.__hudCtx = hudCtx;
      window.__outCtx = outCtx;
      window.__glCanvas = glCanvas;
      window.__hudCanvas = hudCanvas;
      window.__outCanvas = outCanvas;
      window.__api = {
        THREE,
        scene,
        camera,
        renderer,
        hud: hudCtx,
        state: {},
        width: pwArg,
        height: phArg,
        lw: lwArg,
        lh: lhArg,
        scale: scScale,
        makeSprite,
        updateSprite
      };
      window.__mk = (t) => {
        const sObj = {
          t,
          dur: durArg,
          w: lwArg,
          h: lhArg,
          p: Math.min(1, durArg > 0 ? t / durArg : 1),
          rand: (i) => { const x = Math.sin(i * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); },
          caption: { text: wordsArg.map(w => w.text).join(' '), words: wordsArg, size: 42, maxWidth: Math.round(lwArg * 0.80) },
          sfx: (name, time, gain = 1, pitch = 1) => {
            if (window.__collecting) window.__sfxEvents.push({ name, time, gain, pitch });
          },
          ease: { clamp, lerp, inCubic, outCubic, inOutCubic, outBack, smoothstep },
          ui: {
            rrect,
            fitFont,
            drawPill,
            drawCard,
            drawSubtitle: (ctx, opts) => drawSubtitle(ctx, sObj, opts)
          }
        };
        return sObj;
      };
    }, sc.javascript_function, words, dur, LW, LH, PW, PH, scale);

    const isPreview = profile === 'preview';
    const ffPreset = isPreview ? 'ultrafast' : 'slow';
    const ffCrf = isPreview ? '25' : '16';
    const ffAudioBitrate = isPreview ? '192k' : '256k';

    const frame0 = await page.evaluate((pw, ph, scScale) => {
      window.__collecting = true;
      const hudCtx = window.__hudCtx;
      hudCtx.setTransform(1, 0, 0, 1, 0, 0);
      hudCtx.clearRect(0, 0, pw, ph);
      hudCtx.save();
      hudCtx.scale(scScale, scScale);
      window.__scene(window.__mk(0), window.__api);
      hudCtx.restore();
      window.__renderer.render(window.__threeScene, window.__camera);
      window.__outCtx.clearRect(0, 0, pw, ph);
      window.__outCtx.drawImage(window.__glCanvas, 0, 0);
      window.__outCtx.drawImage(window.__hudCanvas, 0, 0);
      const dataUrl = window.__outCanvas.toDataURL('image/png');
      return { b64: dataUrl.split(',')[1], sfx: window.__sfxEvents };
    }, PW, PH, scale);

    let sceneAudio = wavPath;
    if (frame0.sfx && frame0.sfx.length > 0) {
      const sfxJson = path.join(jobDir, `scene_${sid}_sfx.json`);
      const mixedWav = path.join(jobDir, `scene_${sid}_mixed.wav`);
      fs.writeFileSync(sfxJson, JSON.stringify(frame0.sfx, null, 2), 'utf8');
      execFileSync(PYTHON, [AUDIO_MIX_PY, 'scene-sfx', wavPath, sfxJson, String(dur), mixedWav], { stdio: 'pipe', windowsHide: true });
      sceneAudio = mixedWav;
    }

    const ff = spawn(FFMPEG, [
      '-y', '-f', 'image2pipe', '-vcodec', 'png', '-framerate', String(fps), '-i', '-', '-i', sceneAudio,
      '-vf', 'format=yuv420p', '-r', String(fps),
      '-c:v', 'libx264', '-preset', ffPreset, '-crf', ffCrf, '-pix_fmt', 'yuv420p',
      '-c:a', 'aac', '-b:a', ffAudioBitrate, '-ar', '48000', '-af', 'apad', '-t', String(dur), '-movflags', '+faststart', outMp4
    ], { stdio: ['pipe', 'ignore', 'pipe'], windowsHide: true });

    let ffErr = '';
    ff.stderr.on('data', d => { ffErr += d.toString(); });

    if (!ff.stdin.write(Buffer.from(frame0.b64, 'base64'))) {
      await new Promise(r => ff.stdin.once('drain', r));
    }

    for (let i = 1; i < frames; i++) {
      const b64 = await page.evaluate((t, pw, ph, scScale) => {
        window.__collecting = false;
        const hudCtx = window.__hudCtx;
        hudCtx.setTransform(1, 0, 0, 1, 0, 0);
        hudCtx.clearRect(0, 0, pw, ph);
        hudCtx.save();
        hudCtx.scale(scScale, scScale);
        window.__scene(window.__mk(t), window.__api);
        hudCtx.restore();
        window.__renderer.render(window.__threeScene, window.__camera);
        window.__outCtx.clearRect(0, 0, pw, ph);
        window.__outCtx.drawImage(window.__glCanvas, 0, 0);
        window.__outCtx.drawImage(window.__hudCanvas, 0, 0);
        return window.__outCanvas.toDataURL('image/png').split(',')[1];
      }, i / fps, PW, PH, scale);
      if (!ff.stdin.write(Buffer.from(b64, 'base64'))) {
        await new Promise(r => ff.stdin.once('drain', r));
      }
    }
    ff.stdin.end();
    const code = await new Promise(r => ff.on('close', r));
    if (code !== 0) throw new Error(`FFmpeg failed (${code}): ${ffErr.slice(-500)}`);
    return outMp4;
  } finally {
    await page.close();
  }
}

function maybeBurnSceneCaptions(jobDir, sid, srcMp4, wordsPath, captionStyle, fps) {
  if (!captionStyle || captionStyle === 'none') return srcMp4;
  const outMp4 = path.join(jobDir, `scene_${sid}_captioned.mp4`);
  execFileSync(PYTHON, [
    BURN_CAPTIONS_PY,
    '--video', srcMp4,
    '--words', wordsPath,
    '--out', outMp4,
    '--style', captionStyle,
    '--fonts-dir', FONTS_DIR,
    '--fps', String(fps)
  ], { stdio: 'pipe', windowsHide: true });
  return outMp4;
}

function mixSceneExplicitSfx(jobDir, sid, wavPath, sfxList, dur) {
  if (!Array.isArray(sfxList) || sfxList.length === 0) return wavPath;
  const sfxJson = path.join(jobDir, `scene_${sid}_sfx.json`);
  const mixedWav = path.join(jobDir, `scene_${sid}_mixed.wav`);
  fs.writeFileSync(sfxJson, JSON.stringify(sfxList, null, 2), 'utf8');
  execFileSync(PYTHON, [AUDIO_MIX_PY, 'scene-sfx', wavPath, sfxJson, String(dur), mixedWav], { stdio: 'pipe', windowsHide: true });
  return mixedWav;
}

async function spawnBlenderAsync(blenderBin, args, logPath, isLocalWin) {
  const logStream = fs.createWriteStream(logPath, { flags: 'w' });
  await new Promise((resolve, reject) => {
    const child = spawn(blenderBin, args, { stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true });
    if (isLocalWin && child.pid) {
      try {
        os.setPriority(child.pid, os.constants.priority.PRIORITY_BELOW_NORMAL);
      } catch (_) {}
    }
    let tail = '';
    const onData = (chunk) => {
      const s = chunk.toString();
      logStream.write(s);
      tail = (tail + s).slice(-2500);
    };
    child.stdout.on('data', onData);
    child.stderr.on('data', onData);
    child.on('error', (err) => {
      logStream.end();
      reject(new Error(`Blender spawn failed (${blenderBin}): ${err.message}`));
    });
    child.on('close', (code) => {
      logStream.end();
      if (code !== 0) {
        reject(new Error(`Blender exited with code ${code}. Tail:\n${tail}`));
      } else {
        resolve();
      }
    });
  });
}

function prepareBlenderSceneFiles(jobDir, item, PW, PH, fps, project) {
  const { sid, sc, words, wordsPath, dur, wavPath } = item;
  const frames = Math.ceil(dur * fps);
  if (frames > fps * 120) throw new Error(`Scene ${sid} exceeds max frames (${frames})`);

  let scriptPath = sc.blender_script_path || '';
  if (sc.blender_script) {
    scriptPath = path.join(jobDir, `scene_${sid}_blender.py`);
    fs.writeFileSync(scriptPath, sc.blender_script, 'utf8');
  }
  if (!scriptPath || !fs.existsSync(scriptPath)) {
    throw new Error(`Scene ${sid} (blender_py) missing blender_script or valid blender_script_path`);
  }

  const previewStillsOnly = Boolean(sc.preview_stills_only || (project.output && project.output.preview_stills_only));
  const renderScale = Number(sc.render_scale) || (previewStillsOnly ? 0.5 : 1.0);
  const renderW = Math.max(2, Math.round(PW * renderScale) & ~1);
  const renderH = Math.max(2, Math.round(PH * renderScale) & ~1);

  let stillFrames = [];
  if (previewStillsOnly) {
    if (Array.isArray(sc.still_frames) && sc.still_frames.length > 0) {
      stillFrames = sc.still_frames.map(n => Math.max(0, Math.min(frames - 1, Math.round(Number(n)))));
    } else {
      const count = Math.min(6, Math.max(1, frames));
      for (let k = 0; k < count; k++) {
        stillFrames.push(count === 1 ? 0 : Math.round((k * (frames - 1)) / (count - 1)));
      }
      stillFrames = Array.from(new Set(stillFrames));
    }
  }

  const outFramesDir = path.join(jobDir, `scene_${sid}_frames`);
  fs.mkdirSync(outFramesDir, { recursive: true });
  const voiceEnergy = Array.from(computeVoiceEnergy(wavPath, fps, frames));
  const alignedRaw = JSON.parse(fs.readFileSync(wordsPath, 'utf8'));

  const metaPath = path.join(jobDir, `scene_${sid}_blender_meta.json`);
  const meta = {
    scene_id: sid,
    width: renderW,
    height: renderH,
    target_width: PW,
    target_height: PH,
    fps,
    duration: dur,
    frames,
    words: alignedRaw.words || words,
    voiceEnergy,
    out_frames_dir: outFramesDir,
    render_engine: sc.render_engine || 'CYCLES',
    samples: Number(sc.samples) || (previewStillsOnly ? 20 : 28),
    preview_stills_only: previewStillsOnly,
    still_frames: stillFrames,
    style: project.style || {},
    scene: {
      scene_id: sid,
      text: sc.text,
      visual_brief: sc.visual_brief || '',
      style_notes: sc.style_notes || ''
    },
    assets_dir: process.env.ENGINE_VID_ASSETS_DIR || 'D:\\AG\\03_Resources\\EngineVid-Assets'
  };
  fs.writeFileSync(metaPath, JSON.stringify(meta, null, 2), 'utf8');
  return { scriptPath, metaPath, meta, outFramesDir, frames, previewStillsOnly };
}

async function renderBlenderScene(jobDir, item, PW, PH, fps, profile, project, captionStyle, skipIfFramesReady = false) {
  const { sid, sc, wordsPath, dur, wavPath } = item;
  const rawMp4 = path.join(jobDir, `scene_${sid}_raw.mp4`);
  const outMp4 = path.join(jobDir, `scene_${sid}.mp4`);
  const prep = prepareBlenderSceneFiles(jobDir, item, PW, PH, fps, project);
  const { scriptPath, metaPath, outFramesDir, frames, previewStillsOnly } = prep;

  let framesReady = false;
  if (skipIfFramesReady && !previewStillsOnly) {
    let missing = 0;
    for (let f = 0; f < frames; f++) {
      if (!fs.existsSync(path.join(outFramesDir, `frame_${String(f).padStart(5, '0')}.png`))) {
        missing++;
      }
    }
    if (missing === 0) {
      framesReady = true;
    } else if (missing < frames) {
      throw new Error(`Scene ${sid} (--resume-after-prep) missing ${missing}/${frames} rendered PNG frames in ${outFramesDir}`);
    }
  }

  if (!framesReady) {
    const blenderBin = resolveBlenderPath();
    const isLocalWin = IS_WIN && process.env.CI !== 'true';
    const args = ['--background', '--factory-startup', '--python-exit-code', '1'];
    if (isLocalWin) {
      const threads = Math.max(1, Number(sc.threads || process.env.BLENDER_THREADS || 8));
      args.push('--threads', String(threads));
    }
    args.push('--python', scriptPath, '--', metaPath);
    const logPath = path.join(jobDir, `scene_${sid}_blender.log`);
    await spawnBlenderAsync(blenderBin, args, logPath, isLocalWin);
  }

  const sceneAudio = mixSceneExplicitSfx(jobDir, sid, wavPath, sc.sfx, dur);
  const isPreview = profile === 'preview' || previewStillsOnly;
  const ffPreset = isPreview ? 'ultrafast' : 'slow';
  const ffCrf = isPreview ? '25' : '16';
  const ffAudioBitrate = isPreview ? '192k' : '256k';

  if (previewStillsOnly) {
    const pngs = fs.readdirSync(outFramesDir)
      .filter(f => f.toLowerCase().endsWith('.png'))
      .sort()
      .map(f => path.join(outFramesDir, f));
    if (!pngs.length) {
      throw new Error(`Scene ${sid} (blender_py preview_stills_only) produced no PNG stills in ${outFramesDir}`);
    }
    const gridOut = path.join(jobDir, `scene_${sid}_preview_stills.png`);
    const gridPy = [
      'import sys, math',
      'from PIL import Image, ImageDraw',
      'paths = sys.argv[2:]',
      'imgs = [Image.open(p).convert("RGB") for p in paths]',
      'w, h = imgs[0].size',
      'cols = min(3, len(imgs)); rows = math.ceil(len(imgs) / cols)',
      'canvas = Image.new("RGB", (cols * w, rows * h), (15, 23, 42))',
      'draw = ImageDraw.Draw(canvas)',
      'for idx, (im, p) in enumerate(zip(imgs, paths)):',
      '    r, c = divmod(idx, cols)',
      '    canvas.paste(im, (c * w, r * h))',
      '    draw.rectangle([c * w + 8, r * h + 8, c * w + 170, r * h + 38], fill=(0, 0, 0))',
      '    draw.text((c * w + 16, r * h + 14), p.split("\\\\")[-1].split("/")[-1], fill=(250, 204, 21))',
      'canvas.save(sys.argv[1])'
    ].join('\n');
    try {
      execFileSync(PYTHON, ['-c', gridPy, gridOut, ...pngs], { stdio: 'pipe', windowsHide: true });
    } catch (_) {}

    const perDur = Math.max(0.25, dur / pngs.length);
    const listTxt = path.join(jobDir, `scene_${sid}_stills_concat.txt`);
    const lines = [];
    for (const p of pngs) {
      lines.push(`file '${path.resolve(p).replace(/\\/g, '/')}'`);
      lines.push(`duration ${perDur.toFixed(4)}`);
    }
    lines.push(`file '${path.resolve(pngs[pngs.length - 1]).replace(/\\/g, '/')}'`);
    fs.writeFileSync(listTxt, lines.join('\n'), 'utf8');

    execFileSync(FFMPEG, [
      '-y', '-f', 'concat', '-safe', '0', '-i', listTxt, '-i', sceneAudio,
      '-vf', `scale=${PW}:${PH}:force_original_aspect_ratio=decrease,pad=${PW}:${PH}:(ow-iw)/2:(oh-ih)/2,fps=${fps},format=yuv420p`,
      '-t', String(dur),
      '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '24', '-pix_fmt', 'yuv420p',
      '-c:a', 'aac', '-b:a', ffAudioBitrate, '-ar', '48000', '-af', 'apad', '-movflags', '+faststart', outMp4
    ], { stdio: 'pipe', windowsHide: true });
    return outMp4;
  }

  const framePattern = path.join(outFramesDir, 'frame_%05d.png');
  execFileSync(FFMPEG, [
    '-y', '-framerate', String(fps), '-start_number', '0', '-i', framePattern, '-i', sceneAudio,
    '-vf', `scale=${PW}:${PH}:flags=lanczos:force_original_aspect_ratio=increase,crop=${PW}:${PH},fps=${fps},format=yuv420p`,
    '-t', String(dur),
    '-c:v', 'libx264', '-preset', ffPreset, '-crf', ffCrf, '-pix_fmt', 'yuv420p',
    '-c:a', 'aac', '-b:a', ffAudioBitrate, '-ar', '48000', '-af', 'apad', '-movflags', '+faststart', rawMp4
  ], { stdio: 'pipe', windowsHide: true });
  const captioned = maybeBurnSceneCaptions(jobDir, sid, rawMp4, wordsPath, sc.caption_style || captionStyle, fps);
  if (captioned !== outMp4) fs.copyFileSync(captioned, outMp4);
  return outMp4;
}

function getMimeType(filePath) {
  const ext = path.extname(filePath).toLowerCase();
  const map = {
    '.html': 'text/html; charset=utf-8',
    '.js': 'application/javascript; charset=utf-8',
    '.mjs': 'application/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.json': 'application/json; charset=utf-8',
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.svg': 'image/svg+xml',
    '.glb': 'model/gltf-binary',
    '.gltf': 'model/gltf+json',
    '.hdr': 'application/octet-stream',
    '.bin': 'application/octet-stream'
  };
  return map[ext] || 'application/octet-stream';
}

function safeResolveUnder(baseDir, relPath) {
  const clean = relPath.replace(/^\/+/, '').split('?')[0];
  const resolved = path.resolve(baseDir, clean);
  const normBase = path.resolve(baseDir) + path.sep;
  if (resolved !== path.resolve(baseDir) && !resolved.startsWith(normBase)) {
    return null;
  }
  return resolved;
}

async function renderDeep3DHtmlScene(browser, jobDir, item, LW, LH, PW, PH, scale, fps, profile, project) {
  const { sid, sc, words, wordsPath, dur, wavPath } = item;
  const outMp4 = path.join(jobDir, `scene_${sid}.mp4`);
  const frames = Math.ceil(dur * fps);
  if (frames > fps * 120) throw new Error(`Scene ${sid} exceeds max frames (${frames})`);
  const htmlDir = sc.html_dir;
  const entryHtml = sc.entry_html || 'render.html';
  if (!htmlDir || !fs.existsSync(htmlDir)) {
    throw new Error(`Scene ${sid} (deep_3d_html) html_dir not found: ${htmlDir}`);
  }
  const entryPath = safeResolveUnder(htmlDir, entryHtml);
  if (!entryPath || !fs.existsSync(entryPath)) {
    throw new Error(`Scene ${sid} (deep_3d_html) entry_html not found: ${entryHtml}`);
  }

  const page = await browser.newPage();
  try {
    await page.setRequestInterception(true);
    const fontCss = buildFontFaceCss();

    page.on('request', r => {
      const url = r.url();
      if (url.startsWith('data:') || url === 'about:blank') return r.continue();
      if (url.startsWith('https://vidanimation.local/three/')) {
        const rel = url.slice('https://vidanimation.local/three/'.length);
        const fp = safeResolveUnder(THREE_BUILD_DIR, rel);
        if (fp && fs.existsSync(fp)) {
          return r.respond({ status: 200, headers: { 'Access-Control-Allow-Origin': '*' }, contentType: getMimeType(fp), body: fs.readFileSync(fp) });
        }
      }
      if (url.startsWith('https://vidanimation.local/three-addons/')) {
        const rel = url.slice('https://vidanimation.local/three-addons/'.length);
        const fp = safeResolveUnder(THREE_JSM_DIR, rel);
        if (fp && fs.existsSync(fp)) {
          return r.respond({ status: 200, headers: { 'Access-Control-Allow-Origin': '*' }, contentType: getMimeType(fp), body: fs.readFileSync(fp) });
        }
      }
      if (url.startsWith('https://vidanimation.local/project/')) {
        const rel = url.slice('https://vidanimation.local/project/'.length);
        const fp = safeResolveUnder(htmlDir, rel);
        if (fp && fs.existsSync(fp)) {
          if (rel.split('?')[0] === entryHtml) {
            let html = fs.readFileSync(fp, 'utf8');
            const fontTag = `<style>${fontCss}</style>`;
            html = html.includes('</head>') ? html.replace('</head>', `${fontTag}</head>`) : `${fontTag}${html}`;
            return r.respond({ status: 200, contentType: 'text/html; charset=utf-8', body: html });
          }
          return r.respond({ status: 200, headers: { 'Access-Control-Allow-Origin': '*' }, contentType: getMimeType(fp), body: fs.readFileSync(fp) });
        }
      }
      return r.abort();
    });

    await page.setViewport({ width: PW, height: PH, deviceScaleFactor: 1 });
    await page.goto(`https://vidanimation.local/project/${entryHtml}`, { waitUntil: 'networkidle0' });
    await page.evaluate(() => document.fonts.ready);

    const voiceEnergy = Array.from(computeVoiceEnergy(wavPath, fps, frames));
    const alignedRaw = JSON.parse(fs.readFileSync(wordsPath, 'utf8'));
    const initMeta = {
      width: PW,
      height: PH,
      lw: LW,
      lh: LH,
      scale,
      fps,
      duration: dur,
      frames,
      words: alignedRaw.words || words,
      voiceEnergy,
      style: project.style || {},
      scene: sc
    };

    await page.evaluate(async (meta) => {
      if (typeof window.initFilm !== 'function') {
        throw new Error('deep_3d_html entry must define async/sync window.initFilm(meta)');
      }
      await window.initFilm(meta);
    }, initMeta);

    let sfxList = Array.isArray(sc.sfx) ? sc.sfx.slice() : [];
    const filmSfx = await page.evaluate(() => (typeof window.getSfxEvents === 'function' ? window.getSfxEvents() : []));
    if (Array.isArray(filmSfx) && filmSfx.length > 0) {
      sfxList = sfxList.concat(filmSfx);
    }
    const sceneAudio = mixSceneExplicitSfx(jobDir, sid, wavPath, sfxList, dur);

    const isPreview = profile === 'preview';
    const ffPreset = isPreview ? 'ultrafast' : 'slow';
    const ffCrf = isPreview ? '25' : '16';
    const ffAudioBitrate = isPreview ? '192k' : '256k';

    const ff = spawn(FFMPEG, [
      '-y', '-f', 'image2pipe', '-vcodec', 'png', '-framerate', String(fps), '-i', '-', '-i', sceneAudio,
      '-vf', 'format=yuv420p', '-r', String(fps),
      '-c:v', 'libx264', '-preset', ffPreset, '-crf', ffCrf, '-pix_fmt', 'yuv420p',
      '-c:a', 'aac', '-b:a', ffAudioBitrate, '-ar', '48000', '-af', 'apad', '-t', String(dur), '-movflags', '+faststart', outMp4
    ], { stdio: ['pipe', 'ignore', 'pipe'], windowsHide: true });

    let ffErr = '';
    ff.stderr.on('data', d => { ffErr += d.toString(); });

    for (let i = 0; i < frames; i++) {
      const b64 = await page.evaluate(async (frameIdx) => {
        const res = await window.renderFrame(frameIdx);
        if (typeof res === 'string') return res.includes(',') ? res.split(',')[1] : res;
        const c = document.getElementById('out') || document.querySelector('canvas');
        return c.toDataURL('image/png').split(',')[1];
      }, i);
      if (!ff.stdin.write(Buffer.from(b64, 'base64'))) {
        await new Promise(r => ff.stdin.once('drain', r));
      }
    }
    ff.stdin.end();
    const code = await new Promise(r => ff.on('close', r));
    if (code !== 0) throw new Error(`FFmpeg failed (${code}): ${ffErr.slice(-500)}`);
    return outMp4;
  } finally {
    await page.close();
  }
}

function renderImageMotionScene(jobDir, item, PW, PH, fps, aspectRatio, captionStyle) {
  const { sid, sc, wordsPath, dur, wavPath } = item;
  const rawMp4 = path.join(jobDir, `scene_${sid}_raw.mp4`);
  const outMp4 = path.join(jobDir, `scene_${sid}.mp4`);
  const imgPath = sc.image_path;
  if (!imgPath) {
    throw new Error(`Scene ${sid} (image_motion) requires local image_path (paid image_prompt is disabled in STRICT_FREE_MODE).`);
  }
  const sceneAudio = mixSceneExplicitSfx(jobDir, sid, wavPath, sc.sfx, dur);
  execFileSync(PYTHON, [
    POSTPROCESS_PY, 'image-motion',
    '-i', imgPath, '-o', rawMp4,
    '--duration', String(dur), '--width', String(PW), '--height', String(PH), '--fps', String(fps),
    '--audio', sceneAudio
  ], { stdio: 'pipe', windowsHide: true });
  const captioned = maybeBurnSceneCaptions(jobDir, sid, rawMp4, wordsPath, sc.caption_style || captionStyle, fps);
  if (captioned !== outMp4) fs.copyFileSync(captioned, outMp4);
  return outMp4;
}

function renderAiVideoScene(jobDir, item, PW, PH, fps, aspectRatio, captionStyle, profile) {
  const { sid, sc, wordsPath, dur, wavPath } = item;
  const rawMp4 = path.join(jobDir, `scene_${sid}_raw.mp4`);
  const outMp4 = path.join(jobDir, `scene_${sid}.mp4`);
  const srcVid = sc.video_path;
  if (!srcVid) {
    throw new Error(`Scene ${sid} (ai_video) requires local video_path (paid video_prompt is disabled in STRICT_FREE_MODE).`);
  }
  const sceneAudio = mixSceneExplicitSfx(jobDir, sid, wavPath, sc.sfx, dur);
  const isPreview = profile === 'preview';
  const ffPreset = isPreview ? 'ultrafast' : 'slow';
  const ffCrf = isPreview ? '25' : '16';
  const ffAudioBitrate = isPreview ? '192k' : '256k';
  const vf = `scale=${PW}:${PH}:force_original_aspect_ratio=increase,crop=${PW}:${PH},fps=${fps},format=yuv420p`;
  execFileSync(FFMPEG, [
    '-y', '-stream_loop', '-1', '-i', srcVid, '-i', sceneAudio,
    '-map', '0:v', '-map', '1:a',
    '-vf', vf, '-t', String(dur),
    '-c:v', 'libx264', '-preset', ffPreset, '-crf', ffCrf, '-pix_fmt', 'yuv420p',
    '-c:a', 'aac', '-b:a', ffAudioBitrate, '-ar', '48000', '-af', 'apad', '-movflags', '+faststart', rawMp4
  ], { stdio: 'pipe', windowsHide: true });
  const captioned = maybeBurnSceneCaptions(jobDir, sid, rawMp4, wordsPath, sc.caption_style || captionStyle, fps);
  if (captioned !== outMp4) fs.copyFileSync(captioned, outMp4);
  return outMp4;
}

function renderBoilingTitleScene(jobDir, item, PW, PH, fps) {
  const { sid, sc, dur, wavPath } = item;
  const outMp4 = path.join(jobDir, `scene_${sid}.mp4`);
  const silentMp4 = path.join(jobDir, `scene_${sid}_boil_silent.mp4`);

  let imgs = sc.image_paths && sc.image_paths.length ? sc.image_paths : [];
  if (!imgs.length) {
    registerStudioFonts();
    const basePng = path.join(jobDir, `scene_${sid}_title_base.png`);
    const c = createCanvas(PW, PH);
    const ctx = c.getContext('2d');
    ctx.fillStyle = sc.bg_color || '#0B0F19';
    ctx.fillRect(0, 0, PW, PH);

    const scale = PW / (PW > PH ? 1280 : 720);
    ctx.save();
    ctx.scale(scale, scale);
    const LW = PW > PH ? 1280 : 720;
    const LH = PW > PH ? 720 : 1280;
    const title = sc.title_text || sc.text.slice(0, 42);
    const sub = sc.subtitle_text || '';
    const textColor = sc.text_color || '#F8FAFC';

    ctx.strokeStyle = 'rgba(56, 189, 248, 0.55)';
    ctx.lineWidth = 4;
    ctx.strokeRect(48, 48, LW - 96, LH - 96);

    ctx.fillStyle = textColor;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    let sz = 64;
    ctx.font = `800 ${sz}px "StudioSans", sans-serif`;
    while (sz > 24 && ctx.measureText(title).width > LW - 140) {
      sz -= 2;
      ctx.font = `800 ${sz}px "StudioSans", sans-serif`;
    }
    ctx.fillText(title, LW / 2, LH * 0.46);

    if (sub) {
      let ssz = 30;
      ctx.font = `600 ${ssz}px "StudioSans", sans-serif`;
      while (ssz > 16 && ctx.measureText(sub).width > LW - 160) {
        ssz -= 1;
        ctx.font = `600 ${ssz}px "StudioSans", sans-serif`;
      }
      ctx.fillStyle = '#38BDF8';
      ctx.fillText(sub, LW / 2, LH * 0.56);
    }
    ctx.restore();
    fs.writeFileSync(basePng, c.toBuffer('image/png'));
    imgs = [basePng];
  }

  execFileSync(PYTHON, [
    POSTPROCESS_PY, 'boiling-title',
    '--images', ...imgs,
    '--duration', String(dur),
    '--fps', '8',
    '--container-fps', String(fps),
    '--width', String(PW),
    '--height', String(PH),
    '-o', silentMp4
  ], { stdio: 'pipe', windowsHide: true });

  execFileSync(FFMPEG, [
    '-y', '-i', silentMp4, '-i', wavPath,
    '-map', '0:v', '-map', '1:a',
    '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k',
    '-af', 'apad', '-t', String(dur), '-movflags', '+faststart', outMp4
  ], { stdio: 'pipe', windowsHide: true });
  return outMp4;
}

function probeDuration(mp4Path) {
  const raw = execFileSync(FFPROBE, ['-v', 'error', '-show_entries', 'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', mp4Path], { windowsHide: true }).toString().trim();
  return parseFloat(raw) || 0;
}

function assembleWithTransitions(mp4Parts, assembledMp4, transition, transDur, fps) {
  const durs = mp4Parts.map(probeDuration);
  const minDur = Math.min(...durs);
  const td = Math.min(transDur, Math.max(0.12, minDur * 0.35));

  const inputs = [];
  for (const p of mp4Parts) inputs.push('-i', p);

  const filterParts = [];
  for (let i = 0; i < mp4Parts.length; i++) {
    filterParts.push(`[${i}:v]settb=AVTB,fps=${fps},format=yuv420p[v${i}]`);
    filterParts.push(`[${i}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a${i}]`);
  }

  let curV = 'v0';
  let curA = 'a0';
  let accDur = durs[0];
  for (let i = 1; i < mp4Parts.length; i++) {
    const offset = Math.max(0.05, accDur - td);
    const outV = i === mp4Parts.length - 1 ? 'vout' : `vx${i}`;
    const outA = i === mp4Parts.length - 1 ? 'aout' : `ax${i}`;
    filterParts.push(`[${curV}][v${i}]xfade=transition=${transition}:duration=${td.toFixed(3)}:offset=${offset.toFixed(3)}[${outV}]`);
    filterParts.push(`[${curA}][a${i}]acrossfade=d=${td.toFixed(3)}[${outA}]`);
    curV = outV;
    curA = outA;
    accDur = offset + durs[i];
  }

  execFileSync(FFMPEG, [
    '-y', ...inputs,
    '-filter_complex', filterParts.join(';'),
    '-map', `[${curV}]`, '-map', `[${curA}]`,
    '-c:v', 'libx264', '-preset', 'slow', '-crf', '16', '-pix_fmt', 'yuv420p',
    '-c:a', 'aac', '-b:a', '256k', '-ar', '48000', '-movflags', '+faststart', assembledMp4
  ], { stdio: 'pipe', windowsHide: true });
}

async function runWithConcurrency(items, concurrency, fn) {
  const results = new Array(items.length);
  let nextIdx = 0;
  async function worker() {
    while (nextIdx < items.length) {
      const idx = nextIdx++;
      results[idx] = await fn(items[idx], idx);
    }
  }
  await Promise.all(Array.from({ length: Math.min(concurrency, items.length) }, () => worker()));
  return results;
}

function runQc(mp4Path, expectedW, expectedH, expectedFps) {
  const raw = execFileSync(FFPROBE, ['-v', 'error', '-show_streams', '-show_format', '-of', 'json', mp4Path], { windowsHide: true }).toString();
  const j = JSON.parse(raw);
  const v = j.streams.find(s => s.codec_type === 'video');
  const a = j.streams.find(s => s.codec_type === 'audio');
  const [rn, rd] = (v.r_frame_rate || '0/1').split('/').map(Number);
  const [an, ad] = (v.avg_frame_rate || '0/1').split('/').map(Number);
  const rFps = rd ? rn / rd : 0;
  const aFps = ad ? an / ad : 0;
  const measuredFps = (Math.abs(aFps - expectedFps) < 0.2) ? aFps : rFps;
  const checks = {
    resolution: v.width === expectedW && v.height === expectedH,
    fps: Math.abs(measuredFps - expectedFps) < 0.2,
    codec_h264: v.codec_name === 'h264',
    pix_fmt_yuv420p: v.pix_fmt === 'yuv420p',
    audio_aac: !!a && a.codec_name === 'aac',
    duration_positive: parseFloat(j.format.duration) > 0.5
  };
  const passed = Object.values(checks).every(Boolean);
  return {
    passed,
    checks,
    width: v.width,
    height: v.height,
    fps: Math.round(measuredFps * 100) / 100,
    duration_seconds: parseFloat(j.format.duration),
    size_bytes: parseInt(j.format.size, 10)
  };
}

(async () => {
  loadProjectEnv();
  const tStart = Date.now();
  const jobDir = process.argv[2];
  if (!jobDir) throw new Error('Missing job_dir argument');
  const PREP_ONLY = process.argv.includes('--prep-only');
  const RESUME_AFTER_PREP = process.argv.includes('--resume-after-prep');
  const shardArgIdx = process.argv.indexOf('--blender-shard');
  const SHARD_SPEC = shardArgIdx >= 0 ? process.argv[shardArgIdx + 1] : null;

  const projectPath = path.join(jobDir, 'project.json');
  const project = JSON.parse(fs.readFileSync(projectPath, 'utf8'));

  if (SHARD_SPEC) {
    const [idxStr, totalStr] = String(SHARD_SPEC).split('/');
    const shardIdx = parseInt(idxStr, 10);
    const shardTotal = parseInt(totalStr, 10);
    if (!Number.isFinite(shardIdx) || !Number.isFinite(shardTotal) || shardIdx < 0 || shardIdx >= shardTotal) {
      throw new Error(`Invalid --blender-shard spec: ${SHARD_SPEC}`);
    }
    const prepState = JSON.parse(fs.readFileSync(path.join(jobDir, 'prep_state.json'), 'utf8'));
    const blenderBin = resolveBlenderPath();
    const isLocalWin = IS_WIN && process.env.CI !== 'true';
    for (const item of prepState.sceneOutputs) {
      if ((item.sc.type || 'canvas') !== 'blender_py') continue;
      const sid = item.sid;
      const frames = Math.ceil(item.dur * prepState.fps);
      const chunk = Math.ceil(frames / shardTotal);
      const frameStart = shardIdx * chunk;
      const frameEnd = Math.min(frames, frameStart + chunk);
      if (frameStart >= frameEnd) continue;

      const scriptPath = path.join(jobDir, `scene_${sid}_blender.py`);
      const baseMeta = JSON.parse(fs.readFileSync(path.join(jobDir, `scene_${sid}_blender_meta.json`), 'utf8'));
      const outFramesDir = path.join(jobDir, `scene_${sid}_frames`);
      fs.mkdirSync(outFramesDir, { recursive: true });
      const shardMetaPath = path.join(jobDir, `scene_${sid}_blender_meta_shard_${shardIdx}.json`);
      fs.writeFileSync(shardMetaPath, JSON.stringify({
        ...baseMeta,
        out_frames_dir: outFramesDir,
        frame_start: frameStart,
        frame_end: frameEnd
      }, null, 2), 'utf8');

      const args = ['--background', '--factory-startup', '--python-exit-code', '1'];
      if (isLocalWin) {
        const threads = Math.max(1, Number(item.sc.threads || process.env.BLENDER_THREADS || 8));
        args.push('--threads', String(threads));
      }
      args.push('--python', scriptPath, '--', shardMetaPath);
      const logPath = path.join(jobDir, `scene_${sid}_blender_shard_${shardIdx}.log`);
      await spawnBlenderAsync(blenderBin, args, logPath, isLocalWin);
    }
    return;
  }

  const profile = (project.output && project.output.profile) || 'master';
  const aspectRatio = (project.output && project.output.aspect_ratio) || '9:16';
  const LW = aspectRatio === '16:9' ? 1280 : (aspectRatio === '2.35:1' ? 1280 : 720);
  const LH = aspectRatio === '16:9' ? 720 : (aspectRatio === '2.35:1' ? 545 : 1280);
  const scale = profile === 'preview' ? 1.0 : 1.5;
  const PW = Math.round(LW * scale);
  const rawPH = Math.round(LH * scale);
  const PH = rawPH % 2 === 0 ? rawPH : rawPH + 1;
  const fps = (project.output && project.output.fps) || (profile === 'preview' ? 15 : 30);
  const scenes = (project.script && project.script.scenes) || [];
  const voiceEngine = (project.style && project.style.voice_engine) || (project.voice && project.voice.engine) || 'piper';
  const voiceId = (project.style && project.style.voice_id) || (project.voice && project.voice.voice_id) || (voiceEngine === 'edge_tts' ? 'id-ID-GadisNeural' : 'id_ID-news_tts-medium');
  const voiceRate = (project.style && project.style.voice_rate) || '+0%';
  const voicePitch = (project.style && project.style.voice_pitch) || '+0Hz';
  const voiceStylePrompt = (project.style && project.style.voice_style_prompt) || '';
  const voicePreset = (project.style && project.style.voice_preset) || 'negara_gabut';
  const captionStyle = (project.style && project.style.caption_style) || 'none';

  if (!scenes.length || scenes.length > 16) {
    throw new Error(`Invalid scene count: ${scenes.length} (allowed 1..16)`);
  }

  if (isStrictFreeMode()) {
    if (project.style && project.style.bgm_prompt) {
      throw new Error('Blocked by STRICT_FREE_MODE: paid bgm_prompt is disabled.');
    }
    for (const sc of scenes) {
      if (sc.image_prompt || sc.video_prompt) {
        throw new Error(`Blocked by STRICT_FREE_MODE: Scene ${sc.scene_id} uses paid image_prompt/video_prompt.`);
      }
    }
  }

  writeStatus(jobDir, { state: 'validating', progress: 'Validating scene scripts' });
  for (const sc of scenes) {
    const sType = sc.type || 'canvas';
    if (!sc.text) throw new Error(`Scene ${sc.scene_id} missing text`);
    if (sType === 'canvas' || sType === 'three_d') {
      if (!sc.javascript_function) throw new Error(`Scene ${sc.scene_id} missing javascript_function`);
      const problems = validateScene(sc.javascript_function);
      if (problems.length) throw new Error(`Scene ${sc.scene_id} rejected: ${problems.join('; ')}`);
    } else if (sType === 'boiling_title') {
      if (!sc.title_text && !(sc.image_paths && sc.image_paths.length)) {
        throw new Error(`Scene ${sc.scene_id} (boiling_title) requires title_text or image_paths`);
      }
    } else if (sType === 'image_motion') {
      if (!sc.image_path && !sc.image_prompt) throw new Error(`Scene ${sc.scene_id} (image_motion) requires image_path or image_prompt`);
    } else if (sType === 'ai_video') {
      if (!sc.video_path && !sc.video_prompt) throw new Error(`Scene ${sc.scene_id} (ai_video) requires video_path or video_prompt`);
    } else if (sType === 'deep_3d_html') {
      if (!sc.html_dir) throw new Error(`Scene ${sc.scene_id} (deep_3d_html) requires html_dir`);
    } else if (sType === 'blender_py') {
      if (!sc.blender_script && !sc.blender_script_path) {
        throw new Error(`Scene ${sc.scene_id} (blender_py) requires blender_script or blender_script_path`);
      }
    } else {
      throw new Error(`Scene ${sc.scene_id} unknown type: ${sType}`);
    }
  }

  const manifestPath = path.join(jobDir, 'align_manifest.json');
  let prepItems = [];
  let ttsFallbackUsed = false;
  let ttsFallbackReason = null;
  let sceneOutputs = [];
  let globalOffset = 0;

  if (RESUME_AFTER_PREP && fs.existsSync(path.join(jobDir, 'prep_state.json'))) {
    const prepState = JSON.parse(fs.readFileSync(path.join(jobDir, 'prep_state.json'), 'utf8'));
    globalOffset = prepState.globalOffset;
    ttsFallbackUsed = Boolean(prepState.ttsFallbackUsed);
    ttsFallbackReason = prepState.ttsFallbackReason || null;
    sceneOutputs = prepState.sceneOutputs.map(it => ({
      ...it,
      wavPath: path.join(jobDir, `scene_${it.sid}.wav`),
      wordsPath: path.join(jobDir, `scene_${it.sid}_words.json`)
    }));
    prepItems = sceneOutputs.map(it => ({ sid: it.sid, sc: it.sc, wavPath: it.wavPath, wordsPath: it.wordsPath }));
  } else {
    writeStatus(jobDir, { state: 'audio_and_alignment', progress: `Normalizing & synthesizing ${scenes.length} scene audio(s)` });
    const rawTextsPath = path.join(jobDir, 'raw_texts.json');
    fs.writeFileSync(rawTextsPath, JSON.stringify(scenes.map(s => s.text)), 'utf8');
    const normRaw = execFileSync(PYTHON, [NORMALIZER_PY, '--json-file', rawTextsPath], { stdio: 'pipe', windowsHide: true }).toString();
    const normalizedList = JSON.parse(normRaw);

    const alignManifest = [];
    for (let idx = 0; idx < scenes.length; idx++) {
      const sc = scenes[idx];
      const sid = sc.scene_id || (idx + 1);
      const wavPath = path.join(jobDir, `scene_${sid}.wav`);
      const wordsPath = path.join(jobDir, `scene_${sid}_words.json`);
      const norm = normalizedList[idx] || { spoken_text: sc.text, spans: [] };

      if (sc.voice_path && fs.existsSync(sc.voice_path)) {
        execFileSync(PYTHON, [TTS_PREP_PY, 'prepare-external', sc.voice_path, wavPath], { stdio: 'pipe', windowsHide: true });
      } else if (voiceEngine === 'gemini_tts') {
        try {
          const gArgs = [TTS_GEMINI_PY, norm.spoken_text, wavPath, '--voice', voiceId || 'Puck', '--preset', voicePreset];
          if (voiceStylePrompt) gArgs.push('--style-prompt', voiceStylePrompt);
          execFileSync(PYTHON, gArgs, { stdio: 'pipe', windowsHide: true });
        } catch (gemErr) {
          ttsFallbackUsed = true;
          ttsFallbackReason = String(gemErr.message || gemErr).slice(0, 200);
          try {
            execFileSync(PYTHON, [TTS_EDGE_PY, 'id-ID-ArdiNeural', norm.spoken_text, wavPath, voiceRate, voicePitch], { stdio: 'pipe', windowsHide: true });
          } catch (_) {
            execFileSync(PYTHON, [TTS_PY, MODEL, norm.spoken_text, wavPath], { stdio: 'pipe', windowsHide: true });
          }
        }
      } else if (voiceEngine === 'edge_tts') {
        try {
          execFileSync(PYTHON, [TTS_EDGE_PY, voiceId, norm.spoken_text, wavPath, voiceRate, voicePitch], { stdio: 'pipe', windowsHide: true });
        } catch (edgeErr) {
          ttsFallbackUsed = true;
          ttsFallbackReason = String(edgeErr.message || edgeErr).slice(0, 200);
          execFileSync(PYTHON, [TTS_PY, MODEL, norm.spoken_text, wavPath], { stdio: 'pipe', windowsHide: true });
        }
      } else {
        execFileSync(PYTHON, [TTS_PY, MODEL, norm.spoken_text, wavPath], { stdio: 'pipe', windowsHide: true });
      }
      alignManifest.push({ scene_id: sid, wav: wavPath, text: norm.spoken_text, display_spans: norm.spans, out_json: wordsPath });
      prepItems.push({ sid, sc, wavPath, wordsPath });
    }

    writeStatus(jobDir, { state: 'audio_and_alignment', progress: `Batch forced alignment (${scenes.length} scenes)` });
    fs.writeFileSync(manifestPath, JSON.stringify(alignManifest, null, 2), 'utf8');
    execFileSync(PYTHON, [ALIGN_BATCH_PY, manifestPath], { stdio: 'pipe', windowsHide: true });

    for (const item of prepItems) {
      const aligned = JSON.parse(fs.readFileSync(item.wordsPath, 'utf8'));
      const words = aligned.words
        .filter(w => w.start != null)
        .map(w => ({ text: w.text, at: w.start, end: w.end, key: Boolean(w.key) }));
      const dur = Math.round((aligned.duration + 0.35) * 1000) / 1000;

      item.sc.duration_seconds = dur;
      item.sc.start_global_seconds = Math.round(globalOffset * 1000) / 1000;
      item.sc.word_timestamps = aligned.words;
      globalOffset += dur;

      sceneOutputs.push({ ...item, words, dur, problems: aligned.problems || [] });
    }

    if (PREP_ONLY) {
      let hasBlenderPrep = false;
      for (const item of sceneOutputs) {
        if ((item.sc.type || 'canvas') === 'blender_py') {
          hasBlenderPrep = true;
          prepareBlenderSceneFiles(jobDir, item, PW, PH, fps, project);
        }
      }
      const prepState = {
        profile,
        aspectRatio,
        LW,
        LH,
        scale,
        PW,
        PH,
        fps,
        captionStyle,
        globalOffset,
        ttsFallbackUsed,
        ttsFallbackReason,
        hasBlender: hasBlenderPrep,
        sceneOutputs: sceneOutputs.map(it => ({
          sid: it.sid,
          sc: it.sc,
          words: it.words,
          dur: it.dur,
          problems: it.problems
        }))
      };
      fs.writeFileSync(path.join(jobDir, 'prep_state.json'), JSON.stringify(prepState, null, 2), 'utf8');
      writeStatus(jobDir, { state: 'prepped', progress: 'Prepared TTS, alignment, and Blender metadata', has_blender: hasBlenderPrep });
      return;
    }
  }

  const hasCanvas = sceneOutputs.some(item => !item.sc.type || item.sc.type === 'canvas');
  const hasThreeD = sceneOutputs.some(item => item.sc.type === 'three_d' || item.sc.type === 'deep_3d_html');
  const hasBlender = sceneOutputs.some(item => item.sc.type === 'blender_py');
  const canvasEngine = getCanvasEngine();
  const concurrency = hasBlender ? 1 : Math.min(sceneOutputs.length, Math.max(1, Number(project.output && project.output.concurrency) || 2));
  writeStatus(jobDir, { state: 'rendering', progress: `Rendering ${sceneOutputs.length} scene(s) (${canvasEngine}${hasThreeD ? '+three_d' : ''}${hasBlender ? '+blender_py' : ''}, concurrency=${concurrency})` });

  let browser = null;
  if (hasThreeD || (hasCanvas && canvasEngine === 'chrome')) {
    const puppeteer = require('puppeteer-core');
    const launchArgs = ['--no-sandbox', '--disable-setuid-sandbox', '--enable-webgl', '--ignore-gpu-blocklist'];
    if (process.platform !== 'win32' || process.env.CI === 'true' || process.env.VIDANIMATION_SWIFTSHADER === '1') {
      launchArgs.push('--use-gl=angle', '--use-angle=swiftshader-webgl', '--enable-unsafe-swiftshader');
    }
    browser = await puppeteer.launch({ executablePath: resolveChromePath(), headless: true, args: launchArgs });
  }
  let mp4Parts;
  try {
    mp4Parts = await runWithConcurrency(sceneOutputs, concurrency, async (item) => {
      const sType = item.sc.type || 'canvas';
      if (sType === 'three_d') {
        return renderThreeDScene(browser, jobDir, item, LW, LH, PW, PH, scale, fps, profile);
      }
      if (sType === 'deep_3d_html') {
        return renderDeep3DHtmlScene(browser, jobDir, item, LW, LH, PW, PH, scale, fps, profile, project);
      }
      if (sType === 'blender_py') {
        return renderBlenderScene(jobDir, item, PW, PH, fps, profile, project, captionStyle, RESUME_AFTER_PREP);
      }
      if (sType === 'boiling_title') {
        return renderBoilingTitleScene(jobDir, item, PW, PH, fps);
      }
      if (sType === 'image_motion') {
        return renderImageMotionScene(jobDir, item, PW, PH, fps, aspectRatio, captionStyle);
      }
      if (sType === 'ai_video') {
        return renderAiVideoScene(jobDir, item, PW, PH, fps, aspectRatio, captionStyle, profile);
      }
      if (canvasEngine === 'chrome') {
        return renderCanvasSceneChrome(browser, jobDir, item, LW, LH, PW, PH, scale, fps, profile);
      }
      return renderCanvasSceneSkia(jobDir, item, LW, LH, PW, PH, scale, fps, profile);
    });
  } finally {
    if (browser) await browser.close();
  }

  writeStatus(jobDir, { state: 'assembling', progress: 'Assembling & mixing master audio' });
  const outName = profile === 'preview' ? 'preview.mp4' : 'final.mp4';
  const assembledMp4 = path.join(jobDir, 'assembled.mp4');
  const mixedMp4 = path.join(jobDir, 'mixed.mp4');
  const jobMp4 = path.join(jobDir, outName);

  const transition = (project.style && project.style.transition) || 'none';
  const transDur = Number((project.style && project.style.transition_duration) || 0.35);

  if (mp4Parts.length === 1) {
    fs.copyFileSync(mp4Parts[0], assembledMp4);
  } else if (transition !== 'none') {
    assembleWithTransitions(mp4Parts, assembledMp4, transition, transDur, fps);
  } else {
    const listFile = path.join(jobDir, 'concat.txt');
    fs.writeFileSync(listFile, mp4Parts.map(p => `file '${path.resolve(p).replace(/\\/g, '/')}'`).join('\n'), 'utf8');
    execFileSync(FFMPEG, ['-y', '-f', 'concat', '-safe', '0', '-i', listFile, '-c', 'copy', '-movflags', '+faststart', assembledMp4], { stdio: 'pipe', windowsHide: true });
  }

  let bgmPath = project.style && project.style.bgm_path;
  const bgmPreset = project.style && project.style.bgm_preset;
  const hasSceneMoods = sceneOutputs.some(item => item.sc.bgm_mood && item.sc.bgm_mood !== 'none');
  if (!bgmPath && (hasSceneMoods || (bgmPreset && bgmPreset !== 'none'))) {
    bgmPath = path.join(jobDir, 'bgm_preset.wav');
    const totalDur = Math.max(4, globalOffset);
    const defaultMood = (bgmPreset && bgmPreset !== 'none') ? bgmPreset : 'explainer';
    const timeline = sceneOutputs.map(item => ({
      start: item.sc.start_global_seconds || 0,
      end: (item.sc.start_global_seconds || 0) + item.dur,
      mood: (item.sc.bgm_mood && item.sc.bgm_mood !== 'none') ? item.sc.bgm_mood : defaultMood
    }));
    const tlPath = path.join(jobDir, 'bgm_timeline.json');
    fs.writeFileSync(tlPath, JSON.stringify(timeline, null, 2), 'utf8');
    execFileSync(PYTHON, [AUDIO_MIX_PY, 'synth-bgm-timeline', tlPath, String(totalDur), bgmPath], { stdio: 'pipe', windowsHide: true });
  } else if (!bgmPath && project.style && project.style.bgm_prompt) {
    throw new Error('Blocked by STRICT_FREE_MODE: paid bgm_prompt is disabled. Use bgm_path or bgm_preset.');
  }

  const targetLufs = (project.style && project.style.target_lufs !== undefined) ? Number(project.style.target_lufs) : -14;
  const bgmVolume = (project.style && project.style.bgm_volume !== undefined) ? Number(project.style.bgm_volume) : 0.18;
  const mixArgs = [AUDIO_MIX_PY, 'master-mix', assembledMp4, mixedMp4, '--loudnorm', '--target-lufs', String(targetLufs), '--bgm-volume', String(bgmVolume)];
  if (bgmPath && fs.existsSync(bgmPath)) {
    mixArgs.push('--bgm', bgmPath);
  }
  execFileSync(PYTHON, mixArgs, { stdio: 'pipe', windowsHide: true });

  const preset = (project.style && project.style.postprocess_preset) || 'clean';
  if (preset === 'hand_drawn_2d' || preset === 'editorial_grain') {
    execFileSync(PYTHON, [
      POSTPROCESS_PY, 'finish',
      '-i', mixedMp4, '-o', jobMp4,
      '--preset', preset, '--container-fps', String(fps),
      '--width', String(PW), '--height', String(PH)
    ], { stdio: 'pipe', windowsHide: true });
  } else {
    fs.copyFileSync(mixedMp4, jobMp4);
  }

  writeStatus(jobDir, { state: 'qc', progress: 'Running FFprobe & visual frame QA checks' });
  const qcReport = runQc(jobMp4, PW, PH, fps);
  try {
    const cuts = [];
    const xfadeWindows = [];
    let accF = 0;
    const tdFrames = transition !== 'none' ? Math.round(transDur * fps) : 0;
    for (let i = 0; i < sceneOutputs.length - 1; i++) {
      const fLen = Math.round(sceneOutputs[i].dur * fps);
      accF += fLen - tdFrames;
      cuts.push(accF);
      if (tdFrames > 0) xfadeWindows.push([Math.max(0, accF - 2), accF + tdFrames + 2]);
    }
    const cutsJson = path.join(jobDir, 'cuts_qa.json');
    const visualQaJson = path.join(jobDir, 'visual_qa.json');
    fs.writeFileSync(cutsJson, JSON.stringify({ cuts, xfade_windows: xfadeWindows }), 'utf8');
    execFileSync(PYTHON, [QA_VIDEO_PY, jobMp4, visualQaJson, '--cuts-json', cutsJson], { stdio: 'pipe', windowsHide: true });
    if (fs.existsSync(visualQaJson)) {
      qcReport.visual_qa = JSON.parse(fs.readFileSync(visualQaJson, 'utf8'));
    }
  } catch (_) {}
  const qcPath = path.join(jobDir, 'qc-report.json');
  fs.writeFileSync(qcPath, JSON.stringify(qcReport, null, 2), 'utf8');

  if (!qcReport.passed) {
    throw new Error(`QC failed: ${JSON.stringify(qcReport.checks)}`);
  }

  fs.mkdirSync(FINAL_DIR, { recursive: true });
  const slug = (project.project_id || 'video').replace(/[^a-zA-Z0-9_-]/g, '_');
  const stamp = path.basename(jobDir);
  const finalCopy = path.join(FINAL_DIR, `${slug}_${stamp}_${outName}`);
  fs.copyFileSync(jobMp4, finalCopy);

  let finalContactSheet = null;
  try {
    const jobCs = path.join(jobDir, 'contact_sheet.png');
    execFileSync(PYTHON, [POSTPROCESS_PY, 'contact-sheet', '--scenes', ...mp4Parts, '-o', jobCs], { stdio: 'pipe', windowsHide: true });
    if (fs.existsSync(jobCs)) {
      finalContactSheet = path.join(FINAL_DIR, `${slug}_${stamp}_contact_sheet.png`);
      fs.copyFileSync(jobCs, finalContactSheet);
    }
  } catch (_) {}

  project.qc = { status: 'passed', report_asset_id: qcPath };
  if (ttsFallbackUsed) {
    project.voice.fallback_used = true;
    project.voice.fallback_reason = ttsFallbackReason;
  }
  fs.writeFileSync(path.join(jobDir, 'project_completed.json'), JSON.stringify(project, null, 2), 'utf8');

  if (project.output && project.output.keep_work_files === false) {
    const removable = [assembledMp4, mixedMp4, manifestPath, ...mp4Parts, ...prepItems.map(i => i.wavPath)];
    for (const f of removable) {
      if (f && fs.existsSync(f)) {
        try { fs.unlinkSync(f); } catch (_) {}
      }
    }
  }

  const elapsedSec = Math.round(((Date.now() - tStart) / 1000) * 100) / 100;
  writeStatus(jobDir, {
    state: 'completed',
    progress: 'Done',
    elapsed_seconds: elapsedSec,
    output_mp4: finalCopy,
    contact_sheet_png: finalContactSheet,
    job_mp4: jobMp4,
    tts_fallback_used: ttsFallbackUsed,
    qc_report: qcReport,
    alignment_flags: sceneOutputs.flatMap(x => x.problems)
  });
})().catch(err => {
  const jobDir = process.argv[2];
  if (jobDir && fs.existsSync(jobDir)) {
    writeStatus(jobDir, { state: 'failed', error: String(err.message || err) });
  }
  console.error(err);
  process.exit(1);
});
