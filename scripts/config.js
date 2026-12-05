/**
 * Project configuration loader for vidanimation (zero external dependencies).
 * Loads D:\AG\01_Projects\vidanimation\.env without overriding explicit process.env vars.
 */
const fs = require('fs');
const path = require('path');

const PROJECT_ROOT = path.resolve(__dirname, '..');
const ENV_PATH = path.join(PROJECT_ROOT, '.env');

let _loaded = false;

function loadProjectEnv() {
  if (_loaded) return;
  _loaded = true;
  if (!fs.existsSync(ENV_PATH)) return;
  const raw = fs.readFileSync(ENV_PATH, 'utf8');
  for (const line of raw.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const eqIdx = trimmed.indexOf('=');
    if (eqIdx <= 0) continue;
    const key = trimmed.slice(0, eqIdx).trim();
    let val = trimmed.slice(eqIdx + 1).trim();
    if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
      val = val.slice(1, -1);
    }
    if (process.env[key] === undefined) {
      process.env[key] = val;
    }
  }
}

function isStrictFreeMode() {
  loadProjectEnv();
  const v = (process.env.STRICT_FREE_MODE || 'true').trim().toLowerCase();
  return v !== 'false' && v !== '0' && v !== 'no';
}

function getRenderBackend() {
  loadProjectEnv();
  const v = (process.env.RENDER_BACKEND || 'local').trim().toLowerCase();
  return v === 'github' ? 'github' : 'local';
}

function getCanvasEngine() {
  loadProjectEnv();
  const v = (process.env.CANVAS_ENGINE || 'skia').trim().toLowerCase();
  return v === 'chrome' ? 'chrome' : 'skia';
}

function getGithubConfig() {
  loadProjectEnv();
  return {
    repo: (process.env.GITHUB_REPO || '').trim(),
    token: (process.env.GITHUB_TOKEN || '').trim(),
    workflowFile: (process.env.GITHUB_WORKFLOW_FILE || 'render.yml').trim(),
    branch: (process.env.GITHUB_BRANCH || 'main').trim()
  };
}

module.exports = {
  PROJECT_ROOT,
  ENV_PATH,
  loadProjectEnv,
  isStrictFreeMode,
  getRenderBackend,
  getCanvasEngine,
  getGithubConfig
};
