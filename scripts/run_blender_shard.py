"""Pure-Python Blender shard runner for GitHub Actions Cloud Farm (zero Node.js required)."""

import json
import math
import os
from pathlib import Path
import subprocess
import sys


def resolve_blender_path() -> str:
    env_p = (os.environ.get("BLENDER_PATH") or "").strip()
    if env_p and Path(env_p).exists():
        return env_p
    for cand in (
        Path(__file__).resolve().parent.parent / ".blender" / "blender",
        Path("/opt/blender/blender"),
        Path("/usr/local/bin/blender"),
        Path("/usr/bin/blender"),
    ):
        if cand.exists():
            return str(cand)
    return "blender"


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: run_blender_shard.py <job_dir> <shard_idx/shard_total>", file=sys.stderr)
        return 2

    job_dir = Path(sys.argv[1]).resolve()
    idx_str, total_str = sys.argv[2].split("/", 1)
    shard_idx = int(idx_str)
    shard_total = int(total_str)
    if shard_idx < 0 or shard_idx >= shard_total:
        raise ValueError(f"Invalid shard spec: {sys.argv[2]}")

    prep_state = json.loads((job_dir / "prep_state.json").read_text(encoding="utf-8"))
    fps = float(prep_state["fps"])
    blender_bin = resolve_blender_path()
    scripts_dir = str(Path(__file__).resolve().parent)

    for item in prep_state.get("sceneOutputs", []):
        sc = item.get("sc") or {}
        if (sc.get("type") or "canvas") != "blender_py":
            continue
        sid = item["sid"]
        frames = int(math.ceil(float(item["dur"]) * fps))
        chunk = int(math.ceil(frames / shard_total))
        f_start = shard_idx * chunk
        f_end = min(frames, f_start + chunk)
        if f_start >= f_end:
            continue

        script_path = job_dir / f"scene_{sid}_blender.py"
        base_meta = json.loads((job_dir / f"scene_{sid}_blender_meta.json").read_text(encoding="utf-8"))
        out_frames_dir = job_dir / f"scene_{sid}_frames"
        out_frames_dir.mkdir(parents=True, exist_ok=True)

        shard_meta_path = job_dir / f"scene_{sid}_blender_meta_shard_{shard_idx}.json"
        shard_meta = {
            **base_meta,
            "out_frames_dir": str(out_frames_dir),
            "frame_start": f_start,
            "frame_end": f_end,
            "shard_index": shard_idx,
            "shard_total": shard_total,
            "engine_vid_scripts_dir": scripts_dir,
        }
        shard_meta_path.write_text(json.dumps(shard_meta, indent=2), encoding="utf-8")

        log_path = job_dir / f"scene_{sid}_blender_shard_{shard_idx}.log"
        cmd = [
            blender_bin,
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            str(script_path),
            "--",
            str(shard_meta_path),
        ]
        env = os.environ.copy()
        env["PYTHONPATH"] = scripts_dir + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        print(f"[shard {shard_idx}/{shard_total}] scene {sid}: rendering frames {f_start}..{f_end - 1} of {frames}", flush=True)
        with open(log_path, "w", encoding="utf-8") as lf:
            proc = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, env=env)
        if proc.returncode != 0:
            tail = log_path.read_text(encoding="utf-8", errors="ignore")[-2000:]
            print(f"Blender shard {shard_idx} failed ({proc.returncode}):\n{tail}", file=sys.stderr)
            return proc.returncode

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
