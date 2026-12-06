/**
 * One-command Cloud Render Orchestrator for engine-vid (12-Shard GitHub Actions Farm).
 * Usage: node scripts/cloud_render.js <project.json> [--no-wait]
 */
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');
const { loadProjectEnv, getGithubConfig } = require('./config');
const { dispatchCloudJob } = require('./github_backend');

loadProjectEnv();
const ROOT = path.resolve(__dirname, '..');
const PYTHON = process.env.PYTHON_PATH || path.join(ROOT, '.venv', 'Scripts', 'python.exe');
const FINAL_DIR = process.env.FINAL_OUTPUT_DIR || 'D:\\AG\\05_Output\\engine-vid\\Final';
const FFPROBE = process.env.FFPROBE_PATH || 'ffprobe';

function curlJson(token, url, retries = 3) {
  let lastErr;
  for (let i = 0; i < retries; i++) {
    try {
      const out = execFileSync('curl.exe', [
        '-sS', '--connect-timeout', '25', '--max-time', '45',
        '-H', `Authorization: Bearer ${token}`,
        '-H', 'Accept: application/vnd.github+json',
        url
      ], { maxBuffer: 10 * 1024 * 1024 }).toString('utf8');
      return JSON.parse(out);
    } catch (e) {
      lastErr = e;
    }
  }
  throw lastErr;
}

function estimatePct(jobs) {
  const prep = jobs.find(j => j.name === 'prep');
  if (!prep || prep.status !== 'completed') return 5;
  if (prep.conclusion !== 'success') return 10;
  const shards = jobs.filter(j => j.name.startsWith('render-blender-shards'));
  const assemble = jobs.find(j => j.name === 'assemble');
  if (assemble && assemble.status === 'completed') return 100;
  if (assemble && assemble.status === 'in_progress') return 95;
  if (shards.length > 0) {
    const done = shards.filter(s => s.status === 'completed').length;
    return Math.min(89, 10 + Math.round((done / shards.length) * 79));
  }
  return 15;
}

function findFiles(dir, pred, out = []) {
  if (!fs.existsSync(dir)) return out;
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, e.name);
    if (e.isDirectory()) findFiles(full, pred, out);
    else if (pred(e.name)) out.push(full);
  }
  return out;
}

(async () => {
  const projPath = process.argv[2];
  if (!projPath || !fs.existsSync(projPath)) {
    console.error('Usage: node scripts/cloud_render.js <project.json> [--no-wait]');
    process.exit(1);
  }
  const noWait = process.argv.includes('--no-wait');
  const project = JSON.parse(fs.readFileSync(projPath, 'utf8'));

  // Inline local blender_script_path for Cloud portability
  for (const sc of (project.script && project.script.scenes) || []) {
    if (sc.type === 'blender_py' && !sc.blender_script && sc.blender_script_path && fs.existsSync(sc.blender_script_path)) {
      sc.blender_script = fs.readFileSync(sc.blender_script_path, 'utf8');
      delete sc.blender_script_path;
    }
  }

  const jobId = `job_cloud_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
  const jobDir = path.join(ROOT, 'work', 'jobs', jobId);
  fs.mkdirSync(jobDir, { recursive: true });
  fs.writeFileSync(path.join(jobDir, 'project.json'), JSON.stringify(project, null, 2), 'utf8');

  const meta = await dispatchCloudJob(jobId, project, jobDir);
  console.log(JSON.stringify({ event: 'dispatched', job_id: jobId, job_dir: jobDir, repo: meta.repo }));
  if (noWait) return;

  const { token, repo } = getGithubConfig();
  let runId = null;
  let runObj = null;
  for (let tick = 0; tick < 120; tick++) {
    await new Promise(r => setTimeout(r, tick === 0 ? 8000 : 20000));
    if (!runId) {
      const list = curlJson(token, `https://api.github.com/repos/${repo}/actions/runs?event=workflow_dispatch&per_page=10`);
      const match = (list.workflow_runs || []).find(r => r.name === `Render ${jobId}`);
      if (match) runId = match.id;
    }
    if (!runId) {
      console.log(`[0%] Waiting for GitHub Actions run registration...`);
      continue;
    }
    runObj = curlJson(token, `https://api.github.com/repos/${repo}/actions/runs/${runId}`);
    const jobsRes = curlJson(token, `https://api.github.com/repos/${repo}/actions/runs/${runId}/jobs?per_page=30`);
    const pct = estimatePct(jobsRes.jobs || []);
    const shardJobs = (jobsRes.jobs || []).filter(j => j.name.startsWith('render-blender-shards'));
    const shardsDone = shardJobs.filter(j => j.status === 'completed').length;
    const shardsTotal = shardJobs.length || 20;
    console.log(`[${pct}%] status=${runObj.status} shards=${shardsDone}/${shardsTotal} run_id=${runId}`);
    if (runObj.status === 'completed') break;
  }

  if (!runObj || runObj.conclusion !== 'success') {
    console.error(`CLOUD_FAILED: conclusion=${runObj && runObj.conclusion} url=${runObj && runObj.html_url}`);
    process.exit(1);
  }

  const arts = curlJson(token, `https://api.github.com/repos/${repo}/actions/runs/${runId}/artifacts`).artifacts || [];
  const art = arts.find(a => a.name === `engine-vid-${jobId}`) || arts[0];
  if (!art) throw new Error('Final artifact not found');

  const zipPath = path.join(jobDir, 'artifact.zip');
  const extractDir = path.join(jobDir, 'artifact');
  for (let a = 0; a < 3; a++) {
    try {
      execFileSync('curl.exe', ['-sSL', '--connect-timeout', '30', '-H', `Authorization: Bearer ${token}`, '-o', zipPath, art.archive_download_url], { stdio: 'inherit' });
      break;
    } catch (e) {
      if (a === 2) throw e;
    }
  }
  fs.mkdirSync(extractDir, { recursive: true });
  execFileSync(PYTHON, ['-m', 'zipfile', '-e', zipPath, extractDir], { stdio: 'inherit' });

  fs.mkdirSync(FINAL_DIR, { recursive: true });
  const mp4s = findFiles(extractDir, n => n.toLowerCase().endsWith('.mp4'));
  const pngs = findFiles(extractDir, n => n.toLowerCase().endsWith('_contact_sheet.png'));
  const qcs = findFiles(extractDir, n => n === 'qc-report.json');
  const outMp4 = mp4s.length ? path.join(FINAL_DIR, path.basename(mp4s[0])) : null;
  const outCs = pngs.length ? path.join(FINAL_DIR, path.basename(pngs[0])) : null;
  if (outMp4) fs.copyFileSync(mp4s[0], outMp4);
  if (outCs) fs.copyFileSync(pngs[0], outCs);

  let probe = null;
  if (outMp4 && fs.existsSync(outMp4)) {
    probe = JSON.parse(execFileSync(FFPROBE, ['-v', 'error', '-show_entries', 'stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels', '-show_entries', 'format=duration,size', '-of', 'json', outMp4]).toString('utf8'));
  }
  const qc = qcs.length ? JSON.parse(fs.readFileSync(qcs[0], 'utf8')) : null;
  console.log(JSON.stringify({ ready: true, job_id: jobId, run_id: runId, output_mp4: outMp4, contact_sheet_png: outCs, qc_passed: qc && qc.passed, ffprobe: probe }, null, 2));
})().catch(e => {
  console.error(e);
  process.exit(1);
});
