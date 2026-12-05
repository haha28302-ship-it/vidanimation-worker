"""Procedural SFX synthesizer, multi-mood BGM generator, and sidechain audio mixer for vidanimation."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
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


def _env(n: int, a: float = 0.004, d: float = 0.3, sr: int = SR) -> np.ndarray:
    t = np.arange(n, dtype=np.float32) / sr
    return (np.minimum(1.0, t / max(1e-4, a)) * np.exp(-t / max(1e-4, d))).astype(np.float32)


def _sweep(f0: float, f1: float, dur: float, a: float = 0.004, dec: float | None = None, sr: int = SR) -> np.ndarray:
    n = max(1, int(dur * sr))
    t = np.arange(n, dtype=np.float32) / sr
    f = f0 + (f1 - f0) * (t / max(1e-4, t[-1] if len(t) > 1 else 1.0))
    return (np.sin(2 * np.pi * np.cumsum(f) / sr) * _env(n, a, dec or dur / 3.0, sr)).astype(np.float32)


def _tone(freq: float, dur: float, kind: str = "marimba", vel: float = 1.0, sr: int = SR) -> np.ndarray:
    n = max(1, int(dur * sr))
    t = np.arange(n, dtype=np.float32) / sr
    if kind == "marimba":
        s = np.sin(2 * np.pi * freq * t) + 0.25 * np.sin(2 * np.pi * 4 * freq * t) * np.exp(-t / 0.05)
        e = _env(n, 0.003, 0.26, sr)
    elif kind == "epiano":
        s = np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(2 * np.pi * 2 * freq * t) * np.exp(-t / 0.4)
        e = _env(n, 0.01, 0.7, sr)
    elif kind == "musicbox":
        s = (
            np.sin(2 * np.pi * freq * t)
            + 0.35 * np.sin(2 * np.pi * 2.76 * freq * t) * np.exp(-t / 0.15)
            + 0.15 * np.sin(2 * np.pi * 5.4 * freq * t) * np.exp(-t / 0.07)
        )
        e = _env(n, 0.002, 0.9, sr)
    elif kind == "piano":
        s = np.sin(2 * np.pi * freq * t) + 0.4 * np.sin(2 * np.pi * 2 * freq * t) * np.exp(-t / 0.5) + 0.2 * np.sin(2 * np.pi * 3 * freq * t) * np.exp(-t / 0.3)
        e = _env(n, 0.004, 1.0, sr)
    elif kind == "pizz":
        s = np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(2 * np.pi * 3 * freq * t) * np.exp(-t / 0.03)
        e = _env(n, 0.002, 0.09, sr)
    else:
        s = np.sin(2 * np.pi * freq * t) + 0.5 * np.sin(2 * np.pi * 2 * freq * t) * np.exp(-t / 0.1)
        e = _env(n, 0.002, 0.16, sr)
    return (s * e * vel).astype(np.float32)


def synth_sfx(name: str, pitch: float = 1.0, sr: int = SR) -> np.ndarray:
    """Synthesize a clean, royalty-free procedural SFX waveform (15+ cues)."""
    cue = (name or "pop").strip().lower()
    p = float(np.clip(pitch, 0.5, 2.0))
    rng = np.random.default_rng(abs(hash(cue)) % (2**31))

    if any(k in cue for k in ("whoosh", "swoosh", "slide", "swipe")):
        dur = 0.28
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

    if any(k in cue for k in ("sparkle", "magic", "shimmer")):
        dur = 0.65
        s = np.zeros(int(dur * sr), dtype=np.float32)
        notes = [1318.5 * p, 1568.0 * p, 2093.0 * p, 2637.0 * p]
        for i, f in enumerate(notes):
            x = _tone(f, 0.32, "musicbox", 0.55, sr)
            idx = int(i * 0.065 * sr)
            m = min(len(x), len(s) - idx)
            if m > 0:
                s[idx : idx + m] += x[:m]
        return (s * 0.7).astype(np.float32)

    if any(k in cue for k in ("boing", "bounce", "spring")):
        dur = 0.45
        n = int(dur * sr)
        t = np.arange(n, dtype=np.float32) / sr
        f = (180.0 * p) + (260.0 * p) * np.abs(np.sin(2 * np.pi * 3.0 * t)) * np.exp(-t / 0.25)
        return (np.sin(2 * np.pi * np.cumsum(f) / sr) * _env(n, 0.003, 0.20, sr) * 0.6).astype(np.float32)

    if any(k in cue for k in ("tanya", "question", "curious")):
        return (np.concatenate([_sweep(400 * p, 520 * p, 0.12, sr=sr), _sweep(520 * p, 720 * p, 0.18, sr=sr)]) * 0.55).astype(np.float32)

    if any(k in cue for k in ("alarm", "alert", "warn")):
        s = np.zeros(int(0.85 * sr), dtype=np.float32)
        seg_n = int(0.08 * sr)
        t_seg = np.arange(seg_n, dtype=np.float32) / sr
        beep = np.sin(2 * np.pi * (1900.0 * p) * t_seg) * _env(seg_n, 0.002, 0.05, sr) * 0.45
        for k in (0.0, 0.11, 0.38, 0.49):
            idx = int(k * sr)
            m = min(len(beep), len(s) - idx)
            if m > 0:
                s[idx : idx + m] += beep[:m]
        return s

    if any(k in cue for k in ("kilat", "flash", "zap")):
        n = int(0.20 * sr)
        noise = rng.normal(0, 1, n).astype(np.float32)
        sos = signal.butter(2, [2000, 7800], btype="bandpass", fs=sr, output="sos")
        n_filt = signal.sosfilt(sos, noise) * _env(n, 0.001, 0.06, sr) * 0.35
        return (_sweep(320 * p, 2400 * p, 0.20, 0.002, 0.11, sr) * 0.45 + n_filt).astype(np.float32)

    if any(k in cue for k in ("iris", "reveal")):
        return (_sweep(300 * p, 1050 * p, 0.35, 0.01, 0.2, sr) * 0.45).astype(np.float32)

    if any(k in cue for k in ("step", "langkah", "walk")):
        n = int(0.07 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        th = np.sin(2 * np.pi * (140 * p) * t) * _env(n, 0.001, 0.02, sr)
        nz = rng.normal(0, 0.4, n).astype(np.float32) * _env(n, 0.001, 0.012, sr)
        return ((th + nz) * 0.45).astype(np.float32)

    if any(k in cue for k in ("clink", "coin", "metal")):
        dur = 0.18
        t = np.arange(int(dur * sr), dtype=np.float32) / sr
        f0 = 2400.0 * p
        y = np.sin(2 * np.pi * f0 * t) * np.exp(-t / 0.04) + 0.5 * np.sin(2 * np.pi * f0 * 2.5 * t) * np.exp(-t / 0.02)
        return (y * 0.45).astype(np.float32)

    if any(k in cue for k in ("vibes", "warm_bell")):
        return _tone(660.0 * p, 0.75, "epiano", 0.55, sr)

    if any(k in cue for k in ("musicbox", "celesta")):
        return _tone(1046.5 * p, 0.70, "musicbox", 0.55, sr)

    if any(k in cue for k in ("chime", "ding", "success", "bell")):
        dur = 0.48
        n = int(dur * sr)
        t = np.linspace(0, dur, n, endpoint=False)
        f1, f2, f3 = 880.0 * p, 1318.5 * p, 1760.0 * p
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


def _hz(midi: int) -> float:
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


def _pad(chord: list[int], dur: float, vel: float = 0.14) -> np.ndarray:
    n = max(1, int(dur * SR))
    t = np.arange(n, dtype=np.float32) / SR
    s = sum(np.sin(2 * np.pi * _hz(m) * t) + 0.25 * np.sin(2 * np.pi * _hz(m) * 2.002 * t) for m in chord)
    e = np.minimum(1.0, t / 0.5) * np.minimum(1.0, (dur - t) / 0.5)
    return (s * e * vel / max(1, len(chord))).astype(np.float32)


def _put(out: np.ndarray, seg: np.ndarray, t_sec: float) -> None:
    a = int(t_sec * SR)
    if a < 0 or a >= len(out):
        return
    m = min(len(seg), len(out) - a)
    if m > 0:
        out[a : a + m] += seg[:m]


MOODS = {
    "ceria": dict(bpm=112, ch=[[60, 64, 67], [55, 59, 62], [57, 60, 64], [53, 57, 60]], lead="marimba", pat="arp8", bass=1, perc="shaker"),
    "santai": dict(bpm=84, ch=[[60, 64, 67, 71], [57, 60, 64, 67], [53, 57, 60, 64], [55, 59, 62, 65]], lead="epiano", pat="arp4", bass=1, perc="brush"),
    "hangat": dict(bpm=76, ch=[[60, 64, 67], [57, 60, 64], [53, 57, 60], [55, 59, 62]], lead="musicbox", pat="slow", pad=1),
    "sedih": dict(bpm=62, ch=[[57, 60, 64], [53, 57, 60], [48, 52, 55], [52, 56, 59]], lead="piano", pat="sparse", pad=1),
    "tegang": dict(bpm=104, ch=[[45, 48, 52], [44, 47, 51], [45, 48, 52], [41, 44, 48]], lead="pluck", pat="tick", drone=1),
    "semangat": dict(bpm=128, ch=[[62, 66, 69], [57, 61, 64], [59, 62, 66], [55, 59, 62]], lead="marimba", pat="arp8", bass=1, perc="kick"),
    "lucu": dict(bpm=120, ch=[[60, 64, 67], [65, 69, 72], [67, 71, 74], [60, 64, 67]], lead="pizz", pat="bounce", bass=1),
    "misteri": dict(bpm=70, ch=[[57, 60, 63], [56, 59, 62], [57, 60, 63], [53, 56, 59]], lead="musicbox", pat="sparse", drone=1),
    "malam": dict(bpm=66, ch=[[60, 64, 67], [57, 60, 64], [53, 57, 60], [55, 59, 62]], lead="musicbox", pat="slow", pad=1),
    # Aliases for v3.0 presets
    "explainer": dict(bpm=108, ch=[[60, 64, 67], [57, 60, 64], [53, 57, 60], [55, 59, 62]], lead="marimba", pat="arp8", bass=1, perc="shaker"),
    "cinematic": dict(bpm=78, ch=[[57, 60, 64], [53, 57, 60], [55, 59, 62], [52, 55, 59]], lead="piano", pat="slow", pad=1, bass=1),
    "history": dict(bpm=84, ch=[[55, 58, 62], [51, 55, 58], [53, 56, 60], [50, 53, 57]], lead="musicbox", pat="arp4", pad=1, bass=1),
    "tech": dict(bpm=116, ch=[[59, 62, 66], [57, 60, 64], [55, 59, 62], [57, 61, 64]], lead="pluck", pat="tick", bass=1, perc="shaker"),
}


def synth_mood_segment(mood: str, dur: float, seed: int = 1) -> np.ndarray:
    m_cfg = MOODS.get((mood or "explainer").strip().lower(), MOODS["explainer"])
    rng = np.random.default_rng(seed)
    out = np.zeros(int((dur + 1.5) * SR), dtype=np.float32)
    beat = 60.0 / m_cfg["bpm"]
    bar, t = 0, 0.0

    while t < dur + 0.5:
        ch = m_cfg["ch"][bar % 4]
        pat = m_cfg["pat"]
        if pat == "arp8":
            steps = [(k * beat / 2, ch[[0, 1, 2, 1, 0, 2, 1, 2][k] % len(ch)] + 12, 0.5 if k % 2 else 0.7) for k in range(8)]
        elif pat == "arp4":
            steps = [(k * beat, ch[k % len(ch)] + 12, 0.6) for k in range(4)]
        elif pat == "slow":
            steps = [(0.0, ch[2 % len(ch)] + 12, 0.65), (beat * 1.5, ch[1 % len(ch)] + 12, 0.5), (beat * 2.5, ch[0] + 24, 0.55)]
        elif pat == "sparse":
            steps = [(0.0, ch[2 % len(ch)] + 12, 0.75), (beat * 2.5, ch[1 % len(ch)] + 12, 0.5)]
        elif pat == "tick":
            steps = [(k * beat / 2, ch[0] + 24 if k % 4 == 0 else ch[2 % len(ch)] + 12, 0.35) for k in range(8)]
        else:  # bounce
            steps = [(k * beat / 2, ch[[0, 2, 1, 2][k % 4] % len(ch)] + 12, 0.6) for k in (0, 1, 2, 3, 5, 7)]

        for off, midi, vel in steps:
            _put(out, _tone(_hz(midi), 0.7, m_cfg["lead"], vel * 0.45), t + off)

        if m_cfg.get("bass"):
            for k in (0, 2):
                ln = int(beat * 1.6 * SR)
                tb = np.arange(ln, dtype=np.float32) / SR
                _put(out, (np.sin(2 * np.pi * _hz(ch[0] - 24) * tb) * _env(ln, 0.01, 0.45) * 0.42).astype(np.float32), t + k * beat)
        if m_cfg.get("pad"):
            _put(out, _pad([c - 12 for c in ch], beat * 4, 0.16), t)
        if m_cfg.get("drone"):
            _put(out, _pad([ch[0] - 24, ch[0] - 17], beat * 4, 0.20), t)

        perc = m_cfg.get("perc")
        for k in range(8):
            tt = t + k * beat / 2
            if perc == "shaker" and k % 2 == 1:
                ln = int(0.05 * SR)
                _put(out, (rng.standard_normal(ln) * _env(ln, 0.002, 0.015) * 0.06).astype(np.float32), tt)
            elif perc == "brush" and k % 2 == 0:
                ln = int(0.12 * SR)
                _put(out, (rng.standard_normal(ln) * _env(ln, 0.01, 0.05) * 0.035).astype(np.float32), tt)
            elif perc == "kick" and k % 2 == 0:
                ln = int(0.2 * SR)
                tb = np.arange(ln, dtype=np.float32) / SR
                _put(out, (np.sin(2 * np.pi * (110 - 70 * tb / 0.2) * tb) * _env(ln, 0.002, 0.09) * 0.45).astype(np.float32), tt)
        t += beat * 4
        bar += 1

    return out[: int((dur + 1.5) * SR)]


def synth_bgm_from_timeline(sections: list[dict], total: float) -> np.ndarray:
    total = max(2.0, float(total))
    out = np.zeros(int((total + 1.0) * SR), dtype=np.float32)
    for i, sec in enumerate(sections):
        a = float(sec.get("start", 0.0))
        b = float(sec.get("end", total))
        mood = sec.get("mood", "explainer")
        dur = max(0.5, b - a)
        seg = synth_mood_segment(mood, dur + 0.8, seed=i + 3)[: int((dur + 0.8) * SR)].copy()
        fi = min(len(seg) // 2, int(min(0.8, dur / 3.0) * SR))
        if fi > 0:
            seg[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
        fo = min(len(seg) // 2, int(0.8 * SR))
        if fo > 0:
            seg[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
        _put(out, seg, max(0.0, a - 0.35 if i > 0 else a))

    out = out[: int(total * SR)]
    f_end = min(len(out) // 3, int(min(1.8, total / 4.0) * SR))
    if f_end > 0:
        out[-f_end:] *= np.linspace(1.0, 0.0, f_end, dtype=np.float32)
    peak = float(np.max(np.abs(out))) if len(out) else 1.0
    if peak > 0:
        out = (out / peak) * 0.72
    return out


def cmd_scene_sfx(args: argparse.Namespace) -> int:
    narration_wav = Path(args.narration_wav)
    events_json = Path(args.sfx_events_json)
    out_wav = Path(args.out_wav)
    duration = float(args.duration)

    events = json.loads(events_json.read_text(encoding="utf-8-sig")) if events_json.exists() else []
    arr, sr = read_wav_mono(narration_wav)
    if sr != SR:
        target_len = int(round(len(arr) * SR / sr))
        arr = np.interp(np.linspace(0, len(arr) - 1, target_len), np.arange(len(arr)), arr).astype(np.float32)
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
        # Sidechain ducking: music lowers naturally while narrator speaks, recovers in pauses
        fc = (
            f"[0:a]aresample={SR},aformat=channel_layouts=stereo,asplit=2[vo][key];"
            f"[1:a]aresample={SR},aformat=channel_layouts=stereo,volume={bgm_vol},afade=t=in:st=0:d=0.4[m0];"
            f"[m0][key]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[bgm];"
            f"[vo][bgm]amix=inputs=2:duration=first:dropout_transition=1.5:normalize=0"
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

    arr = synth_bgm_from_timeline([{"start": 0.0, "end": duration, "mood": preset}], duration)
    write_wav_mono(out_wav, arr, SR)
    print(str(out_wav))
    return 0


def cmd_synth_bgm_timeline(args: argparse.Namespace) -> int:
    sections = json.loads(Path(args.timeline_json).read_text(encoding="utf-8-sig"))
    duration = max(2.0, float(args.duration))
    out_wav = Path(args.out_wav)
    merged: list[dict] = []
    for sec in sections:
        m = sec.get("mood", "explainer")
        if merged and merged[-1]["mood"] == m:
            merged[-1]["end"] = sec["end"]
        else:
            merged.append({"start": sec["start"], "end": sec["end"], "mood": m})
    if merged:
        merged[-1]["end"] = duration
    arr = synth_bgm_from_timeline(merged, duration)
    write_wav_mono(out_wav, arr, SR)
    print(str(out_wav))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Procedural SFX and Sidechain Audio Mixer for vidanimation.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sfx = sub.add_parser("scene-sfx", help="Synthesize procedural SFX events and mix with narration WAV.")
    p_sfx.add_argument("narration_wav")
    p_sfx.add_argument("sfx_events_json")
    p_sfx.add_argument("duration", type=float)
    p_sfx.add_argument("out_wav")
    p_sfx.set_defaults(func=cmd_scene_sfx)

    p_mix = sub.add_parser("master-mix", help="Mix optional BGM with sidechain ducking and apply loudnorm.")
    p_mix.add_argument("video_mp4")
    p_mix.add_argument("out_mp4")
    p_mix.add_argument("--bgm", default=None)
    p_mix.add_argument("--bgm-volume", type=float, default=0.20)
    p_mix.add_argument("--loudnorm", action="store_true")
    p_mix.set_defaults(func=cmd_master_mix)

    p_bgm = sub.add_parser("synth-bgm", help="Synthesize or load a royalty-free BGM track by mood preset.")
    p_bgm.add_argument("preset", choices=list(MOODS.keys()))
    p_bgm.add_argument("duration", type=float)
    p_bgm.add_argument("out_wav")
    p_bgm.set_defaults(func=cmd_synth_bgm)

    p_tl = sub.add_parser("synth-bgm-timeline", help="Synthesize multi-mood BGM from scene timeline JSON.")
    p_tl.add_argument("timeline_json")
    p_tl.add_argument("duration", type=float)
    p_tl.add_argument("out_wav")
    p_tl.set_defaults(func=cmd_synth_bgm_timeline)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
