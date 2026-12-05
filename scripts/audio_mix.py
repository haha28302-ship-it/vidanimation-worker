"""Procedural SFX synthesizer and master audio mixer (BGM + loudnorm) for vidanimation."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import wave

import numpy as np
from scipy import signal

FFMPEG = os.environ.get("FFMPEG_PATH", "ffmpeg")
SR = 24000


def read_wav_mono(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        ch = w.getnchannels()
        sw = w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if sw == 2:
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 4:
        arr = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        arr = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1)
    return arr, sr


def write_wav_mono(path: Path, arr: np.ndarray, sr: int = SR) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(arr, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def synth_sfx(name: str, pitch: float = 1.0, sr: int = SR) -> np.ndarray:
    """Synthesize a clean, royalty-free procedural SFX waveform."""
    cue = (name or "pop").strip().lower()
    p = float(np.clip(pitch, 0.5, 2.0))
    rng = np.random.default_rng(abs(hash(cue)) % (2**31))

    if any(k in cue for k in ("whoosh", "swoosh", "slide", "swipe")):
        dur = 0.25
        n = int(dur * sr)
        t = np.linspace(0, dur, n, endpoint=False)
        noise = rng.normal(0, 1, n).astype(np.float32)
        sos = signal.butter(3, [min(350 * p, 6000), min(2800 * p, 9500)], btype="bandpass", fs=sr, output="sos")
        filtered = signal.sosfilt(sos, noise)
        env = np.sin(np.pi * (t / dur)) ** 1.4
        return (filtered * env * 0.65).astype(np.float32)

    if any(k in cue for k in ("tick", "type", "tap", "click")):
        dur = 0.045
        n = int(dur * sr)
        t = np.linspace(0, dur, n, endpoint=False)
        freq = 1800.0 * p
        wave_s = np.sin(2 * np.pi * freq * t) + 0.35 * np.sin(2 * np.pi * freq * 1.9 * t)
        env = np.exp(-t * 95.0)
        return (wave_s * env * 0.55).astype(np.float32)

    if any(k in cue for k in ("impact", "hit", "thud", "boom", "slam")):
        dur = 0.30
        n = int(dur * sr)
        t = np.linspace(0, dur, n, endpoint=False)
        f0, f1 = 150.0 * p, 44.0 * p
        freq = f1 + (f0 - f1) * np.exp(-t * 18.0)
        phase = 2 * np.pi * np.cumsum(freq) / sr
        punch = np.sin(phase) * np.exp(-t * 10.0)
        click = rng.normal(0, 0.3, n) * np.exp(-t * 60.0)
        return (punch * 0.85 + click * 0.35).astype(np.float32)

    if any(k in cue for k in ("riser", "swell", "build")):
        dur = 0.60
        n = int(dur * sr)
        t = np.linspace(0, dur, n, endpoint=False)
        freq = (240.0 * p) * (2.6 ** (t / dur))
        phase = 2 * np.pi * np.cumsum(freq) / sr
        tone = 0.45 * np.sin(phase)
        noise = rng.normal(0, 0.25, n)
        sos = signal.butter(2, min(3200 * p, 9500), btype="lowpass", fs=sr, output="sos")
        n_filt = signal.sosfilt(sos, noise)
        env = (t / dur) ** 1.7 * np.exp(-np.maximum(0.0, t - 0.52) * 35.0)
        return ((tone + n_filt) * env * 0.7).astype(np.float32)

    if any(k in cue for k in ("chime", "ding", "spark", "success", "bell")):
        dur = 0.48
        n = int(dur * sr)
        t = np.linspace(0, dur, n, endpoint=False)
        f1 = 880.0 * p
        f2 = 1318.5 * p
        f3 = 1760.0 * p
        bell = 0.5 * np.sin(2 * np.pi * f1 * t) + 0.3 * np.sin(2 * np.pi * f2 * t) + 0.2 * np.sin(2 * np.pi * f3 * t)
        env = (1.0 - np.exp(-t * 180.0)) * np.exp(-t * 7.5)
        return (bell * env * 0.6).astype(np.float32)

    # Default: crisp UI pop / blip
    dur = 0.085
    n = int(dur * sr)
    t = np.linspace(0, dur, n, endpoint=False)
    freq = (520.0 * p) + (380.0 * p) * np.exp(-t * 40.0)
    phase = 2 * np.pi * np.cumsum(freq) / sr
    env = (1.0 - np.exp(-t * 250.0)) * np.exp(-t * 36.0)
    return (np.sin(phase) * env * 0.7).astype(np.float32)


def cmd_scene_sfx(args: argparse.Namespace) -> int:
    narration_wav = Path(args.narration_wav)
    events_json = Path(args.sfx_events_json)
    out_wav = Path(args.out_wav)
    duration = float(args.duration)

    events = json.loads(events_json.read_text(encoding="utf-8-sig")) if events_json.exists() else []
    arr, sr = read_wav_mono(narration_wav)
    if sr != SR:
        # Resample via linear interpolation if Piper/Edge rate differs
        target_len = int(round(len(arr) * SR / sr))
        arr = np.interp(
            np.linspace(0, len(arr) - 1, target_len),
            np.arange(len(arr)),
            arr,
        ).astype(np.float32)
        sr = SR

    total_samples = max(len(arr), int(round(duration * sr)))
    mix = np.zeros(total_samples, dtype=np.float32)
    mix[: len(arr)] = arr

    for ev in events:
        name = ev.get("name", "pop")
        t_sec = max(0.0, float(ev.get("time", 0.0)))
        gain = float(np.clip(ev.get("gain", 1.0), 0.05, 1.5)) * 0.28
        pitch = float(ev.get("pitch", 1.0))

        sfx_wave = synth_sfx(name, pitch=pitch, sr=sr) * gain
        start_idx = int(round(t_sec * sr))
        if start_idx >= total_samples:
            continue
        end_idx = min(total_samples, start_idx + len(sfx_wave))
        mix[start_idx:end_idx] += sfx_wave[: end_idx - start_idx]

    peak = float(np.max(np.abs(mix))) if len(mix) else 0.0
    if peak > 0.95:
        mix = np.tanh(mix / 0.95) * 0.95

    write_wav_mono(out_wav, mix, sr)
    print(json.dumps({"out_wav": str(out_wav), "sfx_count": len(events), "duration": duration}))
    return 0


def cmd_master_mix(args: argparse.Namespace) -> int:
    in_mp4 = Path(args.video_mp4)
    out_mp4 = Path(args.out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    bgm_path = Path(args.bgm) if args.bgm else None

    has_bgm = bgm_path is not None and bgm_path.exists()
    if not has_bgm and not args.loudnorm:
        shutil.copyfile(in_mp4, out_mp4)
        print(str(out_mp4))
        return 0

    if has_bgm:
        bgm_vol = float(np.clip(args.bgm_volume, 0.02, 0.5))
        # Loop BGM, trim/fade, duck slightly under narration, and mix cleanly
        fc = (
            f"[1:a]volume={bgm_vol},afade=t=in:st=0:d=0.4[bgm];"
            f"[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=1.5:normalize=0"
        )
        if args.loudnorm:
            fc += ",loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
        else:
            fc += "[aout]"
        cmd = [
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(in_mp4),
            "-stream_loop", "-1", "-i", str(bgm_path),
            "-filter_complex", fc,
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest", "-movflags", "+faststart",
            str(out_mp4),
        ]
    else:
        cmd = [
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(in_mp4),
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            str(out_mp4),
        ]

    res = subprocess.run(cmd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg master-mix failed with code {res.returncode}")
    print(str(out_mp4))
    return 0


def cmd_synth_bgm(args: argparse.Namespace) -> int:
    preset = args.preset.strip().lower()
    duration = max(2.0, float(args.duration))
    out_wav = Path(args.out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)

    # Check if user placed a royalty-free CC0 track in assets/bgm/<preset>.mp3|.wav
    assets_bgm = Path(__file__).resolve().parent.parent / "assets" / "bgm"
    for ext in (".wav", ".mp3", ".m4a"):
        cand = assets_bgm / f"{preset}{ext}"
        if cand.exists():
            cmd = [
                FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                "-stream_loop", "-1", "-i", str(cand),
                "-t", str(duration), "-ac", "1", "-ar", str(SR),
                "-c:a", "pcm_s16le", str(out_wav),
            ]
            res = subprocess.run(cmd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if res.returncode == 0:
                print(str(out_wav))
                return 0

    presets = {
        "explainer": {"chords": [[261.63, 329.63, 392.0], [220.0, 261.63, 329.63], [174.61, 220.0, 261.63], [196.0, 246.94, 293.66]], "bpm": 108, "cutoff": 1200},
        "cinematic": {"chords": [[220.0, 261.63, 329.63], [174.61, 220.0, 261.63], [196.0, 246.94, 293.66], [164.81, 196.0, 246.94]], "bpm": 78, "cutoff": 850},
        "history": {"chords": [[196.0, 233.08, 293.66], [155.56, 196.0, 233.08], [174.61, 207.65, 261.63], [146.83, 174.61, 220.0]], "bpm": 84, "cutoff": 950},
        "tech": {"chords": [[246.94, 293.66, 369.99], [220.0, 261.63, 329.63], [196.0, 246.94, 293.66], [220.0, 277.18, 329.63]], "bpm": 116, "cutoff": 1450},
    }
    cfg = presets.get(preset, presets["explainer"])
    n = int(round(duration * SR))
    t = np.linspace(0, duration, n, endpoint=False, dtype=np.float32)

    beat_sec = 60.0 / cfg["bpm"]
    bar_sec = beat_sec * 4.0
    chords = cfg["chords"]

    mix = np.zeros(n, dtype=np.float32)
    bar_idx = np.floor(t / bar_sec).astype(np.int32) % len(chords)
    beat_phase = (t % beat_sec) / beat_sec
    bar_phase = (t % bar_sec) / bar_sec

    # Warm pad + gentle bass + soft rhythmic pluck
    pad_env = np.sin(np.pi * np.clip(bar_phase, 0.0, 1.0)) ** 0.45
    pluck_env = np.exp(-beat_phase * 7.5)

    for c_i, chord in enumerate(chords):
        mask = (bar_idx == c_i)
        if not np.any(mask):
            continue
        tm = t[mask]
        bass = 0.34 * np.sin(2 * np.pi * (chord[0] * 0.5) * tm)
        pad = sum(0.16 * np.sin(2 * np.pi * f * tm) for f in chord)
        chord_arr = np.array(chord, dtype=np.float32)
        arp_freq = chord_arr[(np.floor(tm / beat_sec).astype(np.int32)) % len(chord)] * 2.0
        pluck = 0.14 * np.sin(2 * np.pi * arp_freq * tm) * pluck_env[mask]
        mix[mask] = (bass + pad * pad_env[mask] + pluck).astype(np.float32)

    sos = signal.butter(2, cfg["cutoff"], btype="lowpass", fs=SR, output="sos")
    mix = signal.sosfilt(sos, mix).astype(np.float32)

    fade_n = min(n // 4, int(1.0 * SR))
    if fade_n > 0:
        mix[:fade_n] *= np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
        mix[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)

    peak = float(np.max(np.abs(mix))) if len(mix) else 1.0
    if peak > 0:
        mix = (mix / peak) * 0.65

    write_wav_mono(out_wav, mix, SR)
    print(str(out_wav))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Procedural SFX and Master Audio Mixer for vidanimation.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sfx = sub.add_parser("scene-sfx", help="Synthesize procedural SFX events and mix with narration WAV.")
    p_sfx.add_argument("narration_wav")
    p_sfx.add_argument("sfx_events_json")
    p_sfx.add_argument("duration", type=float)
    p_sfx.add_argument("out_wav")
    p_sfx.set_defaults(func=cmd_scene_sfx)

    p_mix = sub.add_parser("master-mix", help="Mix optional BGM and apply loudnorm to assembled MP4.")
    p_mix.add_argument("video_mp4")
    p_mix.add_argument("out_mp4")
    p_mix.add_argument("--bgm", default=None)
    p_mix.add_argument("--bgm-volume", type=float, default=0.14)
    p_mix.add_argument("--loudnorm", action="store_true")
    p_mix.set_defaults(func=cmd_master_mix)

    p_bgm = sub.add_parser("synth-bgm", help="Synthesize or load a royalty-free BGM track by mood preset.")
    p_bgm.add_argument("preset", choices=["explainer", "cinematic", "history", "tech"])
    p_bgm.add_argument("duration", type=float)
    p_bgm.add_argument("out_wav")
    p_bgm.set_defaults(func=cmd_synth_bgm)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
