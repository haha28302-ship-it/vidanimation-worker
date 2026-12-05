/**
 * GitHub Actions Cloud Render Backend for vidanimation (100% Free Private Repo).
 * Uses native Node fetch + GitHub REST API. Never logs or leaks GITHUB_TOKEN.
 */
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const { execFileSync } = require('child_process');
const { getGithubConfig } = require('./config');

const API_BASE = 'https://api.github.com';

function ghHeaders(token) {
  return {
    Authorization: `Bearer ${token}`,
    Accept: 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
    'User-Agent': 'engine-vid-mcp/3.2'
  };
}

async function ghFetch(urlPath, opts = {}) {
  const { token } = getGithubConfig();
  if (!token) throw new Error('GITHUB_TOKEN is not configured in .env');
  const url = urlPath.startsWith('http') ? urlPath : `${API_BASE}${urlPath}`;
  const res = await fetch(url, {
    ...opts,
    headers: { ...ghHeaders(token), ...(opts.headers || {}) }
  });
  return res;
}

async function checkGithubHealth() {
  const { repo, token, workflowFile } = getGithubConfig();
  if (!repo || !token) {
    return { configured: false, live: false, reason: 'GITHUB_REPO or GITHUB_TOKEN not set in .env' };
  }
  try {
    const res = await ghFetch(`/repos/${repo}/actions/workflows/${encodeURIComponent(workflowFile)}`);
    if (!res.ok) {
      return { configured: true, live: false, status: res.status, reason: `GitHub API returned ${res.status}` };
    }
    const data = await res.json();
    return {
      configured: true,
      live: data.state === 'active',
      workflow_name: data.name,
      workflow_state: data.state
    };
  } catch (err) {
    return { configured: true, live: false, reason: String(err.message || err) };
  }
}

async function dispatchCloudJob(jobId, project, jobDir) {
  const { repo, workflowFile, branch } = getGithubConfig();
  if (!repo) throw new Error('GITHUB_REPO is not configured in .env');

  const jsonStr = JSON.stringify(project);
  const b64 = zlib.gzipSync(Buffer.from(jsonStr, 'utf8')).toString('base64');

  let payloadMode = 'input_b64';
  let repoQueuePath = '';
  const inputs = { job_id: jobId };

  if (b64.length <= 48000) {
    inputs.project_b64 = b64;
  } else {
    payloadMode = 'repo_file';
    repoQueuePath = `jobs_queue/${jobId}.json`;
    const putRes = await ghFetch(`/repos/${repo}/contents/${repoQueuePath}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: `Queue render job ${jobId}`,
        content: Buffer.from(jsonStr, 'utf8').toString('base64'),
        branch
      })
    });
    if (!putRes.ok) {
      const txt = await putRes.text();
      throw new Error(`Failed to upload large job payload (${putRes.status}): ${txt.slice(0, 200)}`);
    }
    inputs.project_repo_path = repoQueuePath;
  }

  const dispRes = await ghFetch(`/repos/${repo}/actions/workflows/${encodeURIComponent(workflowFile)}/dispatches`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ref: branch, inputs })
  });
  if (!dispRes.ok) {
    const txt = await dispRes.text();
    throw new Error(`GitHub workflow_dispatch failed (${dispRes.status}): ${txt.slice(0, 250)}`);
  }

  const meta = {
    backend: 'github',
    repo,
    branch,
    workflowFile,
    job_id: jobId,
    payload_mode: payloadMode,
    repo_queue_path: repoQueuePath || null,
    dispatched_at: new Date().toISOString(),
    run_id: null,
    artifact_downloaded: false
  };
  fs.writeFileSync(path.join(jobDir, 'cloud_meta.json'), JSON.stringify(meta, null, 2), 'utf8');
  return meta;
}

async function findRunForJob(repo, workflowFile, jobId) {
  const res = await ghFetch(`/repos/${repo}/actions/workflows/${encodeURIComponent(workflowFile)}/runs?event=workflow_dispatch&per_page=20`);
  if (!res.ok) return null;
  const data = await res.json();
  const targetName = `Render ${jobId}`;
  return (data.workflow_runs || []).find(r => r.name === targetName) || null;
}

async function pollCloudJob(jobId, jobDir) {
  const metaPath = path.join(jobDir, 'cloud_meta.json');
  const statusPath = path.join(jobDir, 'status.json');
  const meta = JSON.parse(fs.readFileSync(metaPath, 'utf8'));
  const curStatus = fs.existsSync(statusPath) ? JSON.parse(fs.readFileSync(statusPath, 'utf8')) : {};

  if (curStatus.state === 'completed' || curStatus.state === 'failed') {
    return curStatus;
  }

  let run = null;
  if (meta.run_id) {
    const rRes = await ghFetch(`/repos/${meta.repo}/actions/runs/${meta.run_id}`);
    if (rRes.ok) run = await rRes.json();
  } else {
    run = await findRunForJob(meta.repo, meta.workflowFile, jobId);
    if (run) {
      meta.run_id = run.id;
      meta.run_url = run.html_url;
      fs.writeFileSync(metaPath, JSON.stringify(meta, null, 2), 'utf8');
    }
  }

  if (!run) {
    const next = {
      ...curStatus,
      state: 'queued',
      progress: 'Waiting for GitHub Actions runner to register job',
      updated_at: new Date().toISOString()
    };
    fs.writeFileSync(statusPath, JSON.stringify(next, null, 2), 'utf8');
    return next;
  }

  if (run.status !== 'completed') {
    const next = {
      ...curStatus,
      state: run.status === 'in_progress' ? 'rendering' : 'queued',
      progress: `GitHub Actions: ${run.status}`,
      run_id: run.id,
      run_url: run.html_url,
      updated_at: new Date().toISOString()
    };
    fs.writeFileSync(statusPath, JSON.stringify(next, null, 2), 'utf8');
    return next;
  }

  if (run.conclusion !== 'success') {
    const failed = {
      ...curStatus,
      state: 'failed',
      progress: `GitHub Actions failed (${run.conclusion})`,
      error: `Cloud render concluded with '${run.conclusion}'. See ${run.html_url}`,
      run_id: run.id,
      run_url: run.html_url,
      updated_at: new Date().toISOString()
    };
    fs.writeFileSync(statusPath, JSON.stringify(failed, null, 2), 'utf8');
    return failed;
  }

  // Run succeeded -> fetch artifact in get_job_result or right here
  const readyPending = {
    ...curStatus,
    state: 'completed',
    progress: 'Cloud render succeeded (ready to download artifact)',
    run_id: run.id,
    run_url: run.html_url,
    updated_at: new Date().toISOString()
  };
  fs.writeFileSync(statusPath, JSON.stringify(readyPending, null, 2), 'utf8');
  return readyPending;
}

async function cleanupQueuedRepoFile(meta) {
  if (!meta.repo_queue_path) return;
  try {
    const getRes = await ghFetch(`/repos/${meta.repo}/contents/${meta.repo_queue_path}?ref=${meta.branch}`);
    if (!getRes.ok) return;
    const info = await getRes.json();
    await ghFetch(`/repos/${meta.repo}/contents/${meta.repo_queue_path}`, {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: `Clean queued job ${meta.job_id}`,
        sha: info.sha,
        branch: meta.branch
      })
    });
  } catch (_) {}
}

function findFilesRecursive(dir, predicate, out = []) {
  if (!fs.existsSync(dir)) return out;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) findFilesRecursive(full, predicate, out);
    else if (predicate(entry.name, full)) out.push(full);
  }
  return out;
}

async function fetchCloudResult(jobId, jobDir, finalDir, pythonBin) {
  const metaPath = path.join(jobDir, 'cloud_meta.json');
  const statusPath = path.join(jobDir, 'status.json');
  const meta = JSON.parse(fs.readFileSync(metaPath, 'utf8'));
  let status = await pollCloudJob(jobId, jobDir);

  if (status.state !== 'completed') {
    return { ready: false, status };
  }

  if (!meta.artifact_downloaded) {
    const artRes = await ghFetch(`/repos/${meta.repo}/actions/runs/${meta.run_id}/artifacts`);
    if (!artRes.ok) throw new Error(`Failed to list artifacts (${artRes.status})`);
    const artData = await artRes.json();
    const targetName = `engine-vid-${jobId}`;
    const art = (artData.artifacts || []).find(a => a.name === targetName || a.name === `vidanimation-${jobId}`) || (artData.artifacts || [])[0];
    if (!art) throw new Error(`Artifact '${targetName}' not found for run ${meta.run_id}`);

    const dlRes = await ghFetch(art.archive_download_url);
    if (!dlRes.ok) throw new Error(`Failed to download artifact (${dlRes.status})`);
    const zipBuf = Buffer.from(await dlRes.arrayBuffer());
    const zipPath = path.join(jobDir, 'artifact.zip');
    const extractDir = path.join(jobDir, 'artifact');
    fs.writeFileSync(zipPath, zipBuf);
    fs.mkdirSync(extractDir, { recursive: true });

    const pyExe = fs.existsSync(pythonBin) ? pythonBin : 'python';
    execFileSync(pyExe, ['-m', 'zipfile', '-e', zipPath, extractDir], { stdio: 'pipe', windowsHide: true });

    fs.mkdirSync(finalDir, { recursive: true });
    const mp4s = findFilesRecursive(extractDir, name => name.toLowerCase().endsWith('.mp4'));
    const pngs = findFilesRecursive(extractDir, name => name.toLowerCase().endsWith('_contact_sheet.png'));
    const qcs = findFilesRecursive(extractDir, name => name === 'qc-report.json');
    const comps = findFilesRecursive(extractDir, name => name === 'project_completed.json');

    let finalMp4 = null;
    if (mp4s.length) {
      finalMp4 = path.join(finalDir, path.basename(mp4s[0]));
      fs.copyFileSync(mp4s[0], finalMp4);
    }
    let finalCs = null;
    if (pngs.length) {
      finalCs = path.join(finalDir, path.basename(pngs[0]));
      fs.copyFileSync(pngs[0], finalCs);
    }
    if (comps.length) {
      fs.copyFileSync(comps[0], path.join(jobDir, 'project_completed.json'));
    }
    const qcReport = qcs.length ? JSON.parse(fs.readFileSync(qcs[0], 'utf8')) : null;

    meta.artifact_downloaded = true;
    fs.writeFileSync(metaPath, JSON.stringify(meta, null, 2), 'utf8');
    await cleanupQueuedRepoFile(meta);

    status = {
      ...status,
      progress: 'Done (downloaded from GitHub Actions)',
      output_mp4: finalMp4,
      contact_sheet_png: finalCs,
      qc_report: qcReport,
      updated_at: new Date().toISOString()
    };
    fs.writeFileSync(statusPath, JSON.stringify(status, null, 2), 'utf8');
  }

  const exists = status.output_mp4 && fs.existsSync(status.output_mp4);
  return {
    ready: Boolean(exists),
    backend: 'github',
    run_url: meta.run_url || null,
    output_mp4: status.output_mp4 || null,
    contact_sheet_png: status.contact_sheet_png || null,
    qc_report: status.qc_report || null,
    completed_project_json: path.join(jobDir, 'project_completed.json')
  };
}

module.exports = {
  checkGithubHealth,
  dispatchCloudJob,
  pollCloudJob,
  fetchCloudResult
};
