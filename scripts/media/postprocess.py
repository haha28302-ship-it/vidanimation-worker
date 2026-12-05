"""2D finishing, Ken Burns image-motion, and boiling-title toolkit for vidanimation."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw

FFMPEG = os.environ.get("FFMPEG_PATH", "ffmpeg")
FFPROBE = os.environ.get("FFPROBE_PATH", "ffprobe")


def run_ffmpeg(args: list[str]) -> None:
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *args]
    res = subprocess.run(cmd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed with exit code {res.returncode}")


def cmd_finish(args: argparse.Namespace) -> int:
    in_path = Path(args.input)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if args.preset == "hand_drawn_2d":
        fps = args.fps if args.fps is not None else 12
        shift = args.rgb_shift if args.rgb_shift is not None else 2
        grain = args.grain if args.grain is not None else 8
    elif args.preset == "editorial_grain":
        fps = args.fps if args.fps is not None else args.container_fps
        shift = args.rgb_shift if args.rgb_shift is not None else 1
        grain = args.grain if args.grain is not None else 5
    else:
        fps = args.fps if args.fps is not None else args.container_fps
        shift = args.rgb_shift if args.rgb_shift is not None else 0
        grain = args.grain if args.grain is not None else 0

    vf_parts: list[str] = []
    if fps != args.container_fps:
        vf_parts.append(f"fps={fps}")
    if args.width and args.height:
        vf_parts.append(
            f"scale={args.width}:{args.height}:force_original_aspect_ratio=decrease"
        )
        vf_parts.append(
            f"pad={args.width}:{args.height}:(ow-iw)/2:(oh-ih)/2:color=#111318"
        )
    if shift > 0:
        vf_parts.append("format=rgba")
        vf_parts.append(f"rgbashift=rh={shift}:bh=-{shift}")
    if grain > 0:
        vf_parts.append(f"noise=alls={grain}:allf=t+u")
    vf_parts.append("format=yuv420p")

    ffmpeg_args = [
        "-i", str(in_path),
        "-vf", ",".join(vf_parts),
        "-r", str(args.container_fps),
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        "-movflags", "+faststart",
        str(out_path),
    ]
    run_ffmpeg(ffmpeg_args)
    print(str(out_path))
    return 0


def _probe_dur(mp4_path: Path) -> float:
    try:
        raw = subprocess.check_output(
            [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(mp4_path)],
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).strip()
        return max(0.5, float(raw))
    except Exception:
        return 2.0


def cmd_contact_sheet(args: argparse.Namespace) -> int:
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    scenes = [Path(p) for p in args.scenes if Path(p).exists()]
    if not scenes:
        raise ValueError("No valid scene MP4s provided for contact sheet.")

    tile_w = args.tile_width
    cols = 3  # Start, Mid, End per scene row
    rows = len(scenes)

    tiles: list[Image.Image] = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for idx, sc_path in enumerate(scenes, start=1):
            dur = _probe_dur(sc_path)
            stamps = [
                ("Start", min(0.35, dur * 0.15)),
                ("Mid", dur * 0.50),
                ("End", max(0.1, dur - 0.35)),
            ]
            for tag, ts in stamps:
                frame_png = tmp_dir / f"tile_{idx:02d}_{tag}.png"
                run_ffmpeg([
                    "-ss", f"{ts:.3f}", "-i", str(sc_path),
                    "-vframes", "1", "-vf", f"scale={tile_w}:-1",
                    str(frame_png),
                ])
                if not frame_png.exists():
                    run_ffmpeg([
                        "-i", str(sc_path),
                        "-vframes", "1", "-vf", f"scale={tile_w}:-1",
                        str(frame_png),
                    ])
                im = Image.open(frame_png).convert("RGB")
                draw = ImageDraw.Draw(im)
                label = f"S{idx} {tag}"
                draw.rectangle([8, 8, 8 + len(label) * 8 + 14, 32], fill=(10, 15, 25))
                draw.text((15, 13), label, fill=(248, 250, 252))
                tiles.append(im)

    tile_h = max(im.height for im in tiles)
    gap = 10
    sheet_w = cols * tile_w + (cols + 1) * gap
    sheet_h = rows * tile_h + (rows + 1) * gap
    sheet = Image.new("RGB", (sheet_w, sheet_h), (15, 23, 42))
    for i, im in enumerate(tiles):
        r, c = divmod(i, cols)
        x = gap + c * (tile_w + gap)
        y = gap + r * (tile_h + gap)
        sheet.paste(im, (x, y))

    sheet.save(out_path, format="PNG")
    print(str(out_path))
    return 0


def cmd_image_motion(args: argparse.Namespace) -> int:
    in_img = Path(args.input)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    frames = max(1, int(round(args.duration * args.fps)))
    w, h = args.width, args.height
    # Smooth Ken Burns zoom-in from 1.0 to 1.08 centered
    zoom_expr = f"1.0+0.08*(on/{frames})"
    vf = (
        f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,"
        f"crop={w*2}:{h*2},"
        f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d={frames}:s={w}x{h}:fps={args.fps},"
        f"format=yuv420p"
    )

    ffmpeg_args = ["-loop", "1", "-i", str(in_img)]
    if args.audio:
        ffmpeg_args.extend(["-i", str(args.audio)])
    ffmpeg_args.extend(["-vf", vf, "-t", str(args.duration), "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"])
    if args.audio:
        ffmpeg_args.extend(["-c:a", "aac", "-b:a", "192k", "-af", "apad"])
    ffmpeg_args.extend(["-movflags", "+faststart", str(out_path)])
    run_ffmpeg(ffmpeg_args)
    print(str(out_path))
    return 0


def _probe_dur(mp4_path: Path) -> float:
    try:
        raw = subprocess.check_output(
            [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(mp4_path)],
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).strip()
        return max(0.5, float(raw))
    except Exception:
        return 2.0


def cmd_contact_sheet(args: argparse.Namespace) -> int:
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    scenes = [Path(p) for p in args.scenes if Path(p).exists()]
    if not scenes:
        raise ValueError("No valid scene MP4s provided for contact sheet.")

    tile_w = args.tile_width
    cols = 3  # Start, Mid, End per scene row
    rows = len(scenes)

    tiles: list[Image.Image] = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for idx, sc_path in enumerate(scenes, start=1):
            dur = _probe_dur(sc_path)
            stamps = [
                ("Start", min(0.35, dur * 0.15)),
                ("Mid", dur * 0.50),
                ("End", max(0.1, dur - 0.35)),
            ]
            for tag, ts in stamps:
                frame_png = tmp_dir / f"tile_{idx:02d}_{tag}.png"
                run_ffmpeg([
                    "-ss", f"{ts:.3f}", "-i", str(sc_path),
                    "-vframes", "1", "-vf", f"scale={tile_w}:-1",
                    str(frame_png),
                ])
                if not frame_png.exists():
                    run_ffmpeg([
                        "-i", str(sc_path),
                        "-vframes", "1", "-vf", f"scale={tile_w}:-1",
                        str(frame_png),
                    ])
                im = Image.open(frame_png).convert("RGB")
                draw = ImageDraw.Draw(im)
                label = f"S{idx} {tag}"
                draw.rectangle([8, 8, 8 + len(label) * 8 + 14, 32], fill=(10, 15, 25))
                draw.text((15, 13), label, fill=(248, 250, 252))
                tiles.append(im)

    tile_h = max(im.height for im in tiles)
    gap = 10
    sheet_w = cols * tile_w + (cols + 1) * gap
    sheet_h = rows * tile_h + (rows + 1) * gap
    sheet = Image.new("RGB", (sheet_w, sheet_h), (15, 23, 42))
    for i, im in enumerate(tiles):
        r, c = divmod(i, cols)
        x = gap + c * (tile_w + gap)
        y = gap + r * (tile_h + gap)
        sheet.paste(im, (x, y))

    sheet.save(out_path, format="PNG")
    print(str(out_path))
    return 0


def cmd_boiling_title(args: argparse.Namespace) -> int:
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    frames = [Path(p) for p in args.images]
    if not frames:
        raise ValueError("Provide at least 1 image.")

    w, h = args.width, args.height
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        seq_paths: list[Path] = []
        if len(frames) == 1:
            base = Image.open(frames[0]).convert("RGB").resize((w, h))
            arr = np.array(base)
            rng = np.random.default_rng(42)
            for i in range(4):
                dx = int(rng.integers(-2, 3))
                dy = int(rng.integers(-2, 3))
                shifted = np.roll(arr, shift=(dy, dx), axis=(0, 1))
                p = tmp_dir / f"frame_{i:03d}.png"
                Image.fromarray(shifted).save(p)
                seq_paths.append(p)
        else:
            for i, f in enumerate(frames):
                p = tmp_dir / f"frame_{i:03d}.png"
                Image.open(f).convert("RGB").resize((w, h)).save(p)
                seq_paths.append(p)

        total_frames = int(args.duration * args.fps)
        expanded_dir = tmp_dir / "expanded"
        expanded_dir.mkdir()
        for i in range(total_frames):
            src = seq_paths[i % len(seq_paths)]
            (expanded_dir / f"seq_{i:05d}.png").write_bytes(src.read_bytes())

        run_ffmpeg([
            "-framerate", str(args.fps),
            "-i", str(expanded_dir / "seq_%05d.png"),
            "-r", str(args.container_fps),
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            str(out_path),
        ])
    print(str(out_path))
    return 0


def _probe_dur(mp4_path: Path) -> float:
    try:
        raw = subprocess.check_output(
            [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(mp4_path)],
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).strip()
        return max(0.5, float(raw))
    except Exception:
        return 2.0


def cmd_contact_sheet(args: argparse.Namespace) -> int:
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    scenes = [Path(p) for p in args.scenes if Path(p).exists()]
    if not scenes:
        raise ValueError("No valid scene MP4s provided for contact sheet.")

    tile_w = args.tile_width
    cols = 3  # Start, Mid, End per scene row
    rows = len(scenes)

    tiles: list[Image.Image] = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for idx, sc_path in enumerate(scenes, start=1):
            dur = _probe_dur(sc_path)
            stamps = [
                ("Start", min(0.35, dur * 0.15)),
                ("Mid", dur * 0.50),
                ("End", max(0.1, dur - 0.35)),
            ]
            for tag, ts in stamps:
                frame_png = tmp_dir / f"tile_{idx:02d}_{tag}.png"
                run_ffmpeg([
                    "-ss", f"{ts:.3f}", "-i", str(sc_path),
                    "-vframes", "1", "-vf", f"scale={tile_w}:-1",
                    str(frame_png),
                ])
                if not frame_png.exists():
                    run_ffmpeg([
                        "-i", str(sc_path),
                        "-vframes", "1", "-vf", f"scale={tile_w}:-1",
                        str(frame_png),
                    ])
                im = Image.open(frame_png).convert("RGB")
                draw = ImageDraw.Draw(im)
                label = f"S{idx} {tag}"
                draw.rectangle([8, 8, 8 + len(label) * 8 + 14, 32], fill=(10, 15, 25))
                draw.text((15, 13), label, fill=(248, 250, 252))
                tiles.append(im)

    tile_h = max(im.height for im in tiles)
    gap = 10
    sheet_w = cols * tile_w + (cols + 1) * gap
    sheet_h = rows * tile_h + (rows + 1) * gap
    sheet = Image.new("RGB", (sheet_w, sheet_h), (15, 23, 42))
    for i, im in enumerate(tiles):
        r, c = divmod(i, cols)
        x = gap + c * (tile_w + gap)
        y = gap + r * (tile_h + gap)
        sheet.paste(im, (x, y))

    sheet.save(out_path, format="PNG")
    print(str(out_path))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Post-processing & 2D motion toolkit for vidanimation.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_fin = sub.add_parser("finish", help="Apply 2D finishing preset (stepped fps, chromatic aberration, grain).")
    p_fin.add_argument("--input", "-i", required=True)
    p_fin.add_argument("--output", "-o", required=True)
    p_fin.add_argument("--preset", choices=["hand_drawn_2d", "editorial_grain", "custom"], default="hand_drawn_2d")
    p_fin.add_argument("--fps", type=int, default=None)
    p_fin.add_argument("--container-fps", type=int, default=30)
    p_fin.add_argument("--rgb-shift", type=int, default=None)
    p_fin.add_argument("--grain", type=int, default=None)
    p_fin.add_argument("--width", type=int, default=None)
    p_fin.add_argument("--height", type=int, default=None)
    p_fin.set_defaults(func=cmd_finish)

    p_im = sub.add_parser("image-motion", help="Create smooth Ken Burns motion clip from a static image.")
    p_im.add_argument("--input", "-i", required=True)
    p_im.add_argument("--output", "-o", required=True)
    p_im.add_argument("--duration", type=float, required=True)
    p_im.add_argument("--width", type=int, default=1080)
    p_im.add_argument("--height", type=int, default=1920)
    p_im.add_argument("--fps", type=int, default=30)
    p_im.add_argument("--audio", default=None)
    p_im.set_defaults(func=cmd_image_motion)

    p_boil = sub.add_parser("boiling-title", help="Build 8fps boiling-line title clip from images.")
    p_boil.add_argument("--images", nargs="+", required=True)
    p_boil.add_argument("--duration", type=float, default=3.0)
    p_boil.add_argument("--fps", type=int, default=8)
    p_boil.add_argument("--container-fps", type=int, default=30)
    p_boil.add_argument("--width", type=int, default=1080)
    p_boil.add_argument("--height", type=int, default=1920)
    p_boil.add_argument("--output", "-o", required=True)
    p_boil.set_defaults(func=cmd_boiling_title)

    p_cs = sub.add_parser("contact-sheet", help="Generate a PNG grid preview from scene MP4s.")
    p_cs.add_argument("--scenes", nargs="+", required=True)
    p_cs.add_argument("--output", "-o", required=True)
    p_cs.add_argument("--cols", type=int, default=4)
    p_cs.add_argument("--tile-width", type=int, default=320)
    p_cs.set_defaults(func=cmd_contact_sheet)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
