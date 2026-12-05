"""Frame-by-frame automated visual & loudness QA for vidanimation (adapted from 3d-stickman qa.py).

Detects black frames, blank white frames, frozen segments (>= 12 identical frames),
unexpected 1-frame pops outside planned cuts/transitions, and EBU R128 loudness summary.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np

FFMPEG = os.environ.get("FFMPEG_PATH", "ffmpeg")
FFPROBE = os.environ.get("FFPROBE_PATH", "ffprobe")


def run_visual_qa(video_path: Path, out_json: Path, cuts_cfg: dict | None = None) -> dict:
    cfg = cuts_cfg or {}
    probe_raw = subprocess.check_output(
        [FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(video_path)],
        text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).strip()
    vw, vh = [int(x) for x in probe_raw.split(",")[:2]]
    w, h = (160, 90) if vw >= vh else (90, 160)

    raw = subprocess.run(
        [FFMPEG, "-v", "error", "-i", str(video_path), "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        capture_output=True,
        check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout

    fr = np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.float32) / 255.0
    n = len(fr)
    mean = fr.mean((1, 2))
    diff = np.r_[0.0, np.abs(np.diff(fr, axis=0)).mean((1, 2))]

    planned_cuts = set(cfg.get("cuts", [])) | {f for f in range(n) if diff[f] > 0.22}
    xf_windows = cfg.get("xfade_windows", [])  # list of [start_frame, end_frame]

    def near_planned(f: int) -> bool:
        if any(abs(f - c) <= 3 for c in planned_cuts):
            return True
        return any(a - 2 <= f <= b + 2 for a, b in xf_windows)

    issues: list[dict] = []
    for f in range(n):
        if mean[f] < 0.04:
            issues.append({"frame": int(f), "type": "black_frame", "value": round(float(mean[f]), 3)})
        elif mean[f] > 0.95:
            issues.append({"frame": int(f), "type": "white_frame", "value": round(float(mean[f]), 3)})
        if f > 0 and 0.09 < diff[f] <= 0.22 and not near_planned(f):
            issues.append({"frame": int(f), "type": "visual_pop", "value": round(float(diff[f]), 3)})

    run = 0
    for f in range(1, n):
        run = run + 1 if diff[f] < 0.0008 else 0
        if run == 12:
            issues.append({"frame": int(f - 11), "type": "frozen_12_frames", "value": None})

    lo = subprocess.run(
        [FFMPEG, "-hide_banner", "-i", str(video_path), "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True,
        text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stderr
    summary = lo[lo.rfind("Summary:") :].strip() if "Summary:" in lo else "no_audio"

    report = {
        "frames": int(n),
        "issue_count": len(issues),
        "issues": issues[:50],
        "loudness_summary": summary[:600],
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Automated frame-by-frame visual & loudness QA.")
    ap.add_argument("video_mp4")
    ap.add_argument("out_json")
    ap.add_argument("--cuts-json", default=None)
    args = ap.parse_args()
    cfg = json.loads(Path(args.cuts_json).read_text(encoding="utf-8-sig")) if args.cuts_json and Path(args.cuts_json).exists() else None
    rep = run_visual_qa(Path(args.video_mp4), Path(args.out_json), cfg)
    print(json.dumps({"frames": rep["frames"], "issue_count": rep["issue_count"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
