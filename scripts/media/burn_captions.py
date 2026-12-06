"""Burn word-timed styled captions onto ai_video / image_motion MP4s using Pillow + FFmpeg."""

import argparse
import json
import os
from pathlib import Path
import subprocess
from PIL import Image, ImageDraw, ImageFont

FFMPEG = os.environ.get("FFMPEG_PATH", "ffmpeg")
FFPROBE = os.environ.get("FFPROBE_PATH", "ffprobe")


def _probe_video(mp4: Path) -> tuple[int, int, float]:
    raw = subprocess.check_output(
        [FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration", "-of", "json", str(mp4)],
        text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    j = json.loads(raw)
    st = j["streams"][0]
    dur = float(j["format"]["duration"])
    return int(st["width"]), int(st["height"]), dur


def _load_font(fonts_dir: Path, names: list[str], size: int) -> ImageFont.FreeTypeFont:
    for n in names:
        cand = fonts_dir / n
        if cand.exists():
            return ImageFont.truetype(str(cand), size=size)
    return ImageFont.load_default()


def _build_chunks_ink(words: list[dict], max_chars: int = 22, max_words: int = 4) -> list[dict]:
    chunks = []
    cur = []
    for w in words:
        txt = str(w.get("text", "")).strip()
        if not txt or w.get("at") is None:
            continue
        t0 = float(w["at"])
        t1 = float(w.get("end") or (t0 + 0.3))
        cand = " ".join([c["text"] for c in cur] + [txt])
        if cur and (len(cur) >= max_words or len(cand) > max_chars):
            chunks.append({
                "text": " ".join(c["text"] for c in cur),
                "start": cur[0]["start"],
                "end": t0,
            })
            cur = []
        cur.append({"text": txt, "start": t0, "end": t1, "key": bool(w.get("key"))})
    if cur:
        chunks.append({
            "text": " ".join(c["text"] for c in cur),
            "start": cur[0]["start"],
            "end": cur[-1]["end"] + 0.35,
        })
    return chunks


def _build_chunks_karaoke(words: list[dict], max_chars: int = 20, max_words: int = 3) -> list[dict]:
    chunks = []
    cur = []
    for w in words:
        txt = str(w.get("text", "")).strip()
        if not txt or w.get("at") is None:
            continue
        t0 = float(w["at"])
        t1 = float(w.get("end") or (t0 + 0.3))
        cand = " ".join([c["text"] for c in cur] + [txt])
        if cur and (len(cur) >= max_words or len(cand) > max_chars):
            chunks.append({"words": cur, "start": cur[0]["start"], "end": t0})
            cur = []
        cur.append({"text": txt, "start": t0, "end": t1, "key": bool(w.get("key"))})
    if cur:
        chunks.append({"words": cur, "start": cur[0]["start"], "end": cur[-1]["end"] + 0.35})
    return chunks


def _ease_out_back(u: float) -> float:
    u = max(0.0, min(1.0, u))
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * ((u - 1.0) ** 3) + c1 * ((u - 1.0) ** 2)


def main() -> int:
    parser = argparse.ArgumentParser(description="Burn word-timed styled captions onto MP4.")
    parser.add_argument("--video", required=True)
    parser.add_argument("--words", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--style", default="ink_story", choices=["ink_story", "stickman_pop", "photoreal_plain", "blocky_karaoke", "mascot_select_box"])
    parser.add_argument("--fonts-dir", required=True)
    parser.add_argument("--fps", type=float, default=30.0)
    args = parser.parse_args()

    in_mp4 = Path(args.video)
    out_mp4 = Path(args.out)
    words_data = json.loads(Path(args.words).read_text(encoding="utf-8-sig"))
    raw_words = words_data.get("words", [])
    words = [
        {"text": w.get("text", ""), "at": w.get("start", w.get("at")), "end": w.get("end"), "key": bool(w.get("key"))}
        for w in raw_words
        if w.get("start", w.get("at")) is not None
    ]

    w_px, h_px, dur = _probe_video(in_mp4)
    if not words:
        subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(in_mp4), "-c", "copy", str(out_mp4)], check=True)
        return 0

    scale = w_px / 1080.0
    fonts_dir = Path(args.fonts_dir)
    fps = float(args.fps)
    total_frames = max(1, int(round(dur * fps)))

    if args.style == "ink_story":
        font = _load_font(fonts_dir, ["Poppins-Bold.ttf", "Poppins-ExtraBold.ttf"], max(24, int(round(80 * scale))))
        chunks = _build_chunks_ink(words, max_chars=18, max_words=4)
        y_pos = int(round(h_px * 0.80))
        stroke_w = max(2, int(round(6 * scale)))
    elif args.style == "stickman_pop":
        font_names = ["Poppins-ExtraBold.ttf", "Poppins-Bold.ttf"]
        y_pos = int(round(h_px * 0.70))
        stroke_w = max(3, int(round(9 * scale)))
    elif args.style == "photoreal_plain":
        font = _load_font(fonts_dir, ["PlusJakartaSans.ttf", "Poppins-Bold.ttf"], max(22, int(round(68 * scale))))
        chunks = _build_chunks_ink(words, max_chars=24, max_words=3)
        y_pos = int(round(h_px * 0.78))
        stroke_w = max(2, int(round(4 * scale)))
    elif args.style == "mascot_select_box":
        font_reg = _load_font(fonts_dir, ["PlusJakartaSans.ttf", "Poppins-Bold.ttf"], max(20, int(round(46 * scale))))
        font_bold = _load_font(fonts_dir, ["Poppins-Bold.ttf", "Poppins-ExtraBold.ttf"], max(20, int(round(48 * scale))))
        chunks = _build_chunks_karaoke(words, max_chars=26, max_words=5)
        y_pos = int(round(h_px * 0.1875))
    else:  # blocky_karaoke
        font = _load_font(fonts_dir, ["PlusJakartaSans.ttf", "Poppins-Bold.ttf"], max(20, int(round(52 * scale))))
        chunks = _build_chunks_karaoke(words, max_chars=20, max_words=3)
        y_pos = int(round(h_px * 0.69))
        stroke_w = 0

    ff = subprocess.Popen(
        [
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(in_mp4),
            "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w_px}x{h_px}", "-r", str(fps), "-i", "-",
            "-filter_complex", "[0:v][1:v]overlay=0:0:shortest=1,format=yuv420p[vout]",
            "-map", "[vout]", "-map", "0:a?",
            "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart", str(out_mp4),
        ],
        stdin=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )

    empty_bytes = Image.new("RGBA", (w_px, h_px), (0, 0, 0, 0)).tobytes()
    fade_s = 3.0 / max(1.0, fps)

    try:
        for f_idx in range(total_frames):
            t = f_idx / fps
            if args.style == "stickman_pop":
                active = None
                for w in words:
                    if t >= float(w["at"]) - (1.0 / fps) and t <= float(w.get("end") or (w["at"] + 0.35)) + 0.12:
                        active = w
                if active is None:
                    ff.stdin.write(empty_bytes)
                    continue
                age_f = max(0.0, (t - float(active["at"])) * fps)
                pop_sc = 0.6 + 0.4 * _ease_out_back(min(1.0, age_f / 4.0))
                if active.get("key"):
                    pop_sc *= 1.12
                fill = (255, 216, 74, 255) if active.get("key") else (255, 255, 255, 255)
                dyn_sz = max(18, int(round(74 * scale * pop_sc)))
                dyn_font = _load_font(fonts_dir, font_names, dyn_sz)
                dyn_stroke = max(2, int(round(stroke_w * pop_sc)))
                im = Image.new("RGBA", (w_px, h_px), (0, 0, 0, 0))
                d = ImageDraw.Draw(im)
                d.text((w_px // 2, y_pos + max(2, int(4 * scale))), active["text"], font=dyn_font, anchor="mm", fill=(0, 0, 0, 120), stroke_width=dyn_stroke, stroke_fill=(0, 0, 0, 120))
                d.text((w_px // 2, y_pos), active["text"], font=dyn_font, anchor="mm", fill=fill, stroke_width=dyn_stroke, stroke_fill=(0, 0, 0, 255))
                ff.stdin.write(im.tobytes())
            elif args.style in ("blocky_karaoke", "mascot_select_box"):
                active_c = None
                for c in chunks:
                    if t >= c["start"] - (1.0 / fps) and t <= c["end"]:
                        active_c = c
                        break
                if active_c is None:
                    ff.stdin.write(empty_bytes)
                    continue
                c_words = active_c["words"]
                im = Image.new("RGBA", (w_px, h_px), (0, 0, 0, 0))
                d = ImageDraw.Draw(im)
                sp_w = d.textlength(" ", font=font if args.style == "blocky_karaoke" else font_bold)
                if args.style == "blocky_karaoke":
                    widths = [d.textlength(cw["text"], font=font) for cw in c_words]
                    tot_w = sum(widths) + sp_w * max(0, len(c_words) - 1)
                    pad_x, pad_y = int(18 * scale), int(12 * scale)
                    box_h = int(66 * scale)
                    x0 = int(w_px / 2 - tot_w / 2)
                    d.rounded_rectangle([x0 - pad_x, y_pos - box_h // 2 - pad_y // 2, x0 + tot_w + pad_x, y_pos + box_h // 2 + pad_y // 2], radius=int(12 * scale), fill=(20, 22, 25, 235))
                    cur_x = float(x0)
                    for cw, ww in zip(c_words, widths):
                        is_cur = (t >= cw["start"] - (1.0 / fps) and t <= cw["end"] + 0.08)
                        col = (248, 243, 12, 255) if is_cur else (252, 255, 255, 255)
                        d.text((cur_x, y_pos), cw["text"], font=font, anchor="lm", fill=col)
                        cur_x += ww + sp_w
                else:
                    vis = [cw for cw in c_words if t >= cw["start"] - (1.0 / fps)]
                    if not vis:
                        ff.stdin.write(empty_bytes)
                        continue
                    widths = [d.textlength(cw["text"], font=font_bold) for cw in c_words]
                    tot_w = sum(widths) + sp_w * max(0, len(c_words) - 1)
                    cur_x = float(w_px / 2 - tot_w / 2)
                    key_idx = next((i for i, cw in enumerate(c_words) if cw.get("key")), -1)
                    for i, (cw, ww) in enumerate(zip(c_words, widths)):
                        if t >= cw["start"] - (1.0 / fps):
                            is_cur = (t <= cw["end"] + 0.08)
                            f_use = font_bold if is_cur else font_reg
                            col = (255, 255, 255, 255) if is_cur else (110, 110, 110, 255)
                            if i == key_idx:
                                bx0, by0 = int(cur_x - 8 * scale), int(y_pos - 28 * scale)
                                bx1, by1 = int(cur_x + ww + 8 * scale), int(y_pos + 28 * scale)
                                d.rectangle([bx0, by0, bx1, by1], fill=(61, 119, 209, 32), outline=(61, 119, 209, 255), width=max(2, int(2 * scale)))
                                hr = max(4, int(6 * scale))
                                for hx, hy in ((bx0, by0), (bx1, by1)):
                                    d.ellipse([hx - hr, hy - hr, hx + hr, hy + hr], fill=(61, 119, 209, 255), outline=(255, 255, 255, 255), width=max(1, int(2 * scale)))
                            d.text((cur_x, y_pos), cw["text"], font=f_use, anchor="lm", fill=col)
                        cur_x += ww + sp_w
                ff.stdin.write(im.tobytes())
            else:
                active_c = None
                for c in chunks:
                    if t >= c["start"] - (1.0 / fps) and t <= c["end"]:
                        active_c = c
                        break
                if active_c is None:
                    ff.stdin.write(empty_bytes)
                    continue
                alpha = int(round(255 * min(1.0, max(0.0, (t - (active_c["start"] - (1.0 / fps))) / fade_s)))) if args.style == "ink_story" else 255
                im = Image.new("RGBA", (w_px, h_px), (0, 0, 0, 0))
                d = ImageDraw.Draw(im)
                if args.style == "blocky_karaoke":
                    bbox = d.textbbox((w_px // 2, y_pos), active_c["text"], font=font, anchor="mm")
                    pad_x, pad_y = int(18 * scale), int(10 * scale)
                    d.rounded_rectangle([bbox[0] - pad_x, bbox[1] - pad_y, bbox[2] + pad_x, bbox[3] + pad_y], radius=int(12 * scale), fill=(20, 22, 25, 235))
                    d.text((w_px // 2, y_pos), active_c["text"], font=font, anchor="mm", fill=(248, 243, 12, 255))
                elif args.style == "ink_story":
                    d.text((w_px // 2, y_pos + max(2, int(3 * scale))), active_c["text"], font=font, anchor="mm", fill=(0, 0, 0, int(alpha * 0.40)))
                    d.text((w_px // 2, y_pos), active_c["text"], font=font, anchor="mm", fill=(220, 169, 6, alpha), stroke_width=stroke_w, stroke_fill=(11, 11, 11, alpha))
                else:
                    d.text((w_px // 2, y_pos + max(2, int(2 * scale))), active_c["text"], font=font, anchor="mm", fill=(0, 0, 0, 150))
                    d.text((w_px // 2, y_pos), active_c["text"], font=font, anchor="mm", fill=(255, 255, 255, 255), stroke_width=stroke_w, stroke_fill=(0, 0, 0, 255))
                ff.stdin.write(im.tobytes())
    finally:
        if ff.stdin:
            ff.stdin.close()
    rc = ff.wait()
    if rc != 0:
        raise RuntimeError(f"burn_captions FFmpeg failed with exit code {rc}")
    print(str(out_mp4))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
