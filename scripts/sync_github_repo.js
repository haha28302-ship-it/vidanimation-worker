/**
 * Pure Node.js GitHub repo sync utility for vidanimation (no local git CLI required).
 * Uploads worker files to the user's Private GitHub repo using Git Data API.
 */
const fs = require('fs');
const path = require('path');
const { getGithubConfig } = require('./config');

const ROOT = path.resolve(__dirname, '..');
const API_BASE = 'https://api.github.com';

const INCLUDE_ROOT_FILES = [
  '.gitignore',
  '.env.example',
  'package.json',
  'package-lock.json',
  'requirements-worker.txt'
];
const INCLUDE_DIRS = ['.github', 'scripts', 'assets'];
const EXCLUDE_PREFIXES = ['scripts/test_'];

function collectFiles(dirRel, out = []) {
  const fullDir = path.join(ROOT, dirRel);
  if (!fs.existsSync(fullDir)) return out;
  for (const entry of fs.readdirSync(fullDir, { withFileTypes: true })) {
    const rel = path.posix.join(dirRel.replace(/\\/g, '/'), entry.name);
    if (entry.isDirectory()) {
      if (entry.name === '__pycache__' || entry.name === 'node_modules') continue;
      collectFiles(rel, out);
    } else {
      if (EXCLUDE_PREFIXES.some(p => rel.startsWith(p))) continue;
      out.push(rel);
    }
  }
  return out;
}

async function api(token, urlPath, opts = {}) {
  const res = await fetch(`${API_BASE}${urlPath}`, {
    ...opts,
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'engine-vid-sync/3.2',
      ...(opts.headers || {})
    }
  });
  const text = await res.text();
  let json = null;
  try { json = text ? JSON.parse(text) : null; } catch (_) {}
  if (!res.ok) {
    throw new Error(`GitHub API ${opts.method || 'GET'} ${urlPath} failed (${res.status}): ${text.slice(0, 250)}`);
  }
  return json;
}

(async () => {
  const { repo, token, branch } = getGithubConfig();
  if (!repo || !token) {
    console.error('Error: Set GITHUB_REPO and GITHUB_TOKEN in D:\\AG\\01_Projects\\vidanimation\\.env first.');
    process.exit(1);
  }

  const files = [];
  for (const f of INCLUDE_ROOT_FILES) {
    if (fs.existsSync(path.join(ROOT, f))) files.push(f);
  }
  for (const d of INCLUDE_DIRS) collectFiles(d, files);
  console.log(`Syncing ${files.length} worker files to ${repo} (${branch})...`);

  // Ensure branch exists (initialize with README if repo is completely empty)
  let baseCommitSha;
  try {
    const ref = await api(token, `/repos/${repo}/git/ref/heads/${branch}`);
    baseCommitSha = ref.object.sha;
  } catch (_) {
    console.log(`Branch '${branch}' not found; initializing repository with README.md...`);
    const init = await api(token, `/repos/${repo}/contents/README.md`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: 'Initialize vidanimation worker repository',
        content: Buffer.from('# Vidanimation Cloud Worker\n\nPrivate GitHub Actions worker for Universal Motion Video Studio.\n').toString('base64'),
        branch
      })
    });
    baseCommitSha = init.commit.sha;
  }

  const baseCommit = await api(token, `/repos/${repo}/git/commits/${baseCommitSha}`);
  const treeItems = [];

  for (const rel of files) {
    const abs = path.join(ROOT, rel);
    const b64 = fs.readFileSync(abs).toString('base64');
    const blob = await api(token, `/repos/${repo}/git/blobs`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content: b64, encoding: 'base64' })
    });
    treeItems.push({ path: rel, mode: '100644', type: 'blob', sha: blob.sha });
  }

  const tree = await api(token, `/repos/${repo}/git/trees`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ base_tree: baseCommit.tree.sha, tree: treeItems })
  });

  const commit = await api(token, `/repos/${repo}/git/commits`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message: 'Sync engine-vid v3.3 cloud worker (Blender 5.3 + Gemini TTS + v2 upgrades)',
      tree: tree.sha,
      parents: [baseCommitSha]
    })
  });

  await api(token, `/repos/${repo}/git/refs/heads/${branch}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ sha: commit.sha, force: false })
  });

  console.log(`SYNC_OK: ${files.length} files pushed to ${repo}@${branch} (commit ${commit.sha.slice(0, 7)})`);
})().catch(err => {
  console.error('SYNC_FAILED:', err.message);
  process.exit(1);
});
